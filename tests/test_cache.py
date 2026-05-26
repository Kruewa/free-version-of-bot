"""Unit tests for cache system."""
import pytest
import time
from cache import TTLCache, CacheManager


class TestTTLCache:
    """Test TTL cache functionality."""
    
    def test_cache_set_get(self):
        """Test basic cache set and get."""
        cache = TTLCache(ttl_seconds=60)
        cache.set("key1", "value1")
        assert cache.get("key1") == "value1"
    
    def test_cache_expiration(self):
        """Test cache entry expiration."""
        cache = TTLCache(ttl_seconds=1)
        cache.set("key1", "value1")
        assert cache.get("key1") == "value1"
        time.sleep(1.1)
        assert cache.get("key1") is None
    
    def test_cache_delete(self):
        """Test cache entry deletion."""
        cache = TTLCache(ttl_seconds=60)
        cache.set("key1", "value1")
        assert cache.delete("key1") is True
        assert cache.get("key1") is None
        assert cache.delete("key1") is False  # Already deleted
    
    def test_cache_clear(self):
        """Test clearing all cache entries."""
        cache = TTLCache(ttl_seconds=60)
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.clear()
        assert cache.get("key1") is None
        assert cache.get("key2") is None
    
    def test_cache_max_size(self):
        """Test cache size limit."""
        cache = TTLCache(ttl_seconds=60, max_size=2)
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        cache.set("key3", "value3")  # Should evict oldest
        assert cache.get("key1") is None  # Evicted
        assert cache.get("key2") == "value2"
        assert cache.get("key3") == "value3"
    
    def test_cache_cleanup_expired(self):
        """Test cleanup of expired entries."""
        cache = TTLCache(ttl_seconds=1)
        cache.set("key1", "value1")
        cache.set("key2", "value2")
        time.sleep(1.1)
        removed = cache.cleanup_expired()
        assert removed == 2
        assert cache.get_stats()["valid_entries"] == 0
    
    def test_cache_stats(self):
        """Test cache statistics."""
        cache = TTLCache(ttl_seconds=60)
        cache.set("key1", "value1")
        stats = cache.get_stats()
        assert stats["total_entries"] == 1
        assert stats["valid_entries"] == 1
        assert stats["max_size"] == 1000


class TestCacheManager:
    """Test cache manager functionality."""
    
    def test_get_cache(self):
        """Test getting or creating cache."""
        manager = CacheManager()
        cache1 = manager.get_cache("test", ttl_seconds=60)
        cache2 = manager.get_cache("test", ttl_seconds=60)
        assert cache1 is cache2  # Same instance
    
    def test_multiple_caches(self):
        """Test multiple named caches."""
        manager = CacheManager()
        cache1 = manager.get_cache("cache1", ttl_seconds=60)
        cache2 = manager.get_cache("cache2", ttl_seconds=120)
        assert cache1 is not cache2
    
    def test_cleanup_all(self):
        """Test cleanup of all caches."""
        manager = CacheManager()
        cache1 = manager.get_cache("cache1", ttl_seconds=1)
        cache2 = manager.get_cache("cache2", ttl_seconds=1)
        cache1.set("key1", "value1")
        cache2.set("key2", "value2")
        time.sleep(1.1)
        results = manager.cleanup_all()
        assert results["cache1"] == 1
        assert results["cache2"] == 1
    
    def test_get_all_stats(self):
        """Test getting statistics for all caches."""
        manager = CacheManager()
        manager.get_cache("cache1", ttl_seconds=60)
        manager.get_cache("cache2", ttl_seconds=120)
        stats = manager.get_all_stats()
        assert "cache1" in stats
        assert "cache2" in stats
