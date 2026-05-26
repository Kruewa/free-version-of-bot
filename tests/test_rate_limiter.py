"""Unit tests for rate limiter."""
import pytest
import time
from rate_limiter import RateLimiter, RateLimiterManager


class TestRateLimiter:
    """Test rate limiter functionality."""
    
    def test_basic_rate_limit(self):
        """Test basic rate limiting."""
        limiter = RateLimiter(max_calls=3, time_window=60)
        user_id = 12345
        
        assert limiter.is_allowed(user_id) is True
        assert limiter.is_allowed(user_id) is True
        assert limiter.is_allowed(user_id) is True
        assert limiter.is_allowed(user_id) is False  # Exceeded
    
    def test_rate_limit_reset(self):
        """Test rate limit reset after time window."""
        limiter = RateLimiter(max_calls=2, time_window=1)
        user_id = 12345
        
        assert limiter.is_allowed(user_id) is True
        assert limiter.is_allowed(user_id) is True
        assert limiter.is_allowed(user_id) is False
        
        time.sleep(1.1)
        assert limiter.is_allowed(user_id) is True
    
    def test_remaining_calls(self):
        """Test getting remaining calls."""
        limiter = RateLimiter(max_calls=5, time_window=60)
        user_id = 12345
        
        assert limiter.get_remaining_calls(user_id) == 5
        limiter.is_allowed(user_id)
        assert limiter.get_remaining_calls(user_id) == 4
    
    def test_reset_user(self):
        """Test resetting user rate limit."""
        limiter = RateLimiter(max_calls=2, time_window=60)
        user_id = 12345
        
        limiter.is_allowed(user_id)
        limiter.is_allowed(user_id)
        assert limiter.is_allowed(user_id) is False
        
        limiter.reset_user(user_id)
        assert limiter.is_allowed(user_id) is True
    
    def test_cleanup_old_entries(self):
        """Test cleanup of old entries."""
        limiter = RateLimiter(max_calls=10, time_window=60)
        user_id = 12345
        limiter.is_allowed(user_id)
        
        limiter.cleanup_old_entries(max_age=0.1)
        time.sleep(0.2)
        removed = limiter.cleanup_old_entries(max_age=0.1)
        # Should clean up the old entry
        assert limiter.get_remaining_calls(user_id) == 10


class TestRateLimiterManager:
    """Test rate limiter manager functionality."""
    
    def test_add_limiter(self):
        """Test adding a new rate limiter."""
        manager = RateLimiterManager()
        manager.add_limiter("test", max_calls=5, time_window=60)
        assert manager.check("test", 12345) is True
    
    def test_check_nonexistent_limiter(self):
        """Test checking non-existent limiter (should allow)."""
        manager = RateLimiterManager()
        assert manager.check("nonexistent", 12345) is True
    
    def test_multiple_limiters(self):
        """Test multiple independent limiters."""
        manager = RateLimiterManager()
        manager.add_limiter("limiter1", max_calls=2, time_window=60)
        manager.add_limiter("limiter2", max_calls=5, time_window=60)
        
        user_id = 12345
        assert manager.check("limiter1", user_id) is True
        assert manager.check("limiter1", user_id) is True
        assert manager.check("limiter1", user_id) is False
        
        # limiter2 should still work
        assert manager.check("limiter2", user_id) is True
    
    def test_get_stats(self):
        """Test getting limiter statistics."""
        manager = RateLimiterManager()
        manager.add_limiter("test", max_calls=10, time_window=60)
        manager.check("test", 12345)
        
        stats = manager.get_stats("test")
        assert stats["max_calls"] == 10
        assert stats["time_window"] == 60
        assert stats["tracked_users"] == 1
    
    def test_cleanup_all(self):
        """Test cleanup of all limiters."""
        manager = RateLimiterManager()
        manager.add_limiter("limiter1", max_calls=10, time_window=60)
        manager.add_limiter("limiter2", max_calls=10, time_window=60)
        
        manager.check("limiter1", 12345)
        manager.check("limiter2", 67890)
        
        manager.cleanup_all(max_age=0)
        # Should clean up all entries
        assert manager.get_stats("limiter1")["tracked_users"] == 0
        assert manager.get_stats("limiter2")["tracked_users"] == 0
