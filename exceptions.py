"""Custom exceptions for the bot."""
from typing import Optional


class BotError(Exception):
    """Base exception for bot errors."""
    
    def __init__(self, message: str, user_friendly: Optional[str] = None):
        """Initialize bot error.
        
        Args:
            message: Technical error message
            user_friendly: User-friendly error message (defaults to message)
        """
        self.message = message
        self.user_friendly = user_friendly or message
        super().__init__(self.message)


class ConfigurationError(BotError):
    """Raised when configuration is invalid."""
    pass


class VoiceConnectionError(BotError):
    """Raised when voice connection fails."""
    pass


class TTSError(BotError):
    """Raised when TTS operation fails."""
    pass


class MusicError(BotError):
    """Raised when music operation fails."""
    pass


class DatabaseError(BotError):
    """Raised when database operation fails."""
    pass


class PermissionError(BotError):
    """Raised when user lacks permission."""
    pass


class ValidationError(BotError):
    """Raised when input validation fails."""
    pass


class RateLimitError(BotError):
    """Raised when rate limit is exceeded."""
    pass


class GuildNotActivatedError(BotError):
    """Raised when guild is not activated with license key."""
    pass


class UserBlacklistedError(BotError):
    """Raised when user is blacklisted."""
    pass
