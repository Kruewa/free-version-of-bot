"""Guild-specific configuration management with SQLite persistence."""
from typing import Optional, Dict, Any
import discord

from core_db import load_all_guild_configs, save_guild_config, delete_guild_config


class GuildConfig:
    """Manages guild-specific settings."""
    
    def __init__(self):
        self.configs: Dict[int, Dict[str, Any]] = {}
        self._load_configs()
    
    def _load_configs(self):
        """Load configurations from database."""
        self.configs = load_all_guild_configs()
    
    def _save_configs(self):
        """Save all configurations to database."""
        for gid, config in self.configs.items():
            save_guild_config(gid, config)
    
    def get_guild_config(self, guild_id: int) -> Dict[str, Any]:
        """Get or create guild config."""
        if guild_id not in self.configs:
            self.configs[guild_id] = self._create_default_config()
            save_guild_config(guild_id, self.configs[guild_id])
        return self.configs[guild_id]
    
    def _create_default_config(self) -> Dict[str, Any]:
        """Create default configuration for a new guild."""
        return {
            # Channel Configuration
            "ticket_setup_channel": None,      # Where ticket button is posted
            "ticket_log_channel": None,        # Where ticket logs are sent
            "ticket_category": None,           # Category for new tickets
            "patrol_log_channel": None,        # Patrol training logs
            "training_log_channel": None,      # Training logs
            "recruit_channel": None,           # Recruitment channel
            "warn_log_channel": None,          # Warn logs
            "admin_log_channel": None,         # Admin logs
            "leaderboard_log_channel": None,   # Leaderboard logs
            "roblox_status_channel": None,     # Roblox tracker status
            
            # Role Configuration
            "recruit_role": None,
            "staff_roles": [],                 # Staff roles for tickets
            
            # Ticket Settings
            "ticket_message": "Click the button below to create a support ticket. Our staff will assist you as soon as possible.",
            "ticket_system_open": True,
            
            # TTS Settings
            "tts_enabled": True,
            "tts_lang": "en",
        }
    
    def update_guild_config(self, guild_id: int, key: str, value: Any) -> bool:
        """Update a specific config key."""
        config = self.get_guild_config(guild_id)
        config[key] = value
        save_guild_config(guild_id, config)
        return True
    
    def update_guild_config_bulk(self, guild_id: int, updates: Dict[str, Any]) -> bool:
        """Update multiple config keys at once."""
        config = self.get_guild_config(guild_id)
        config.update(updates)
        save_guild_config(guild_id, config)
        return True
    
    def is_configured(self, guild_id: int) -> bool:
        """Check if guild has minimal setup."""
        config = self.get_guild_config(guild_id)
        return bool(config.get("ticket_setup_channel") or config.get("recruit_channel"))


# Global instance
_guild_config = GuildConfig()


def get_guild_config(guild_id: int) -> Dict[str, Any]:
    """Get guild configuration."""
    return _guild_config.get_guild_config(guild_id)


def update_guild_config(guild_id: int, key: str, value: Any) -> bool:
    """Update guild configuration."""
    return _guild_config.update_guild_config(guild_id, key, value)


def update_guild_config_bulk(guild_id: int, updates: Dict[str, Any]) -> bool:
    """Update multiple guild configuration keys."""
    return _guild_config.update_guild_config_bulk(guild_id, updates)


def is_guild_configured(guild_id: int) -> bool:
    """Check if guild is configured."""
    return _guild_config.is_configured(guild_id)
