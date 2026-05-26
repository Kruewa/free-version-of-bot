use std::collections::{HashMap, VecDeque};
use std::sync::Mutex;

fn now_secs() -> f64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap()
        .as_secs_f64()
}

pub struct RateLimiter {
    max_calls: usize,
    time_window: f64,
    users: Mutex<HashMap<u64, VecDeque<f64>>>,
}

impl RateLimiter {
    pub fn new(max_calls: usize, time_window: f64) -> Self {
        Self {
            max_calls,
            time_window,
            users: Mutex::new(HashMap::new()),
        }
    }

    fn prune(&self, calls: &mut VecDeque<f64>, now: f64) {
        while let Some(&front) = calls.front() {
            if now - front > self.time_window {
                calls.pop_front();
            } else {
                break;
            }
        }
    }

    pub fn is_allowed(&self, user_id: u64) -> bool {
        let now = now_secs();
        let mut users = self.users.lock().unwrap();
        let calls = users.entry(user_id).or_insert_with(VecDeque::new);
        self.prune(calls, now);
        if calls.len() >= self.max_calls {
            false
        } else {
            calls.push_back(now);
            true
        }
    }

    pub fn get_remaining(&self, user_id: u64) -> usize {
        let now = now_secs();
        let mut users = self.users.lock().unwrap();
        let calls = users.entry(user_id).or_insert_with(VecDeque::new);
        self.prune(calls, now);
        self.max_calls.saturating_sub(calls.len())
    }

    pub fn get_reset_time(&self, user_id: u64) -> f64 {
        let now = now_secs();
        let users = self.users.lock().unwrap();
        if let Some(calls) = users.get(&user_id) {
            if let Some(&earliest) = calls.front() {
                return earliest + self.time_window;
            }
        }
        now
    }

    pub fn reset(&self, user_id: u64) {
        let mut users = self.users.lock().unwrap();
        users.remove(&user_id);
    }

    pub fn cleanup_old(&self, max_age: f64) {
        let now = now_secs();
        let mut users = self.users.lock().unwrap();
        users.retain(|_, calls| {
            self.prune(calls, now);
            calls.front().is_some_and(|&f| now - f < max_age)
        });
    }
}

#[pyo3::pyclass(name = "RateLimiter")]
pub struct PyRateLimiter {
    inner: RateLimiter,
}

#[pyo3::pymethods]
impl PyRateLimiter {
    #[new]
    pub fn new(max_calls: usize, time_window: f64) -> Self {
        Self {
            inner: RateLimiter::new(max_calls, time_window),
        }
    }

    pub fn is_allowed(&self, user_id: u64) -> bool {
        self.inner.is_allowed(user_id)
    }

    pub fn get_remaining(&self, user_id: u64) -> usize {
        self.inner.get_remaining(user_id)
    }

    pub fn get_reset_time(&self, user_id: u64) -> f64 {
        self.inner.get_reset_time(user_id)
    }

    pub fn reset(&self, user_id: u64) {
        self.inner.reset(user_id);
    }

    pub fn cleanup_old(&self, max_age: f64) {
        self.inner.cleanup_old(max_age);
    }
}
