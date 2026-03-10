from datetime import datetime, timedelta, timezone
from typing import Optional, Any


class SimpleCache:
    """
    Simple in-memory cache with TTL (time-to-live) support.

    NOTE: Redis swap-in: replace store dict with redis.Redis client
    """

    def __init__(self):
        self.store: dict = {}

    def get(self, key: str) -> Optional[Any]:
        """
        Retrieve a value from cache if it exists and has not expired.

        Args:
            key: Cache key

        Returns:
            Cached value if found and not expired, None otherwise
        """
        if key not in self.store:
            return None

        value, expiry_time = self.store[key]

        if datetime.now(timezone.utc) > expiry_time:
            del self.store[key]
            return None

        return value

    def set(self, key: str, value: Any, ttl: int) -> None:
        """
        Store a value in cache with a time-to-live duration.

        Args:
            key: Cache key
            value: Value to cache
            ttl: Time-to-live in seconds
        """
        expiry_time = datetime.now(timezone.utc) + timedelta(seconds=ttl)
        self.store[key] = (value, expiry_time)
