import os, sqlite3, json, time, secrets
from datetime import datetime
from pathlib import Path

import sys
_core_dir = Path(__file__).parent.parent
if str(_core_dir) not in sys.path:
    sys.path.insert(0, str(_core_dir))
import core_db

_env_db = os.getenv("CORE_DB_PATH")
if _env_db:
    _CORE_DB = Path(_env_db)
elif getattr(sys, 'frozen', False):
    _CORE_DB = Path(sys.executable).parent / "core.db"
else:
    _CORE_DB = _core_dir / "core.db"


def _get_core():
    conn = sqlite3.connect(str(_CORE_DB))
    conn.row_factory = sqlite3.Row
    return conn


# ── Servers ────────────────────────────────────────────────────────────────
def get_servers():
    seen = set()
    servers = []
    with _get_core() as db:
        rows = db.execute("SELECT guild_id, data FROM guild_configs").fetchall()
        for row in rows:
            gid = row["guild_id"]
            if gid in seen: continue
            seen.add(gid)
            data = {}
            try: data = json.loads(row["data"])
            except: pass
            servers.append({"guild_id": gid, "config": data})
    with _get_core() as db:
        rows = db.execute("SELECT guild_id, key_used FROM key_activations").fetchall()
        for row in rows:
            try: gid = int(row["guild_id"])
            except: continue
            if gid in seen: continue
            seen.add(gid)
            servers.append({"guild_id": gid, "config": {"unique_key": row["key_used"]}})
    with _get_core() as db:
        rows = db.execute("SELECT DISTINCT guild_id FROM member_cache").fetchall()
        for row in rows:
            gid = row["guild_id"]
            if gid in seen: continue
            seen.add(gid)
            servers.append({"guild_id": gid, "config": {}})
    return servers


def is_server_activated(guild_id: int) -> bool:
    with _get_core() as db:
        return db.execute("SELECT 1 FROM key_activations WHERE guild_id=?", (str(guild_id),)).fetchone() is not None


def activate_server(guild_id: int) -> str:
    key = "dash_" + secrets.token_hex(8)
    with _get_core() as db:
        db.execute("INSERT OR REPLACE INTO key_activations (guild_id, key_used) VALUES (?,?)", (str(guild_id), key))
        db.execute("INSERT OR REPLACE INTO used_keys (key, guild_id) VALUES (?,?)", (key, str(guild_id)))
        db.commit()
    return key


def get_guild_config(guild_id: int) -> dict:
    with _get_core() as db:
        row = db.execute("SELECT data FROM guild_configs WHERE guild_id=?", (guild_id,)).fetchone()
        if row:
            try: return json.loads(row["data"])
            except: pass
    return {}


def save_guild_config(guild_id: int, config: dict):
    with _get_core() as db:
        db.execute("INSERT OR REPLACE INTO guild_configs (guild_id, data) VALUES (?,?)",
                   (guild_id, json.dumps(config)))
        db.commit()


def set_roblox_group_id(guild_id: int, group_id: int):
    cfg = get_guild_config(guild_id)
    cfg["roblox_group_id"] = group_id
    save_guild_config(guild_id, cfg)


# ── Channels / Members ────────────────────────────────────────────────────
def get_cached_channels(guild_id: int) -> list[dict]:
    with _get_core() as db:
        rows = db.execute("SELECT * FROM channel_cache WHERE guild_id=? ORDER BY name ASC", (guild_id,)).fetchall()
    return [dict(r) for r in rows]


def get_members(guild_id: int) -> list[dict]:
    with _get_core() as db:
        rows = db.execute("SELECT * FROM member_cache WHERE guild_id=? ORDER BY display_name ASC", (guild_id,)).fetchall()
    return [dict(r) for r in rows]


# ── Commands ──────────────────────────────────────────────────────────────
def push_command(guild_id: int, channel_id: int, command: str, params: dict = None) -> int:
    ts = int(time.time())
    with _get_core() as db:
        db.execute(
            "INSERT INTO command_queue (guild_id, channel_id, command, params, created_at) VALUES (?,?,?,?,?)",
            (guild_id, channel_id, command, json.dumps(params or {}), ts))
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def get_command(cmd_id: int) -> dict | None:
    with _get_core() as db:
        row = db.execute("SELECT * FROM command_queue WHERE id=?", (cmd_id,)).fetchone()
    return dict(row) if row else None


