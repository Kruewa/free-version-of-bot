"""Music bot — separate process, shares DB with dashboard."""
from __future__ import annotations

import asyncio
import json
import re
import os
import time
import traceback

import discord
from discord import app_commands
from discord.ext import commands

import yt_dlp as youtube_dl
from dotenv import load_dotenv
from core_db import record_boot, record_status

# ── Config ──────────────────────────────────────────────────────────────────
load_dotenv()
TOKEN = os.environ.get("MUSIC_BOT_TOKEN") or os.environ.get("MUSIC_DISCORD_TOKEN", "")
if not TOKEN:
    print("FATAL: MUSIC_BOT_TOKEN or MUSIC_DISCORD_TOKEN env var not set")
    exit(1)

OWNER_ID = int(os.environ.get("PANEL_OWNER_ID", "0"))

CORE_DB = os.environ.get("CORE_DB_PATH") or os.path.join(os.path.dirname(__file__), "core.db")

_COOKIES = os.path.join(os.path.dirname(__file__), "cookies.txt")
ydl_opts = {
    "format": "bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "extract_flat": False,
    "skip_download": True,
    "default_search": "ytsearch5",
    "source_address": "0.0.0.0",
    "cookiefile": _COOKIES if os.path.exists(_COOKIES) else None,
}
if ydl_opts.get("cookiefile"):
    ydl_opts["user_agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"

ffmpeg_opts = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}

# ── Helpers ─────────────────────────────────────────────────────────────────

def _get_pending_commands():
    import sqlite3
    try:
        db = sqlite3.connect(CORE_DB)
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT * FROM command_queue WHERE status='pending' AND command LIKE 'music_%' ORDER BY id ASC LIMIT 10"
        ).fetchall()
        db.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def _mark_done(cmd_id: int, result: str):
    import sqlite3
    try:
        db = sqlite3.connect(CORE_DB)
        db.execute(
            "UPDATE command_queue SET status='done', result=?, processed_at=? WHERE id=?",
            (result, int(time.time()), cmd_id),
        )
        db.commit()
        db.close()
    except Exception:
        pass


def _mark_failed(cmd_id: int, error: str):
    import sqlite3
    try:
        db = sqlite3.connect(CORE_DB)
        db.execute(
            "UPDATE command_queue SET status='failed', result=?, processed_at=? WHERE id=?",
            (error[:200], int(time.time()), cmd_id),
        )
        db.commit()
        db.close()
    except Exception:
        pass


async def _save_queue_state(guild_id: int, state: dict):
    import sqlite3, json as j
    try:
        db = sqlite3.connect(CORE_DB)
        db.execute(
            "INSERT OR REPLACE INTO music_state (guild_id, data) VALUES (?,?)",
            (str(guild_id), j.dumps(state)),
        )
        db.commit()
        db.close()
    except Exception:
        pass


async def _load_queue_state(guild_id: int) -> dict:
    import sqlite3, json as j
    try:
        db = sqlite3.connect(CORE_DB)
        row = db.execute("SELECT data FROM music_state WHERE guild_id=?", (str(guild_id),)).fetchone()
        db.close()
        return j.loads(row[0]) if row else {}
    except Exception:
        return {}


# ── Bot ─────────────────────────────────────────────────────────────────────

class MusicBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.voice_states = True
        super().__init__(command_prefix=commands.when_mentioned_or(""), intents=intents)
        self.queues: dict[int, list[dict]] = {}
        self.now_playing: dict[int, dict | None] = {}
        self._voice_connections: dict[int, discord.VoiceClient] = {}
        self._volume: dict[int, float] = {}
        self.autoplay: dict[int, bool] = {}
        self.repeat: dict[int, bool] = {}
        self._track_start_time: dict[int, float] = {}
        self._current_url: dict[int, str] = {}
        self._seek_position: dict[int, float] = {}
        self._alone_since: dict[int, float] = {}

    async def setup_hook(self):
        await self.add_cog(MusicCog(self))

    async def on_ready(self):
        record_boot("Music Bot")
        print(f"[MusicBot] Logged in as {self.user} — Made by Kruewa")
        try:
            synced = await self.tree.sync()
            print(f"[MusicBot] Synced {len(synced)} slash commands")
        except Exception as e:
            print(f"[MusicBot] Slash sync failed (commands may not appear): {e}")
        self.loop.create_task(self._command_processor())
        self.loop.create_task(self._auto_disconnect_loop())
        self.loop.create_task(self._status_cycle())

    async def _status_cycle(self):
        await self.wait_until_ready()
        messages = ["Made by Kruewa • Credits * Kruewa", "Made by Kruewa • Credits * Kruewa"]
        idx = 0
        while not self.is_closed():
            try:
                await self.change_presence(activity=discord.Game(name=messages[idx % 2]))
                idx += 1
                await asyncio.sleep(8)
            except Exception:
                await asyncio.sleep(8)

    async def _command_processor(self):
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                cmds = _get_pending_commands()
                for cmd in cmds:
                    guild = self.get_guild(int(cmd["guild_id"])) if cmd["guild_id"] else None
                    channel = None
                    if cmd["channel_id"]:
                        channel = self.get_channel(int(cmd["channel_id"]))
                    params = {}
                    try:
                        params = json.loads(cmd["params"]) if cmd["params"] else {}
                    except Exception:
                        pass

                    try:
                        await self._dispatch(cmd["command"], guild, channel, params, cmd["id"])
                    except Exception as e:
                        _mark_failed(cmd["id"], str(e)[:200])
                        print(f"[MusicBot] Error {cmd['command']}: {e}")
                        traceback.print_exc()
            except Exception as e:
                print(f"[MusicBot] Processor error: {e}")
            await asyncio.sleep(3)

    async def _auto_disconnect_loop(self):
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                for guild_id, vc in list(self._voice_connections.items()):
                    if not vc or not vc.is_connected():
                        continue
                    channel = vc.channel
                    if not channel:
                        continue
                    non_bot = [m for m in channel.members if not m.bot]
                    if len(non_bot) == 0:
                        if guild_id not in self._alone_since:
                            self._alone_since[guild_id] = time.time()
                        elif time.time() - self._alone_since[guild_id] >= 600:
                            print(f"[MusicBot] Alone in {channel.name} for 10min, disconnecting")
                            await vc.disconnect()
                            self._voice_connections.pop(guild_id, None)
                            self._alone_since.pop(guild_id, None)
                    else:
                        self._alone_since.pop(guild_id, None)
            except Exception:
                pass
            await asyncio.sleep(10)

    async def _dispatch(self, command: str, guild, channel, params: dict, cmd_id: int):
        if command == "music_play":
            query = params.get("query", "")
            if not query or not guild:
                _mark_failed(cmd_id, "Missing query or guild")
                return
            vc = self._voice_connections.get(guild.id)
            if not vc or not vc.is_connected():
                vc_id = params.get("voice_channel_id", 0)
                ch = guild.get_channel(vc_id)
                if ch and isinstance(ch, discord.VoiceChannel):
                    vc = await ch.connect(cls=discord.VoiceClient)
                    self._voice_connections[guild.id] = vc
                else:
                    _mark_failed(cmd_id, "Voice channel not found or not a voice channel")
                    return

            # Search on YouTube
            loop = asyncio.get_event_loop()
            with youtube_dl.YoutubeDL(ydl_opts) as ydl:
                info = await loop.run_in_executor(None, lambda: ydl.extract_info(query, download=False))
                if "entries" in info:
                    entries = info["entries"]
                else:
                    entries = [info]

            if not entries:
                _mark_failed(cmd_id, "No results found")
                return

            track = {
                "title": entries[0].get("title", "Unknown"),
                "url": entries[0].get("webpage_url", entries[0].get("url", "")),
                "duration": entries[0].get("duration", 0),
                "thumbnail": entries[0].get("thumbnail", ""),
                "uploader": entries[0].get("uploader", ""),
            }

            self.queues.setdefault(guild.id, []).append(track)
            _mark_done(cmd_id, f"Queued: {track['title']}")

            if not self.now_playing.get(guild.id):
                await self._play_next(guild.id)

        elif command == "music_search":
            query = params.get("query", "")
            if not query:
                _mark_failed(cmd_id, "No query")
                return
            loop = asyncio.get_event_loop()
            with youtube_dl.YoutubeDL(ydl_opts) as ydl:
                info = await loop.run_in_executor(None, lambda: ydl.extract_info(query, download=False))
            results = []
            if "entries" in info:
                for e in info["entries"][:10]:
                    results.append({
                        "title": e.get("title", "?"),
                        "url": e.get("webpage_url", ""),
                        "duration": e.get("duration", 0),
                        "thumbnail": e.get("thumbnail", ""),
                        "uploader": e.get("uploader", ""),
                    })
            _mark_done(cmd_id, json.dumps(results))

        elif command == "music_pause":
            gid = guild.id if guild else params.get("guild_id", 0)
            vc = self._voice_connections.get(gid)
            if vc and vc.is_playing():
                vc.pause()
            _mark_done(cmd_id, "Paused")

        elif command == "music_resume":
            gid = guild.id if guild else params.get("guild_id", 0)
            vc = self._voice_connections.get(gid)
            if vc and vc.is_paused():
                vc.resume()
            _mark_done(cmd_id, "Resumed")

        elif command == "music_skip":
            gid = guild.id if guild else params.get("guild_id", 0)
            vc = self._voice_connections.get(gid)
            if vc and vc.is_playing():
                vc.stop()
            _mark_done(cmd_id, "Skipped")

        elif command == "music_stop":
            gid = guild.id if guild else params.get("guild_id", 0)
            self.queues[gid] = []
            self.now_playing[gid] = None
            vc = self._voice_connections.get(gid)
            if vc and vc.is_playing():
                vc.stop()
            if vc and vc.is_connected():
                await vc.disconnect()
                self._voice_connections.pop(gid, None)
            _mark_done(cmd_id, "Stopped & left")

        elif command == "music_volume":
            gid = guild.id if guild else params.get("guild_id", 0)
            vol = max(0, min(200, params.get("volume", 100)))
            self._volume[gid] = vol / 100.0
            vc = self._voice_connections.get(gid)
            if vc and hasattr(vc.source, 'volume'):
                vc.source.volume = self._volume[gid]
            _mark_done(cmd_id, f"Volume: {vol}%")

        elif command == "music_seek":
            gid = guild.id if guild else params.get("guild_id", 0)
            pos = float(params.get("position", 0))
            track = self.now_playing.get(gid)
            if not track:
                _mark_failed(cmd_id, "No track playing")
                return
            duration = track.get("duration", 0)
            if duration and pos > duration:
                pos = float(duration)
            if pos < 0:
                pos = 0
            vc = self._voice_connections.get(gid)
            self._seek_position[gid] = pos
            if vc and vc.is_playing():
                vc.stop()
            else:
                await self._play_next(gid, seek_to=pos)
            _mark_done(cmd_id, f"Seek: {pos:.0f}s")

        elif command == "music_toggle_autoplay":
            gid = guild.id if guild else params.get("guild_id", 0)
            current = self.autoplay.get(gid, False)
            self.autoplay[gid] = not current
            _mark_done(cmd_id, f"Autoplay: {'ON' if self.autoplay[gid] else 'OFF'}")

        elif command == "music_queue":
            gid = guild.id if guild else params.get("guild_id", 0)
            q = self.queues.get(gid, [])
            np = self.now_playing.get(gid)
            cur_pos = 0
            st = self._track_start_time.get(gid, 0)
            if st and np:
                cur_pos = time.time() - st
            data = {"queue": q, "now_playing": np, "position": cur_pos}
            _mark_done(cmd_id, json.dumps(data))

        elif command == "music_join":
            if not guild:
                _mark_failed(cmd_id, "No guild")
                return
            vc_id = params.get("voice_channel_id", 0)
            if vc_id:
                ch = guild.get_channel(vc_id)
                if ch and isinstance(ch, discord.VoiceChannel):
                    vc = await ch.connect(cls=discord.VoiceClient)
                    self._voice_connections[guild.id] = vc
                    _mark_done(cmd_id, f"Joined {ch.name}")
                else:
                    _mark_failed(cmd_id, "Voice channel not found")
                return
            author_id = params.get("author_id", 0)
            member = guild.get_member(author_id)
            if member and member.voice and member.voice.channel:
                vc = await member.voice.channel.connect(cls=discord.VoiceClient)
                self._voice_connections[guild.id] = vc
                _mark_done(cmd_id, f"Joined {member.voice.channel.name}")
            else:
                _mark_failed(cmd_id, "Not in a voice channel")

        elif command == "music_shuffle":
            gid = guild.id if guild else params.get("guild_id", 0)
            q = self.queues.get(gid, [])
            import random as _r
            _r.shuffle(q)
            self.queues[gid] = q
            _mark_done(cmd_id, f"Shuffled {len(q)} tracks")
        elif command == "music_repeat":
            gid = guild.id if guild else params.get("guild_id", 0)
            old = self.repeat.get(gid, False)
            self.repeat[gid] = not old
            _mark_done(cmd_id, f"Repeat: {'ON' if self.repeat[gid] else 'OFF'}")
        elif command == "music_playlist":
            query = params.get("url", "")
            if not query or not guild:
                _mark_failed(cmd_id, "Missing URL or guild")
                return
            vc = self._voice_connections.get(guild.id)
            if not vc or not vc.is_connected():
                vc_id = params.get("voice_channel_id", 0)
                ch = guild.get_channel(vc_id)
                if ch and isinstance(ch, discord.VoiceChannel):
                    vc = await ch.connect(cls=discord.VoiceClient)
                    self._voice_connections[guild.id] = vc
                else:
                    _mark_failed(cmd_id, "Voice channel not found")
                    return
            loop = asyncio.get_event_loop()
            with youtube_dl.YoutubeDL({**ydl_opts, "extract_flat": True}) as ydl:
                info = await loop.run_in_executor(None, lambda: ydl.extract_info(query, download=False))
            entries = info.get("entries", [])
            if not entries:
                _mark_failed(cmd_id, "No entries found")
                return
            added = 0
            for e in entries:
                if e and e.get("url"):
                    self.queues.setdefault(guild.id, []).append({
                        "title": e.get("title", "?"),
                        "url": f"https://www.youtube.com/watch?v={e['url']}" if not e['url'].startswith('http') else e['url'],
                        "duration": e.get("duration", 0),
                        "thumbnail": e.get("thumbnail", ""),
                        "uploader": e.get("uploader", ""),
                    })
                    added += 1
            _mark_done(cmd_id, f"Added {added} tracks from playlist")
            if not self.now_playing.get(guild.id):
                await self._play_next(guild.id)
        elif command == "music_leave":
            gid = guild.id if guild else params.get("guild_id", 0)
            vc = self._voice_connections.get(gid)
            if vc and vc.is_connected():
                self.queues[gid] = []
                self.now_playing[gid] = None
                await vc.disconnect()
                self._voice_connections.pop(gid, None)
                _mark_done(cmd_id, "Left")
            else:
                _mark_failed(cmd_id, "Not connected")

    async def _play_next(self, guild_id: int, seek_to: float = 0):
        q = self.queues.get(guild_id, [])
        if not q and not seek_to:
            self.now_playing[guild_id] = None
            return
        track = self.now_playing.get(guild_id)
        if not track and q:
            track = q.pop(0)
            self.now_playing[guild_id] = track
        if not track:
            return
        vc = self._voice_connections.get(guild_id)
        if not vc or not vc.is_connected():
            return
        loop = asyncio.get_event_loop()
        url = self._current_url.get(guild_id, "")
        if not url or seek_to:
            with youtube_dl.YoutubeDL(ydl_opts) as ydl:
                info = await loop.run_in_executor(None, lambda: ydl.extract_info(track["url"], download=False))
                url = info.get("url", info.get("webpage_url", ""))
                if "entries" in info and info["entries"]:
                    url = info["entries"][0].get("url", "")
                if not url:
                    await self._play_next(guild_id)
                    return
                self._current_url[guild_id] = url
        seek_opts = {}
        if seek_to > 0:
            seek_opts = {"before_options": f"-ss {seek_to}"}
        opts = {**ffmpeg_opts}
        if seek_opts.get("before_options"):
            opts["before_options"] = opts.get("before_options", "") + " " + seek_opts["before_options"]
        source = discord.PCMVolumeTransformer(
            discord.FFmpegPCMAudio(url, **opts),
            volume=self._volume.get(guild_id, 1.0))

        self._track_start_time[guild_id] = time.time() - seek_to
        vc.play(source, after=lambda e: asyncio.run_coroutine_threadsafe(
            self._on_track_end(guild_id), self.loop))


    async def _on_track_end(self, guild_id: int):
        seek_pos = self._seek_position.pop(guild_id, None)
        if seek_pos is not None:
            await self._play_next(guild_id, seek_to=seek_pos)
            return
        prev = self.now_playing.get(guild_id)
        self.now_playing[guild_id] = None
        if prev and self.repeat.get(guild_id):
            self.queues.setdefault(guild_id, []).append(prev)
        if not self.queues.get(guild_id) and self.autoplay.get(guild_id) and prev:
            try:
                query = prev.get("title", "")[:60]
                loop = asyncio.get_event_loop()
                with youtube_dl.YoutubeDL(ydl_opts) as ydl:
                    info = await loop.run_in_executor(
                        None, lambda: ydl.extract_info(f"ytsearch5:{query} audio", download=False))
                if "entries" in info:
                    for e in info["entries"]:
                        if e and e.get("webpage_url") != prev.get("url"):
                            self.queues.setdefault(guild_id, []).append({
                                "title": e.get("title", "?"),
                                "url": e.get("webpage_url", ""),
                                "duration": e.get("duration", 0),
                                "thumbnail": e.get("thumbnail", ""),
                                "uploader": e.get("uploader", ""),
                            })
                            break
            except Exception:
                pass
        await self._play_next(guild_id)


