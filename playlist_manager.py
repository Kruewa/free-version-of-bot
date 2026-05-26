"""Saved playlist manager — CRUD + Spotify import."""
import json
import os
import re
import sqlite3
import threading
import time
import urllib.request
import urllib.parse
from datetime import datetime, timezone

_DB = os.environ.get("CORE_DB_PATH") or os.path.join(os.path.dirname(__file__), "core.db")

def _get_db():
    conn = sqlite3.connect(_DB)
    conn.row_factory = sqlite3.Row
    return conn

def get_playlists(guild_id: int) -> list[dict]:
    with _get_db() as db:
        rows = db.execute(
            "SELECT * FROM saved_playlists WHERE guild_id=? ORDER BY created_ts DESC",
            (guild_id,),
        ).fetchall()
    return [dict(r) for r in rows]

def get_playlist_tracks(playlist_id: int) -> list[dict]:
    with _get_db() as db:
        rows = db.execute(
            "SELECT * FROM playlist_tracks WHERE playlist_id=? ORDER BY sort_order ASC",
            (playlist_id,),
        ).fetchall()
    return [dict(r) for r in rows]

def create_playlist(guild_id: int, name: str, source: str = "youtube", source_url: str = "") -> int:
    with _get_db() as db:
        cur = db.execute(
            "INSERT INTO saved_playlists (guild_id, name, source, source_url, created_ts) VALUES (?,?,?,?,?)",
            (guild_id, name, source, source_url, int(datetime.now(timezone.utc).timestamp())),
        )
        db.commit()
        return cur.lastrowid

def add_track(playlist_id: int, title: str, url: str, duration: int = 0, thumbnail: str = "", uploader: str = "", sort: int = 0):
    with _get_db() as db:
        db.execute(
            "INSERT INTO playlist_tracks (playlist_id, title, url, duration, thumbnail, uploader, sort_order) VALUES (?,?,?,?,?,?,?)",
            (playlist_id, title, url, duration, thumbnail, uploader, sort),
        )
        db.execute("UPDATE saved_playlists SET track_count = (SELECT COUNT(*) FROM playlist_tracks WHERE playlist_id=?) WHERE id=?", (playlist_id, playlist_id))
        db.commit()

def remove_playlist(playlist_id: int):
    with _get_db() as db:
        db.execute("DELETE FROM playlist_tracks WHERE playlist_id=?", (playlist_id,))
        db.execute("DELETE FROM saved_playlists WHERE id=?", (playlist_id,))
        db.commit()

def rename_playlist(playlist_id: int, name: str):
    with _get_db() as db:
        db.execute("UPDATE saved_playlists SET name=? WHERE id=?", (name, playlist_id))
        db.commit()

def is_spotify_url(url: str) -> bool:
    return bool(re.search(r"(open\.spotify\.com|spotify\.link)", url, re.I))

def import_spotify_playlist(url: str, guild_id: int) -> dict:
    """Import a Spotify playlist using yt-dlp to resolve tracks."""
    import yt_dlp as youtube_dl

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "source_address": "0.0.0.0",
    }

    loop = None
    try:
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        with youtube_dl.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        entries = info.get("entries", [])
        if not entries:
            return {"ok": False, "error": "No entries found in playlist"}

        playlist_name = info.get("title", "Imported Playlist")
        pid = create_playlist(guild_id, playlist_name, source="spotify", source_url=url)

        for idx, e in enumerate(entries):
            if not e or not e.get("url"):
                continue
            track_url = e["url"]
            if not track_url.startswith("http"):
                track_url = f"https://www.youtube.com/watch?v={track_url}"
            add_track(pid, e.get("title", "?"), track_url, e.get("duration", 0),
                      e.get("thumbnail", ""), e.get("uploader", ""), idx)

        return {"ok": True, "playlist_id": pid, "name": playlist_name, "count": len(entries)}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}
    finally:
        if loop:
            loop.close()
