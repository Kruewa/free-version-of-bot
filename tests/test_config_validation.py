"""Unit tests for config validation."""
import pytest
from pydantic import ValidationError
from config_validation import BotConfig


class TestBotConfig:
    """Test bot configuration validation."""
    
    def test_token_validation(self):
        """Test Discord token validation."""
        # Valid token format
        config = BotConfig(
            discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef"
        )
        assert config.discord_token == "MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef"
    
    def test_invalid_token_format(self):
        """Test invalid token format raises error."""
        with pytest.raises(ValidationError):
            BotConfig(
                discord_token="invalid_token"
            )
    
    def test_parse_comma_separated_ids(self):
        """Test parsing comma-separated IDs."""
        config = BotConfig(
            discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
            staff_role_ids="123,456,789"
        )
        assert config.staff_role_ids_list == [123, 456, 789]
    
    def test_empty_comma_separated_ids(self):
        """Test empty comma-separated IDs returns empty list."""
        config = BotConfig(
            discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
            staff_role_ids=""
        )
        assert config.staff_role_ids_list == []
    
    def test_validate_interval(self):
        """Test Roblox track interval validation."""
        # Valid interval
        config = BotConfig(
            discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
            roblox_track_interval_seconds=60
        )
        assert config.roblox_track_interval_seconds == 60
        
        # Invalid interval (too small)
        with pytest.raises(ValidationError):
            BotConfig(
                discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
                roblox_track_interval_seconds=30
            )
    
    def test_validate_lang(self):
        """Test TTS language validation."""
        # Valid language
        config = BotConfig(
            discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
            gtts_lang="en"
        )
        assert config.gtts_lang == "en"
        
        # Invalid language
        with pytest.raises(ValidationError):
            BotConfig(
                discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
                gtts_lang="invalid"
            )
    
    def test_validate_tld(self):
        """Test TTS TLD validation."""
        # Valid TLD
        config = BotConfig(
            discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
            gtts_tld="com"
        )
        assert config.gtts_tld == "com"
        
        # Invalid TLD
        with pytest.raises(ValidationError):
            BotConfig(
                discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
                gtts_tld="invalid"
            )
    
    def test_property_accessors(self):
        """Test property accessors for computed values."""
        config = BotConfig(
            discord_token="MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.AbCdEfGhIjKlMnOpQrStUvWxYz.1234567890abcdef",
            logger_slash_bypass_user_ids="123,456",
            staff_role_ids="789,012"
        )
        
        assert 123 in config.logger_slash_bypass_user_ids_set
        assert 456 in config.logger_slash_bypass_user_ids_set
        assert config.staff_role_ids_list == [789, 12]
