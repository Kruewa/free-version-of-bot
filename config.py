"""Central configuration: environment variables."""
import os

from dotenv import load_dotenv

load_dotenv()


def _read_bot_token(var_name: str) -> str:
    raw = os.getenv(var_name)
    if not raw:
        return ""
    t = raw.strip().strip('"').strip("'")
    t = t.replace("\r", "")
    if "\n" in t:
        t = t.split("\n", 1)[0].strip()
    return t


def _int(key: str, default: str = "0") -> int:
    return int(os.getenv(key, default))


def _str(key: str, default: str = "") -> str:
    return os.getenv(key, default)


TOKEN = _read_bot_token("DISCORD_TOKEN")
TOKEN2 = _read_bot_token("DISCORD_TOKEN2")

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing in .env")
if TOKEN.count(".") != 2:
    raise RuntimeError(
        "DISCORD_TOKEN looks malformed (expected three segments separated by dots). "
        "Copy the token again from Discord Developer Portal \u2192 Bot \u2192 Reset Token."
    )

TTS_SLOW = os.getenv("GTTS_SLOW", "false").lower() == "true"
TTS_LANG = os.getenv("GTTS_LANG", "en")
TTS_TLD = os.getenv("GTTS_TLD", "com")

# Channels – set via .env
WARN_LOG_CHANNEL_ID         = _int("WARN_LOG_CHANNEL_ID")
ROBLOX_TRACK_VOICE_CHANNEL_ID = _int("ROBLOX_TRACK_VOICE_CHANNEL_ID")
ROBLOX_GROUP_ID             = _int("ROBLOX_GROUP_ID")
BOT_STATUS_CHANNEL_ID       = _int("BOT_STATUS_CHANNEL_ID")
ROBLOX_TRACK_INTERVAL_SECONDS = _int("ROBLOX_TRACK_INTERVAL_SECONDS", "300")
LEADERBOARD_LOG_CHANNEL_ID  = _int("LEADERBOARD_LOG_CHANNEL_ID")
PATROL_LOG_CHANNEL_ID       = _int("PATROL_LOG_CHANNEL_ID")
TRAINING_LOG_CHANNEL_ID     = _int("TRAINING_LOG_CHANNEL_ID")
ADMIN_LOG_CHANNEL_ID        = _int("ADMIN_LOG_CHANNEL_ID")

_env_recruit_date_log = os.getenv("RECRUIT_DATE_LOG_CHANNEL_ID")
if _env_recruit_date_log and str(_env_recruit_date_log).strip():
    RECRUIT_DATE_LOG_CHANNEL_ID = int(str(_env_recruit_date_log).strip())
else:
    RECRUIT_DATE_LOG_CHANNEL_ID = ADMIN_LOG_CHANNEL_ID or 0

# Roles – set via .env (comma-separated for multiple)
BLACKLIST_ROLE_ID = _int("BLACKLIST_ROLE_ID")
SEA_ROLE_ID       = _int("SEA_ROLE_ID")
PIRATES_ROLE_ID   = _int("PIRATES_ROLE_ID")
STAGE_VC_ROLE_ID  = _int("STAGE_VC_ROLE_ID")
LOGGER_ROLE_ID    = _int("LOGGER_ROLE_ID")

def _int_list(key: str) -> list[int]:
    raw = os.getenv(key, "")
    return [int(x.strip()) for x in raw.split(",") if x.strip()] if raw else []

STAFF_ROLE_IDS  = _int_list("STAFF_ROLE_IDS")
XP_TXP_ROLES    = _int_list("XP_TXP_ROLES")
QXP_ROLES       = _int_list("QXP_ROLES")
MASSBAN_ROLE_IDS = _int_list("MASSBAN_ROLE_IDS")

# Voice channels for raid system
SEA_VC_ID     = _int("SEA_VC_ID")
PIRATES_VC_ID = _int("PIRATES_VC_ID")
END_RAID_VC_ID = _int("END_RAID_VC_ID")

# Recruit system
RECRUIT_CH_1  = _int("RECRUIT_CH_1")
RECRUIT_CH_2  = _int("RECRUIT_CH_2")
RECRUIT_USER_1 = _int("RECRUIT_USER_1")
RECRUIT_USER_2 = _int("RECRUIT_USER_2")

# Owner / admin
PANEL_OWNER_ID = _int("PANEL_OWNER_ID")
BYPASS_ID      = _int("BYPASS_ID", str(PANEL_OWNER_ID) if PANEL_OWNER_ID else "0")

_env_logger_bypass = os.getenv("LOGGER_SLASH_BYPASS_USER_IDS", "").strip()
if _env_logger_bypass:
    _parsed: list[int] = []
    for x in _env_logger_bypass.split(","):
        x = x.strip()
        if x:
            try:
                _parsed.append(int(x))
            except ValueError:
                pass
    LOGGER_SLASH_BYPASS_USER_IDS = frozenset(_parsed) if _parsed else frozenset({PANEL_OWNER_ID}) if PANEL_OWNER_ID else frozenset()
else:
    LOGGER_SLASH_BYPASS_USER_IDS = frozenset({PANEL_OWNER_ID}) if PANEL_OWNER_ID else frozenset()

# Data files (resolved relative to this file's directory)
_CONFIG_DIR = os.path.dirname(__file__) or "."
WARNS_FILE       = os.path.join(_CONFIG_DIR, "warns.json")
LOGS_FILE        = os.path.join(_CONFIG_DIR, "logs.json")
PROMOTIONS_FILE  = os.path.join(_CONFIG_DIR, "promotions.json")
GIVEAWAYS_FILE   = os.path.join(_CONFIG_DIR, "giveaways.json")
EXP_FILE         = os.path.join(_CONFIG_DIR, "exp_data.json")
BLACKLIST_FILE   = os.path.join(_CONFIG_DIR, "blacklist.json")
RECRUIT_LOGS_FILE = os.path.join(_CONFIG_DIR, "recruit_logs.json")
LEADERBOARD_FILE = os.path.join(_CONFIG_DIR, "leaderboard.json")
COOKIE_FILE      = os.path.join(_CONFIG_DIR, "cookie.json")

# Roblox
#ROBLOX_GROUP_ID already set above

# Slash sync
SLASH_GUILD_SYNC_ID = _int("SLASH_GUILD_SYNC_ID")

# OAuth invite URLs (generate dynamically from client_id)
def _make_invite(cid: str) -> str:
    return f"https://discord.com/oauth2/authorize?client_id={cid}&scope=bot%20applications.commands&permissions=136909770321488"

MAIN_BOT_INVITE = _make_invite(os.getenv("MAIN_CLIENT_ID", ""))
MUSIC_BOT_INVITE = _make_invite(os.getenv("MUSIC_CLIENT_ID", ""))
TTS_BOT_INVITE = _make_invite(os.getenv("TTS_CLIENT_ID", ""))

# XP point values per genre (customise per server)
GENRE_EXP: dict[str, int] = {
    "training": _int("EXP_TRAINING", "0"),
    "raid":      _int("EXP_RAID", "0"),
    "event":     _int("EXP_EVENT", "0"),
    "exp":       _int("EXP_EXP", "0"),
    "recruit":   _int("EXP_RECRUIT", "0"),
}

# YouTube
YOUTUBE_API_KEY = _str("YOUTUBE_API_KEY")

# Activation keys for /key command
_valid_keys_env = os.getenv("VALID_KEYS", "")
if _valid_keys_env:
    VALID_KEYS: frozenset[str] = frozenset(k.strip() for k in _valid_keys_env.split(",") if k.strip())
else:
    VALID_KEYS: frozenset[str] = frozenset()
