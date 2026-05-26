use rand::Rng;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Deserialize, Serialize, Clone)]
pub struct GiveawayData {
    pub message_id: String,
    pub channel_id: String,
    pub prize: String,
    pub winners: usize,
    pub host_id: String,
    pub end_time: f64,
    pub participants: Vec<String>,
    pub extra_tickets: HashMap<String, u32>,
}

pub fn add_participant(
    giveaway: &mut GiveawayData,
    user_id: &str,
) -> bool {
    if giveaway.participants.contains(&user_id.to_string()) {
        return false;
    }
    giveaway.participants.push(user_id.to_string());
    true
}

pub fn remove_participant(
    giveaway: &mut GiveawayData,
    user_id: &str,
) -> bool {
    let before = giveaway.participants.len();
    giveaway.participants.retain(|p| p != user_id);
    giveaway.extra_tickets.remove(user_id);
    giveaway.participants.len() < before
}

pub fn pick_winners(
    participants: &[String],
    extra_tickets: &HashMap<String, u32>,
    num_winners: usize,
) -> Vec<String> {
    if participants.is_empty() || num_winners == 0 {
        return Vec::new();
    }

    let actual_winners = num_winners.min(participants.len());

    // Build weighted list using weighted reservoir sampling
    // First, compute total weight
    let total_weight: u64 = participants
        .iter()
        .map(|p| {
            1u64 + *extra_tickets.get(p).unwrap_or(&0) as u64
        })
        .sum();

    if total_weight == 0 {
        return Vec::new();
    }

    let mut rng = rand::thread_rng();
    let mut winners: Vec<String> = Vec::with_capacity(actual_winners);
    let mut used_indices: Vec<usize> = Vec::with_capacity(actual_winners);

    for _ in 0..actual_winners {
        let remaining_weight: u64 = participants
            .iter()
            .enumerate()
            .filter(|(i, _)| !used_indices.contains(i))
            .map(|(_, p)| 1u64 + *extra_tickets.get(p).unwrap_or(&0) as u64)
            .sum();

        if remaining_weight == 0 {
            break;
        }

        let pick = rng.gen_range(0..remaining_weight);
        let mut cumulative = 0u64;
        let mut chosen = None;

        for (i, p) in participants.iter().enumerate() {
            if used_indices.contains(&i) {
                continue;
            }
            cumulative += 1u64 + *extra_tickets.get(p).unwrap_or(&0) as u64;
            if pick < cumulative {
                chosen = Some((i, p.clone()));
                break;
            }
        }

        if let Some((idx, name)) = chosen {
            winners.push(name);
            used_indices.push(idx);
        }
    }

    winners
}

// PyO3 wrappers
#[pyo3::pyfunction(name = "pick_winners")]
pub fn py_pick_winners(
    participants_json: &str,
    extra_tickets_json: Option<&str>,
    num_winners: usize,
) -> String {
    let participants: Vec<String> = match serde_json::from_str(participants_json) {
        Ok(p) => p,
        Err(_) => return "[]".to_string(),
    };
    let extra_tickets: HashMap<String, u32> = match extra_tickets_json {
        Some(json) => serde_json::from_str(json).unwrap_or_default(),
        None => HashMap::new(),
    };
    let winners = pick_winners(&participants, &extra_tickets, num_winners);
    serde_json::to_string(&winners).unwrap_or_else(|_| "[]".to_string())
}

#[pyo3::pyfunction(name = "giveaway_add_participant")]
pub fn py_giveaway_add_participant(giveaway_json: &str, user_id: &str) -> String {
    let mut giveaway: GiveawayData = match serde_json::from_str(giveaway_json) {
        Ok(g) => g,
        Err(_) => return "{}".to_string(),
    };
    add_participant(&mut giveaway, user_id);
    serde_json::to_string(&giveaway).unwrap_or_else(|_| "{}".to_string())
}

#[pyo3::pyfunction(name = "giveaway_remove_participant")]
pub fn py_giveaway_remove_participant(giveaway_json: &str, user_id: &str) -> String {
    let mut giveaway: GiveawayData = match serde_json::from_str(giveaway_json) {
        Ok(g) => g,
        Err(_) => return "{}".to_string(),
    };
    remove_participant(&mut giveaway, user_id);
    serde_json::to_string(&giveaway).unwrap_or_else(|_| "{}".to_string())
}
