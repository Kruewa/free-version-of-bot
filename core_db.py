"""SQLite backend replacing all JSON file storage.

Each data category has load_* / save_* functions matching the original JSON
signatures so the rest of the codebase needs only import changes.
"""

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_DB_PATH = os.getenv("CORE_DB_PATH") or os.path.join(os.path.dirname(__file__), "core.db")


def _get_db():
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_core_db():
    with _get_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS kv_store (
                category TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                PRIMARY KEY (category, key)
            );

            CREATE TABLE IF NOT EXISTS warns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                reason TEXT,
                moderator_id TEXT,
                timestamp TEXT
            );

            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user TEXT,
                user_id INTEGER,
                type TEXT,
                amount INTEGER DEFAULT 0,
                rank TEXT DEFAULT '',
                rank_name TEXT DEFAULT '',
                timestamp INTEGER DEFAULT 0,
                logged_by TEXT DEFAULT '',
                logged_by_id INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS promotions (
                user_id TEXT PRIMARY KEY,
                rank TEXT DEFAULT '',
                rank_name TEXT DEFAULT '',
                timestamp INTEGER DEFAULT 0,
                confirmed_by TEXT DEFAULT '',
                confirmed_by_id INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS giveaways_legacy (
                message_id TEXT PRIMARY KEY,
                guild_id INTEGER DEFAULT 0,
                channel_id INTEGER DEFAULT 0,
                prize TEXT DEFAULT '',
                winners_count INTEGER DEFAULT 1,
                ends_at INTEGER DEFAULT 0,
                hosted_by_id INTEGER DEFAULT 0,
                hosted_by TEXT DEFAULT '',
                participants TEXT DEFAULT '[]',
                extra_tickets TEXT DEFAULT '{}',
                ended INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER,
                channel_id INTEGER,
                message_id INTEGER,
                prize TEXT,
                winners INTEGER DEFAULT 1,
                host_id INTEGER,
                host_name TEXT,
                entries INTEGER DEFAULT 0,
                winner_ids TEXT,
                status TEXT DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                ended_at TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS exp_data (
                user_id TEXT PRIMARY KEY,
                exp INTEGER DEFAULT 0,
                tasks TEXT DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS blacklist (
                user_id TEXT PRIMARY KEY,
                name TEXT DEFAULT '',
                by_name TEXT DEFAULT '',
                by_id INTEGER DEFAULT 0,
                ts INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS recruit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER,
                message_id INTEGER UNIQUE,
                author_id INTEGER DEFAULT 0,
                recruit_count INTEGER DEFAULT 1,
                ts INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS leaderboard_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT DEFAULT '',
                user_id INTEGER,
                amount INTEGER DEFAULT 0,
                confirmed_by INTEGER DEFAULT 0,
                ts INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS cookies (
                user_id TEXT PRIMARY KEY,
                given INTEGER DEFAULT 0,
                last_give REAL DEFAULT 0,
                username TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS event_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                log_type TEXT NOT NULL,
                event_type TEXT DEFAULT '',
                host TEXT DEFAULT '',
                cohost TEXT DEFAULT '',
                attendees TEXT DEFAULT '',
                pass_field TEXT DEFAULT '',
                link TEXT DEFAULT '',
                date TEXT DEFAULT '',
                duration TEXT DEFAULT '',
                map_name TEXT DEFAULT '',
                base TEXT DEFAULT '',
                logged_by_id INTEGER DEFAULT 0,
                logged_by_name TEXT DEFAULT '',
                message_link TEXT DEFAULT '',
                confirmed INTEGER DEFAULT 0,
                confirmed_by TEXT DEFAULT '',
                created_at INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS guild_configs (
                guild_id INTEGER PRIMARY KEY,
                data TEXT DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS key_activations (
                guild_id TEXT PRIMARY KEY,
                key_used TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS used_keys (
                key TEXT PRIMARY KEY,
                guild_id TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS view_store (
                view_id TEXT PRIMARY KEY,
                view_type TEXT DEFAULT '',
                state TEXT DEFAULT '{}',
                message_id INTEGER
            );

            CREATE TABLE IF NOT EXISTS member_cache (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT DEFAULT '',
                display_name TEXT DEFAULT '',
                avatar_url TEXT DEFAULT '',
                is_bot INTEGER DEFAULT 0,
                joined_at TEXT DEFAULT '',
                roles TEXT DEFAULT '[]',
                last_updated INTEGER DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS command_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL DEFAULT 0,
                channel_id INTEGER NOT NULL DEFAULT 0,
                command TEXT NOT NULL,
                params TEXT DEFAULT '{}',
                status TEXT DEFAULT 'pending',
                created_at INTEGER DEFAULT 0,
                processed_at INTEGER DEFAULT 0,
                result TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS action_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                user_name TEXT DEFAULT '',
                action_type TEXT NOT NULL,
                reason TEXT DEFAULT '',
                duration INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at INTEGER DEFAULT 0,
                processed_at INTEGER DEFAULT 0,
                result TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS server_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                user_id INTEGER DEFAULT 0,
                details TEXT DEFAULT '{}',
                ts INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_events_guild_type ON server_events(guild_id, event_type);
            CREATE INDEX IF NOT EXISTS idx_events_ts ON server_events(guild_id, ts);
            CREATE TABLE IF NOT EXISTS saved_playlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                source TEXT DEFAULT 'youtube',
                source_url TEXT DEFAULT '',
                created_ts INTEGER DEFAULT 0,
                track_count INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS playlist_tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                playlist_id INTEGER NOT NULL,
                title TEXT DEFAULT '',
                url TEXT DEFAULT '',
                duration INTEGER DEFAULT 0,
                thumbnail TEXT DEFAULT '',
                uploader TEXT DEFAULT '',
                sort_order INTEGER DEFAULT 0,
                FOREIGN KEY (playlist_id) REFERENCES saved_playlists(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_playlist_tracks_playlist ON playlist_tracks(playlist_id);
            CREATE TABLE IF NOT EXISTS guild_cache (
                guild_id INTEGER PRIMARY KEY,
                name TEXT DEFAULT '',
                icon_hash TEXT DEFAULT '',
                member_count INTEGER DEFAULT 0,
                last_updated INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS channel_cache (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                name TEXT DEFAULT '',
                channel_type TEXT DEFAULT 'text',
                PRIMARY KEY (guild_id, channel_id)
            );
            CREATE INDEX IF NOT EXISTS idx_channel_cache_guild ON channel_cache(guild_id);
            CREATE TABLE IF NOT EXISTS music_state (
                guild_id TEXT PRIMARY KEY,
                data TEXT DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS bot_status (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bot_name TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'offline',
                boot_time INTEGER DEFAULT 0,
                last_seen INTEGER DEFAULT 0,
                updated_at INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER,
                channel_id INTEGER,
                user_id INTEGER,
                user_name TEXT,
                status TEXT DEFAULT 'open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                closed_at TIMESTAMP,
                transcript_file TEXT
            );
            CREATE TABLE IF NOT EXISTS ticket_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER,
                author_id INTEGER,
                author_name TEXT,
                content TEXT,
                attachment_url TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (ticket_id) REFERENCES tickets(id)
            );
            CREATE INDEX IF NOT EXISTS idx_command_queue_status ON command_queue(status);
            CREATE INDEX IF NOT EXISTS idx_action_queue_status ON action_queue(status);
            CREATE INDEX IF NOT EXISTS idx_logs_user_id ON logs(user_id);
            CREATE INDEX IF NOT EXISTS idx_logs_type ON logs(type);
            CREATE INDEX IF NOT EXISTS idx_warns_guild ON warns(guild_id, user_id);
            CREATE INDEX IF NOT EXISTS idx_recruit_channel ON recruit_logs(channel_id);
            CREATE INDEX IF NOT EXISTS idx_leaderboard_user ON leaderboard_entries(user_id);
        """)
        db.commit()

    # Migrate old giveaways table (with participants column) to giveaways_legacy
    try:
        old = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='giveaways'"
        ).fetchone()
        if old:
            cols = [r[1] for r in db.execute("PRAGMA table_info(giveaways)").fetchall()]
            if "participants" in cols:
                legacy_exists = db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='giveaways_legacy'"
                ).fetchone()
                if legacy_exists:
                    db.execute("DROP TABLE giveaways_legacy")
                db.execute("ALTER TABLE giveaways RENAME TO giveaways_legacy")
                db.execute("""CREATE TABLE IF NOT EXISTS giveaways (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER,
                    channel_id INTEGER,
                    message_id INTEGER,
                    prize TEXT,
                    winners INTEGER DEFAULT 1,
                    host_id INTEGER,
                    host_name TEXT,
                    entries INTEGER DEFAULT 0,
                    winner_ids TEXT,
                    status TEXT DEFAULT 'active',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    ended_at TIMESTAMP
                )""")
    except Exception:
        pass

    _migrate_from_json()


def _migrate_from_json() -> None:
    """Import existing JSON data into SQLite tables (runs once on first init)."""
    import json as _json
    from pathlib import Path as _Path

    _files_to_tables = {
        "warns.json": ("warns",),
        "logs.json": ("logs",),
        "promotions.json": ("promotions",),
        "giveaways.json": ("giveaways",),
        "exp_data.json": ("exp_data",),
        "blacklist.json": ("blacklist",),
        "recruit_logs.json": ("recruit_logs",),
        "leaderboard.json": ("leaderboard_entries",),
        "cookie.json": ("cookies",),
        "guild_configs.json": ("guild_configs",),
        "keys.json": ("keys",),
        "view_store.json": ("view_store",),
    }

    with _get_db() as db:
        # Check if any table already has data
        for json_file in _files_to_tables:
            if not _Path(json_file).is_file():
                continue
            if json_file == "warns.json":
                if db.execute("SELECT COUNT(*) FROM warns").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for gid, users in data.items():
                        for uid, warn_list in users.items():
                            for w in warn_list:
                                db.execute(
                                    "INSERT INTO warns (guild_id, user_id, reason, moderator_id, timestamp) VALUES (?,?,?,?,?)",
                                    (str(gid), str(uid), w.get("reason", ""), str(w.get("moderator_id", "")), w.get("timestamp", "")),
                                )
                    db.commit()
                    print(f"[migrate] warns.json -> SQLite ({sum(len(u) for u in data.values())} warns)")
                except Exception as exc:
                    print(f"[migrate] SKIP warns.json: {exc}")

            elif json_file == "logs.json":
                if db.execute("SELECT COUNT(*) FROM logs").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, list):
                        continue
                    for e in data:
                        db.execute(
                            "INSERT INTO logs (user, user_id, type, amount, rank, rank_name, timestamp, logged_by, logged_by_id) "
                            "VALUES (?,?,?,?,?,?,?,?,?)",
                            (e.get("user", ""), e.get("user_id", 0), e.get("type", ""), e.get("amount", 0),
                             e.get("rank", ""), e.get("rank_name", ""), e.get("timestamp", 0),
                             e.get("logged_by", ""), e.get("logged_by_id", 0)),
                        )
                    db.commit()
                    print(f"[migrate] logs.json -> SQLite ({len(data)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP logs.json: {exc}")

            elif json_file == "promotions.json":
                if db.execute("SELECT COUNT(*) FROM promotions").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for uid, p in data.items():
                        db.execute(
                            "INSERT INTO promotions (user_id, rank, rank_name, timestamp, confirmed_by, confirmed_by_id) "
                            "VALUES (?,?,?,?,?,?)",
                            (str(uid), p.get("rank", ""), p.get("rank_name", ""), p.get("timestamp", 0),
                             p.get("confirmed_by", ""), p.get("confirmed_by_id", 0)),
                        )
                    db.commit()
                    print(f"[migrate] promotions.json -> SQLite ({len(data)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP promotions.json: {exc}")

            elif json_file == "giveaways.json":
                if db.execute("SELECT COUNT(*) FROM giveaways_legacy").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for mid, ga in data.items():
                        db.execute(
                            "INSERT INTO giveaways_legacy (message_id, guild_id, channel_id, prize, winners_count, ends_at, "
                            "hosted_by_id, hosted_by, participants, extra_tickets, ended) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (str(mid), ga.get("guild_id", 0), ga.get("channel_id", 0), ga.get("prize", ""),
                             ga.get("winners_count", 1), ga.get("ends_at", 0), ga.get("hosted_by_id", 0),
                             ga.get("hosted_by", ""), _json.dumps(ga.get("participants", [])),
                             _json.dumps(ga.get("extra_tickets", {})), 1 if ga.get("ended") else 0),
                        )
                    db.commit()
                    print(f"[migrate] giveaways.json -> SQLite ({len(data)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP giveaways.json: {exc}")

            elif json_file == "exp_data.json":
                if db.execute("SELECT COUNT(*) FROM exp_data").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for uid, rec in data.items():
                        db.execute(
                            "INSERT INTO exp_data (user_id, exp, tasks) VALUES (?,?,?)",
                            (str(uid), rec.get("exp", 0), _json.dumps(rec.get("tasks", []))),
                        )
                    db.commit()
                    print(f"[migrate] exp_data.json -> SQLite ({len(data)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP exp_data.json: {exc}")

            elif json_file == "blacklist.json":
                if db.execute("SELECT COUNT(*) FROM blacklist").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for uid, info in data.items():
                        db.execute(
                            "INSERT INTO blacklist (user_id, name, by_name, by_id, ts) VALUES (?,?,?,?,?)",
                            (str(uid), info.get("name", ""), info.get("by", ""), info.get("by_id", 0), info.get("ts", 0)),
                        )
                    db.commit()
                    print(f"[migrate] blacklist.json -> SQLite ({len(data)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP blacklist.json: {exc}")

            elif json_file == "recruit_logs.json":
                if db.execute("SELECT COUNT(*) FROM recruit_logs").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    entries = data.get("entries", []) if isinstance(data, dict) else []
                    for e in entries:
                        db.execute(
                            "INSERT INTO recruit_logs (channel_id, message_id, author_id, recruit_count, ts) "
                            "VALUES (?,?,?,?,?)",
                            (e.get("channel_id", 0), e.get("message_id", 0), e.get("author_id", 0),
                             e.get("recruit_count", 1), e.get("ts", 0)),
                        )
                    db.commit()
                    print(f"[migrate] recruit_logs.json -> SQLite ({len(entries)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP recruit_logs.json: {exc}")

            elif json_file == "leaderboard.json":
                if db.execute("SELECT COUNT(*) FROM leaderboard_entries").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    entries = data.get("entries", []) if isinstance(data, dict) else []
                    for e in entries:
                        db.execute(
                            "INSERT INTO leaderboard_entries (type, user_id, amount, confirmed_by, ts) VALUES (?,?,?,?,?)",
                            (e.get("type", ""), e.get("user_id", 0), e.get("amount", 0), e.get("confirmed_by", 0), e.get("ts", 0)),
                        )
                    db.commit()
                    print(f"[migrate] leaderboard.json -> SQLite ({len(entries)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP leaderboard.json: {exc}")

            elif json_file == "cookie.json":
                if db.execute("SELECT COUNT(*) FROM cookies").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    cookies = data.get("cookies", {}) if isinstance(data, dict) else {}
                    for uid, info in cookies.items():
                        db.execute(
                            "INSERT INTO cookies (user_id, given, last_give, username) VALUES (?,?,?,?)",
                            (str(uid), info.get("given", 0), info.get("last_give", 0), info.get("username", "")),
                        )
                    db.commit()
                    print(f"[migrate] cookie.json -> SQLite ({len(cookies)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP cookie.json: {exc}")

            elif json_file == "guild_configs.json":
                if db.execute("SELECT COUNT(*) FROM guild_configs").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for gid, config in data.items():
                        db.execute(
                            "INSERT INTO guild_configs (guild_id, data) VALUES (?,?)",
                            (int(gid), _json.dumps(config)),
                        )
                    db.commit()
                    print(f"[migrate] guild_configs.json -> SQLite ({len(data)} configs)")
                except Exception as exc:
                    print(f"[migrate] SKIP guild_configs.json: {exc}")

            elif json_file == "keys.json":
                if db.execute("SELECT COUNT(*) FROM key_activations").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for gid, key in data.get("activated", {}).items():
                        db.execute("INSERT INTO key_activations (guild_id, key_used) VALUES (?,?)", (str(gid), str(key)))
                    for key, gid in data.get("used_keys", {}).items():
                        db.execute("INSERT INTO used_keys (key, guild_id) VALUES (?,?)", (str(key), str(gid)))
                    db.commit()
                    print(f"[migrate] keys.json -> SQLite ({len(data.get('activated',{}))} activations)")
                except Exception as exc:
                    print(f"[migrate] SKIP keys.json: {exc}")

            elif json_file == "view_store.json":
                if db.execute("SELECT COUNT(*) FROM view_store").fetchone()[0] > 0:
                    continue
                try:
                    data = _json.loads(_Path(json_file).read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        continue
                    for vid, entry in data.items():
                        db.execute(
                            "INSERT INTO view_store (view_id, view_type, state, message_id) VALUES (?,?,?,?)",
                            (vid, entry.get("type", ""), _json.dumps(entry.get("state", {})), entry.get("message_id")),
                        )
                    db.commit()
                    print(f"[migrate] view_store.json -> SQLite ({len(data)} entries)")
                except Exception as exc:
                    print(f"[migrate] SKIP view_store.json: {exc}")


# Auto-init on first import so tables exist before any load* function runs.
if not globals().get("_core_db_inited"):
    init_core_db()
    globals()["_core_db_inited"] = True


# ── KV STORE (generic string table) ───────────────────────────────────────────

def _kv_get(category: str, key: str, default: Any = None) -> Any:
    with _get_db() as db:
        row = db.execute("SELECT value FROM kv_store WHERE category=? AND key=?", (category, key)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (json.JSONDecodeError, TypeError):
            return row["value"]


def _kv_set(category: str, key: str, value: Any) -> None:
    with _get_db() as db:
        db.execute("INSERT OR REPLACE INTO kv_store (category, key, value) VALUES (?, ?, ?)",
                   (category, key, json.dumps(value)))
        db.commit()


def _kv_delete(category: str, key: str) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM kv_store WHERE category=? AND key=?", (category, key))
        db.commit()


def _kv_get_all(category: str) -> dict[str, Any]:
    with _get_db() as db:
        rows = db.execute("SELECT key, value FROM kv_store WHERE category=?", (category,)).fetchall()
        result = {}
        for row in rows:
            try:
                result[row["key"]] = json.loads(row["value"])
            except (json.JSONDecodeError, TypeError):
                result[row["key"]] = row["value"]
        return result


# ── WARNS ─────────────────────────────────────────────────────────────────────

def load_warns() -> dict:
    """Returns {guild_id: {user_id: [{reason, moderator_id, timestamp}, ...]}}"""
    result: dict[str, dict[str, list]] = {}
    with _get_db() as db:
        rows = db.execute("SELECT guild_id, user_id, reason, moderator_id, timestamp FROM warns ORDER BY id").fetchall()
        for row in rows:
            gid = row["guild_id"]
            uid = row["user_id"]
            result.setdefault(gid, {}).setdefault(uid, [])
            result[gid][uid].append({
                "reason": row["reason"] or "",
                "moderator_id": row["moderator_id"] or "",
                "timestamp": row["timestamp"] or "",
            })
    return result


def save_warns(data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM warns")
        for gid, users in data.items():
            for uid, warn_list in users.items():
                for w in warn_list:
                    db.execute(
                        "INSERT INTO warns (guild_id, user_id, reason, moderator_id, timestamp) VALUES (?, ?, ?, ?, ?)",
                        (str(gid), str(uid), w.get("reason", ""), str(w.get("moderator_id", "")), w.get("timestamp", "")),
                    )
        db.commit()


# ── LOGS ──────────────────────────────────────────────────────────────────────

def load_logs() -> list:
    """Returns list of dict log entries."""
    with _get_db() as db:
        rows = db.execute("SELECT * FROM logs ORDER BY id").fetchall()
        return [dict(r) for r in rows]


def save_logs(logs_list: list) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM logs")
        for e in logs_list:
            db.execute(
                "INSERT INTO logs (user, user_id, type, amount, rank, rank_name, timestamp, logged_by, logged_by_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (e.get("user", ""), e.get("user_id", 0), e.get("type", ""), e.get("amount", 0),
                 e.get("rank", ""), e.get("rank_name", ""), e.get("timestamp", 0),
                 e.get("logged_by", ""), e.get("logged_by_id", 0)),
            )
        db.commit()


# ── PROMOTIONS ────────────────────────────────────────────────────────────────

def load_promotions() -> dict:
    """Returns {user_id: {rank, rank_name, timestamp, confirmed_by, confirmed_by_id}}"""
    result = {}
    with _get_db() as db:
        rows = db.execute("SELECT * FROM promotions").fetchall()
        for row in rows:
            result[row["user_id"]] = dict(row)
            result[row["user_id"]].pop("user_id", None)
    return result


def save_promotions(promos: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM promotions")
        for uid, p in promos.items():
            db.execute(
                "INSERT INTO promotions (user_id, rank, rank_name, timestamp, confirmed_by, confirmed_by_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (str(uid), p.get("rank", ""), p.get("rank_name", ""), p.get("timestamp", 0),
                 p.get("confirmed_by", ""), p.get("confirmed_by_id", 0)),
            )
        db.commit()


# ── GIVEAWAYS ─────────────────────────────────────────────────────────────────

def load_giveaways() -> dict:
    """Returns {message_id: {guild_id, channel_id, prize, ...}}"""
    result = {}
    with _get_db() as db:
        rows = db.execute("SELECT * FROM giveaways_legacy").fetchall()
        for row in rows:
            mid = row["message_id"]
            result[mid] = {
                "guild_id": row["guild_id"],
                "channel_id": row["channel_id"],
                "prize": row["prize"],
                "winners_count": row["winners_count"],
                "ends_at": row["ends_at"],
                "hosted_by_id": row["hosted_by_id"],
                "hosted_by": row["hosted_by"],
                "participants": json.loads(row["participants"]) if row["participants"] else [],
                "extra_tickets": json.loads(row["extra_tickets"]) if row["extra_tickets"] else {},
                "ended": bool(row["ended"]),
            }
    return result


def save_giveaways(giveaways_data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM giveaways_legacy")
        for mid, ga in giveaways_data.items():
            db.execute(
                "INSERT INTO giveaways_legacy (message_id, guild_id, channel_id, prize, winners_count, ends_at, "
                "hosted_by_id, hosted_by, participants, extra_tickets, ended) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (str(mid), ga.get("guild_id", 0), ga.get("channel_id", 0), ga.get("prize", ""),
                 ga.get("winners_count", 1), ga.get("ends_at", 0), ga.get("hosted_by_id", 0),
                 ga.get("hosted_by", ""), json.dumps(ga.get("participants", [])),
                 json.dumps(ga.get("extra_tickets", {})), 1 if ga.get("ended") else 0),
            )
        db.commit()


# ── GIVEAWAY LIST (dashboard) ─────────────────────────────────────────────────

def add_giveaway(guild_id: int, channel_id: int, message_id: int, prize: str,
                 winners: int, host_id: int, host_name: str) -> int:
    with _get_db() as db:
        db.execute(
            "INSERT INTO giveaways (guild_id, channel_id, message_id, prize, winners, host_id, host_name) "
            "VALUES (?,?,?,?,?,?,?)",
            (guild_id, channel_id, message_id, prize, winners, host_id, host_name),
        )
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def end_giveaway_db(giveaway_id: int, winner_ids: str) -> None:
    import time
    with _get_db() as db:
        db.execute(
            "UPDATE giveaways SET status='ended', winner_ids=?, ended_at=? WHERE id=?",
            (winner_ids, time.time(), giveaway_id),
        )
        db.commit()


def get_giveaways(guild_id: int | None = None) -> list[dict]:
    with _get_db() as db:
        if guild_id:
            rows = db.execute(
                "SELECT * FROM giveaways WHERE guild_id=? ORDER BY created_at DESC LIMIT 100",
                (guild_id,),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM giveaways ORDER BY created_at DESC LIMIT 200"
            ).fetchall()
    return [dict(r) for r in rows]


def delete_giveaway_db(giveaway_id: int) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM giveaways WHERE id=?", (giveaway_id,))
        db.commit()


def increment_giveaway_entries(message_id: int) -> None:
    with _get_db() as db:
        db.execute(
            "UPDATE giveaways SET entries = entries + 1 WHERE message_id=? AND status='active'",
            (message_id,),
        )
        db.commit()


# ── EXP DATA ──────────────────────────────────────────────────────────────────

def load_exp() -> dict:
    """Returns {user_id: {exp: N, tasks: [...]}}"""
    result = {}
    with _get_db() as db:
        rows = db.execute("SELECT * FROM exp_data").fetchall()
        for row in rows:
            result[row["user_id"]] = {
                "exp": row["exp"],
                "tasks": json.loads(row["tasks"]) if row["tasks"] else [],
            }
    return result


def save_exp(exp_data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM exp_data")
        for uid, rec in exp_data.items():
            db.execute(
                "INSERT INTO exp_data (user_id, exp, tasks) VALUES (?, ?, ?)",
                (str(uid), rec.get("exp", 0), json.dumps(rec.get("tasks", []))),
            )
        db.commit()


# ── BLACKLIST ─────────────────────────────────────────────────────────────────

def load_blacklist() -> dict:
    """Returns {user_id: {name, by, by_id, ts}}"""
    result = {}
    with _get_db() as db:
        rows = db.execute("SELECT * FROM blacklist").fetchall()
        for row in rows:
            result[row["user_id"]] = {
                "name": row["name"],
                "by": row["by_name"],
                "by_id": row["by_id"],
                "ts": row["ts"],
            }
    return result


def save_blacklist(bl: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM blacklist")
        for uid, info in bl.items():
            db.execute(
                "INSERT INTO blacklist (user_id, name, by_name, by_id, ts) VALUES (?, ?, ?, ?, ?)",
                (str(uid), info.get("name", ""), info.get("by", ""), info.get("by_id", 0), info.get("ts", 0)),
            )
        db.commit()


# ── RECRUIT LOGS ──────────────────────────────────────────────────────────────

def load_recruit_store() -> dict:
    """Returns {"entries": [{channel_id, message_id, author_id, recruit_count, ts}]}"""
    entries = []
    with _get_db() as db:
        rows = db.execute("SELECT * FROM recruit_logs ORDER BY id").fetchall()
        for row in rows:
            entries.append({
                "channel_id": row["channel_id"],
                "message_id": row["message_id"],
                "author_id": row["author_id"],
                "recruit_count": row["recruit_count"],
                "ts": row["ts"],
            })
    return {"entries": entries}


def save_recruit_store(data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM recruit_logs")
        for e in data.get("entries", []):
            db.execute(
                "INSERT INTO recruit_logs (channel_id, message_id, author_id, recruit_count, ts) "
                "VALUES (?, ?, ?, ?, ?)",
                (e.get("channel_id", 0), e.get("message_id", 0), e.get("author_id", 0),
                 e.get("recruit_count", 1), e.get("ts", 0)),
            )
        db.commit()


def upsert_recruit_entry(channel_id: int, message_id: int, author_id: int, recruit_count: int, ts: int) -> None:
    with _get_db() as db:
        db.execute(
            "INSERT OR REPLACE INTO recruit_logs (channel_id, message_id, author_id, recruit_count, ts) "
            "VALUES (?, ?, ?, ?, ?)",
            (channel_id, message_id, author_id, recruit_count, ts),
        )
        cutoff = int((datetime.now(UTC) - __import__("datetime").timedelta(days=90)).timestamp())
        db.execute("DELETE FROM recruit_logs WHERE ts < ?", (cutoff,))
        db.commit()


def replace_channel_recruits(ch_id: int, merged: dict[int, int], authors: dict[int, int]) -> None:
    mids = list(merged.keys())
    with _get_db() as db:
        placeholders = ",".join("?" for _ in mids)
        db.execute(f"DELETE FROM recruit_logs WHERE channel_id=? AND message_id IN ({placeholders})",
                   (ch_id, *mids))
        ts = int(datetime.now(UTC).timestamp())
        for mid, cnt in merged.items():
            db.execute(
                "INSERT INTO recruit_logs (channel_id, message_id, author_id, recruit_count, ts) VALUES (?, ?, ?, ?, ?)",
                (ch_id, mid, int(authors.get(mid, 0)), int(cnt), ts),
            )
        cutoff = int((datetime.now(UTC) - __import__("datetime").timedelta(days=90)).timestamp())
        db.execute("DELETE FROM recruit_logs WHERE ts < ?", (cutoff,))
        db.commit()


# ── LEADERBOARD ───────────────────────────────────────────────────────────────

def load_leaderboard_store() -> dict:
    """Returns {"entries": [{type, user_id, amount, confirmed_by, ts}]}"""
    entries = []
    with _get_db() as db:
        rows = db.execute("SELECT * FROM leaderboard_entries ORDER BY id").fetchall()
        for row in rows:
            entries.append({
                "type": row["type"],
                "user_id": row["user_id"],
                "amount": row["amount"],
                "confirmed_by": row["confirmed_by"],
                "ts": row["ts"],
            })
    return {"entries": entries}


def save_leaderboard_store(data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM leaderboard_entries")
        for e in data.get("entries", []):
            db.execute(
                "INSERT INTO leaderboard_entries (type, user_id, amount, confirmed_by, ts) VALUES (?, ?, ?, ?, ?)",
                (e.get("type", ""), e.get("user_id", 0), e.get("amount", 0), e.get("confirmed_by", 0), e.get("ts", 0)),
            )
        db.commit()


def add_leaderboard_entry(lb_type: str, user_id: int, amount: int, confirmed_by: int) -> None:
    ts = int(datetime.now(UTC).timestamp())
    with _get_db() as db:
        db.execute(
            "INSERT INTO leaderboard_entries (type, user_id, amount, confirmed_by, ts) VALUES (?, ?, ?, ?, ?)",
            (lb_type, user_id, amount, confirmed_by, ts),
        )
        db.commit()


def get_leaderboard_stats(user_id: int) -> dict[str, int]:
    stats = {"goldbar": 0, "transport": 0, "pizza": 0}
    with _get_db() as db:
        rows = db.execute(
            "SELECT type, SUM(amount) as total FROM leaderboard_entries WHERE user_id=? GROUP BY type",
            (user_id,),
        ).fetchall()
        for row in rows:
            t = row["type"]
            if t in stats:
                stats[t] = row["total"] or 0
    return stats


# ── COOKIES ───────────────────────────────────────────────────────────────────

def load_cookie_data() -> dict:
    """Returns {"cookies": {user_id: {given, last_give, username}}}"""
    result = {}
    with _get_db() as db:
        rows = db.execute("SELECT * FROM cookies").fetchall()
        for row in rows:
            result[row["user_id"]] = {
                "given": row["given"],
                "last_give": row["last_give"],
                "username": row["username"],
            }
    return {"cookies": result}


def save_cookie_data(data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM cookies")
        for uid, info in data.get("cookies", {}).items():
            db.execute(
                "INSERT INTO cookies (user_id, given, last_give, username) VALUES (?, ?, ?, ?)",
                (str(uid), info.get("given", 0), info.get("last_give", 0), info.get("username", "")),
            )
        db.commit()


# ── GUILD CONFIGS ─────────────────────────────────────────────────────────────

def load_all_guild_configs() -> dict[int, dict]:
    result = {}
    with _get_db() as db:
        rows = db.execute("SELECT guild_id, data FROM guild_configs").fetchall()
        for row in rows:
            try:
                result[row["guild_id"]] = json.loads(row["data"])
            except (json.JSONDecodeError, TypeError):
                result[row["guild_id"]] = {}
    return result


def get_guild_config(guild_id: int) -> dict | None:
    with _get_db() as db:
        row = db.execute("SELECT data FROM guild_configs WHERE guild_id=?", (guild_id,)).fetchone()
    if row:
        try: return json.loads(row["data"])
        except: return {}
    return None


def save_guild_config(guild_id: int, config: dict) -> None:
    with _get_db() as db:
        db.execute(
            "INSERT OR REPLACE INTO guild_configs (guild_id, data) VALUES (?, ?)",
            (guild_id, json.dumps(config)),
        )
        db.commit()


def delete_guild_config(guild_id: int) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM guild_configs WHERE guild_id=?", (guild_id,))
        db.commit()


# ── KEY SYSTEM ────────────────────────────────────────────────────────────────

def load_keys() -> dict:
    """Returns {"activated": {guild_id: key}, "used_keys": {key: guild_id}}"""
    activated = {}
    used_keys = {}
    with _get_db() as db:
        rows = db.execute("SELECT guild_id, key_used FROM key_activations").fetchall()
        for row in rows:
            activated[row["guild_id"]] = row["key_used"]
        rows = db.execute("SELECT key, guild_id FROM used_keys").fetchall()
        for row in rows:
            used_keys[row["key"]] = row["guild_id"]
    return {"activated": activated, "used_keys": used_keys}


def save_keys(data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM key_activations")
        db.execute("DELETE FROM used_keys")
        for gid, key in data.get("activated", {}).items():
            db.execute("INSERT INTO key_activations (guild_id, key_used) VALUES (?, ?)", (str(gid), str(key)))
        for key, gid in data.get("used_keys", {}).items():
            db.execute("INSERT INTO used_keys (key, guild_id) VALUES (?, ?)", (str(key), str(gid)))
        db.commit()


def is_guild_activated_db(guild_id: int) -> bool:
    with _get_db() as db:
        row = db.execute("SELECT 1 FROM key_activations WHERE guild_id=?", (str(guild_id),)).fetchone()
        return row is not None


def is_key_used_db(key: str) -> int | None:
    with _get_db() as db:
        row = db.execute("SELECT guild_id FROM used_keys WHERE key=?", (key,)).fetchall()
        if row:
            return int(row[0]["guild_id"])
        return None


def activate_guild_db(guild_id: int, key: str) -> None:
    with _get_db() as db:
        db.execute("INSERT OR REPLACE INTO key_activations (guild_id, key_used) VALUES (?, ?)",
                   (str(guild_id), key))
        db.execute("INSERT OR REPLACE INTO used_keys (key, guild_id) VALUES (?, ?)",
                   (key, str(guild_id)))
        db.commit()


# ── VIEW STORE ────────────────────────────────────────────────────────────────

def load_view_store() -> dict:
    """Returns {view_id: {type, state, message_id}}"""
    result = {}
    with _get_db() as db:
        rows = db.execute("SELECT * FROM view_store").fetchall()
        for row in rows:
            try:
                state = json.loads(row["state"]) if row["state"] else {}
            except (json.JSONDecodeError, TypeError):
                state = {}
            result[row["view_id"]] = {
                "type": row["view_type"],
                "state": state,
                "message_id": row["message_id"],
            }
    return result


def save_view_store(data: dict) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM view_store")
        for vid, entry in data.items():
            db.execute(
                "INSERT INTO view_store (view_id, view_type, state, message_id) VALUES (?, ?, ?, ?)",
                (vid, entry.get("type", ""), json.dumps(entry.get("state", {})), entry.get("message_id")),
            )
        db.commit()


def view_store_put(view_id: str, view_type: str, state: dict, message_id: int | None = None) -> None:
    with _get_db() as db:
        db.execute(
            "INSERT OR REPLACE INTO view_store (view_id, view_type, state, message_id) VALUES (?, ?, ?, ?)",
            (view_id, view_type, json.dumps(state), message_id),
        )
        db.commit()


def view_store_remove(view_id: str) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM view_store WHERE view_id=?", (view_id,))
        db.commit()


def view_store_get(view_id: str) -> dict | None:
    with _get_db() as db:
        row = db.execute("SELECT * FROM view_store WHERE view_id=?", (view_id,)).fetchone()
        if row is None:
            return None
        try:
            state = json.loads(row["state"]) if row["state"] else {}
        except (json.JSONDecodeError, TypeError):
            state = {}
        return {"type": row["view_type"], "state": state, "message_id": row["message_id"]}


def view_store_get_by_type(view_type: str) -> list[tuple[str, dict]]:
    result = []
    with _get_db() as db:
        rows = db.execute("SELECT * FROM view_store WHERE view_type=?", (view_type,)).fetchall()
        for row in rows:
            try:
                state = json.loads(row["state"]) if row["state"] else {}
            except (json.JSONDecodeError, TypeError):
                state = {}
            result.append((row["view_id"], {"type": row["view_type"], "state": state, "message_id": row["message_id"]}))
    return result


def view_store_get_all() -> dict:
    return load_view_store()


# ── GENERIC JSON REPLACEMENT (for user_search.py etc.) ────────────────────────

def load_json_replacement(path: str, default: Any) -> Any:
    """Read-only backward compat — reads from core.db if possible, falls back to JSON file."""
    mapping = {
        "warns.json": ("warns", load_warns),
        "logs.json": ("logs", load_logs),
        "exp_data.json": ("exp_data", load_exp),
        "blacklist.json": ("blacklist", load_blacklist),
    }
    key = Path(path).name
    if key in mapping:
        return mapping[key][1]()
    p = Path(path)
    if not p.is_file():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, type(default) if hasattr(default, "__class__") else type(default)) else default
    except (json.JSONDecodeError, OSError):
        return default


# ── COMMAND QUEUE ──────────────────────────────────────────────────────────

def push_command(guild_id: int, channel_id: int, command: str, params: dict = None) -> int:
    ts = int(__import__("time").time())
    with _get_db() as db:
        db.execute(
            "INSERT INTO command_queue (guild_id, channel_id, command, params, created_at) VALUES (?,?,?,?,?)",
            (guild_id, channel_id, command, json.dumps(params or {}), ts),
        )
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def get_command(cmd_id: int):
    with _get_db() as db:
        row = db.execute("SELECT * FROM command_queue WHERE id=?", (cmd_id,)).fetchone()
    return dict(row) if row else None


def get_pending_commands(limit: int = 10) -> list[dict]:
    with _get_db() as db:
        rows = db.execute("SELECT * FROM command_queue WHERE status='pending' ORDER BY id ASC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def mark_command_done(cmd_id: int, result: str = "") -> None:
    ts = int(__import__("time").time())
    with _get_db() as db:
        db.execute("UPDATE command_queue SET status='done', processed_at=?, result=? WHERE id=?",
                   (ts, result, cmd_id))
        db.commit()


def mark_command_failed(cmd_id: int, error: str = "") -> None:
    ts = int(__import__("time").time())
    with _get_db() as db:
        db.execute("UPDATE command_queue SET status='failed', processed_at=?, result=? WHERE id=?",
                   (ts, error, cmd_id))
        db.commit()


# ── MEMBER CACHE ────────────────────────────────────────────────────────────

def cache_members(guild_id: int, members: list[dict]) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM member_cache WHERE guild_id=?", (guild_id,))
        ts = int(__import__("time").time())
        for m in members:
            db.execute(
                "INSERT OR REPLACE INTO member_cache (guild_id, user_id, name, display_name, avatar_url, is_bot, joined_at, roles, last_updated) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (guild_id, m["user_id"], m["name"], m["display_name"], m["avatar_url"],
                 m.get("is_bot", 0), m.get("joined_at", ""), json.dumps(m.get("roles", [])), ts),
            )
        db.commit()


def get_cached_members(guild_id: int) -> list[dict]:
    with _get_db() as db:
        rows = db.execute("SELECT * FROM member_cache WHERE guild_id=? ORDER BY name ASC", (guild_id,)).fetchall()
    return [dict(r) for r in rows]


def get_cached_member(guild_id: int, user_id: int) -> dict | None:
    with _get_db() as db:
        row = db.execute("SELECT * FROM member_cache WHERE guild_id=? AND user_id=?", (guild_id, user_id)).fetchone()
    return dict(row) if row else None


def cache_channels(guild_id: int, channels: list[dict]) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM channel_cache WHERE guild_id=?", (guild_id,))
        for ch in channels:
            db.execute(
                "INSERT OR REPLACE INTO channel_cache (guild_id, channel_id, name, channel_type) VALUES (?,?,?,?)",
                (guild_id, ch["channel_id"], ch["name"], ch.get("channel_type", "text")),
            )
        db.commit()


def get_cached_channels(guild_id: int) -> list[dict]:
    with _get_db() as db:
        rows = db.execute("SELECT * FROM channel_cache WHERE guild_id=? ORDER BY name ASC", (guild_id,)).fetchall()
    return [dict(r) for r in rows]


# ── ACTION QUEUE ────────────────────────────────────────────────────────────

def push_action(guild_id: int, user_id: int, user_name: str, action_type: str, reason: str = "", duration: int = 0) -> int:
    ts = int(__import__("time").time())
    with _get_db() as db:
        db.execute(
            "INSERT INTO action_queue (guild_id, user_id, user_name, action_type, reason, duration, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (guild_id, user_id, user_name, action_type, reason, duration, ts),
        )
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def get_pending_actions(limit: int = 20) -> list[dict]:
    with _get_db() as db:
        rows = db.execute("SELECT * FROM action_queue WHERE status='pending' ORDER BY id ASC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def mark_action_done(action_id: int, result: str = "") -> None:
    ts = int(__import__("time").time())
    with _get_db() as db:
        db.execute("UPDATE action_queue SET status='done', processed_at=?, result=? WHERE id=?",
                   (ts, result, action_id))
        db.commit()


def mark_action_failed(action_id: int, error: str = "") -> None:
    ts = int(__import__("time").time())
    with _get_db() as db:
        db.execute("UPDATE action_queue SET status='failed', processed_at=?, result=? WHERE id=?",
                   (ts, error, action_id))
        db.commit()


def get_action_history(guild_id: int | None = None, limit: int = 100) -> list[dict]:
    with _get_db() as db:
        if guild_id:
            rows = db.execute("SELECT * FROM action_queue WHERE guild_id=? ORDER BY id DESC LIMIT ?",
                              (guild_id, limit)).fetchall()
        else:
            rows = db.execute("SELECT * FROM action_queue ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ── BOT STATUS ────────────────────────────────────────────────────────────

def record_boot(bot_name: str) -> None:
    ts = int(__import__("time").time())
    with _get_db() as db:
        row = db.execute("SELECT id FROM bot_status WHERE bot_name=?", (bot_name,)).fetchone()
        if row:
            db.execute("UPDATE bot_status SET status='online', boot_time=?, last_seen=?, updated_at=? WHERE bot_name=?",
                       (ts, ts, ts, bot_name))
        else:
            db.execute("INSERT INTO bot_status (bot_name, status, boot_time, last_seen, updated_at) VALUES (?, 'online', ?, ?, ?)",
                       (bot_name, ts, ts, ts))
        db.commit()


def record_status(bot_name: str, status: str) -> None:
    ts = int(__import__("time").time())
    with _get_db() as db:
        row = db.execute("SELECT id FROM bot_status WHERE bot_name=?", (bot_name,)).fetchone()
        if row:
            db.execute("UPDATE bot_status SET status=?, last_seen=?, updated_at=? WHERE bot_name=?",
                       (status, ts, ts, bot_name))
        else:
            db.execute("INSERT INTO bot_status (bot_name, status, boot_time, last_seen, updated_at) VALUES (?, ?, ?, ?, ?)",
                       (bot_name, status, ts, ts, ts))
        db.commit()


def get_bot_status(bot_name: str) -> dict | None:
    with _get_db() as db:
        row = db.execute("SELECT * FROM bot_status WHERE bot_name=?", (bot_name,)).fetchone()
        return dict(row) if row else None


def get_all_bot_status() -> list[dict]:
    with _get_db() as db:
        rows = db.execute("SELECT * FROM bot_status ORDER BY bot_name").fetchall()
        return [dict(r) for r in rows]


# ── TICKETS (core-level, used by both bot and dashboard) ──────────────────

def add_ticket_db(guild_id: int, channel_id: int, user_id: int, user_name: str) -> int:
    with _get_db() as db:
        db.execute(
            "INSERT INTO tickets (guild_id, channel_id, user_id, user_name, status) VALUES (?,?,?,?,'open')",
            (guild_id, channel_id, user_id, user_name),
        )
        db.commit()
        return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def close_ticket_db(channel_id: int, transcript_file: str = "") -> None:
    import time
    ts = time.time()
    with _get_db() as db:
        db.execute(
            "UPDATE tickets SET status='closed', closed_at=?, transcript_file=? WHERE channel_id=? AND status='open'",
            (ts, transcript_file, channel_id),
        )
        db.commit()


def delete_ticket_db(ticket_id: int) -> None:
    with _get_db() as db:
        db.execute("DELETE FROM ticket_messages WHERE ticket_id=?", (ticket_id,))
        db.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
        db.commit()


def get_ticket_by_channel_db(channel_id: int) -> dict | None:
    with _get_db() as db:
        row = db.execute("SELECT * FROM tickets WHERE channel_id=?", (channel_id,)).fetchone()
    return dict(row) if row else None


def save_ticket_message_db(ticket_id: int, author_id: int, author_name: str, content: str, attachment_url: str = "") -> None:
    with _get_db() as db:
        db.execute(
            "INSERT INTO ticket_messages (ticket_id, author_id, author_name, content, attachment_url) VALUES (?,?,?,?,?)",
            (ticket_id, author_id, author_name, content, attachment_url),
        )
        db.commit()


def get_ticket_messages_db(ticket_id: int) -> list[dict]:
    with _get_db() as db:
        rows = db.execute("SELECT * FROM ticket_messages WHERE ticket_id=? ORDER BY id ASC", (ticket_id,)).fetchall()
    return [dict(r) for r in rows]


# ── GUILD CACHE ────────────────────────────────────────────────────────────

def update_guild_cache(guild_id: int, name: str, icon_hash: str = "", member_count: int = 0) -> None:
    import time as _time
    with _get_db() as db:
        db.execute(
            "INSERT OR REPLACE INTO guild_cache (guild_id, name, icon_hash, member_count, last_updated) VALUES (?,?,?,?,?)",
            (guild_id, name, icon_hash, member_count, int(_time.time()))
        )
        db.commit()


def get_guild_name(guild_id: int) -> str | None:
    with _get_db() as db:
        row = db.execute("SELECT name FROM guild_cache WHERE guild_id=?", (guild_id,)).fetchone()
    return row["name"] if row else None
