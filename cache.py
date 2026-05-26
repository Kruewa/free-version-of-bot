"""Cache system for storing frequently accessed data."""
import time
from typing import Any, Dict, Optional, Callable
from threading import Lock
from functools import wraps
from datetime import datetime, timedelta
from logger_config import get_logger

logger = get_logger(__name__)


class TTLCache:
    """Time-to-live cache with automatic expiration."""
    
    def __init__(self, ttl_seconds: int = 300, max_size: int = 1000):
        """Initialize TTL cache.
        
        Args:
            ttl_seconds: Time-to-live for cache entries in seconds
            max_size: Maximum number of entries in cache
        """
        self.ttl = ttl_seconds
        self.max_size = max_size
        self.cache: Dict[str, tuple[Any, float]] = {}
        self.lock = Lock()
    
    def get(self, key: str) -> Optional[Any]:
        """Get value from cache if not expired.
        
        Args:
            key: Cache key
            
        Returns:
            Cached value or None if expired/not found
        """
        with self.lock:
            if key not in self.cache:
                return None
            
            value, timestamp = self.cache[key]
            now = time.time()
            
            if now - timestamp > self.ttl:
                # Expired
                del self.cache[key]
                return None
            
            return value
    
    def set(self, key: str, value: Any) -> None:
        """Set value in cache.
        
        Args:
            key: Cache key
            value: Value to cache
        """
        with self.lock:
            # Check size limit
            if len(self.cache) >= self.max_size and key not in self.cache:
                # Remove oldest entry
                oldest_key = min(self.cache.keys(), key=lambda k: self.cache[k][1])
                del self.cache[oldest_key]
            
            self.cache[key] = (value, time.time())
    
    def delete(self, key: str) -> bool:
        """Delete entry from cache.
        
        Args:
            key: Cache key
            
        Returns:
            True if entry was deleted, False if not found
        """
        with self.lock:
            if key in self.cache:
                del self.cache[key]
                return True
            return False
    
    def clear(self) -> None:
        """Clear all entries from cache."""
        with self.lock:
            self.cache.clear()
    
    def cleanup_expired(self) -> int:
        """Remove all expired entries.
        
        Returns:
            Number of entries removed
        """
        with self.lock:
            now = time.time()
            expired_keys = [
                key for key, (_, timestamp) in self.cache.items()
                if now - timestamp > self.ttl
            ]
            
            for key in expired_keys:
                del self.cache[key]
            
            if expired_keys:
                logger.debug(f"Cleaned up {len(expired_keys)} expired cache entries")
            
            return len(expired_keys)
    
    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics.
        
        Returns:
            Dictionary with cache statistics
        """
        with self.lock:
            now = time.time()
            expired_count = sum(
                1 for _, timestamp in self.cache.values()
                if now - timestamp > self.ttl
            )
            
            return {
                "total_entries": len(self.cache),
                "expired_entries": expired_count,
                "valid_entries": len(self.cache) - expired_count,
                "max_size": self.max_size,
                "ttl_seconds": self.ttl
            }


class CacheManager:
    """Manages multiple cache instances."""
    
    def __init__(self):
        """Initialize cache manager."""
        self.caches: Dict[str, TTLCache] = {}
        self.lock = Lock()
    
    def get_cache(self, name: str, ttl_seconds: int = 300, max_size: int = 1000) -> TTLCache:
        """Get or create a cache instance.
        
        Args:
            name: Cache name
            ttl_seconds: Time-to-live in seconds
            max_size: Maximum cache size
            
        Returns:
            TTLCache instance
        """
        with self.lock:
            if name not in self.caches:
                self.caches[name] = TTLCache(ttl_seconds, max_size)
                logger.info(f"Created cache '{name}' with TTL={ttl_seconds}s, max_size={max_size}")
            return self.caches[name]
    
    def cleanup_all(self) -> Dict[str, int]:
        """Cleanup expired entries in all caches.
        
        Returns:
            Dictionary mapping cache names to removed entry counts
        """
        with self.lock:
            results = {}
            for name, cache in self.caches.items():
                results[name] = cache.cleanup_expired()
            return results
    
    def get_all_stats(self) -> Dict[str, Dict[str, Any]]:
        """Get statistics for all caches.
        
        Returns:
            Dictionary mapping cache names to their statistics
        """
        with self.lock:
            return {name: cache.get_stats() for name, cache in self.caches.items()}


def cached(ttl_seconds: int = 300, cache_name: str = "default"):
    """Decorator for caching function results.
    
    Args:
        ttl_seconds: Time-to-live for cached results
        cache_name: Name of the cache to use
        
    Returns:
        Decorated function
    """
    def decorator(func: Callable) -> Callable:
        cache_key_prefix = f"{func.__module__}.{func.__name__}"
        
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            # Generate cache key from function arguments
            cache_key = f"{cache_key_prefix}:{hash(str(args) + str(kwargs))}"
            
            cache_manager = get_cache_manager()
            cache = cache_manager.get_cache(cache_name, ttl_seconds)
            
            # Try to get from cache
            cached_result = cache.get(cache_key)
            if cached_result is not None:
                return cached_result
            
            # Execute function and cache result
            result = func(*args, **kwargs)
            cache.set(cache_key, result)
            
            return result
        
        return wrapper
    return decorator


# Global cache manager
_cache_manager: Optional[CacheManager] = None


def get_cache_manager() -> CacheManager:
    """Get the global cache manager.
    
    Returns:
        CacheManager: Global manager instance
    """
    global _cache_manager
    if _cache_manager is None:
        _cache_manager = CacheManager()
        # Create default caches
        _cache_manager.get_cache("user_profiles", ttl_seconds=600, max_size=500)
        _cache_manager.get_cache("guild_configs", ttl_seconds=300, max_size=100)
        _cache_manager.get_cache("discord_api", ttl_seconds=120, max_size=1000)
        _cache_manager.get_cache("music_metadata", ttl_seconds=3600, max_size=200)
    return _cache_manager