def get_command_history(limit: int = 50) -> list[dict]:
    with _get_core() as db:
        rows = db.execute("SELECT * FROM command_queue ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ── Logs ──────────────────────────────────────────────────────────────────
def get_all_logs():
    with _get_core() as db:
        rows = db.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 500").fetchall()
    return [dict(r) for r in rows]


def get_training_logs():
    with _get_core() as db:
        rows = db.execute("SELECT * FROM recruit_logs ORDER BY id DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]


# ── Warns / Blacklist / Promotions ────────────────────────────────────────
def get_warns():
    with _get_core() as db:
        rows = db.execute("SELECT * FROM warns ORDER BY id DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]


def get_blacklist():
    with _get_core() as db:
        rows = db.execute("SELECT * FROM blacklist").fetchall()
    return [dict(r) for r in rows]


def get_promotions():
    with _get_core() as db:
        rows = db.execute("SELECT * FROM promotions").fetchall()
    return [dict(r) for r in rows]


def get_exp_data():
    with _get_core() as db:
        rows = db.execute("SELECT * FROM exp_data ORDER BY CAST(exp AS INTEGER) DESC LIMIT 50").fetchall()
    result = []
    for row in rows:
        r = dict(row)
        try: r["tasks"] = json.loads(r["tasks"])
        except: r["tasks"] = []
        result.append(r)
    return result


# ── Actions ───────────────────────────────────────────────────────────────
def push_action(guild_id: int, user_id: int, user_name: str, action_type: str, reason: str = "", duration: int = 0) -> int:
    ts = int(time.time())
    with _get_core() as db:
        db.execute(
            "INSERT INTO action_queue (guild_id, user_id, user_name, action_type, reason, duration, created_at) VALUES (?,?,?,?,?,?,?)",
            (guild_id, user_id, user_name, action_type, reason, duration, ts))
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def get_action_history(guild_id: int | None = None, limit: int = 100) -> list[dict]:
    with _get_core() as db:
        if guild_id:
            rows = db.execute("SELECT * FROM action_queue WHERE guild_id=? ORDER BY id DESC LIMIT ?", (guild_id, limit)).fetchall()
        else:
            rows = db.execute("SELECT * FROM action_queue ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ── Giveaways ─────────────────────────────────────────────────────────────
def get_giveaways(guild_id: int | None = None) -> list[dict]:
    try:
        return core_db.get_giveaways(guild_id)
    except:
        return []


def end_giveaway(giveaway_id: int, winner_ids: str) -> None:
    core_db.end_giveaway_db(giveaway_id, winner_ids)


def delete_giveaway(giveaway_id: int) -> None:
    core_db.delete_giveaway_db(giveaway_id)


# ── Event Logs (Patrol / Training) ───────────────────────────────────────
def get_event_logs(limit: int = 200):
    with _get_core() as db:
        rows = db.execute("SELECT * FROM event_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def save_event_log(data: dict) -> int:
    with _get_core() as db:
        db.execute("""INSERT INTO event_logs
            (guild_id, log_type, event_type, host, cohost, attendees, pass_field,
             link, date, duration, map_name, base, logged_by_id, logged_by_name,
             message_link, confirmed, confirmed_by, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (data.get("guild_id"), data.get("log_type"), data.get("event_type"),
             data.get("host"), data.get("cohost"), data.get("attendees"),
             data.get("pass_field"), data.get("link"), data.get("date"),
             data.get("duration"), data.get("map_name"), data.get("base"),
             data.get("logged_by_id"), data.get("logged_by_name"),
             data.get("message_link"), 0, "", int(time.time())))
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def confirm_event_log(log_id: int, confirmed_by: str):
    with _get_core() as db:
        db.execute("UPDATE event_logs SET confirmed=1, confirmed_by=? WHERE id=?", (confirmed_by, log_id))
        db.commit()


def delete_event_log(log_id: int):
    with _get_core() as db:
        row = db.execute("SELECT message_link FROM event_logs WHERE id=?", (log_id,)).fetchone()
        db.execute("DELETE FROM event_logs WHERE id=?", (log_id,))
        db.commit()
    return dict(row)["message_link"] if row else None


# ── Tickets ───────────────────────────────────────────────────────────────
def get_ticket_summary(guild_id: int | None = None):
    try:
        with _get_core() as db:
            if guild_id:
                total = db.execute("SELECT COUNT(*) as c FROM tickets WHERE guild_id=?", (guild_id,)).fetchone()["c"]
                opened = db.execute("SELECT COUNT(*) as c FROM tickets WHERE guild_id=? AND status='open'", (guild_id,)).fetchone()["c"]
            else:
                total = db.execute("SELECT COUNT(*) as c FROM tickets").fetchone()["c"]
                opened = db.execute("SELECT COUNT(*) as c FROM tickets WHERE status='open'").fetchone()["c"]
        return {"total": total or 0, "open": opened or 0}
    except: return {"total": 0, "open": 0}


def get_tickets(guild_id: int | None = None):
    try:
        with _get_core() as db:
            if guild_id:
                rows = db.execute("SELECT * FROM tickets WHERE guild_id=? ORDER BY created_at DESC LIMIT 100", (guild_id,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM tickets ORDER BY created_at DESC LIMIT 100").fetchall()
        return [dict(r) for r in rows]
    except: return []


def add_ticket(guild_id: int, channel_id: int, user_id: int, user_name: str) -> int:
    with _get_core() as db:
        db.execute(
            "INSERT INTO tickets (guild_id, channel_id, user_id, user_name, status) VALUES (?,?,?,?,'open')",
            (guild_id, channel_id, user_id, user_name),
        )
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def close_ticket(channel_id: int, transcript_file: str = ""):
    import time
    ts = time.time()
    with _get_core() as db:
        db.execute(
            "UPDATE tickets SET status='closed', closed_at=?, transcript_file=? WHERE channel_id=? AND status='open'",
            (ts, transcript_file, channel_id),
        )
        db.commit()


def delete_ticket(ticket_id: int):
    with _get_core() as db:
        db.execute("DELETE FROM ticket_messages WHERE ticket_id=?", (ticket_id,))
        db.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
        db.commit()


def get_ticket_by_channel(channel_id: int) -> dict | None:
    with _get_core() as db:
        row = db.execute("SELECT * FROM tickets WHERE channel_id=?", (channel_id,)).fetchone()
    return dict(row) if row else None


def get_ticket_messages(ticket_id: int) -> list[dict]:
    with _get_core() as db:
        rows = db.execute("SELECT * FROM ticket_messages WHERE ticket_id=? ORDER BY id ASC", (ticket_id,)).fetchall()
    return [dict(r) for r in rows]


def save_ticket_message(ticket_id: int, author_id: int, author_name: str, content: str, attachment_url: str = ""):
    with _get_core() as db:
        db.execute(
            "INSERT INTO ticket_messages (ticket_id, author_id, author_name, content, attachment_url) VALUES (?,?,?,?,?)",
            (ticket_id, author_id, author_name, content, attachment_url),
        )
        db.commit()


# ── Stats Tracker ─────────────────────────────────────────────────────────
def get_30day_stats(guild_id: int) -> dict:
    try:
        from stats_tracker import get_30day_stats as _g30
        return _g30(guild_id)
    except:
        return {"member_join": 0, "member_leave": 0, "warn_issued": 0,
                "blacklist_added": 0, "recruit_logged": 0}


# ── Bot Status (from core_db) ──────────────────────────────────────────────
def get_all_bot_status() -> list[dict]:
    """Get status of all bots from the bot_status table."""
    try:
        return core_db.get_all_bot_status()
    except Exception:
        return []


def get_bot_status(bot_name: str) -> dict | None:
    """Get status for a specific bot by name."""
    try:
        return core_db.get_bot_status(bot_name)
    except Exception:
        return None


# ── Roles Count ────────────────────────────────────────────────────────────
def get_roles_count(guild_id: int) -> int:
    """Count unique roles across all cached members of a guild."""
    import json
    with _get_core() as db:
        rows = db.execute(
            "SELECT roles FROM member_cache WHERE guild_id=?", (guild_id,)).fetchall()
    roles: set = set()
    for row in rows:
        try:
            for r in json.loads(row["roles"]):
                roles.add(str(r))
        except Exception:
            pass
    return len(roles)


# ── Per-Bot Key Activation (stored in guild_configs.data) ──────────────────
def get_key_activation(guild_id: int) -> dict:
    """Get per-bot key activation info for a guild.

    Returns a dict like: {"Main Bot": {"key": "...", "activated": True}, ...}
    """
    cfg = get_guild_config(guild_id)
    return cfg.get("bot_keys", {})


def activate_key(guild_id: int, bot_type: str, key: str) -> bool:
    """Activate a key for a specific bot type on a guild.

    Stores the key in guild_configs.data under 'bot_keys/<bot_type>'.
    """
    cfg = get_guild_config(guild_id)
    bot_keys = cfg.get("bot_keys", {})
    bot_keys[bot_type] = {"key": key, "activated": True}
    cfg["bot_keys"] = bot_keys
    save_guild_config(guild_id, cfg)
    return True


def deactivate_key(guild_id: int, bot_type: str) -> bool:
    """Deactivate a key for a specific bot type."""
    cfg = get_guild_config(guild_id)
    bot_keys = cfg.get("bot_keys", {})
    if bot_type in bot_keys:
        bot_keys[bot_type] = {"key": "", "activated": False}
    cfg["bot_keys"] = bot_keys
    save_guild_config(guild_id, cfg)
    return True


# ── Kick Bot Command ──────────────────────────────────────────────────────
def kick_bot(guild_id: int, bot_type: str, channel_id: int = 0) -> int:
    """Push a kick_bot command into the command queue.

    The bot daemon will pick this up and remove the specified bot from the guild.
    """
    return push_command(guild_id, channel_id, "kick_bot", {"bot_type": bot_type})


def get_server_name(guild_id: int) -> str:
    from core_db import get_guild_name
    name = get_guild_name(guild_id)
    if name:
        return name
    from core_db import get_guild_config as _get_guild_config
    cfg = _get_guild_config(guild_id)
    if cfg and isinstance(cfg, dict):
        return cfg.get("guild_name", "") or cfg.get("server_name", "") or f"Server {guild_id}"
    return f"Server {guild_id}"
