"""Minimal TTS-only bot (uses DISCORD_TOKEN2) — prefix commands (!)."""
import asyncio, os, re, time, io, contextlib, json
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
import discord
from discord.ext import commands
from gtts import gTTS
import tts_engine
from config import TOKEN2, TTS_SLOW, TTS_LANG, TTS_TLD, XP_TXP_ROLES, BLACKLIST_FILE
from core_db import record_boot

LANGUAGES: dict[str, str] = {
    "English": "en", "Turkish": "tr", "German": "de", "French": "fr",
    "Spanish": "es", "Italian": "it", "Portuguese": "pt", "Russian": "ru",
    "Japanese": "ja", "Korean": "ko", "Chinese": "zh-CN", "Arabic": "ar",
    "Hindi": "hi", "Dutch": "nl", "Polish": "pl", "Swedish": "sv",
    "Norwegian": "no", "Danish": "da", "Finnish": "fi", "Greek": "el",
    "Ukrainian": "uk", "Romanian": "ro", "Hungarian": "hu", "Czech": "cs",
    "Slovak": "sk", "Bulgarian": "bg", "Croatian": "hr", "Serbian": "sr",
    "Vietnamese": "vi", "Indonesian": "id",
}

SLANG_MAP: dict[str, str] = {
    r"\balr\b": "alright", r"\bbtw\b": "by the way", r"\bidk\b": "I don't know",
    r"\bimo\b": "in my opinion", r"\bngl\b": "not gonna lie", r"\bnvm\b": "nevermind",
    r"\bomg\b": "oh my god", r"\bidc\b": "I don't care", r"\blol\b": "laughing out loud",
    r"\blmao\b": "laughing my ass off", r"\bgg\b": "good game", r"\bgl\b": "good luck",
    r"\bhf\b": "have fun", r"\bty\b": "thank you", r"\bthx\b": "thanks",
    r"\bnp\b": "no problem", r"\bfr\b": "for real", r"\bsus\b": "suspicious",
}

URL_PATTERN = re.compile(r"https?://\S+")

