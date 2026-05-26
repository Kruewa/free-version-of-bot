"""Rate limiting system for bot commands."""
import time
from typing import Dict, List, Tuple
from logger_config import get_logger
from exceptions import RateLimitError
import tts_engine

logger = get_logger(__name__)


class RateLimiter:
    """Thread-safe rate limiter using sliding window algorithm (backed by Rust)."""
    
    def __init__(self, max_calls: int, time_window: float):
        """Initialize rate limiter.
        
        Args:
            max_calls: Maximum number of calls allowed in time window
            time_window: Time window in seconds
        """
        self.max_calls = max_calls
        self.time_window = time_window
        self.limiter = tts_engine.RateLimiter(max_calls, time_window)
        self._seen_users: set = set()
    
    def is_allowed(self, user_id: int) -> bool:
        """Check if user is allowed to make a call.
        
        Args:
            user_id: Discord user ID
            
        Returns:
            True if allowed, False otherwise
        """
        result = self.limiter.is_allowed(user_id)
        if result:
            self._seen_users.add(user_id)
        return result
    
    def get_remaining_calls(self, user_id: int) -> int:
        """Get remaining calls for user.
        
        Args:
            user_id: Discord user ID
            
        Returns:
            Number of remaining calls
        """
        return self.limiter.get_remaining(user_id)
    
    def get_reset_time(self, user_id: int) -> float:
        """Get time when rate limit resets for user.
        
        Args:
            user_id: Discord user ID
            
        Returns:
            Unix timestamp when limit resets
        """
        return self.limiter.get_reset_time(user_id)
    
    def reset_user(self, user_id: int) -> None:
        """Reset rate limit for a specific user.
        
        Args:
            user_id: Discord user ID
        """
        self.limiter.reset(user_id)
    
    def cleanup_old_entries(self, max_age: float = 3600.0) -> None:
        """Clean up old entries from memory.
        
        Args:
            max_age: Maximum age in seconds to keep entries
        """
        self.limiter.cleanup_old(max_age)
        self._seen_users.clear()


class RateLimiterManager:
    """Manages multiple rate limiters for different command types."""
    
    def __init__(self):
        """Initialize rate limiter manager."""
        self.limiters: Dict[str, RateLimiter] = {}
    
    def add_limiter(self, name: str, max_calls: int, time_window: float) -> None:
        """Add a new rate limiter.
        
        Args:
            name: Name/identifier for the limiter
            max_calls: Maximum calls per window
            time_window: Time window in seconds
        """
        self.limiters[name] = RateLimiter(max_calls, time_window)
        logger.info(f"Added rate limiter '{name}': {max_calls} calls per {time_window}s")
    
    def check(self, name: str, user_id: int) -> bool:
        """Check if user is allowed by specific limiter.
        
        Args:
            name: Name of the limiter to check
            user_id: Discord user ID
            
        Returns:
            True if allowed, False otherwise
        """
        if name not in self.limiters:
            logger.warning(f"Rate limiter '{name}' not found, allowing by default")
            return True
        return self.limiters[name].is_allowed(user_id)
    
    def check_or_raise(self, name: str, user_id: int) -> None:
        """Check rate limit and raise exception if exceeded.
        
        Args:
            name: Name of the limiter to check
            user_id: Discord user ID
            
        Raises:
            RateLimitError: If rate limit is exceeded
        """
        if name not in self.limiters:
            return
        
        limiter = self.limiters[name]
        if not limiter.is_allowed(user_id):
            reset_time = limiter.get_reset_time(user_id)
            remaining = reset_time - time.time()
            raise RateLimitError(
                f"Rate limit exceeded for {name}",
                user_friendly=f"⏱️ Rate limit exceeded. Try again in {remaining:.1f} seconds."
            )
    
    def get_stats(self, name: str) -> Dict:
        """Get statistics for a specific limiter.
        
        Args:
            name: Name of the limiter
            
        Returns:
            Dictionary with limiter statistics
        """
        if name not in self.limiters:
            return {}
        limiter = self.limiters[name]
        return {
            "max_calls": limiter.max_calls,
            "time_window": limiter.time_window,
            "tracked_users": len(limiter._seen_users)
        }

    def _track_user(self, user_id: int):
        self._seen_users.add(user_id)
    
    def cleanup_all(self, max_age: float = 3600.0) -> None:
        """Clean up old entries in all limiters.
        
        Args:
            max_age: Maximum age in seconds
        """
        for limiter in self.limiters.values():
            limiter.cleanup_old_entries(max_age)


# Global rate limiter manager
_rate_limiter_manager: RateLimiterManager = None


def get_rate_limiter_manager() -> RateLimiterManager:
    """Get the global rate limiter manager.
    
    Returns:
        RateLimiterManager: Global manager instance
    """
    global _rate_limiter_manager
    if _rate_limiter_manager is None:
        _rate_limiter_manager = RateLimiterManager()
        # Add default limiters
        _rate_limiter_manager.add_limiter("default", 10, 60)  # 10 calls per minute
        _rate_limiter_manager.add_limiter("tts", 20, 60)  # 20 TTS calls per minute
        _rate_limiter_manager.add_limiter("music", 5, 60)  # 5 music commands per minute
        _rate_limiter_manager.add_limiter("admin", 30, 60)  # 30 admin commands per minute
    return _rate_limiter_manager
