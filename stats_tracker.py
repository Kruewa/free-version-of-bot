"""Server analytics — tracks events and computes 30-day stats."""
import json
import os
import sqlite3
from datetime import datetime, timezone

_DB = os.getenv("CORE_DB_PATH") or os.path.join(os.path.dirname(__file__), "core.db")

def _get_db():
    conn = sqlite3.connect(_DB)
    conn.row_factory = sqlite3.Row
    return conn

def record_event(guild_id: int, event_type: str, user_id: int = 0, details: dict | None = None):
    """Record a server event (member_join, warn_issued, etc.)."""
    with _get_db() as db:
        db.execute(
            "INSERT INTO server_events (guild_id, event_type, user_id, details, ts) VALUES (?, ?, ?, ?, ?)",
            (guild_id, event_type, user_id, json.dumps(details or {}), int(datetime.now(timezone.utc).timestamp())),
        )
        db.commit()

def get_30day_stats(guild_id: int) -> dict:
    """Aggregate last-30-day stats for a guild."""
    cutoff = int(datetime.now(timezone.utc).timestamp()) - 30 * 86400
    with _get_db() as db:
        rows = db.execute(
            "SELECT event_type, COUNT(*) as cnt FROM server_events WHERE guild_id=? AND ts>=? GROUP BY event_type",
            (guild_id, cutoff),
        ).fetchall()
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["event_type"]] = r["cnt"]
    return counts

def get_alltime_counts(guild_id: int) -> dict:
    """Aggregate ALL-TIME counts for quick display."""
    with _get_db() as db:
        rows = db.execute(
            "SELECT event_type, COUNT(*) as cnt FROM server_events WHERE guild_id=? GROUP BY event_type",
            (guild_id,),
        ).fetchall()
    return {r["event_type"]: r["cnt"] for r in rows}

def count_unique_users(guild_id: int, event_type: str, hours: int = 720) -> int:
    """Count unique users who triggered an event type in the last N hours."""
    cutoff = int(datetime.now(timezone.utc).timestamp()) - hours * 3600
    with _get_db() as db:
        r = db.execute(
            "SELECT COUNT(DISTINCT user_id) as cnt FROM server_events WHERE guild_id=? AND event_type=? AND ts>=? AND user_id>0",
            (guild_id, event_type, cutoff),
        ).fetchone()
    return r["cnt"] if r else 0