def load_blacklist() -> dict:
    if os.path.exists(BLACKLIST_FILE):
        try:
            with open(BLACKLIST_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except: pass
    return {}

def save_blacklist(data: dict):
    with open(BLACKLIST_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def has_staff_role(member: discord.Member) -> bool:
    return any(r.id in XP_TXP_ROLES for r in member.roles)

intents = discord.Intents.default()
intents.guilds = intents.voice_states = intents.messages = intents.message_content = intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)

@dataclass
class GuildState:
    queue: deque[tuple[str, str]] = field(default_factory=deque)
    muted: bool = False
    playing: bool = False
    tts_channel_id: int | None = None
    tts_active: bool = False
    language: str = "English"
    user_languages: dict[int, str] = field(default_factory=dict)

states: dict[int, GuildState] = {}
_main_loop: asyncio.AbstractEventLoop | None = None
_alone_since: dict[int, float] = {}


async def _auto_disconnect_loop():
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            for guild in bot.guilds:
                vc = guild.voice_client
                if not vc or not vc.is_connected():
                    _alone_since.pop(guild.id, None)
                    continue
                channel = vc.channel
                if not channel:
                    continue
                non_bot = [m for m in channel.members if not m.bot]
                if len(non_bot) == 0:
                    if guild.id not in _alone_since:
                        _alone_since[guild.id] = time.time()
                    elif time.time() - _alone_since[guild.id] >= 600:
                        print(f"[TTSBot] Alone in {channel.name} for 10min, disconnecting")
                        await vc.disconnect()
                        _alone_since.pop(guild.id, None)
                else:
                    _alone_since.pop(guild.id, None)
        except Exception:
            pass
        await asyncio.sleep(10)

@bot.event
async def on_ready():
    global _main_loop
    record_boot("TTS Bot")
    _main_loop = asyncio.get_running_loop()
    bot.loop.create_task(_auto_disconnect_loop())
    bot.loop.create_task(_status_cycle())
    print(f"TTS Bot logged in as {bot.user} — prefix: ! Made by Kruewa")


async def _status_cycle():
    await bot.wait_until_ready()
    messages = ["Made by Kruewa • Credits * Kruewa", "Made by Kruewa • Credits * Kruewa"]
    idx = 0
    while not bot.is_closed():
        try:
            await bot.change_presence(activity=discord.Game(name=messages[idx % 2]))
            idx += 1
            await asyncio.sleep(8)
        except Exception:
            await asyncio.sleep(8)

def get_state(guild_id: int) -> GuildState:
    if guild_id not in states:
        states[guild_id] = GuildState()
    return states[guild_id]

def expand_slang(text: str) -> str:
    for pat, rep in SLANG_MAP.items():
        text = re.sub(pat, rep, text, flags=re.IGNORECASE)
    return text

def clean_message(text: str, guild: discord.Guild | None) -> str:
    def rep_user(m):
        uid, mem = int(m.group(1)), guild.get_member(int(m.group(1))) if guild else None
        return mem.display_name if mem else "someone"
    def rep_channel(m):
        cid, ch = int(m.group(1)), guild.get_channel(int(m.group(1))) if guild else None
        return f"#{ch.name}" if ch else "a channel"
    def rep_role(m):
        rid, role = int(m.group(1)), guild.get_role(int(m.group(1))) if guild else None
        return role.name if role else "a role"
    text = re.sub(r"<@!?(\d+)>", rep_user, text)
    text = re.sub(r"<#(\d+)>", rep_channel, text)
    text = re.sub(r"<@&(\d+)>", rep_role, text)
    text = re.sub(r"<a?:[^:>]+:\d+>", "", text)
    text = URL_PATTERN.sub("a link", text)
    return expand_slang(text).strip()

async def get_voice_client(guild: discord.Guild, channel: discord.VoiceChannel) -> discord.VoiceClient:
    vc = guild.voice_client
    if vc is None:
        vc = await channel.connect()
    elif not vc.is_connected():
        with contextlib.suppress(Exception): await vc.disconnect(force=True)
        vc = await channel.connect()
    elif vc.channel.id != channel.id:
        await vc.move_to(channel)
    return vc

async def ensure_voice(ctx) -> discord.VoiceClient | None:
    if not ctx.guild or not isinstance(ctx.author, discord.Member):
        await ctx.send("Server only."); return None
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Join a voice channel first."); return None
    try:
        return await get_voice_client(ctx.guild, ctx.author.voice.channel)
    except Exception as e:
        await ctx.send(f"Could not join voice: {e}"); return None

async def play_next(guild: discord.Guild):
    state = get_state(guild.id)
    if state.playing or state.muted: return
    vc = guild.voice_client
    if vc is None or not vc.is_connected(): state.playing = False; return
    if not state.queue: state.playing = False; return
    text, lang_code = state.queue.popleft()
    state.playing = True
    try:
        buf = io.BytesIO()
        await asyncio.to_thread(lambda: gTTS(text=text, lang=lang_code, tld=TTS_TLD, slow=TTS_SLOW).write_to_fp(buf))
        pcm_data = tts_engine.mp3_to_pcm(buf.getvalue())
    except Exception as err:
        print(f"TTS error: {err}"); state.playing = False
        asyncio.create_task(play_next(guild)); return
    vc = guild.voice_client
    if vc is None or not vc.is_connected() or vc.is_playing():
        state.playing = False; return
    def after(err):
        if err: print(f"TTS playback error: {err}")
        state.playing = False
        if _main_loop and _main_loop.is_running():
            asyncio.run_coroutine_threadsafe(play_next(guild), _main_loop)
    try: vc.play(discord.PCMAudio(io.BytesIO(pcm_data)), after=after)
    except Exception as err:
        print(f"TTS play error: {err}"); state.playing = False

async def enqueue(guild: discord.Guild, text: str, lang_code: str):
    text = text.strip()
    if not text: return
    state = get_state(guild.id)
    state.queue.append((text, lang_code))
    if not state.playing:
        await play_next(guild)

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild: return
    # Let commands process first
    await bot.process_commands(message)
    bl = load_blacklist()
    if str(message.author.id) in bl: return
    state = get_state(message.guild.id)
    if state.tts_active and state.tts_channel_id == message.channel.id:
        vc = message.guild.voice_client
        if vc and vc.is_connected():
            cleaned = clean_message(message.content, message.guild)
            if cleaned:
                lang_name = state.user_languages.get(message.author.id, state.language)
                asyncio.create_task(enqueue(message.guild, cleaned, LANGUAGES.get(lang_name, TTS_LANG)))

@bot.event
async def on_voice_state_update(member: discord.Member, before, after):
    if member.id != bot.user.id: return
    if before.channel and after.channel and before.channel.id != after.channel.id:
        state = get_state(member.guild.id)
        if after.channel.category:
            for ch in after.channel.category.channels:
                if isinstance(ch, discord.TextChannel): state.tts_channel_id = ch.id; break
        return
    if before.channel and after.channel is None:
        state = get_state(member.guild.id)
        state.queue.clear(); state.playing = False
        state.tts_active = False; state.tts_channel_id = None; state.muted = False

@bot.command(name="join", help="Join your VC and start TTS in this channel")
async def join(ctx):
    if not ctx.guild: return
    vc = await ensure_voice(ctx)
    if not vc: return
    s = get_state(ctx.guild.id); s.tts_active = True; s.tts_channel_id = ctx.channel.id
    await ctx.send("✅ Joined. I'll read messages from this channel.")

@bot.command(name="languages", help="List available TTS languages or change yours")
async def languages(ctx, language: str = ""):
    if not ctx.guild: return
    if language:
        langs_lower = {k.lower(): k for k in LANGUAGES}
        match = langs_lower.get(language.lower())
        if not match:
            await ctx.send(f"Language not found. Use `!languages` to see options.")
            return
        s = get_state(ctx.guild.id); s.user_languages[ctx.author.id] = match
        await ctx.send(f"✅ Language set to {match}.")
    else:
        page = "\n".join(f"• {k} ({v})" for k, v in list(LANGUAGES.items())[:25])
        await ctx.send(f"**Available languages:**\n{page}\nUse `!languages <name>` to set yours.")

@bot.command(name="skip", help="Clear TTS queue and stop playback")
async def skip(ctx):
    if not ctx.guild: return
    s = get_state(ctx.guild.id); s.queue.clear(); s.playing = False
    vc = ctx.guild.voice_client
    if vc and vc.is_playing(): vc.stop()
    await ctx.send("⏭ Queue cleared.")

@bot.command(name="mute", help="Toggle TTS mute")
async def mute(ctx):
    if not ctx.guild: return
    s = get_state(ctx.guild.id); s.muted = not s.muted
    if s.muted:
        s.queue.clear(); s.playing = False
        vc = ctx.guild.voice_client
        if vc and vc.is_playing(): vc.stop()
    else:
        await play_next(ctx.guild)
    await ctx.send("🔇 Muted." if s.muted else ("🔊 Unmuted."))

@bot.command(name="leave", help="Leave voice and clear TTS state")
async def leave(ctx):
    if not ctx.guild: return
    s = get_state(ctx.guild.id); s.queue.clear(); s.playing = False
    s.tts_active = False; s.tts_channel_id = None; s.muted = False
    vc = ctx.guild.voice_client
    if vc:
        with contextlib.suppress(Exception):
            if vc.is_playing(): vc.stop()
            await vc.disconnect(force=True)
    await ctx.send("👋 Left voice.")

@bot.command(name="blacklist", help="Blacklist/unblacklist a user from TTS")
async def blacklist(ctx, member: discord.Member = None):
    if not ctx.guild or not isinstance(ctx.author, discord.Member):
        return
    if not member:
        await ctx.send("Usage: `!blacklist @user`")
        return
    if not has_staff_role(ctx.author):
        await ctx.send("You don't have permission."); return
    bl = load_blacklist()
    uid = str(member.id)
    if uid in bl:
        bl.pop(uid)
        save_blacklist(bl)
        await ctx.send(f"✅ {member.mention} removed from blacklist.")
    else:
        bl[uid] = {"name": str(member), "by": str(ctx.author), "by_id": ctx.author.id, "ts": int(datetime.now(timezone.utc).timestamp())}
        save_blacklist(bl)
        await ctx.send(f"🚫 {member.mention} is now blacklisted. `!blacklist @user` again to remove.")

@bot.command(name="blacklistview", help="Show blacklisted users")
async def blacklistview(ctx):
    if not ctx.guild or not isinstance(ctx.author, discord.Member):
        return
    if not has_staff_role(ctx.author):
        await ctx.send("No permission."); return
    bl = load_blacklist()
    if not bl:
        await ctx.send("No blacklisted users."); return
    e = discord.Embed(title="🚫 Blacklisted Users", color=discord.Color.dark_red())
    for uid, info in bl.items():
        e.add_field(name=info.get("name", uid), value=f"<@{uid}>", inline=False)
    e.set_footer(text=f"Total: {len(bl)}")
    await ctx.send(embed=e)

if __name__ == "__main__":
    if not TOKEN2:
        print("FATAL: DISCORD_TOKEN2 not set in .env")
        exit(1)
    bot.run(TOKEN2)
