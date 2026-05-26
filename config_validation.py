"""Configuration validation using Pydantic."""
from typing import List, FrozenSet, Optional
from pydantic import validator, Field
from pydantic_settings import BaseSettings


from pydantic import ConfigDict

class BotConfig(BaseSettings):
    model_config = ConfigDict(extra='allow', env_file='.env', env_file_encoding='utf-8', case_sensitive=False)
    """Bot configuration with validation."""
    
    # Discord Token
    discord_token: str = Field(..., env="DISCORD_TOKEN")
    
    # TTS Settings
    gtts_slow: bool = Field(False, env="GTTS_SLOW")
    gtts_lang: str = Field("en", env="GTTS_LANG")
    gtts_tld: str = Field("com", env="GTTS_TLD")
    
    # Channel IDs (set via .env, defaults to 0 = not configured)
    warn_log_channel_id: int = Field(0, env="WARN_LOG_CHANNEL_ID")
    roblox_track_voice_channel_id: int = Field(0, env="ROBLOX_TRACK_VOICE_CHANNEL_ID")
    bot_status_channel_id: int = Field(0, env="BOT_STATUS_CHANNEL_ID")
    patrol_log_channel_id: int = Field(0, env="PATROL_LOG_CHANNEL_ID")
    training_log_channel_id: int = Field(0, env="TRAINING_LOG_CHANNEL_ID")
    admin_log_channel_id: int = Field(0, env="ADMIN_LOG_CHANNEL_ID")
    recruit_date_log_channel_id: int = Field(0, env="RECRUIT_DATE_LOG_CHANNEL_ID")
    
    # Roblox Settings
    roblox_group_id: int = Field(0, env="ROBLOX_GROUP_ID")
    roblox_track_interval_seconds: int = Field(300, env="ROBLOX_TRACK_INTERVAL_SECONDS")
    
    # Role IDs (set via .env)
    sea_role_id: int = Field(0, env="SEA_ROLE_ID")
    pirates_role_id: int = Field(0, env="PIRATES_ROLE_ID")
    sea_vc_id: int = Field(0, env="SEA_VC_ID")
    pirates_vc_id: int = Field(0, env="PIRATES_VC_ID")
    end_raid_vc_id: int = Field(0, env="END_RAID_VC_ID")
    stage_vc_role_id: int = Field(0, env="STAGE_VC_ROLE_ID")
    logger_role_id: int = Field(0, env="LOGGER_ROLE_ID")
    blacklist_role_id: int = Field(0, env="BLACKLIST_ROLE_ID")
    
    # User IDs
    panel_owner_id: int = Field(0, env="PANEL_OWNER_ID")
    bypass_id: int = Field(0, env="BYPASS_ID")
    
    # Staff Roles
    logger_slash_bypass_user_ids: str = Field("", env="LOGGER_SLASH_BYPASS_USER_IDS")
    staff_role_ids: str = Field("", env="STAFF_ROLE_IDS")
    xp_txp_roles: str = Field("", env="XP_TXP_ROLES")
    qxp_roles: str = Field("", env="QXP_ROLES")
    massban_role_ids: str = Field("", env="MASSBAN_ROLE_IDS")
    
    # Recruit Settings
    recruit_ch_1: int = Field(0, env="RECRUIT_CH_1")
    recruit_ch_2: int = Field(0, env="RECRUIT_CH_2")
    recruit_user_1: int = Field(0, env="RECRUIT_USER_1")
    recruit_user_2: int = Field(0, env="RECRUIT_USER_2")
    
    # Slash Command Settings
    slash_guild_sync_id: int = Field(0, env="SLASH_GUILD_SYNC_ID")
    
    # File Paths
    warns_file: str = Field("warns.json", env="WARNS_FILE")
    logs_file: str = Field("logs.json", env="LOGS_FILE")
    promotions_file: str = Field("promotions.json", env="PROMOTIONS_FILE")
    giveaways_file: str = Field("giveaways.json", env="GIVEAWAYS_FILE")
    exp_file: str = Field("exp_data.json", env="EXP_FILE")
    blacklist_file: str = Field("blacklist.json", env="BLACKLIST_FILE")
    recruit_logs_file: str = Field("recruit_logs.json", env="RECRUIT_LOGS_FILE")
    leaderboard_file: str = Field("leaderboard.json", env="LEADERBOARD_FILE")
    cookie_file: str = Field("cookie.json", env="COOKIE_FILE")
    
    # Music Bot Settings
    music_discord_token: Optional[str] = Field(None, env="MUSIC_DISCORD_TOKEN")
    music_guild_id: int = Field(0, env="MUSIC_GUILD_ID")
    ytdlp_cookies_file: str = Field("", env="YTDLP_COOKIES_FILE")
    ytdlp_cookies_browser: str = Field("", env="YTDLP_COOKIES_BROWSER")
    
    @validator('discord_token', 'music_discord_token')
    def validate_token(cls, v):
        if v is None:
            return v
        if v.count('.') != 2:
            raise ValueError('Discord token must have 3 segments separated by dots')
        return v.strip().strip('"').strip("'").replace("\r", "")
    
    @validator('logger_slash_bypass_user_ids', 'staff_role_ids', 'xp_txp_roles', 'qxp_roles', 'massban_role_ids')
    def parse_comma_separated_ids(cls, v):
        if not v:
            return []
        try:
            return [int(x.strip()) for x in v.split(',') if x.strip()]
        except ValueError:
            raise ValueError(f'Invalid comma-separated IDs: {v}')
    
    @validator('roblox_track_interval_seconds')
    def validate_interval(cls, v):
        if v < 60:
            raise ValueError('Roblox track interval must be at least 60 seconds')
        return v
    
    @validator('gtts_lang')
    def validate_lang(cls, v):
        valid_langs = ['en', 'tr', 'de', 'fr', 'es', 'it', 'pt', 'ru', 'ja', 'ko', 'zh-CN', 'ar']
        if v not in valid_langs:
            raise ValueError(f'Invalid language code. Valid: {", ".join(valid_langs)}')
        return v
    
    @validator('gtts_tld')
    def validate_tld(cls, v):
        valid_tlds = ['com', 'co.uk', 'co.in', 'com.au', 'ca', 'fr', 'de', 'es', 'it', 'co.kr']
        if v not in valid_tlds:
            raise ValueError(f'Invalid TLD. Valid: {", ".join(valid_tlds)}')
        return v
    
    @property
    def logger_slash_bypass_user_ids_set(self) -> FrozenSet[int]:
        if not self.logger_slash_bypass_user_ids:
            return frozenset({self.panel_owner_id}) if self.panel_owner_id else frozenset()
        return frozenset(self.logger_slash_bypass_user_ids)
    
    @property
    def staff_role_ids_list(self) -> List[int]:
        return self.staff_role_ids
    
    @property
    def xp_txp_roles_list(self) -> List[int]:
        return self.xp_txp_roles
    
    @property
    def qxp_roles_list(self) -> List[int]:
        return self.qxp_roles
    
    @property
    def massban_role_ids_list(self) -> List[int]:
        return self.massban_role_ids


# Global config instance
_config: Optional[BotConfig] = None


def get_config() -> BotConfig:
    global _config
    if _config is None:
        _config = BotConfig()
    return _config


def reload_config() -> BotConfig:
    global _config
    _config = BotConfig()
    return _config
