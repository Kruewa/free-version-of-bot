use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use symphonia::core::audio::SampleBuffer;
use symphonia::core::codecs::DecoderOptions;
use symphonia::core::formats::FormatOptions;
use symphonia::core::io::MediaSourceStream;
use symphonia::core::meta::MetadataOptions;
use symphonia::core::probe::Hint;

mod text;
mod ratelimit;
mod giveaway;
mod music;

fn linear_resample_to_i16(
    input: &[f32],
    input_rate: u32,
    input_ch: usize,
    output_rate: u32,
    output_ch: usize,
) -> Vec<i16> {
    if input.is_empty() {
        return vec![0i16; 1024];
    }
    let ratio = input_rate as f64 / output_rate as f64;
    let in_frames = input.len() / input_ch;
    let out_frames = (in_frames as f64 / ratio).ceil() as usize;
    let mut out = vec![0i16; out_frames * output_ch];

    for of in 0..out_frames {
        let pos = of as f64 * ratio;
        let fi = pos.floor() as usize;
        let frac = pos.fract() as f32;
        for c in 0..output_ch.min(input_ch) {
            let idx = fi * input_ch + c;
            let oidx = of * output_ch + c;
            let sample = if idx + input_ch < input.len() {
                let v1 = input[idx];
                let v2 = input[idx + input_ch];
                v1 + frac * (v2 - v1)
            } else if idx < input.len() {
                input[idx]
            } else {
                0.0
            };
            out[oidx] = (sample.clamp(-1.0, 1.0) * 32767.0) as i16;
        }
        for c in input_ch..output_ch {
            let src = of * output_ch + (c % input_ch);
            let dst = of * output_ch + c;
            out[dst] = out[src];
        }
    }
    out
}

#[pyfunction]
fn mp3_to_pcm(mp3_bytes: &[u8]) -> PyResult<Vec<u8>> {
    let owned = mp3_bytes.to_vec();
    let cursor = std::io::Cursor::new(owned);
    let mss = MediaSourceStream::new(Box::new(cursor), Default::default());
    let hint = Hint::new();
    let format_opts = FormatOptions::default();
    let meta_opts = MetadataOptions::default();

    let probed = symphonia::default::get_probe()
        .format(&hint, mss, &format_opts, &meta_opts)
        .map_err(|e| PyRuntimeError::new_err(format!("Probe failed: {e}")))?;

    let mut format = probed.format;
    let track = format
        .tracks()
        .iter()
        .find(|t| t.codec_params.codec != symphonia::core::codecs::CODEC_TYPE_NULL)
        .ok_or_else(|| PyRuntimeError::new_err("No audio track found"))?;

    let codec_params = &track.codec_params;
    let track_id = track.id;

    let mut decoder = symphonia::default::get_codecs()
        .make(codec_params, &DecoderOptions::default())
        .map_err(|e| PyRuntimeError::new_err(format!("Decoder error: {e}")))?;

    let sample_rate = codec_params.sample_rate.unwrap_or(44100);
    let num_ch = codec_params
        .channels
        .map(|c| c.count())
        .unwrap_or(1);

    let mut all_samples: Vec<f32> = Vec::new();
    let mut src_rate = sample_rate;
    let mut src_ch = num_ch;

    loop {
        let packet = match format.next_packet() {
            Ok(p) => p,
            Err(symphonia::core::errors::Error::IoError(ref e))
                if e.kind() == std::io::ErrorKind::UnexpectedEof =>
            {
                break;
            }
            Err(_) => break,
        };
        if packet.track_id() != track_id {
            continue;
        }
        match decoder.decode(&packet) {
            Ok(audio_buf) => {
                let spec = *audio_buf.spec();
                src_rate = spec.rate;
                src_ch = spec.channels.count();
                let frames = audio_buf.frames();
                let mut sample_buf = SampleBuffer::new(frames as u64, spec);
                sample_buf.copy_interleaved_ref(audio_buf);
                let samples = sample_buf.samples();
                all_samples.extend_from_slice(samples);
            }
            Err(_) => continue,
        }
    }

    let pcm_i16 = linear_resample_to_i16(&all_samples, src_rate, src_ch, 48000, 2);

    let bytes: Vec<u8> = pcm_i16
        .iter()
        .flat_map(|s| s.to_le_bytes())
        .collect();

    Ok(bytes)
}

#[pymodule]
fn tts_engine(m: &Bound<'_, PyModule>) -> PyResult<()> {
    // Audio
    m.add_function(wrap_pyfunction!(mp3_to_pcm, m)?)?;

    // Text cleaning
    m.add_function(wrap_pyfunction!(text::py_clean_text, m)?)?;

    // Rate limiter
    m.add_class::<ratelimit::PyRateLimiter>()?;

    // Giveaway
    m.add_function(wrap_pyfunction!(giveaway::py_pick_winners, m)?)?;
    m.add_function(wrap_pyfunction!(giveaway::py_giveaway_add_participant, m)?)?;
    m.add_function(wrap_pyfunction!(giveaway::py_giveaway_remove_participant, m)?)?;

    // Music
    m.add_function(wrap_pyfunction!(music::py_parse_duration, m)?)?;
    m.add_function(wrap_pyfunction!(music::py_normalize_audio, m)?)?;

    Ok(())
}
