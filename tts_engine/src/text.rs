use once_cell::sync::Lazy;
use regex::Regex;
use std::collections::HashMap;

static SLANG: Lazy<Vec<(Regex, &'static str)>> = Lazy::new(|| {
    vec![
        (Regex::new(r"(?i)\balr\b").unwrap(), "alright"),
        (Regex::new(r"(?i)\bbtw\b").unwrap(), "by the way"),
        (Regex::new(r"(?i)\bidk\b").unwrap(), "I don't know"),
        (Regex::new(r"(?i)\bimo\b").unwrap(), "in my opinion"),
        (Regex::new(r"(?i)\bngl\b").unwrap(), "not gonna lie"),
        (Regex::new(r"(?i)\bnvm\b").unwrap(), "nevermind"),
        (Regex::new(r"(?i)\bomg\b").unwrap(), "oh my god"),
        (Regex::new(r"(?i)\bidc\b").unwrap(), "I don't care"),
        (Regex::new(r"(?i)\blol\b").unwrap(), "laughing out loud"),
        (Regex::new(r"(?i)\blmao\b").unwrap(), "laughing my ass off"),
        (Regex::new(r"(?i)\bgg\b").unwrap(), "good game"),
        (Regex::new(r"(?i)\bgl\b").unwrap(), "good luck"),
        (Regex::new(r"(?i)\bhf\b").unwrap(), "have fun"),
        (Regex::new(r"(?i)\bty\b").unwrap(), "thank you"),
        (Regex::new(r"(?i)\bthx\b").unwrap(), "thanks"),
        (Regex::new(r"(?i)\bnp\b").unwrap(), "no problem"),
        (Regex::new(r"(?i)\bfr\b").unwrap(), "for real"),
        (Regex::new(r"(?i)\bsus\b").unwrap(), "suspicious"),
        (Regex::new(r"(?i)\bidc\b").unwrap(), "I don't care"),
        (Regex::new(r"(?i)\bwth\b").unwrap(), "what the hell"),
        (Regex::new(r"(?i)\bgtg\b").unwrap(), "got to go"),
        (Regex::new(r"(?i)\bbrb\b").unwrap(), "be right back"),
        (Regex::new(r"(?i)\bafk\b").unwrap(), "away from keyboard"),
        (Regex::new(r"(?i)\bjk\b").unwrap(), "just kidding"),
        (Regex::new(r"(?i)\bwdym\b").unwrap(), "what do you mean"),
        (Regex::new(r"(?i)\bwym\b").unwrap(), "what you mean"),
    ]
});

static EMOJI_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"<a?:[^:>]+:\d+>").unwrap());
static URL_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"https?://\S+").unwrap());
static USER_MENTION_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"<@!?(\d+)>").unwrap());
static CHANNEL_MENTION_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"<#(\d+)>").unwrap());
static ROLE_MENTION_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"<@&(\d+)>").unwrap());

pub fn clean_text(text: &str, member_names: &HashMap<u64, String>) -> String {
    let mut result = text.to_string();

    // Replace user mentions
    result = USER_MENTION_RE
        .replace_all(&result, |caps: &regex::Captures| {
            let uid: u64 = caps[1].parse().unwrap_or(0);
            member_names
                .get(&uid)
                .map(|s| s.as_str())
                .unwrap_or("someone")
                .to_string()
        })
        .to_string();

    // Replace channel mentions
    result = CHANNEL_MENTION_RE
        .replace_all(&result, |caps: &regex::Captures| {
            let cid: u64 = caps[1].parse().unwrap_or(0);
            let name = member_names.get(&(cid | 1 << 63)).cloned();
            name.unwrap_or_else(|| "a channel".to_string())
        })
        .to_string();

    // Replace role mentions
    result = ROLE_MENTION_RE
        .replace_all(&result, |caps: &regex::Captures| {
            let rid: u64 = caps[1].parse().unwrap_or(0);
            let name = member_names.get(&(rid | 1 << 62)).cloned();
            name.unwrap_or_else(|| "a role".to_string())
        })
        .to_string();

    // Remove custom emotes
    result = EMOJI_RE.replace_all(&result, "").to_string();

    // Replace URLs
    result = URL_RE.replace_all(&result, "a link").to_string();

    // Expand slang
    for (re, replacement) in SLANG.iter() {
        result = re.replace_all(&result, *replacement).to_string();
    }

    result.trim().to_string()
}

#[pyo3::pyfunction(name = "clean_text")]
pub fn py_clean_text(text: &str, member_names_json: Option<&str>) -> String {
    let names: HashMap<u64, String> = match member_names_json {
        Some(json) => serde_json::from_str(json).unwrap_or_default(),
        None => HashMap::new(),
    };
    clean_text(text, &names)
}