class MusicCog(commands.Cog):
    def __init__(self, bot: MusicBot):
        self.bot = bot

    @app_commands.command(name="join", description="Join your voice channel")
    async def slash_join(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if not interaction.guild:
            await interaction.followup.send("Server only.", ephemeral=True); return
        member = interaction.guild.get_member(interaction.user.id)
        if not member or not member.voice or not member.voice.channel:
            await interaction.followup.send("You must be in a voice channel.", ephemeral=True); return
        vc = interaction.guild.voice_client
        if vc and vc.is_connected():
            await vc.move_to(member.voice.channel)
        else:
            vc = await member.voice.channel.connect(cls=discord.VoiceClient)
        self.bot._voice_connections[interaction.guild.id] = vc
        await interaction.followup.send(f"Joined {member.voice.channel.name}", ephemeral=True)

    @app_commands.command(name="play", description="Search and play a song from YouTube")
    @app_commands.describe(query="Song name or YouTube URL")
    async def slash_play(self, interaction: discord.Interaction, query: str):
        await interaction.response.defer(ephemeral=True)
        if not interaction.guild:
            await interaction.followup.send("Server only.", ephemeral=True); return
        member = interaction.guild.get_member(interaction.user.id)
        if not member or not member.voice or not member.voice.channel:
            await interaction.followup.send("You must be in a voice channel.", ephemeral=True); return
        vc = interaction.guild.voice_client
        if vc and vc.is_connected():
            if vc.channel.id != member.voice.channel.id:
                await vc.move_to(member.voice.channel)
        else:
            vc = await member.voice.channel.connect(cls=discord.VoiceClient)
        self.bot._voice_connections[interaction.guild.id] = vc
        loop = asyncio.get_event_loop()
        with youtube_dl.YoutubeDL(ydl_opts) as ydl:
            info = await loop.run_in_executor(None, lambda: ydl.extract_info(query, download=False))
            if "entries" in info:
                entries = info["entries"]
            else:
                entries = [info]
        if not entries:
            await interaction.followup.send("No results found.", ephemeral=True); return
        track = {
            "title": entries[0].get("title", "Unknown"),
            "url": entries[0].get("webpage_url", entries[0].get("url", "")),
            "duration": entries[0].get("duration", 0),
            "thumbnail": entries[0].get("thumbnail", ""),
            "uploader": entries[0].get("uploader", ""),
        }
        self.bot.queues.setdefault(interaction.guild.id, []).append(track)
        await interaction.followup.send(f"Queued: {track['title']}", ephemeral=True)
        if not self.bot.now_playing.get(interaction.guild.id):
            await self.bot._play_next(interaction.guild.id)

    @app_commands.command(name="skip", description="Skip current track")
    async def slash_skip(self, interaction: discord.Interaction):
        if not interaction.guild: return
        vc = self.bot._voice_connections.get(interaction.guild.id)
        if vc and vc.is_playing():
            vc.stop()
        await interaction.response.send_message("Skipped", ephemeral=True)

    @app_commands.command(name="stop", description="Stop playback and clear queue")
    async def slash_stop(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if not interaction.guild:
            await interaction.followup.send("Server only.", ephemeral=True); return
        gid = interaction.guild.id
        self.bot.queues[gid] = []
        self.bot.now_playing[gid] = None
        vc = self.bot._voice_connections.get(gid)
        if vc and vc.is_playing():
            vc.stop()
        if vc and vc.is_connected():
            await vc.disconnect()
            self.bot._voice_connections.pop(gid, None)
        await interaction.followup.send("Stopped and left", ephemeral=True)

    @app_commands.command(name="volume", description="Set playback volume (0-200)")
    @app_commands.describe(percent="Volume percentage (0-200)")
    async def slash_volume(self, interaction: discord.Interaction, percent: int):
        if not interaction.guild: return
        vol = max(0, min(200, percent))
        self.bot._volume[interaction.guild.id] = vol / 100.0
        vc = self.bot._voice_connections.get(interaction.guild.id)
        if vc and hasattr(vc.source, 'volume'):
            vc.source.volume = vol / 100.0
        await interaction.response.send_message(f"Volume: {vol}%", ephemeral=True)

    @app_commands.command(name="queue", description="Show current queue")
    async def slash_queue(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True); return
        gid = interaction.guild.id
        q = self.bot.queues.get(gid, [])
        np = self.bot.now_playing.get(gid)
        lines = []
        if np:
            lines.append(f"**Now Playing:** {np['title']} ({np.get('uploader','?')})")
        if q:
            for i, t in enumerate(q, 1):
                lines.append(f"{i}. {t['title']}")
        else:
            lines.append("Queue is empty.")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)


    @app_commands.command(name="playlist", description="Load a YouTube playlist into the queue")
    @app_commands.describe(url="YouTube playlist URL")
    async def slash_playlist(self, interaction: discord.Interaction, url: str):
        await interaction.response.defer(ephemeral=True)
        if not interaction.guild:
            await interaction.followup.send("Server only.", ephemeral=True); return
        member = interaction.guild.get_member(interaction.user.id)
        if not member or not member.voice or not member.voice.channel:
            await interaction.followup.send("You must be in a voice channel.", ephemeral=True); return
        vc = interaction.guild.voice_client
        if vc and vc.is_connected():
            if vc.channel.id != member.voice.channel.id:
                await vc.move_to(member.voice.channel)
        else:
            vc = await member.voice.channel.connect(cls=discord.VoiceClient)
        self.bot._voice_connections[interaction.guild.id] = vc
        loop = asyncio.get_event_loop()
        with youtube_dl.YoutubeDL({**ydl_opts, "extract_flat": True}) as ydl:
            info = await loop.run_in_executor(None, lambda: ydl.extract_info(url, download=False))
        entries = info.get("entries", [])
        if not entries:
            await interaction.followup.send("No entries found in playlist.", ephemeral=True); return
        added = 0
        for e in entries:
            if e and e.get("url"):
                self.bot.queues.setdefault(interaction.guild.id, []).append({
                    "title": e.get("title", "?"),
                    "url": f"https://www.youtube.com/watch?v={e['url']}" if not e['url'].startswith('http') else e['url'],
                    "duration": e.get("duration", 0),
                    "thumbnail": e.get("thumbnail", ""),
                    "uploader": e.get("uploader", ""),
                })
                added += 1
        await interaction.followup.send(f"Added {added} tracks from playlist.", ephemeral=True)
        if not self.bot.now_playing.get(interaction.guild.id):
            await self.bot._play_next(interaction.guild.id)

    @app_commands.command(name="shuffle", description="Shuffle the current queue")
    async def slash_shuffle(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True); return
        import random as _r
        q = self.bot.queues.get(interaction.guild.id, [])
        _r.shuffle(q)
        self.bot.queues[interaction.guild.id] = q
        await interaction.response.send_message(f"Shuffled {len(q)} tracks.", ephemeral=True)

    @app_commands.command(name="repeat", description="Toggle repeat mode (re-queue current track)")
    async def slash_repeat(self, interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True); return
        old = self.bot.repeat.get(interaction.guild.id, False)
        self.bot.repeat[interaction.guild.id] = not old
        status = "ON" if self.bot.repeat[interaction.guild.id] else "OFF"
        await interaction.response.send_message(f"Repeat: {status}", ephemeral=True)


if __name__ == "__main__":
    bot = MusicBot()
    bot.run(TOKEN)
