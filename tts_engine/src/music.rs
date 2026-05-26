/// Parse duration string like "5:30" or "1:15:30" to seconds.
#[pyo3::pyfunction(name = "parse_duration")]
pub fn py_parse_duration(text: &str) -> f64 {
    let trimmed = text.trim();
    let parts: Vec<&str> = trimmed.split(':').collect();
    match parts.len() {
        1 => parts[0].parse::<f64>().unwrap_or(0.0),
        2 => {
            let mins = parts[0].parse::<f64>().unwrap_or(0.0);
            let secs = parts[1].parse::<f64>().unwrap_or(0.0);
            mins * 60.0 + secs
        }
        3 => {
            let hrs = parts[0].parse::<f64>().unwrap_or(0.0);
            let mins = parts[1].parse::<f64>().unwrap_or(0.0);
            let secs = parts[2].parse::<f64>().unwrap_or(0.0);
            hrs * 3600.0 + mins * 60.0 + secs
        }
        _ => 0.0,
    }
}

/// Simple peak normalization for PCM16 stereo data.
/// Scales the entire buffer so the peak sample reaches `target_level` (0.0-1.0).
#[pyo3::pyfunction(name = "normalize_audio")]
pub fn py_normalize_audio(pcm_bytes: &[u8], target_level: f64) -> Vec<u8> {
    if pcm_bytes.len() < 4 || target_level <= 0.0 || target_level > 1.0 {
        return pcm_bytes.to_vec();
    }

    // Find peak
    let samples = pcm_bytes.len() / 2;
    let mut peak: f64 = 0.0;
    for i in 0..samples {
        let val = i16::from_le_bytes([pcm_bytes[i * 2], pcm_bytes[i * 2 + 1]]);
        let abs = val.abs() as f64;
        if abs > peak {
            peak = abs;
        }
    }

    if peak == 0.0 {
        return pcm_bytes.to_vec();
    }

    let scale = (target_level * 32767.0) / peak;
    if scale >= 1.0 {
        return pcm_bytes.to_vec();
    }

    let mut out = Vec::with_capacity(pcm_bytes.len());
    for i in 0..samples {
        let val = i16::from_le_bytes([pcm_bytes[i * 2], pcm_bytes[i * 2 + 1]]);
        let scaled = (val as f64 * scale).round().clamp(-32768.0, 32767.0) as i16;
        out.extend_from_slice(&scaled.to_le_bytes());
    }
    out
}
