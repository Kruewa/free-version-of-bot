import asyncio
import io
import json
import re
import random
from datetime import UTC, datetime, timedelta
from collections import deque
from dataclasses import dataclass, field
import contextlib

import discord
from discord import app_commands
from gtts import gTTS
import aiohttp
import tts_engine
try:
    from deep_translator import GoogleTranslator
    _HAS_TRANSLATOR = True
except ImportError:
    GoogleTranslator = None
    _HAS_TRANSLATOR = False

from config import (
    TOKEN,
    TTS_SLOW,
    TTS_LANG,
    TTS_TLD,
    WARN_LOG_CHANNEL_ID,
    ROBLOX_GROUP_ID,
    ROBLOX_TRACK_VOICE_CHANNEL_ID,
    BOT_STATUS_CHANNEL_ID,
    ROBLOX_TRACK_INTERVAL_SECONDS,
    BLACKLIST_ROLE_ID,
    ADMIN_LOG_CHANNEL_ID,
    SEA_ROLE_ID,
    PIRATES_ROLE_ID,
    SEA_VC_ID,
    PIRATES_VC_ID,
    END_RAID_VC_ID,
    PANEL_OWNER_ID,
    BYPASS_ID,
    XP_TXP_ROLES,
    GENRE_EXP,
    SLASH_GUILD_SYNC_ID,
)
from patrol_training import configure_patrol_training, handle_patrol_message, patrol_sessions, register_patrol_training_commands
from recruit_system import configure_recruit, recruit_on_message, register_recruit_commands
from user_search import configure_user_search, register_user_search_commands
from setup_wizard import setup_commands
from ticket_system import setup_ticket_cog, setup_ticket_button, TicketSetupView, TicketView, TicketDeleteView, TicketSetupPanelView
from leaderboard_system import configure_leaderboard, register_leaderboard_commands, LeaderboardConfirmView
from key_system import is_guild_activated, register_key_commands
from recruit_system import RecruitConfirmView
from patrol_training import PatrolConfirmView

from config import MASSBAN_ROLE_IDS, BYPASS_ID as _config_bypass

from core_db import (
    load_warns, save_warns,
    load_logs as _load_logs_db, save_logs as _save_logs_db,
    load_promotions as _load_promotions_db, save_promotions as _save_promotions_db,
    load_giveaways as _load_giveaways_db, save_giveaways as _save_giveaways_db,
    load_exp as _load_exp_db, save_exp as _save_exp_db,
    load_blacklist as _load_blacklist_db, save_blacklist as _save_blacklist_db,
    load_cookie_data as _load_cookie_data_db, save_cookie_data as _save_cookie_data_db,
    load_all_guild_configs, save_guild_config, delete_guild_config,
    update_guild_cache,
    cache_members, cache_channels, get_pending_actions, mark_action_done, mark_action_failed,
    get_pending_commands, mark_command_done, mark_command_failed, push_command,
    record_boot, record_status, increment_giveaway_entries,
)

roblox_tracker_task: asyncio.Task | None = None
uptime_task:         asyncio.Task | None = None
console_task:        asyncio.Task | None = None
member_cache_task:   asyncio.Task | None = None
action_processor_task: asyncio.Task | None = None
command_processor_task: asyncio.Task | None = None
status_task:         asyncio.Task | None = None

uptime_message_id:   int | None           = None
boot_time:           datetime | None      = None
roblox_update_event: asyncio.Event | None = None

_main_loop: asyncio.AbstractEventLoop | None = None
_setup_commands_registered: bool = False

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

URL_PATTERN   = re.compile(r"https?://\S+")

def clean_message(text: str, guild: discord.Guild | None) -> str:
    names = {}
    if guild:
        for m in guild.members:
            names[str(m.id)] = m.display_name
    return tts_engine.clean_text(text, json.dumps(names) if names else None)


# ===========================================================================
# HELPERS
# ===========================================================================
# TTS STATE
# ===========================================================================
@dataclass
class GuildState:
    queue:                deque[tuple[str, str]] = field(default_factory=deque)
    muted:                bool                   = False
    playing:              bool                   = False
    tts_channel_id:       int | None             = None
    tts_active:           bool                   = False
    language:             str                    = "English"
    user_languages:       dict[int, str]         = field(default_factory=dict)
    translate_channel_id: int | None             = None


intents = discord.Intents.default()
intents.guilds          = True
intents.voice_states    = True
intents.messages        = True
intents.message_content = True
intents.members         = True
intents.bans            = True
bot  = discord.Client(intents=intents)


class _KeyAwareTree(app_commands.CommandTree):
    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        if (
            interaction.type == discord.InteractionType.application_command
            and interaction.guild
        ):
            cmd_name = interaction.data.get("name", "") if interaction.data else ""
            if cmd_name != "key" and not is_guild_activated(interaction.guild.id):
                with contextlib.suppress(discord.HTTPException):
                    await interaction.response.send_message(
                        "🔒 This server is not activated. Use `/key` to enter your license key and unlock all commands.",
                        ephemeral=True,
                    )
                return False
        return True


tree = _KeyAwareTree(bot)

# Register persistent views at module level (survives restart)
bot.add_view(TicketSetupView())
bot.add_view(TicketView())
bot.add_view(TicketDeleteView())
bot.add_view(TicketSetupPanelView())
_persistent_views_registered = True

states: dict[int, GuildState] = {}


def get_state(guild_id: int) -> GuildState:
    if guild_id not in states:
        states[guild_id] = GuildState()
    return states[guild_id]


async def get_voice_client(guild: discord.Guild, channel: discord.VoiceChannel) -> discord.VoiceClient:
    vc = guild.voice_client
    if vc is None:
        vc = await channel.connect()
    elif not vc.is_connected():
        with contextlib.suppress(Exception):
            await vc.disconnect(force=True)
        vc = await channel.connect()
    elif vc.channel.id != channel.id:
        await vc.move_to(channel)
    return vc


async def ensure_voice(interaction: discord.Interaction) -> discord.VoiceClient | None:
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await interaction.followup.send("This command can be used only in a server.", ephemeral=True)
        return None
    if not interaction.user.voice or not interaction.user.voice.channel:
        await interaction.followup.send("Join a voice channel first.", ephemeral=True)
        return None
    try:
        return await get_voice_client(interaction.guild, interaction.user.voice.channel)
    except Exception as e:
        await interaction.followup.send(f"Could not join voice channel: {e}", ephemeral=True)
        return None


async def play_next(guild: discord.Guild):
    state = get_state(guild.id)
    if state.playing or state.muted:
        return
    vc = guild.voice_client
    if vc is None or not vc.is_connected():
        state.playing = False
        return
    if not state.queue:
        state.playing = False
        return

    text, lang_code = state.queue.popleft()
    state.playing   = True

    try:
        buf = io.BytesIO()
        await asyncio.to_thread(
            lambda: gTTS(text=text, lang=lang_code, tld=TTS_TLD, slow=TTS_SLOW).write_to_fp(buf)
        )
        mp3_data = buf.getvalue()
        pcm_data = tts_engine.mp3_to_pcm(mp3_data)
    except Exception as err:
        print(f"TTS synthesis error: {err}")
        state.playing = False
        asyncio.create_task(play_next(guild))
        return

    vc = guild.voice_client
    if vc is None or not vc.is_connected() or vc.is_playing():
        state.playing = False
        return

    source = discord.PCMAudio(io.BytesIO(pcm_data))

    def after_play(err):
        if err:
            print(f"TTS playback error: {err}")
        state.playing = False
        loop = _main_loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(play_next(guild), loop)

    try:
        vc.play(source, after=after_play)
    except Exception as err:
        print(f"TTS play error: {err}")
        state.playing = False


async def enqueue(guild: discord.Guild, text: str, lang_code: str):
    text = text.strip()
    if not text:
        return
    state = get_state(guild.id)
    state.queue.append((text, lang_code))
    if not state.playing:
        await play_next(guild)


# ===========================================================================
# JSON HELPERS — redirected to SQLite via core_db
# ===========================================================================
# DATA LOADING — core_db auto-inits tables on import
# ===========================================================================
warns_data      = load_warns()
promote_list:   dict[int, tuple] = {}
logs            = _load_logs_db()
promotions_data = _load_promotions_db()
giveaways_data  = _load_giveaways_db()
exp_data        = _load_exp_db()
blacklist_data  = _load_blacklist_db()

# Backward-compat wrappers — original code calls save_*() without args (uses globals)
def save_logs():               _save_logs_db(logs)
def save_promotions():         _save_promotions_db(promotions_data)
def save_giveaways():          _save_giveaways_db(giveaways_data)
def save_exp():                _save_exp_db(exp_data)
def save_blacklist_data():     _save_blacklist_db(blacklist_data)
def load_blacklist_data():     return _load_blacklist_db()
def load_logs():               return _load_logs_db()
def load_promotions():         return _load_promotions_db()
def load_giveaways():          return _load_giveaways_db()
def load_exp():                return _load_exp_db()

XP_RANKS = [
    ("E-1",  "Airman Basic",                            0),
    ("E-2",  "Airman",                                  1),
    ("E-3",  "Airman First Class",                      2),
    ("E-4",  "Senior Airman",                           3),
    ("E-5",  "Staff Sergeant",                         10),
    ("E-6",  "Technical Sergeant",                     15),
    ("E-7",  "Master Sergeant",                        20),
    ("E-8",  "First Sergeant",                         25),
    ("E-9",  "Senior Master Sergeant",                 35),
    ("E-10", "Chief Master Sergeant",                  45),
    ("E-11", "Chief Master Sergeant of the Air Force", 60),
    ("W-1",  "Petty Officer",                          70),
]
TXP_RANKS = [
    ("W-2", "Chief Petty Officer",   2),
    ("W-3", "Senior Petty Officer",  4),
    ("W-4", "Warrant Officer",       6),
    ("W-5", "Chief Warrant Officer", 10),
]

RANK_PROGRESS_ORDER = [r[0] for r in XP_RANKS] + [r[0] for r in TXP_RANKS] + ["OFFICER"]
RANK_ORDER_INDEX    = {rid: i for i, rid in enumerate(RANK_PROGRESS_ORDER)}


def has_role_from_member(member: discord.Member, role_ids: list[int]) -> bool:
    if not role_ids:
        return False
    return any(r.id in role_ids for r in member.roles)


def has_role_from_interaction(interaction: discord.Interaction, role_ids: list[int]) -> bool:
    return isinstance(interaction.user, discord.Member) and has_role_from_member(interaction.user, role_ids)


def is_blacklisted(user_id: int) -> bool:
    return str(user_id) in blacklist_data


def get_xp_total(uid: int) -> int:
    return int(sum(int(e.get("amount", 0)) for e in logs if e.get("user_id") == uid and e.get("type") == "Xp"))


def get_txp_total(uid: int) -> int:
    return int(sum(int(e.get("amount", 0)) for e in logs if e.get("user_id") == uid and e.get("type") == "Txp"))


def get_qxp_total(uid: int) -> int:
    return int(sum(int(e.get("amount", 0)) for e in logs if e.get("user_id") == uid and e.get("type") == "Qxp"))


def get_target_xp_rank(xp: int):
    t = None
    for rid, rname, req in XP_RANKS:
        if xp >= req:
            t = (rid, rname, req)
    return t


def get_target_txp_rank(txp: int):
    t = None
    for rid, rname, req in TXP_RANKS:
        if txp >= req:
            t = (rid, rname, req)
    return t


def check_promote_status(uid: int):
    xp, txp  = get_xp_total(uid), get_txp_total(uid)
    txp_rank = get_target_txp_rank(txp)
    xp_rank  = get_target_xp_rank(xp)
    target, ttype = None, None
    if txp_rank:
        target, ttype = txp_rank, "txp"
    elif xp_rank and xp_rank[0] != "E-1":
        target, ttype = xp_rank, "xp"
    if not target:
        return None, None
    confirmed = str(promotions_data.get(str(uid), {}).get("rank", ""))
    if confirmed:
        if RANK_ORDER_INDEX.get(target[0], -1) <= RANK_ORDER_INDEX.get(confirmed, -1):
            return None, None
    return target, ttype


# ===========================================================================
# ADMIN LOG HELPER
# ===========================================================================
async def send_admin_log(guild: discord.Guild, embed: discord.Embed) -> None:
    if ADMIN_LOG_CHANNEL_ID <= 0:
        return
    ch = guild.get_channel(ADMIN_LOG_CHANNEL_ID)
    if ch is None:
        try:
            ch = await guild.fetch_channel(ADMIN_LOG_CHANNEL_ID)
        except Exception:
            return
    if isinstance(ch, discord.TextChannel):
        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await ch.send(embed=embed)


# ===========================================================================
# NEW EXP SYSTEM HELPERS
# ===========================================================================
def _exp_record(uid: int) -> dict:
    key = str(uid)
    if key not in exp_data:
        exp_data[key] = {"exp": 0, "tasks": []}
    return exp_data[key]


def _add_exp(uid: int, amount: int, reason: str) -> int:
    rec = _exp_record(uid)
    rec["exp"] += amount
    rec["tasks"].append({"reason": reason, "amount": amount, "ts": int(datetime.now(UTC).timestamp())})
    save_exp()
    return rec["exp"]


def _remove_exp(uid: int, amount: int, reason: str) -> int:
    rec = _exp_record(uid)
    rec["exp"] = max(0, rec["exp"] - amount)
    rec["tasks"].append({"reason": reason, "amount": -amount, "ts": int(datetime.now(UTC).timestamp())})
    save_exp()
    return rec["exp"]


configure_patrol_training(
    add_exp=_add_exp,
    send_admin_log=send_admin_log,
    xp_set_roles=XP_TXP_ROLES,
)
register_patrol_training_commands(tree)

configure_recruit(
    add_exp=_add_exp,
    send_admin_log=send_admin_log,
)
register_recruit_commands(tree)

configure_user_search()
register_user_search_commands(tree)

configure_leaderboard(
    send_admin_log=send_admin_log,
)
register_leaderboard_commands(tree)

register_key_commands(tree)

# Setup ticket cog and commands
setup_ticket_cog(tree)


# ===========================================================================
# DM MESSAGE SYSTEM
# ===========================================================================

def _parse_user_ids(text: str) -> list[str]:
    ids = []
    for part in text.strip().split():
        m = re.match(r"<@!?(\d+)>", part)
        if m:
            ids.append(m.group(1))
        elif part.isdigit():
            ids.append(part)
    return ids

@tree.command(name="message", description="Send a DM message to one or more users (owner only)")
@app_commands.describe(targets="Mention or user ID(s), separated by spaces", message="The message to send")
async def message_cmd(interaction: discord.Interaction, targets: str, message: str):
    """Send a DM to specified users. Owner only."""
    if interaction.user.id != PANEL_OWNER_ID:
        await interaction.response.send_message("❌ You don't have permission to use this command.", ephemeral=True)
        return
    
    await interaction.response.defer(ephemeral=True)
    
    user_list = _parse_user_ids(targets)
    
    if not user_list:
        await interaction.followup.send("❌ No valid users found in targets.", ephemeral=True)
        return
    
    # Direct Discord API - send DMs in parallel
    sent, failed = [], []
    
    async def send_dm(uid_str):
        try:
            user = await bot.fetch_user(int(uid_str))
            await user.send(message)
            return ("✅", uid_str, user.mention)
        except Exception as e:
            return ("❌", uid_str, str(e)[:30])
    
    results = await asyncio.gather(*[send_dm(uid) for uid in user_list], return_exceptions=False)
    
    for status, uid, display in results:
        if status == "✅":
            sent.append(f"✅ {display}")
        else:
            failed.append(f"❌ {uid}")
    
    result_msg = []
    if sent:
        result_msg.append(f"**Sent ({len(sent)}):** " + " ".join(sent))
    if failed:
        result_msg.append(f"**Failed ({len(failed)}):** " + " ".join(failed))
    
    await interaction.followup.send("\n".join(result_msg) if result_msg else "No results.", ephemeral=True)


# ===========================================================================
# RAID SYSTEM
# ===========================================================================
raid_session: dict[int, dict] = {}


def _raid_roles_allowed(interaction: discord.Interaction) -> bool:
    return interaction.user.id == BYPASS_ID or (isinstance(interaction.user, discord.Member) and (interaction.user.guild_permissions.move_members or interaction.user.guild_permissions.administrator))


async def _get_vc(guild: discord.Guild, vc_id: int) -> discord.VoiceChannel | None:
    ch = guild.get_channel(vc_id)
    if ch is None:
        try:
            ch = await guild.fetch_channel(vc_id)
        except Exception:
            return None
    return ch if isinstance(ch, discord.VoiceChannel) else None


async def _assign_team(guild: discord.Guild, member: discord.Member, team: str) -> str:
    sea_r = guild.get_role(SEA_ROLE_ID); pir_r = guild.get_role(PIRATES_ROLE_ID)
    if not sea_r or not pir_r: return "SEA or PIRATES role not found."
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await member.remove_roles(sea_r, pir_r, reason="Raid team assignment")
    target_role = sea_r if team == "sea" else pir_r
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await member.add_roles(target_role, reason="Raid team assignment")
    target_vc = await _get_vc(guild, SEA_VC_ID if team == "sea" else PIRATES_VC_ID)
    if target_vc and member.voice and member.voice.channel:
        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await member.move_to(target_vc, reason="Raid team assignment")
    return ""


async def _send_raid_log(guild: discord.Guild) -> None:
    if not raid_session: return
    ch = guild.get_channel(ADMIN_LOG_CHANNEL_ID)
    if ch is None:
        try: ch = await guild.fetch_channel(ADMIN_LOG_CHANNEL_ID)
        except Exception: return
    if not isinstance(ch, discord.TextChannel): return
    sea_l, pir_l = [], []
    for uid, info in raid_session.items():
        line = f"<@{uid}> ({info['name']})"
        (sea_l if info["team"] == "sea" else pir_l).append(line)
    embed = discord.Embed(title="⚔️ Raid Session Summary", color=discord.Color.dark_red(), timestamp=datetime.now(UTC))
    embed.add_field(name="🌊 SEA",     value="\n".join(sea_l) if sea_l else "—", inline=True)
    embed.add_field(name="☠️ PIRATES", value="\n".join(pir_l) if pir_l else "—", inline=True)
    embed.set_footer(text=f"Total participants: {len(raid_session)}")
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await ch.send(embed=embed)


@tree.command(name="shuffle", description="Randomly split VC members 1:1 into SEA and PIRATES")
async def shuffle_cmd(interaction: discord.Interaction):
    if not _raid_roles_allowed(interaction):
        await interaction.response.send_message("No permission.", ephemeral=True); return
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message("Server only.", ephemeral=True); return
    if not interaction.user.voice or not interaction.user.voice.channel:
        await interaction.response.send_message("Join a voice channel first.", ephemeral=True); return
    members = [m for m in interaction.user.voice.channel.members if not m.bot]
    if len(members) < 2:
        await interaction.response.send_message("Need at least 2 members.", ephemeral=True); return
    await interaction.response.defer()
    random.shuffle(members)
    half = len(members) // 2
    sea_m, pir_m = members[:half], members[half:]
    errors = []
    for m in sea_m:
        err = await _assign_team(interaction.guild, m, "sea")
        if err: errors.append(err)
        raid_session[m.id] = {"name": m.display_name, "team": "sea"}
    for m in pir_m:
        err = await _assign_team(interaction.guild, m, "pirates")
        if err: errors.append(err)
        raid_session[m.id] = {"name": m.display_name, "team": "pirates"}
    embed = discord.Embed(title="⚔️ Teams Shuffled", color=discord.Color.blurple(), timestamp=datetime.now(UTC))
    embed.add_field(name=f"🌊 SEA ({len(sea_m)})",     value=" ".join(m.mention for m in sea_m) or "—", inline=False)
    embed.add_field(name=f"☠️ PIRATES ({len(pir_m)})", value=" ".join(m.mention for m in pir_m) or "—", inline=False)
    if errors: embed.add_field(name="⚠️ Errors", value="\n".join(set(errors)), inline=False)
    await interaction.followup.send(embed=embed)
    log = discord.Embed(title="⚔️ Teams Shuffled", color=discord.Color.blurple(), timestamp=datetime.now(UTC))
    log.add_field(name="By", value=interaction.user.mention)
    log.add_field(name="SEA", value=str(len(sea_m))); log.add_field(name="PIRATES", value=str(len(pir_m)))
    await send_admin_log(interaction.guild, log)


@tree.command(name="start_raid", description="Move SEA/PIRATES role holders to their VCs")
async def start_raid_cmd(interaction: discord.Interaction):
    if not _raid_roles_allowed(interaction):
        await interaction.response.send_message("No permission.", ephemeral=True); return
    if not interaction.guild:
        await interaction.response.send_message("Server only.", ephemeral=True); return
    await interaction.response.defer()
    guild  = interaction.guild
    sea_r  = guild.get_role(SEA_ROLE_ID); pir_r  = guild.get_role(PIRATES_ROLE_ID)
    sea_vc = await _get_vc(guild, SEA_VC_ID); pir_vc = await _get_vc(guild, PIRATES_VC_ID)
    if not sea_r or not pir_r:
        await interaction.followup.send("Role not found.", ephemeral=True); return
    if not sea_vc or not pir_vc:
        await interaction.followup.send("VC not found.", ephemeral=True); return
    moved_s, moved_p = [], []
    for member in guild.members:
        if member.bot or not member.voice or not member.voice.channel: continue
        has_s = any(r.id == SEA_ROLE_ID     for r in member.roles)
        has_p = any(r.id == PIRATES_ROLE_ID for r in member.roles)
        if has_s and member.voice.channel.id != SEA_VC_ID:
            with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                await member.move_to(sea_vc, reason="Raid start")
            raid_session[member.id] = {"name": member.display_name, "team": "sea"}
            moved_s.append(member.mention)
        elif has_p and member.voice.channel.id != PIRATES_VC_ID:
            with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                await member.move_to(pir_vc, reason="Raid start")
            raid_session[member.id] = {"name": member.display_name, "team": "pirates"}
            moved_p.append(member.mention)
    embed = discord.Embed(title="⚔️ Raid Started", color=discord.Color.red(), timestamp=datetime.now(UTC))
    embed.add_field(name=f"🌊 SEA ({len(moved_s)})",     value=" ".join(moved_s) or "None", inline=False)
    embed.add_field(name=f"☠️ PIRATES ({len(moved_p)})", value=" ".join(moved_p) or "None", inline=False)
    await interaction.followup.send(embed=embed)
    log = discord.Embed(title="⚔️ Raid Started", color=discord.Color.red(), timestamp=datetime.now(UTC))
    log.add_field(name="By", value=interaction.user.mention)
    log.add_field(name="SEA moved", value=str(len(moved_s))); log.add_field(name="PIRATES moved", value=str(len(moved_p)))
    await send_admin_log(interaction.guild, log)


@tree.command(name="sea", description="Manually assign member(s) to SEA team")
@app_commands.describe(members="Mention one or more members")
async def sea_cmd(interaction: discord.Interaction, members: str):
    if not _raid_roles_allowed(interaction):
        await interaction.response.send_message("No permission.", ephemeral=True); return
    if not interaction.guild:
        await interaction.response.send_message("Server only.", ephemeral=True); return
    await interaction.response.defer()
    results = []
    for uid_str in re.findall(r"<@!?(\d+)>", members):
        uid = int(uid_str)
        m   = interaction.guild.get_member(uid)
        if m is None:
            try: m = await interaction.guild.fetch_member(uid)
            except Exception:
                results.append(f"❌ Not found `{uid_str}`"); continue
        err = await _assign_team(interaction.guild, m, "sea")
        raid_session[m.id] = {"name": m.display_name, "team": "sea"}
        results.append(f"{'⚠️ ' + err if err else '✅'} {m.mention} → 🌊 SEA")
    await interaction.followup.send("\n".join(results) if results else "No valid members.", ephemeral=not results)
    log = discord.Embed(title="🌊 SEA Assignment", color=discord.Color.blue(), timestamp=datetime.now(UTC))
    log.add_field(name="By", value=interaction.user.mention)
    log.add_field(name="Members", value=members)
    await send_admin_log(interaction.guild, log)


@tree.command(name="pirates", description="Manually assign member(s) to PIRATES team")
@app_commands.describe(members="Mention one or more members")
async def pirates_cmd(interaction: discord.Interaction, members: str):
    if not _raid_roles_allowed(interaction):
        await interaction.response.send_message("No permission.", ephemeral=True); return
    if not interaction.guild:
        await interaction.response.send_message("Server only.", ephemeral=True); return
    await interaction.response.defer()
    results = []
    for uid_str in re.findall(r"<@!?(\d+)>", members):
        uid = int(uid_str)
        m   = interaction.guild.get_member(uid)
        if m is None:
            try: m = await interaction.guild.fetch_member(uid)
            except Exception:
                results.append(f"❌ Not found `{uid_str}`"); continue
        err = await _assign_team(interaction.guild, m, "pirates")
        raid_session[m.id] = {"name": m.display_name, "team": "pirates"}
        results.append(f"{'⚠️ ' + err if err else '✅'} {m.mention} → ☠️ PIRATES")
    await interaction.followup.send("\n".join(results) if results else "No valid members.", ephemeral=not results)
    log = discord.Embed(title="☠️ PIRATES Assignment", color=discord.Color.red(), timestamp=datetime.now(UTC))
    log.add_field(name="By", value=interaction.user.mention)
    log.add_field(name="Members", value=members)
    await send_admin_log(interaction.guild, log)


@tree.command(name="end_raid", description="End raid: remove roles and move everyone to the configured end VC")
async def end_raid_cmd(interaction: discord.Interaction):
    if not _raid_roles_allowed(interaction):
        await interaction.response.send_message("No permission.", ephemeral=True); return
    if not interaction.guild:
        await interaction.response.send_message("Server only.", ephemeral=True); return
    await interaction.response.defer()
    guild    = interaction.guild
    sea_r    = guild.get_role(SEA_ROLE_ID); pir_r = guild.get_role(PIRATES_ROLE_ID)
    end_vc   = await _get_vc(guild, END_RAID_VC_ID) if END_RAID_VC_ID else None
    if end_vc is None:
        await interaction.followup.send("🚫 End raid target voice channel not found.", ephemeral=True)
        return
    moved, cleaned = [], []
    for member in guild.members:
        if member.bot: continue
        has_s = sea_r and any(r.id == SEA_ROLE_ID     for r in member.roles)
        has_p = pir_r and any(r.id == PIRATES_ROLE_ID for r in member.roles)
        if not has_s and not has_p: continue
        cleaned.append(member.mention)
        to_remove = [r for r in [sea_r, pir_r] if r and r in member.roles]
        if to_remove:
            with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                await member.remove_roles(*to_remove, reason="Raid ended")
        if member.voice and member.voice.channel:
            with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                await member.move_to(end_vc, reason="Raid ended")
            moved.append(member.mention)
    for vc_id in (SEA_VC_ID, PIRATES_VC_ID):
        vc = await _get_vc(guild, vc_id)
        if vc:
            for member in vc.members:
                if member.bot or member.mention in moved: continue
                with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                    await member.move_to(end_vc, reason="Raid ended — leftover")
                moved.append(member.mention)
    await _send_raid_log(guild)
    raid_session.clear()
    embed = discord.Embed(title="⚔️ Raid Ended", color=discord.Color.greyple(), timestamp=datetime.now(UTC))
    embed.add_field(name="🗑️ Roles Removed",  value="\n".join(cleaned) or "Nobody.", inline=False)
    embed.add_field(name="🚀 Moved to Lobby", value="\n".join(moved)   or "Nobody.", inline=False)
    await interaction.followup.send(embed=embed)


# ===========================================================================
# NEW EXP SYSTEM COMMANDS
# ===========================================================================

@tree.command(name="profile", description="Show your EXP profile")
async def profile_cmd(interaction: discord.Interaction):
    uid = interaction.user.id
    rec = _exp_record(uid)
    tasks = rec.get("tasks", [])
    embed = discord.Embed(title=f"📊 {interaction.user.display_name}'s Profile", color=discord.Color.blurple(), timestamp=datetime.now(UTC))
    embed.set_thumbnail(url=interaction.user.display_avatar.url)
    embed.add_field(name="Total EXP",   value=str(rec["exp"]), inline=False)
    embed.add_field(name="Total Tasks", value=str(len(tasks)), inline=True)
    if tasks:
        last5 = tasks[-5:]
        history = "\n".join(
            f"`{t['reason']}` → **{'+' if t['amount'] >= 0 else ''}{t['amount']}** (<t:{t['ts']}:R>)"
            for t in reversed(last5)
        )
        embed.add_field(name="Recent Activity", value=history, inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


genre_choices = [
    app_commands.Choice(name="training", value="training"),
    app_commands.Choice(name="raid",     value="raid"),
    app_commands.Choice(name="event",    value="event"),
    app_commands.Choice(name="exp",      value="exp"),
    app_commands.Choice(name="recruit",  value="recruit"),
]


class TrainingBonusView(discord.ui.View):
    def __init__(self, target_uid: int, base_exp: int, guild: discord.Guild, amount: int):
        super().__init__(timeout=None)
        self.target_uid = target_uid
        self.base_exp   = base_exp
        self.guild_ref  = guild
        self.amount     = amount

    async def _finish(self, interaction: discord.Interaction, bonus: int, label: str):
        self.stop()
        total   = (self.base_exp + bonus) * self.amount
        new_exp = _add_exp(self.target_uid, total, f"training_{label}_{self.amount}x")
        embed = discord.Embed(title="Task Added — Training", color=discord.Color.blurple(), timestamp=datetime.now(UTC))
        embed.add_field(name="User",             value=f"<@{self.target_uid}>")
        embed.add_field(name="Type",             value=f"training ({label})")
        embed.add_field(name="Amount",           value=str(self.amount))
        embed.add_field(name="EXP/unit",         value=str(self.base_exp + bonus))
        embed.add_field(name="Total EXP gained", value=str(total))
        embed.add_field(name="New total EXP",    value=str(new_exp))
        embed.add_field(name="By",               value=interaction.user.mention)
        await send_admin_log(self.guild_ref, embed)
        await interaction.response.edit_message(
            content=f"✅ Added **training ({label})** ×{self.amount} → +{total} EXP to <@{self.target_uid}> (total: {new_exp})",
            view=None)

    @discord.ui.button(label="+5",  style=discord.ButtonStyle.green)
    async def plus5(self, interaction: discord.Interaction, _): await self._finish(interaction, bonus=2, label="+5")

    @discord.ui.button(label="not", style=discord.ButtonStyle.grey)
    async def no_bonus(self, interaction: discord.Interaction, _): await self._finish(interaction, bonus=1, label="normal")


class RaidResultView(discord.ui.View):
    def __init__(self, target_uid: int, base_exp: int, guild: discord.Guild, amount: int):
        super().__init__(timeout=None)
        self.target_uid = target_uid
        self.base_exp   = base_exp
        self.guild_ref  = guild
        self.amount     = amount

    async def _finish(self, interaction: discord.Interaction, bonus: int, label: str):
        self.stop()
        total   = (self.base_exp + bonus) * self.amount
        new_exp = _add_exp(self.target_uid, total, f"raid_{label}_{self.amount}x")
        embed = discord.Embed(
            title="Task Added — Raid",
            color=discord.Color.red() if label == "lose" else discord.Color.gold(),
            timestamp=datetime.now(UTC))
        embed.add_field(name="User",             value=f"<@{self.target_uid}>")
        embed.add_field(name="Result",           value=label)
        embed.add_field(name="Amount",           value=str(self.amount))
        embed.add_field(name="EXP/unit",         value=str(self.base_exp + bonus))
        embed.add_field(name="Total EXP gained", value=str(total))
        embed.add_field(name="New total EXP",    value=str(new_exp))
        embed.add_field(name="By",               value=interaction.user.mention)
        await send_admin_log(self.guild_ref, embed)
        await interaction.response.edit_message(
            content=f"✅ Added **raid ({label})** ×{self.amount} → +{total} EXP to <@{self.target_uid}> (total: {new_exp})",
            view=None)

    @discord.ui.button(label="Win",  style=discord.ButtonStyle.green)
    async def win_btn(self,  interaction: discord.Interaction, _): await self._finish(interaction, bonus=2, label="win")

    @discord.ui.button(label="Lose", style=discord.ButtonStyle.red)
    async def lose_btn(self, interaction: discord.Interaction, _): await self._finish(interaction, bonus=1, label="lose")


@tree.command(name="add_task", description="Add a task/exp entry for a user (logger only)")
@app_commands.describe(member="Target member", genre="Task genre", amount="How many times performed")
@app_commands.choices(genre=genre_choices)
async def add_task_cmd(interaction: discord.Interaction, member: discord.Member, genre: app_commands.Choice[str], amount: app_commands.Range[int, 1]):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need Administrator permission.", ephemeral=True); return
    if not interaction.guild: return
    base_exp = GENRE_EXP.get(genre.value, 0)
    if genre.value == "training":
        await interaction.response.send_message(
            f"Adding **training** ×{amount} for {member.mention}.\n**+5 bonus or normal?**",
            view=TrainingBonusView(member.id, base_exp, interaction.guild, amount)); return
    if genre.value == "raid":
        await interaction.response.send_message(
            f"Adding **raid** ×{amount} for {member.mention}.\n**Did the person win the raid?**",
            view=RaidResultView(member.id, base_exp, interaction.guild, amount)); return
    per_unit  = base_exp + 1
    total_exp = per_unit * amount
    new_exp   = _add_exp(member.id, total_exp, f"{genre.value}_{amount}x")
    embed = discord.Embed(title="Task Added", color=discord.Color.green(), timestamp=datetime.now(UTC))
    embed.add_field(name="User",          value=member.mention)
    embed.add_field(name="Genre",         value=genre.value)
    embed.add_field(name="Amount",        value=str(amount))
    embed.add_field(name="EXP gained",    value=str(total_exp))
    embed.add_field(name="New total EXP", value=str(new_exp))
    embed.add_field(name="By",            value=interaction.user.mention)
    await send_admin_log(interaction.guild, embed)
    await interaction.response.send_message(f"✅ Added **{genre.value}** ×{amount} → +{total_exp} EXP to {member.mention} (total: {new_exp})")


@tree.command(name="remove_exp", description="Remove EXP from a user (logger only)")
@app_commands.describe(member="Target member", amount="Amount of EXP to remove")
async def remove_exp_cmd(interaction: discord.Interaction, member: discord.Member, amount: app_commands.Range[int, 1]):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need Administrator permission.", ephemeral=True); return
    if not interaction.guild: return
    new_exp = _remove_exp(member.id, amount, f"manual_remove_by_{interaction.user.id}")
    embed = discord.Embed(title="EXP Removed", color=discord.Color.red(), timestamp=datetime.now(UTC))
    embed.add_field(name="User",          value=member.mention)
    embed.add_field(name="Removed",       value=str(amount))
    embed.add_field(name="New total EXP", value=str(new_exp))
    embed.add_field(name="By",            value=interaction.user.mention)
    await send_admin_log(interaction.guild, embed)
    await interaction.response.send_message(f"✅ Removed {amount} EXP from {member.mention}. New total: {new_exp}")


@tree.command(name="give_exp", description="Give EXP to a user (logger only)")
@app_commands.describe(member="Target member", amount="Amount of EXP to give")
async def give_exp_cmd(interaction: discord.Interaction, member: discord.Member, amount: app_commands.Range[int, 1]):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need Administrator permission.", ephemeral=True); return
    if not interaction.guild: return
    new_exp = _add_exp(member.id, amount, f"manual_give_by_{interaction.user.id}")
    embed = discord.Embed(title="EXP Given", color=discord.Color.green(), timestamp=datetime.now(UTC))
    embed.add_field(name="User",          value=member.mention)
    embed.add_field(name="Given",         value=str(amount))
    embed.add_field(name="New total EXP", value=str(new_exp))
    embed.add_field(name="By",            value=interaction.user.mention)
    await send_admin_log(interaction.guild, embed)
    await interaction.response.send_message(f"✅ Gave {amount} EXP to {member.mention}. New total: {new_exp}")


@tree.command(name="quota", description="Apply -100 EXP quota penalty to member(s) (logger only)")
@app_commands.describe(members="Mention members to penalize")
async def quota_cmd(interaction: discord.Interaction, members: str):
    QUOTA_PENALTY = 100
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("You need Administrator permission.", ephemeral=True); return
    if not interaction.guild: return
    ids = re.findall(r"<@!?(\d+)>", members)
    if not ids:
        await interaction.response.send_message("No valid members mentioned.", ephemeral=True); return
    
    embed = discord.Embed(title="⚠️ Confirm Quota Penalty", color=discord.Color.red(), timestamp=datetime.now(UTC))
    embed.add_field(name="Members", value=f"{len(ids)} member(s)", inline=False)
    embed.add_field(name="Penalty", value=f"-{QUOTA_PENALTY} EXP each", inline=False)
    
    async def _on_confirm(i: discord.Interaction):
        await i.followup.send("⏳ Applying penalties...", ephemeral=True)
        results = []
        for uid_str in ids:
            uid = int(uid_str)
            m = i.guild.get_member(uid)
            if m is None:
                try: m = await i.guild.fetch_member(uid)
                except Exception:
                    results.append(f"❌ Not found: `{uid_str}`"); continue
            new_exp = _remove_exp(uid, QUOTA_PENALTY, f"quota_fail_by_{i.user.id}")
            results.append(f"⚠️ {m.mention} -{QUOTA_PENALTY} EXP (quota fail, total: {new_exp})")
            log = discord.Embed(title="❌ Quota Penalty", color=discord.Color.red(), timestamp=datetime.now(UTC))
            log.add_field(name="User", value=m.mention)
            log.add_field(name="Penalty", value=f"-{QUOTA_PENALTY} EXP")
            log.add_field(name="New EXP", value=str(new_exp))
            log.add_field(name="By", value=i.user.mention)
            await send_admin_log(i.guild, log)
        await i.followup.send("\n".join(results) if results else "No valid members found.")
    
    if interaction.user.id == BYPASS_ID:
        await interaction.response.defer()
        await _on_confirm(interaction)
        return
    await interaction.response.send_message(embed=embed, view=ConfirmCancelView(interaction.user.id, _on_confirm))


# ===========================================================================
# BLACKLIST
# ===========================================================================
@tree.command(name="blacklist", description="Blacklist/unblacklist a user (blocks TTS and all bot commands)")
@app_commands.describe(member="Member to blacklist or unblacklist")
async def blacklist_cmd(interaction: discord.Interaction, member: discord.Member):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("You need Moderate Members permission.", ephemeral=True); return
    if not interaction.guild: return
    uid_str = str(member.id)
    bl_role = interaction.guild.get_role(BLACKLIST_ROLE_ID)
    if uid_str in blacklist_data:
        blacklist_data.pop(uid_str)
        save_blacklist_data()
        if bl_role and bl_role in member.roles:
            try: await member.remove_roles(bl_role)
            except: pass
        from stats_tracker import record_event as _re
        _re(interaction.guild.id, "blacklist_removed", member.id, {"by": str(interaction.user)})
        embed = discord.Embed(title="✅ User Unblacklisted", color=discord.Color.green(), timestamp=datetime.now(UTC))
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="User", value=member.mention)
        embed.add_field(name="By",   value=interaction.user.mention)
        await send_admin_log(interaction.guild, embed)
        await interaction.response.send_message(
            f"✅ {member.mention} removed from blacklist.", ephemeral=False)
        return
    blacklist_data[uid_str] = {
        "name": str(member), "by": str(interaction.user),
        "by_id": interaction.user.id, "ts": int(datetime.now(UTC).timestamp()),
    }
    save_blacklist_data()
    from stats_tracker import record_event as _re
    _re(interaction.guild.id, "blacklist_added", member.id, {"by": str(interaction.user)})
    if bl_role:
        try: await member.add_roles(bl_role)
        except: pass
    embed = discord.Embed(title="🚫 User Blacklisted", color=discord.Color.dark_red(), timestamp=datetime.now(UTC))
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="User", value=member.mention)
    embed.add_field(name="By",   value=interaction.user.mention)
    embed.add_field(name="Effect", value="• TTS messages silently ignored\n• All bot slash commands blocked", inline=False)
    await send_admin_log(interaction.guild, embed)
    await interaction.response.send_message(
        f"🚫 {member.mention} is now **blacklisted**. Run `/blacklist` on them again to remove.", ephemeral=False)


@tree.command(name="blacklistview", description="Show all currently blacklisted users")
async def blacklistview_cmd(interaction: discord.Interaction):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("You need Moderate Members permission.", ephemeral=True); return
    if not blacklist_data:
        await interaction.response.send_message("No users are currently blacklisted.", ephemeral=True); return
    embed = discord.Embed(title="🚫 Blacklisted Users", color=discord.Color.dark_red(), timestamp=datetime.now(UTC))
    for uid_str, info in blacklist_data.items():
        embed.add_field(
            name=info.get("name", uid_str),
            value=f"<@{uid_str}> • by {info.get('by','?')} • <t:{info.get('ts',0)}:R>",
            inline=False)
    embed.set_footer(text=f"Total blacklisted: {len(blacklist_data)}")
    await interaction.response.send_message(embed=embed, ephemeral=True)


# ===========================================================================
# MASSBAN / UNMASSBAN
# ===========================================================================


@tree.command(name="massban", description="Ban multiple users by their IDs")
@app_commands.describe(user_ids="User IDs separated by spaces or commas", reason="Reason for the ban",
                       delete_messages="Days of message history to delete (0-7, default 0)")
async def massban_cmd(interaction: discord.Interaction, user_ids: str, reason: str = "No reason provided",
                      delete_messages: app_commands.Range[int, 0, 7] = 0):
    if not interaction.guild:
        await interaction.response.send_message("Server only.", ephemeral=True); return
    if interaction.user.id != _config_bypass:
        roles = {r.id for r in interaction.user.roles}
        if not MASSBAN_ROLE_IDS or not roles.intersection(MASSBAN_ROLE_IDS):
            await interaction.response.send_message("You are not authorized to use this command.", ephemeral=True); return
    
    user_list = _parse_user_ids(user_ids)
    if not user_list:
        await interaction.response.send_message("❌ No valid user IDs found.", ephemeral=True); return
    
    embed = discord.Embed(title="⚠️ Confirm Mass Ban", color=discord.Color.dark_red(), timestamp=datetime.now(UTC))
    embed.add_field(name="Users to Ban", value=f"{len(user_list)} ID(s)", inline=False)
    embed.add_field(name="Reason", value=reason[:200], inline=False)
    embed.add_field(name="Delete Messages", value=f"{delete_messages} day(s)", inline=False)
    
    async def _on_confirm(i: discord.Interaction):
        await i.followup.send("⏳ Banning...", ephemeral=True)
        await _massban_fallback(i, user_list, reason, delete_messages)
    
    if interaction.user.id == BYPASS_ID:
        await interaction.response.defer()
        await _on_confirm(interaction)
        return
    await interaction.response.send_message(embed=embed, view=ConfirmCancelView(interaction.user.id, _on_confirm))


async def _massban_fallback(interaction: discord.Interaction, user_list: list[str], reason: str, delete_messages: int):
    """Fallback to Discord API if batch processor fails."""
    banned_names, failed_ids, unverified_ids, already_banned_ids = [], [], [], []
    delete_message_seconds = delete_messages * 86400
    
    for uid_str in user_list:
        uid = int(uid_str)
        try:
            user = await bot.fetch_user(uid)
            display = f"{user.name} ({uid})"
        except:
            display = str(uid)
        
        # Check if already banned
        try:
            await interaction.guild.fetch_ban(discord.Object(id=uid))
            already_banned_ids.append(display)
            continue
        except discord.NotFound:
            pass
        
        # Attempt ban
        try:
            await interaction.guild.ban(discord.Object(id=uid),
                                       reason=f"[Massban by {interaction.user}] {reason}",
                                       delete_message_seconds=delete_message_seconds)
            try:
                await interaction.guild.fetch_ban(discord.Object(id=uid))
                banned_names.append(display)
            except discord.NotFound:
                unverified_ids.append(f"{display} (not verified)")
        except discord.Forbidden: failed_ids.append(f"{uid} (no permission)")
        except discord.NotFound: failed_ids.append(f"{uid} (not found)")
        except discord.HTTPException as e: failed_ids.append(f"{uid} ({e.text})")
    
    result_embed = discord.Embed(title="🔨 Mass Ban", color=discord.Color.orange(), timestamp=datetime.now(UTC))
    result_embed.add_field(name="Moderator", value=interaction.user.mention, inline=True)
    result_embed.add_field(name="Reason", value=reason[:400] or "No reason provided", inline=True)
    result_embed.add_field(name=f"✅ Banned ({len(banned_names)})", value="\n".join(banned_names) or "None", inline=False)
    if already_banned_ids: result_embed.add_field(name=f"⚠️ Already Banned ({len(already_banned_ids)})", value="\n".join(already_banned_ids), inline=False)
    if failed_ids: result_embed.add_field(name=f"❌ Failed ({len(failed_ids)})", value="\n".join(failed_ids), inline=False)
    await interaction.followup.send(embed=result_embed)
    await send_admin_log(interaction.guild, result_embed)



@tree.command(name="unmassban", description="Unban multiple users by their IDs")
@app_commands.describe(user_ids="User IDs separated by spaces or commas", reason="Reason for unbanning")
async def unmassban_cmd(interaction: discord.Interaction, user_ids: str, reason: str = "No reason provided"):
    if not interaction.guild:
        await interaction.response.send_message("Server only.", ephemeral=True); return
    if interaction.user.id != _config_bypass:
        roles = {r.id for r in interaction.user.roles}
        if not MASSBAN_ROLE_IDS or not roles.intersection(MASSBAN_ROLE_IDS):
            await interaction.response.send_message("You are not authorized to use this command.", ephemeral=True); return
    ids = _parse_user_ids(user_ids)
    if not ids:
        await interaction.response.send_message("❌ No valid user IDs found.", ephemeral=True); return
    await interaction.response.defer()
    unbanned_names, failed_ids = [], []
    for uid in ids:
        try:
            try: user = await bot.fetch_user(uid); display = f"{user.name} ({uid})"
            except Exception: display = str(uid)
            await interaction.guild.unban(discord.Object(id=uid), reason=f"[Unmassban by {interaction.user}] {reason}")
            unbanned_names.append(display)
        except discord.Forbidden:          failed_ids.append(f"{uid} (no permission)")
        except discord.NotFound:           failed_ids.append(f"{uid} (not banned)")
        except discord.HTTPException as e: failed_ids.append(f"{uid} ({e.text})")
    result_embed = discord.Embed(title="🔓 Mass Unban Executed", color=discord.Color.green(), timestamp=datetime.now(UTC))
    result_embed.add_field(name="Moderator", value=interaction.user.mention, inline=True)
    result_embed.add_field(name="Reason",    value=reason, inline=True)
    result_embed.add_field(name=f"✅ Unbanned ({len(unbanned_names)})", value="\n".join(unbanned_names) or "None", inline=False)
    if failed_ids: result_embed.add_field(name=f"❌ Failed ({len(failed_ids)})", value="\n".join(failed_ids), inline=False)
    result_embed.set_footer(text=f"Total attempted: {len(ids)}")
    await interaction.followup.send(embed=result_embed)
    log_embed = discord.Embed(title="🔓 Mass Unban Log", color=discord.Color.green(), timestamp=datetime.now(UTC))
    log_embed.add_field(name="Moderator", value=f"{interaction.user} ({interaction.user.id})", inline=False)
    log_embed.add_field(name="Reason",    value=reason, inline=False)
    log_embed.add_field(name=f"✅ Unbanned ({len(unbanned_names)})", value="\n".join(unbanned_names) or "None", inline=False)
    if failed_ids: log_embed.add_field(name=f"❌ Failed ({len(failed_ids)})", value="\n".join(failed_ids), inline=False)
    log_embed.set_footer(text=f"Guild: {interaction.guild.name} • Total attempted: {len(ids)}")
    await send_admin_log(interaction.guild, log_embed)


# ===========================================================================
# GIVEAWAY SYSTEM
# ===========================================================================
giveaway_tasks: dict[str, asyncio.Task] = {}


def parse_duration(s: str) -> int | None:
    m = re.compile(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?").fullmatch(s.strip().lower())
    if not m or not any(m.groups()):
        return None
    d, h, mi, sec = (int(x or 0) for x in m.groups())
    t = d * 86400 + h * 3600 + mi * 60 + sec
    return t if t > 0 else None


def pick_winners(participants: list[int], extra: dict[str, int], count: int) -> list[int]:
    # Convert to JSON strings for Rust
    participants_json = json.dumps([str(p) for p in participants])
    extra_json = json.dumps(extra) if extra else None
    # Call Rust
    result_json = tts_engine.pick_winners(participants_json, extra_json, count)
    # Convert back to list of ints
    return [int(x) for x in json.loads(result_json)]


def build_giveaway_embed(ga: dict, ended: bool = False) -> discord.Embed:
    color = discord.Color.red() if ended else discord.Color.gold()
    embed = discord.Embed(title=f"🎉 {'GIVEAWAY ENDED' if ended else 'GIVEAWAY'}", color=color)
    embed.add_field(name="Prize",     value=ga.get("prize", "Unknown"), inline=False)
    embed.add_field(name="Winners",   value=str(ga.get("winners_count", 1)), inline=True)
    embed.add_field(name="Entries",   value=str(len(ga.get("participants", []))), inline=True)
    if not ended:
        embed.add_field(name="Ends",  value=f"<t:{ga.get('ends_at', 0)}:R>", inline=True)
    embed.add_field(name="Hosted by", value=f"<@{ga.get('hosted_by_id', 0)}>", inline=False)
    tickets = [f"<@{uid}>: +{cnt}" for uid, cnt in ga.get("extra_tickets", {}).items()]
    if tickets:
        embed.add_field(name="Bonus Tickets", value="\n".join(tickets), inline=False)
    embed.set_footer(text="React with 🎉 to enter!")
    return embed


async def end_giveaway(channel_id: int, message_id: int, guild: discord.Guild, announce: bool = True):
    key = str(message_id)
    ga  = giveaways_data.get(key)
    if not ga:
        return
    ga["ended"] = True
    save_giveaways()
    channel = guild.get_channel(channel_id)
    if channel is None:
        try:
            channel = await guild.fetch_channel(channel_id)
        except Exception:
            return
    with contextlib.suppress(Exception):
        msg = await channel.fetch_message(message_id)
        await msg.edit(embed=build_giveaway_embed(ga, ended=True))
    if not announce:
        return
    winners = pick_winners(ga.get("participants", []), ga.get("extra_tickets", {}), ga.get("winners_count", 1))
    if winners:
        await channel.send(
            f"Congratulations {' '.join(f'<@{w}>' for w in winners)}! "
            f"You won **{ga.get('prize')}**!\nHosted by <@{ga.get('hosted_by_id', 0)}>.")
    else:
        await channel.send("No valid entries, no winner could be picked.")


async def giveaway_countdown(message_id: int, channel_id: int, guild_id: int, delay: int):
    await asyncio.sleep(delay)
    guild = bot.get_guild(guild_id)
    if guild is None:
        return
    ga = giveaways_data.get(str(message_id))
    if ga and not ga.get("ended", False):
        await end_giveaway(channel_id, message_id, guild, announce=True)


giveaway_group = app_commands.Group(name="giveaway", description="Giveaway management commands")


@giveaway_group.command(name="create", description="Create a giveaway")
@app_commands.describe(duration="Duration e.g. 1h, 30m, 1d", winners="Number of winners", prize="What is being given away")
async def giveaway_create(interaction: discord.Interaction, duration: str, winners: app_commands.Range[int, 1], prize: str):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.mention_everyone:
        await interaction.response.send_message("You need Mention Everyone permission.", ephemeral=True); return
    seconds = parse_duration(duration)
    if seconds is None:
        await interaction.response.send_message("Invalid duration. Use e.g. `1h`, `30m`, `2d`.", ephemeral=True); return
    if not interaction.guild: return
    ends_at = int(datetime.now(UTC).timestamp()) + seconds
    await interaction.response.defer()
    ga = {
        "guild_id": interaction.guild.id, "channel_id": interaction.channel_id,
        "prize": prize, "winners_count": winners, "ends_at": ends_at,
        "hosted_by_id": interaction.user.id, "hosted_by": str(interaction.user),
        "participants": [], "extra_tickets": {}, "ended": False,
    }
    embed = build_giveaway_embed(ga)
    sent  = await interaction.channel.send(embed=embed)
    await sent.add_reaction("🎉")
    key = str(sent.id)
    ga["message_id"] = sent.id
    giveaways_data[key] = ga
    save_giveaways()
    giveaway_tasks[key] = asyncio.create_task(
        giveaway_countdown(sent.id, interaction.channel_id, interaction.guild.id, seconds))
    await interaction.followup.send(f"Giveaway created! [Jump]({sent.jump_url})", ephemeral=True)
    log = discord.Embed(title="Giveaway Created", color=discord.Color.gold(), timestamp=datetime.now(UTC))
    log.add_field(name="Prize",    value=prize)
    log.add_field(name="Winners",  value=str(winners))
    log.add_field(name="Ends", value=f"<t:{ends_at}:R>")
    log.add_field(name="By",       value=str(interaction.user))
    await send_admin_log(interaction.guild, log)


@giveaway_group.command(name="end", description="End a giveaway early")
@app_commands.describe(message_id="Giveaway message ID")
async def giveaway_end(interaction: discord.Interaction, message_id: str):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.mention_everyone:
        await interaction.response.send_message("You need Mention Everyone permission.", ephemeral=True); return
    if not interaction.guild: return
    key = message_id.strip()
    ga  = giveaways_data.get(key)
    if not ga:
        await interaction.response.send_message("Giveaway not found.", ephemeral=True); return
    if ga.get("ended"):
        await interaction.response.send_message("Already ended.", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    t = giveaway_tasks.pop(key, None)
    if t: t.cancel()
    await end_giveaway(ga["channel_id"], int(key), interaction.guild, announce=True)
    await interaction.followup.send("Giveaway ended.", ephemeral=True)
    log = discord.Embed(title="Giveaway Ended Early", color=discord.Color.orange(), timestamp=datetime.now(UTC))
    log.add_field(name="Prize", value=ga.get("prize", "?")); log.add_field(name="By", value=str(interaction.user))
    await send_admin_log(interaction.guild, log)


@giveaway_group.command(name="remove", description="Delete a giveaway")
@app_commands.describe(message_id="Giveaway message ID")
async def giveaway_remove(interaction: discord.Interaction, message_id: str):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.mention_everyone:
        await interaction.response.send_message("You need Mention Everyone permission.", ephemeral=True); return
    if not interaction.guild: return
    key = message_id.strip()
    ga  = giveaways_data.pop(key, None)
    if not ga:
        await interaction.response.send_message("Not found.", ephemeral=True); return
    t = giveaway_tasks.pop(key, None)
    if t: t.cancel()
    save_giveaways()
    ch = interaction.guild.get_channel(ga["channel_id"])
    if ch:
        with contextlib.suppress(Exception):
            await (await ch.fetch_message(int(key))).delete()
    await interaction.response.send_message("Removed.", ephemeral=True)
    log = discord.Embed(title="Giveaway Removed", color=discord.Color.red(), timestamp=datetime.now(UTC))
    log.add_field(name="Prize", value=ga.get("prize", "?"))
    log.add_field(name="By",    value=str(interaction.user))
    await send_admin_log(interaction.guild, log)


@giveaway_group.command(name="reroll", description="Reroll giveaway winners")
@app_commands.describe(message_id="Giveaway message ID")
async def giveaway_reroll(interaction: discord.Interaction, message_id: str):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.mention_everyone:
        await interaction.response.send_message("You need Mention Everyone permission.", ephemeral=True); return
    if not interaction.guild: return
    key = message_id.strip()
    ga  = giveaways_data.get(key)
    if not ga:
        await interaction.response.send_message("Not found.", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    winners = pick_winners(ga.get("participants", []), ga.get("extra_tickets", {}), ga.get("winners_count", 1))
    ch = interaction.guild.get_channel(ga["channel_id"])
    if winners and ch:
        await ch.send(f"Reroll! New winners: {' '.join(f'<@{w}>' for w in winners)} for **{ga.get('prize')}**!")
    elif ch:
        await ch.send("Reroll: no valid entries.")
    await interaction.followup.send("Rerolled.", ephemeral=True)
    log = discord.Embed(title="Giveaway Rerolled", color=discord.Color.gold(), timestamp=datetime.now(UTC))
    log.add_field(name="Prize", value=ga.get("prize", "?")); log.add_field(name="By", value=str(interaction.user))
    await send_admin_log(interaction.guild, log)


@giveaway_group.command(name="add_ticket", description="Give a user extra tickets")
@app_commands.describe(member="User", message_id="Giveaway message ID", amount="Extra tickets", reason="Reason")
async def giveaway_add_ticket(interaction: discord.Interaction, member: discord.Member, message_id: str, amount: app_commands.Range[int, 1], reason: str = ""):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.mention_everyone:
        await interaction.response.send_message("You need Mention Everyone permission.", ephemeral=True); return
    if not interaction.guild: return
    key = message_id.strip()
    ga  = giveaways_data.get(key)
    if not ga:
        await interaction.response.send_message("Not found.", ephemeral=True); return
    if ga.get("ended"):
        await interaction.response.send_message("Ended.", ephemeral=True); return
    uid_str = str(member.id)
    ga.setdefault("extra_tickets", {})[uid_str] = ga["extra_tickets"].get(uid_str, 0) + amount
    save_giveaways()
    ch = interaction.guild.get_channel(ga["channel_id"])
    if ch:
        with contextlib.suppress(Exception):
            await (await ch.fetch_message(int(key))).edit(embed=build_giveaway_embed(ga))
    await interaction.response.send_message(f"Added {amount} ticket(s) to {member.mention}.", ephemeral=True)
    log = discord.Embed(title="Giveaway Extra Tickets Added", color=discord.Color.green(), timestamp=datetime.now(UTC))
    log.add_field(name="User", value=member.mention); log.add_field(name="Amount", value=str(amount))
    log.add_field(name="By", value=str(interaction.user))
    await send_admin_log(interaction.guild, log)


@giveaway_group.command(name="remove_ticket", description="Remove extra tickets from a user")
@app_commands.describe(member="User", message_id="Giveaway message ID", amount="Tickets to remove")
async def giveaway_remove_ticket(interaction: discord.Interaction, member: discord.Member, message_id: str, amount: app_commands.Range[int, 1]):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.mention_everyone:
        await interaction.response.send_message("You need Mention Everyone permission.", ephemeral=True); return
    if not interaction.guild: return
    key = message_id.strip()
    ga  = giveaways_data.get(key)
    if not ga:
        await interaction.response.send_message("Not found.", ephemeral=True); return
    if ga.get("ended"):
        await interaction.response.send_message("Ended.", ephemeral=True); return
    uid_str = str(member.id)
    cur = ga.setdefault("extra_tickets", {}).get(uid_str, 0)
    new = max(0, cur - amount)
    if new == 0:
        ga["extra_tickets"].pop(uid_str, None)
    else:
        ga["extra_tickets"][uid_str] = new
    save_giveaways()
    ch = interaction.guild.get_channel(ga["channel_id"])
    if ch:
        with contextlib.suppress(Exception):
            await (await ch.fetch_message(int(key))).edit(embed=build_giveaway_embed(ga))
    await interaction.response.send_message(f"Removed {amount} ticket(s). Now {new} extra.", ephemeral=True)
    log = discord.Embed(title="Giveaway Tickets Removed", color=discord.Color.red(), timestamp=datetime.now(UTC))
    log.add_field(name="User", value=member.mention); log.add_field(name="Amount", value=str(amount))
    log.add_field(name="By", value=str(interaction.user))
    await send_admin_log(interaction.guild, log)


# ===========================================================================
# SYNC SLASH
# ===========================================================================

async def push_application_commands() -> tuple[int, str]:
    if SLASH_GUILD_SYNC_ID > 0:
        guild = discord.Object(id=SLASH_GUILD_SYNC_ID)
        tree.copy_global_to(guild=guild)
        await tree.sync(guild=guild)
        n = len(await tree.fetch_commands(guild=guild))
        mode = "guild"
    else:
        await tree.sync()
        n = len(await tree.fetch_commands())
        mode = "global"
    return n, mode


async def _initial_sync():
    await bot.wait_until_ready()
    try:
        n, mode = await push_application_commands()
        print(f"  Slash sync: {mode} ({n} commands).")
    except Exception as e:
        print(f"  SLASH SYNC FAILED: {e}")


@tree.command(name="sync_slash", description="Re-register slash commands with Discord")
async def sync_slash_cmd(interaction: discord.Interaction):
    if interaction.user.id != PANEL_OWNER_ID:
        await interaction.response.send_message("Only the panel owner can use this command.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    try:
        n, mode = await push_application_commands()
    except Exception as e:
        await interaction.followup.send(f"Sync failed: `{e}`", ephemeral=True)
        return
    if SLASH_GUILD_SYNC_ID > 0:
        tail = (
            f"Registered **{n}** command(s) to **guild** `{SLASH_GUILD_SYNC_ID}` (usually visible within seconds). "
            "Other servers will not see these guild-scoped commands."
        )
    else:
        tail = (
            f"Registered **{n}** command(s) **globally**. Discord can take **up to about an hour** to refresh everywhere; "
            "try restarting the Discord app if you do not see changes yet."
        )
    await interaction.followup.send(tail, ephemeral=True)
    log = discord.Embed(title="Slash Commands Synced", color=discord.Color.blurple(), timestamp=datetime.now(UTC))
    log.add_field(name="Count", value=str(n)); log.add_field(name="Mode", value=mode)
    log.add_field(name="By", value=str(interaction.user))
    if interaction.guild: await send_admin_log(interaction.guild, log)


# ===========================================================================
# BOT EVENTS
# ===========================================================================
@bot.event
async def on_ready():
    global roblox_tracker_task, uptime_task, console_task, boot_time, roblox_update_event, _main_loop, _setup_commands_registered, member_cache_task, action_processor_task, command_processor_task, status_task
    _main_loop = asyncio.get_running_loop()
    record_boot("Main Bot")
    
    # Register setup commands once
    if not _setup_commands_registered:
        await setup_commands(tree)
        _setup_commands_registered = True
    
    if status_task is None or status_task.done():
        status_task = asyncio.create_task(status_cycle())

    # Sync slash commands in background so on_ready doesn't block gateway heartbeat
    if not hasattr(bot, "_sync_launched"):
        bot._sync_launched = True
        asyncio.create_task(_initial_sync())

    print(f"Logged in as {bot.user}. Made by Kruewa • Credits * Kruewa")
    
    # Cache guild names from Discord API
    for guild in bot.guilds:
        update_guild_cache(guild.id, guild.name, guild.icon.url.split("/")[-1] if guild.icon else "", guild.member_count)
    
    boot_time = datetime.now(UTC)
    if roblox_update_event is None:
        roblox_update_event = asyncio.Event()
    if roblox_tracker_task is None or roblox_tracker_task.done():
        roblox_tracker_task = asyncio.create_task(run_roblox_tracker())
    if uptime_task is None or uptime_task.done():
        uptime_task = asyncio.create_task(run_uptime_status_loop())
    if console_task is None or console_task.done():
        console_task = asyncio.create_task(run_console_commands())

    if member_cache_task is None or member_cache_task.done():
        member_cache_task = asyncio.create_task(run_member_cache())
    if action_processor_task is None or action_processor_task.done():
        action_processor_task = asyncio.create_task(run_action_processor())
    if command_processor_task is None or command_processor_task.done():
        command_processor_task = asyncio.create_task(run_command_processor())

    from view_store import get_by_type
    for vid, entry in get_by_type("recruit_confirm"):
        v = RecruitConfirmView(0, 0, 0, 0, view_id=vid)
        bot.add_view(v, message_id=entry["message_id"])
    for vid, entry in get_by_type("patrol_confirm"):
        v = PatrolConfirmView(0, "", "", view_id=vid)
        bot.add_view(v, message_id=entry["message_id"])
    for vid, entry in get_by_type("leaderboard_confirm"):
        v = LeaderboardConfirmView(None, "", 0, [], view_id=vid)
        bot.add_view(v, message_id=entry["message_id"])

    # Re-register persistent views as safety measure after restart
    bot.add_view(TicketSetupView())
    bot.add_view(TicketView())
    bot.add_view(TicketDeleteView())
    bot.add_view(TicketSetupPanelView())

    now = int(datetime.now(UTC).timestamp())
    for key, ga in giveaways_data.items():
        if ga.get("ended"): continue
        remaining = ga.get("ends_at", 0) - now
        if remaining <= 0:
            guild = bot.get_guild(ga["guild_id"])
            if guild:
                asyncio.create_task(end_giveaway(ga["channel_id"], int(key), guild, announce=True))
        else:
            giveaway_tasks[key] = asyncio.create_task(
                giveaway_countdown(int(key), ga["channel_id"], ga["guild_id"], remaining))


@bot.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type == discord.InteractionType.application_command:
        if is_blacklisted(interaction.user.id):
            with contextlib.suppress(discord.HTTPException):
                await interaction.response.send_message(
                    "🚫 You are blacklisted and cannot use bot commands.", ephemeral=True)
            return


@bot.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    if payload.user_id == bot.user.id or str(payload.emoji) != "🎉": return
    key = str(payload.message_id)
    ga  = giveaways_data.get(key)
    if not ga or ga.get("ended") or payload.user_id in ga["participants"]: return
    ga["participants"].append(payload.user_id)
    save_giveaways()
    try:
        increment_giveaway_entries(payload.message_id)
    except Exception:
        pass
    guild = bot.get_guild(ga["guild_id"])
    if guild:
        ch = guild.get_channel(ga["channel_id"])
        if ch:
            with contextlib.suppress(Exception):
                await (await ch.fetch_message(payload.message_id)).edit(embed=build_giveaway_embed(ga))


@bot.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent):
    if payload.user_id == bot.user.id or str(payload.emoji) != "🎉": return
    key = str(payload.message_id)
    ga  = giveaways_data.get(key)
    if not ga or ga.get("ended") or payload.user_id not in ga["participants"]: return
    ga["participants"].remove(payload.user_id)
    save_giveaways()
    guild = bot.get_guild(ga["guild_id"])
    if guild:
        ch = guild.get_channel(ga["channel_id"])
        if ch:
            with contextlib.suppress(Exception):
                await (await ch.fetch_message(payload.message_id)).edit(embed=build_giveaway_embed(ga))


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if not message.guild:
        return

    await recruit_on_message(message)

    # Patrol wizard
    if message.author.id in patrol_sessions:
        await handle_patrol_message(message)
        return

    # TTS
    state = get_state(message.guild.id)
    if state.tts_active and state.tts_channel_id == message.channel.id:
        vc = message.guild.voice_client
        if vc and vc.is_connected() and not is_blacklisted(message.author.id):
            cleaned = clean_message(message.content, message.guild)
            if cleaned:
                lang_name = state.user_languages.get(message.author.id, state.language)
                lang_code = LANGUAGES.get(lang_name, TTS_LANG)
                asyncio.create_task(enqueue(message.guild, cleaned, lang_code))

    # Translation
    if _HAS_TRANSLATOR and state.translate_channel_id == message.channel.id and message.content.strip():
        try:
            translated = GoogleTranslator(source="auto", target="en").translate(message.content)
            if translated and translated != message.content.strip():
                await message.reply(translated, mention_author=False)
        except Exception:
            pass


@bot.event
async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    if member.id != bot.user.id: return
    if before.channel is not None and after.channel is not None and before.channel.id != after.channel.id:
        state  = get_state(member.guild.id)
        new_vc = after.channel
        if new_vc.category:
            for ch in new_vc.category.channels:
                if isinstance(ch, discord.TextChannel):
                    state.tts_channel_id = ch.id; break
        return
    if before.channel is not None and after.channel is None:
        state = get_state(member.guild.id)
        state.queue.clear(); state.playing = False
        state.tts_active = False; state.tts_channel_id = None; state.muted = False


# ===========================================================================
# ANALYTICS EVENT HOOKS
# ===========================================================================
@bot.event
async def on_member_join(member: discord.Member):
    if not member.guild: return
    from stats_tracker import record_event as _re
    _re(member.guild.id, "member_join", member.id, {"name": str(member)})

@bot.event
async def on_member_remove(member: discord.Member):
    if not member.guild: return
    from stats_tracker import record_event as _re
    _re(member.guild.id, "member_leave", member.id, {"name": str(member)})

# ===========================================================================
# ROBLOX TRACKER
# ===========================================================================
async def fetch_roblox_group_count(session: aiohttp.ClientSession) -> int | None:
    url = f"https://groups.roblox.com/v1/groups/{ROBLOX_GROUP_ID}"
    try:
        async with session.get(url, timeout=15) as resp:
            if resp.status != 200: return None
            data  = await resp.json()
            count = data.get("memberCount")
            return int(count) if isinstance(count, int) else None
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        return None


async def run_roblox_tracker() -> None:
    await bot.wait_until_ready()
    if ROBLOX_TRACK_VOICE_CHANNEL_ID <= 0: return
    async with aiohttp.ClientSession() as session:
        while not bot.is_closed():
            await update_roblox_channel_once(session)
            if roblox_update_event is None:
                await asyncio.sleep(ROBLOX_TRACK_INTERVAL_SECONDS); continue
            try:
                await asyncio.wait_for(roblox_update_event.wait(), timeout=max(10, ROBLOX_TRACK_INTERVAL_SECONDS))
                roblox_update_event.clear()
            except asyncio.TimeoutError:
                pass


async def update_roblox_channel_once(session: aiohttp.ClientSession) -> None:
    ch = bot.get_channel(ROBLOX_TRACK_VOICE_CHANNEL_ID)
    if ch is None:
        try: ch = await bot.fetch_channel(ROBLOX_TRACK_VOICE_CHANNEL_ID)
        except (discord.Forbidden, discord.NotFound, discord.HTTPException) as err:
            print(f"Roblox tracker: {err}"); return
    if not isinstance(ch, (discord.VoiceChannel, discord.StageChannel)): return
    count = await fetch_roblox_group_count(session)
    if count is None: return
    name = f"Roblox Group: {count:,}"
    if ch.name != name:
        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await ch.edit(name=name, reason="Roblox member tracker update")

async def run_console_commands() -> None:
    await bot.wait_until_ready()
    print("Console commands: update_roblox, tracker_status")
    while not bot.is_closed():
        try:
            raw = await asyncio.to_thread(input, "")
        except EOFError:
            await asyncio.sleep(5); continue
        cmd = raw.strip().lower()
        if not cmd: continue
        if cmd == "update_roblox":
            if roblox_update_event: roblox_update_event.set()
            print("Queued manual Roblox refresh.")
        elif cmd == "tracker_status":
            print(f"interval={ROBLOX_TRACK_INTERVAL_SECONDS}s ch={ROBLOX_TRACK_VOICE_CHANNEL_ID} group={ROBLOX_GROUP_ID}")
        else:
            print("Unknown. Use: update_roblox, tracker_status")


# ===========================================================================
# MEMBER CACHE & ACTION PROCESSOR
# ===========================================================================

async def run_member_cache() -> None:
    """Cache all members and channels for all guilds the bot is in."""
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            for guild in bot.guilds:
                members = []
                for m in guild.members:
                    members.append({
                        "user_id": m.id,
                        "name": str(m),
                        "display_name": m.display_name,
                        "avatar_url": str(m.display_avatar.url) if m.display_avatar else "",
                        "is_bot": 1 if m.bot else 0,
                        "joined_at": str(m.joined_at) if m.joined_at else "",
                        "roles": [r.id for r in m.roles if r.id != guild.id],
                    })
                cache_members(guild.id, members)

                channels = []
                for ch in guild.channels:
                    channels.append({
                        "channel_id": ch.id,
                        "name": ch.name,
                        "channel_type": str(ch.type).split(".")[-1] if hasattr(ch.type, 'name') else str(ch.type),
                    })
                cache_channels(guild.id, channels)
        except Exception as e:
            print(f"[MemberCache] Error: {e}")
        await asyncio.sleep(300)


async def run_action_processor() -> None:
    """Process pending moderation actions from the queue."""
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            actions = get_pending_actions()
            for action in actions:
                guild = bot.get_guild(action["guild_id"])
                if not guild:
                    mark_action_failed(action["id"], "Guild not found")
                    continue
                try:
                    member = guild.get_member(action["user_id"])
                    if not member:
                        try:
                            member = await guild.fetch_member(action["user_id"])
                        except:
                            mark_action_failed(action["id"], "Member not found")
                            continue

                    atype = action["action_type"]
                    reason = action.get("reason", "") or "No reason"

                    if atype == "kick":
                        await member.kick(reason=f"[Dashboard] {reason}")
                        mark_action_done(action["id"], f"Kicked: {reason}")

                    elif atype == "ban":
                        await member.ban(reason=f"[Dashboard] {reason}")
                        mark_action_done(action["id"], f"Banned: {reason}")

                    elif atype == "timeout":
                        duration = action.get("duration", 60)
                        until = discord.utils.utcnow() + timedelta(seconds=duration)
                        await member.timeout(until, reason=f"[Dashboard] {reason}")
                        mark_action_done(action["id"], f"Timeout {duration}s: {reason}")

                    elif atype == "warn":
                        gid = str(action["guild_id"])
                        uid = str(action["user_id"])
                        warns_data.setdefault(gid, {}).setdefault(uid, [])
                        warns_data[gid][uid].append({
                            "reason": reason,
                            "moderator_id": str(bot.user.id),
                            "timestamp": datetime.now(UTC).isoformat(),
                        })
                        save_warns(warns_data)
                        mark_action_done(action["id"], f"Warned: {reason}")

                except discord.Forbidden as e:
                    mark_action_failed(action["id"], f"Permission error: {e}")
                except Exception as e:
                    mark_action_failed(action["id"], str(e)[:100])
        except Exception as e:
            print(f"[ActionProcessor] Error: {e}")
        await asyncio.sleep(10)


async def run_command_processor() -> None:
    """Process queued commands from the dashboard."""
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            cmds = get_pending_commands()
            for cmd in cmds:
                guild_id = cmd["guild_id"]
                channel_id = cmd["channel_id"]
                command = cmd["command"]
                params = {}
                try:
                    import json as _json
                    params = _json.loads(cmd["params"]) if cmd["params"] else {}
                except: pass

                guild = bot.get_guild(guild_id) if guild_id else None
                channel = None
                if channel_id:
                    channel = bot.get_channel(channel_id)
                    if not channel:
                        try: channel = await bot.fetch_channel(channel_id)
                        except: pass

                try:
                    if command.startswith("music_"):
                        continue

                    if command == "say":
                        if channel and isinstance(channel, discord.TextChannel):
                            await channel.send(params.get("message", ""))
                        mark_command_done(cmd["id"], "sent")

                    elif command == "change_activity":
                        act_map = {"playing": discord.ActivityType.playing,
                                   "watching": discord.ActivityType.watching,
                                   "listening": discord.ActivityType.listening,
                                   "streaming": discord.ActivityType.streaming}
                        atype = act_map.get(params.get("type", "playing"), discord.ActivityType.playing)
                        await bot.change_presence(activity=discord.Activity(type=atype, name=params.get("text", "")))
                        mark_command_done(cmd["id"], "activity changed")

                    elif command == "sync_slash":
                        try:
                            from bot import push_application_commands as _push
                            n, mode = await _push()
                            mark_command_done(cmd["id"], f"Synced {n} commands ({mode})")
                        except Exception as e:
                            mark_command_done(cmd["id"], f"Sync error: {e}")

                    elif command == "giveaway_end":
                        msg_id = params.get("message_id", "")
                        ga = giveaways_data.get(str(msg_id))
                        if ga and not ga.get("ended"):
                            if guild:
                                await end_giveaway(ga["channel_id"], int(msg_id), guild, announce=True)
                            mark_command_done(cmd["id"], "giveaway ended")
                        else:
                            mark_command_done(cmd["id"], "giveaway not found or already ended")

                    elif command == "giveaway_create":
                        prize = params.get("prize", "Prize")
                        winners = params.get("winners", 1)
                        duration_str = params.get("duration", "1h")
                        seconds = parse_duration(duration_str)
                        if seconds is None:
                            seconds = 3600
                        ends_at = int(datetime.now(UTC).timestamp()) + seconds
                        if guild and channel:
                            ga = {
                                "guild_id": guild.id, "channel_id": channel.id,
                                "prize": prize, "winners_count": winners, "ends_at": ends_at,
                                "hosted_by_id": 0, "hosted_by": "Dashboard",
                                "participants": [], "extra_tickets": {}, "ended": False,
                            }
                            embed = build_giveaway_embed(ga)
                            sent = await channel.send(embed=embed)
                            await sent.add_reaction("\U0001f389")
                            key = str(sent.id)
                            ga["message_id"] = sent.id
                            giveaways_data[key] = ga
                            save_giveaways()
                            giveaway_tasks[key] = asyncio.create_task(
                                giveaway_countdown(sent.id, channel.id, guild.id, seconds))
                            from core_db import add_giveaway
                            add_giveaway(guild.id, channel.id, sent.id, prize, winners, 0, "Dashboard")
                            mark_command_done(cmd["id"], f"giveaway created: {sent.jump_url}")
                        else:
                            mark_command_done(cmd["id"], "no guild or channel")

                    elif command == "ping":
                        mark_command_done(cmd["id"], f"Pong! {round(bot.latency * 1000)}ms")

                    elif command == "send_ticket_embed":
                        target = channel
                        if not target and guild:
                            all_configs = load_all_guild_configs()
                            cfg = all_configs.get(str(guild.id), {})
                            ch_id = cfg.get("ticket_setup_channel")
                            if ch_id:
                                target = bot.get_channel(int(ch_id))
                        if target and isinstance(target, discord.TextChannel):
                            try:
                                ok = await setup_ticket_button(target)
                                mark_command_done(cmd["id"], f"sent to {target.id}" if ok else "failed")
                            except Exception as e:
                                mark_command_failed(cmd["id"], f"error: {e}")
                        else:
                            mark_command_failed(cmd["id"], "no valid text channel")

                    elif command == "event_confirm":
                        from patrol_training import _process_event_confirm, _log_to_admin
                        gid = params.get("guild_id", 0)
                        eid = params.get("event_log_id", 0)
                        by = params.get("confirmed_by", "dashboard")
                        result = _process_event_confirm(gid, eid, by)
                        if "error" in result:
                            mark_command_failed(cmd["id"], result["error"])
                        else:
                            lines = [
                                f"**Event:** {result['event_type']} #{result['event_id']}",
                                f"**Attendees XP:** {result['attendees_given']} users",
                                f"**Logger ID:** {result['logger_id']}",
                                f"**Confirmed by:** {by}",
                            ]
                            if guild:
                                _log_to_admin(guild, f"✅ Event Confirmed — {result['event_type']}", lines, 0x2ecc71)
                            mark_command_done(cmd["id"], f"confirmed event {eid}")

                    elif command == "event_delete":
                        from patrol_training import _process_event_delete, _log_to_admin
                        gid = params.get("guild_id", 0)
                        eid = params.get("event_log_id", 0)
                        result = _process_event_delete(gid, eid)
                        if "error" in result:
                            mark_command_failed(cmd["id"], result["error"])
                        else:
                            lines = [
                                f"**Event:** {result['event_type']} #{result['event_id']}",
                                f"**Attendees XP revoked:** {result['attendees_revoked']} users",
                                f"**Logger ID:** {result['logger_id']}",
                                f"**Was confirmed:** {result['was_confirmed']}",
                            ]
                            if guild:
                                _log_to_admin(guild, f"🗑 Event Deleted — {result['event_type']}", lines, 0xe74c3c)
                            # Also delete the Discord post if we have the link
                            msg_link = result.get("message_link", "")
                            if msg_link:
                                try:
                                    import re as _re
                                    m = _re.match(r"https://discord\.com/channels/(\d+)/(\d+)/(\d+)", msg_link)
                                    if m:
                                        ch2 = bot.get_channel(int(m.group(2)))
                                        if ch2:
                                            msg2 = await ch2.fetch_message(int(m.group(3)))
                                            await msg2.delete()
                                except:
                                    pass
                            mark_command_done(cmd["id"], f"deleted event {eid}")

                    else:
                        mark_command_failed(cmd["id"], f"Unknown command: {command}")

                except Exception as e:
                    mark_command_failed(cmd["id"], str(e)[:200])

        except Exception as e:
            print(f"[CommandProcessor] Error: {e}")
        await asyncio.sleep(5)


async def get_status_channel() -> discord.TextChannel | None:
    if BOT_STATUS_CHANNEL_ID <= 0: return None
    ch = bot.get_channel(BOT_STATUS_CHANNEL_ID)
    if isinstance(ch, discord.TextChannel): return ch
    try:
        f = await bot.fetch_channel(BOT_STATUS_CHANNEL_ID)
        if isinstance(f, discord.TextChannel): return f
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return None
    return None


async def status_cycle() -> None:
    await bot.wait_until_ready()
    messages = ["Made by Kruewa • Credits * Kruewa", "Made by Kruewa • Credits * Kruewa"]
    idx = 0
    while True:
        try:
            await bot.change_presence(activity=discord.Game(name=messages[idx % 2]))
            idx += 1
            await asyncio.sleep(8)
        except Exception:
            await asyncio.sleep(8)


async def run_uptime_status_loop() -> None:
    global uptime_message_id
    await bot.wait_until_ready()
    channel = await get_status_channel()
    if channel is None: return
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        async for msg in channel.history(limit=20):
            if msg.author.id == bot.user.id:
                await msg.delete()

    def build_embed() -> discord.Embed:
        uptime_ts = f"<t:{int(boot_time.timestamp())}:R>" if boot_time else "Starting..."
        embed = discord.Embed(title="🟢 Bot Online", color=discord.Color.green(), timestamp=datetime.now(UTC))
        embed.add_field(name="⏱️ Uptime",      value=uptime_ts, inline=True)
        embed.add_field(name="🚀 Started",      value=f"<t:{int(boot_time.timestamp())}:F>" if boot_time else "—", inline=True)
        embed.add_field(name="🔄 Last Restart", value=f"<t:{int(boot_time.timestamp())}:R>" if boot_time else "—", inline=True)
        embed.add_field(name="📡 Status",       value="All systems operational", inline=False)
        embed.set_footer(text="Last updated")
        return embed

    sent = await channel.send(embed=build_embed())
    uptime_message_id = sent.id
    while not bot.is_closed():
        await asyncio.sleep(60)
        if uptime_message_id is None: continue
        try:
            msg = await channel.fetch_message(uptime_message_id)
            await msg.edit(embed=build_embed())
        except Exception:
            pass


# ===========================================================================
# TTS COMMANDS
# ===========================================================================
@tree.command(name="join", description="Join your voice channel and start reading this text channel")
async def join(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild:
        await interaction.followup.send("Server only.", ephemeral=True); return
    vc = await ensure_voice(interaction)
    if not vc: return
    state                = get_state(interaction.guild.id)
    state.tts_active     = True
    state.tts_channel_id = interaction.channel_id
    await interaction.followup.send("Joined. I'll read messages from this channel.", ephemeral=True)


async def language_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    search  = current.lower().strip()
    matches = [n for n in LANGUAGES if search in n.lower()] if search else list(LANGUAGES.keys())
    return [app_commands.Choice(name=n, value=n) for n in matches[:25]]


@tree.command(name="languages", description="Change YOUR personal TTS language")
@app_commands.describe(language="Your speech language")
@app_commands.autocomplete(language=language_autocomplete)
async def languages(interaction: discord.Interaction, language: str):
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild:
        await interaction.followup.send("Server only.", ephemeral=True); return
    if language not in LANGUAGES:
        await interaction.followup.send("Invalid language.", ephemeral=True); return
    state = get_state(interaction.guild.id)
    state.user_languages[interaction.user.id] = language
    embed = discord.Embed(title="Your TTS Language Updated", color=discord.Color.blurple())
    embed.add_field(name="Language", value=language)
    embed.add_field(name="Code",     value=LANGUAGES[language])
    embed.set_footer(text="Only your messages will be read in this language.")
    await interaction.followup.send(embed=embed, ephemeral=True)


@tree.command(name="skip", description="Clear the TTS queue and stop playback")
async def skip(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild:
        await interaction.followup.send("Server only.", ephemeral=True); return
    state = get_state(interaction.guild.id)
    state.queue.clear(); state.playing = False
    vc = interaction.guild.voice_client
    if vc and vc.is_playing(): vc.stop()
    await interaction.followup.send("Queue cleared.", ephemeral=True)


@tree.command(name="mute", description="Toggle TTS mute")
async def mute(interaction: discord.Interaction):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.moderate_members:
        await interaction.response.send_message("You need Moderate Members permission.", ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild:
        await interaction.followup.send("Server only.", ephemeral=True); return
    state       = get_state(interaction.guild.id)
    state.muted = not state.muted
    if state.muted:
        state.queue.clear(); state.playing = False
        vc = interaction.guild.voice_client
        if vc and vc.is_playing(): vc.stop()
    else:
        await play_next(interaction.guild)
    await interaction.followup.send("Muted." if state.muted else "Unmuted.", ephemeral=True)


@tree.command(name="leave", description="Leave voice and clear TTS state")
async def leave(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild:
        await interaction.followup.send("Server only.", ephemeral=True); return
    state = get_state(interaction.guild.id)
    state.queue.clear(); state.playing = False
    state.tts_active = False; state.tts_channel_id = None; state.muted = False
    vc = interaction.guild.voice_client
    if vc:
        with contextlib.suppress(Exception):
            if vc.is_playing(): vc.stop()
            await vc.disconnect(force=True)
    await interaction.followup.send("Left voice.", ephemeral=True)


@tree.command(name="translate", description="Auto-translate all messages in this channel to English")
@app_commands.describe(enabled="True = translate on, False = translate off")
async def translate_cmd(interaction: discord.Interaction, enabled: bool):
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild:
        await interaction.followup.send("Server only.", ephemeral=True); return
    if enabled and not _HAS_TRANSLATOR:
        await interaction.followup.send("Translation unavailable (deep-translator not installed).", ephemeral=True); return
    state = get_state(interaction.guild.id)
    if enabled:
        state.translate_channel_id = interaction.channel_id
        await interaction.followup.send("Translation enabled. Messages in this channel will be translated to English.", ephemeral=True)
    else:
        state.translate_channel_id = None
        await interaction.followup.send("Translation disabled.", ephemeral=True)


@tree.command(name="ping", description="Check the bot's WebSocket latency")
async def ping_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(f"Pong! {round(bot.latency * 1000)}ms", ephemeral=True)


@tree.command(name="uptime", description="Show how long the bot has been running")
async def uptime_cmd(interaction: discord.Interaction):
    if boot_time is None:
        await interaction.response.send_message("Bot hasn't fully started yet.", ephemeral=True)
        return
    await interaction.response.send_message(f"Online since <t:{int(boot_time.timestamp())}:R>", ephemeral=True)


# ===========================================================================
# BOT DISCONNECT HANDLER
# ===========================================================================
@bot.event
async def on_disconnect():
    try:
        record_status("Main Bot", "offline")
    except Exception:
        pass
    try:
        channel = await get_status_channel()
        if channel:
            embed = discord.Embed(title="🔴 Bot Offline", color=discord.Color.red(), timestamp=datetime.now(UTC))
            embed.add_field(name="Status", value="Bot has disconnected", inline=False)
            await channel.send(embed=embed)
    except Exception:
        pass


@bot.event
async def on_resumed():
    record_status("Main Bot", "online")


# ===========================================================================
# WARN / UNWARN
# ===========================================================================

def build_warn_embed(action, member, moderator, reason, warn_count, color):
    embed = discord.Embed(title=f"Member {action}", description=f"{member.mention} has been {action}.",
                          color=color, timestamp=datetime.now(UTC))
    embed.add_field(name="Reason",      value=reason[:200], inline=False)
    embed.add_field(name="Moderator",   value=moderator.mention, inline=True)
    embed.add_field(name="Total Warns", value=str(max(warn_count, 0)), inline=True)
    if member.display_avatar: embed.set_thumbnail(url=member.display_avatar.url)
    return embed


async def send_warn_log(guild: discord.Guild, embed: discord.Embed) -> None:
    ch = guild.get_channel(WARN_LOG_CHANNEL_ID)
    if ch is None:
        try:
            f = await guild.fetch_channel(WARN_LOG_CHANNEL_ID)
            if isinstance(f, discord.TextChannel): ch = f
        except (discord.Forbidden, discord.NotFound, discord.HTTPException): return
    if isinstance(ch, discord.TextChannel): await ch.send(embed=embed)


@tree.command(name="warn", description="Warn a member")
@app_commands.default_permissions(kick_members=True)
@app_commands.describe(member="Member to warn", reason="Warn reason")
async def warn(interaction: discord.Interaction, member: discord.Member, reason: str):
    await interaction.response.defer(ephemeral=False)
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await interaction.followup.send("Server only."); return
    gid = str(interaction.guild.id); mid = str(member.id)
    mw  = warns_data.setdefault(gid, {}).setdefault(mid, [])
    mw.append({"reason": reason[:200], "moderator_id": str(interaction.user.id), "timestamp": datetime.now(UTC).isoformat()})
    save_warns(warns_data)
    warn_count = len(mw)
    embed = build_warn_embed("warned", member, interaction.user, reason, warn_count, discord.Color.orange())
    timeout_msg = ""
    if warn_count >= 3:
        try:
            minutes = 10 * (2 ** (warn_count - 3))
            until = discord.utils.utcnow() + timedelta(minutes=minutes)
            await member.timeout(until, reason=f"Auto-timeout: {warn_count} warns")
            timeout_msg = f"\n⏰ **Timeout** until <t:{int(until.timestamp())}:R> for reaching {warn_count} warns."
        except discord.Forbidden:
            timeout_msg = "\n⚠️ Could not timeout — missing permissions."
        except Exception:
            timeout_msg = "\n⚠️ Could not timeout."
    await interaction.followup.send(embed=embed, content=timeout_msg if timeout_msg else None)
    await send_warn_log(interaction.guild, embed)
    from stats_tracker import record_event as _re
    _re(interaction.guild.id, "warn_issued", member.id, {"mod": str(interaction.user)})


@tree.command(name="unwarn", description="Remove latest warn from a member")
@app_commands.default_permissions(kick_members=True)
@app_commands.describe(member="Member to unwarn", reason="Reason")
async def unwarn(interaction: discord.Interaction, member: discord.Member, reason: str):
    await interaction.response.defer(ephemeral=False)
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await interaction.followup.send("Server only."); return
    gid = str(interaction.guild.id); mid = str(member.id)
    gw  = warns_data.setdefault(gid, {})
    mw  = gw.setdefault(mid, [])
    if mw: mw.pop()
    if not mw: gw.pop(mid, None)
    save_warns(warns_data)
    embed = build_warn_embed("unwarned", member, interaction.user, reason, len(mw), discord.Color.green())
    await interaction.followup.send(embed=embed)
    await send_warn_log(interaction.guild, embed)


# ===========================================================================
# XP / LOG COMMANDS
# ===========================================================================
@tree.command(name="log", description="Add an XP log for a user")
@app_commands.describe(user="User", xp_type="XP type", amount="Amount")
@app_commands.choices(xp_type=[
    app_commands.Choice(name="Xp",  value="Xp"),
    app_commands.Choice(name="Txp", value="Txp"),
    app_commands.Choice(name="Qxp", value="Qxp"),
])
async def log_cmd(interaction: discord.Interaction, user: discord.Member, xp_type: app_commands.Choice[str], amount: app_commands.Range[int, 1]):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    ts = int(datetime.now().timestamp())
    logs.append({"user": str(user), "user_id": user.id, "type": xp_type.value, "amount": amount,
                 "timestamp": ts, "logged_by": str(interaction.user), "logged_by_id": interaction.user.id})
    save_logs()
    embed = discord.Embed(title="Log Added", color=discord.Color.green())
    embed.add_field(name="User",   value=user.mention); embed.add_field(name="Type",   value=xp_type.value)
    embed.add_field(name="Amount", value=str(amount));  embed.add_field(name="Date",   value=f"<t:{ts}:F>", inline=False)
    embed.set_footer(text=f"Logged by: {interaction.user}")
    await interaction.response.send_message(embed=embed)
    alog = discord.Embed(title="XP Log Added", color=discord.Color.green(), timestamp=datetime.now(UTC))
    alog.add_field(name="User", value=user.mention); alog.add_field(name="Type", value=xp_type.value)
    alog.add_field(name="Amount", value=str(amount)); alog.add_field(name="By", value=str(interaction.user))
    await send_admin_log(interaction.guild, alog)


@tree.command(name="removeexp", description="Remove XP from a user")
@app_commands.describe(user="User", xp_type="XP type", amount="Amount to remove")
@app_commands.choices(xp_type=[
    app_commands.Choice(name="Xp",  value="Xp"),
    app_commands.Choice(name="Txp", value="Txp"),
    app_commands.Choice(name="Qxp", value="Qxp"),
])
async def removeexp(interaction: discord.Interaction, user: discord.Member, xp_type: app_commands.Choice[str], amount: app_commands.Range[int, 1]):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    
    embed = discord.Embed(title="⚠️ Confirm XP Removal", color=discord.Color.red(), timestamp=datetime.now(UTC))
    embed.add_field(name="User", value=user.mention, inline=False)
    embed.add_field(name="Type", value=xp_type.value, inline=True)
    embed.add_field(name="Amount", value=str(amount), inline=True)
    
    async def _on_confirm(i: discord.Interaction):
        ts = int(datetime.now().timestamp())
        logs.append({"user": str(user), "user_id": user.id, "type": xp_type.value, "amount": -amount,
                     "timestamp": ts, "logged_by": str(i.user), "logged_by_id": i.user.id})
        save_logs()
        emb = discord.Embed(title="XP Removed", color=discord.Color.red())
        emb.add_field(name="User", value=user.mention); emb.add_field(name="Type", value=xp_type.value)
        emb.add_field(name="Amount", value=str(amount)); emb.add_field(name="Date", value=f"<t:{ts}:F>", inline=False)
        emb.set_footer(text=f"Removed by: {i.user}")
        await i.followup.send(embed=emb)
        alog = discord.Embed(title="XP Removed", color=discord.Color.red(), timestamp=datetime.now(UTC))
        alog.add_field(name="User", value=user.mention); alog.add_field(name="Type", value=xp_type.value)
        alog.add_field(name="Amount", value=str(amount)); alog.add_field(name="By", value=str(i.user))
        await send_admin_log(i.guild, alog)
    
    if interaction.user.id == BYPASS_ID:
        await interaction.response.defer()
        await _on_confirm(interaction)
        return
    await interaction.response.send_message(embed=embed, view=ConfirmCancelView(interaction.user.id, _on_confirm))


@tree.command(name="resetuser", description="Reset all XP for a user (QXP only)")
@app_commands.describe(user="User")
async def resetuser(interaction: discord.Interaction, user: discord.Member):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    
    embed = discord.Embed(title="⚠️ Confirm Reset", color=discord.Color.red(), timestamp=datetime.now(UTC))
    embed.add_field(name="User", value=user.mention, inline=False)
    embed.add_field(name="Action", value="All XP, logs, and promotion data will be deleted.", inline=False)
    
    async def _on_confirm(i: discord.Interaction):
        global logs
        logs = [e for e in logs if e.get("user_id") != user.id]
        save_logs()
        promotions_data.pop(str(user.id), None); save_promotions()
        ts = int(datetime.now().timestamp())
        emb = discord.Embed(title="User Reset", color=discord.Color.red())
        emb.add_field(name="User", value=user.mention)
        emb.add_field(name="Status", value="All XP reset.", inline=False)
        emb.add_field(name="Date", value=f"<t:{ts}:F>", inline=False)
        emb.set_footer(text=f"Reset by: {i.user}")
        await i.followup.send(embed=emb)
        alog = discord.Embed(title="User Reset", color=discord.Color.red(), timestamp=datetime.now(UTC))
        alog.add_field(name="User", value=user.mention); alog.add_field(name="By", value=str(i.user))
        await send_admin_log(i.guild, alog)
    
    if interaction.user.id == BYPASS_ID:
        await interaction.response.defer()
        await _on_confirm(interaction)
        return
    await interaction.response.send_message(embed=embed, view=ConfirmCancelView(interaction.user.id, _on_confirm))


# ===========================================================================
# PAGINATED LOG VIEW
# ===========================================================================
class LogsView(discord.ui.View):
    def __init__(self, total_pages: int):
        super().__init__(timeout=None)
        self.page = 1; self.total_pages = total_pages
        self.update_buttons()

    def update_buttons(self):
        self.first_btn.disabled  = self.page == 1
        self.prev_btn.disabled   = self.page == 1
        self.next_btn.disabled   = self.page == self.total_pages
        self.last_btn.disabled   = self.page == self.total_pages
        self.counter_btn.label   = f"{self.page}/{self.total_pages}"

    def get_embed(self):
        per_page = 5; start = (self.page - 1) * per_page
        embed = discord.Embed(title="All Logs", color=discord.Color.blue())
        for i, e in enumerate(logs[start:start+per_page], start + 1):
            embed.add_field(name=f"{i}. {e.get('user','Unknown')}",
                            value=f"Type: {e.get('type','-')} | Amount: {e.get('amount',0)} | Date: <t:{e.get('timestamp',0)}:F>",
                            inline=False)
        embed.set_footer(text=f"Page {self.page}/{self.total_pages} • Total: {len(logs)}")
        return embed

    @discord.ui.button(label="<<", style=discord.ButtonStyle.blurple)
    async def first_btn(self, i, _): self.page=1; self.update_buttons(); await i.response.edit_message(embed=self.get_embed(), view=self)
    @discord.ui.button(label="<",  style=discord.ButtonStyle.grey)
    async def prev_btn(self, i, _):  self.page-=1; self.update_buttons(); await i.response.edit_message(embed=self.get_embed(), view=self)
    @discord.ui.button(label="1/1", style=discord.ButtonStyle.grey, disabled=True)
    async def counter_btn(self, i, _): await i.response.defer()
    @discord.ui.button(label=">",  style=discord.ButtonStyle.green)
    async def next_btn(self, i, _):  self.page+=1; self.update_buttons(); await i.response.edit_message(embed=self.get_embed(), view=self)
    @discord.ui.button(label=">>", style=discord.ButtonStyle.blurple)
    async def last_btn(self, i, _): self.page=self.total_pages; self.update_buttons(); await i.response.edit_message(embed=self.get_embed(), view=self)


# ===========================================================================
# PROMOTION SYSTEM
# ===========================================================================
class PromoteConfirmView(discord.ui.View):
    def __init__(self, user: discord.Member, target_rank: tuple, rank_type: str):
        super().__init__(timeout=None)
        self.user = user; self.target_rank = target_rank; self.rank_type = rank_type

    @discord.ui.button(label="Confirm Promotion", style=discord.ButtonStyle.green)
    async def confirm(self, interaction: discord.Interaction, _):
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("Member context required.", ephemeral=True); return
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.ban_members:
            await interaction.response.send_message("You need Ban Members permission.", ephemeral=True); return
        ts = int(datetime.now().timestamp())
        if self.target_rank[0] in ["W-1","W-2"]:
            global logs
            logs = [e for e in logs if not (e.get("user_id")==self.user.id and e.get("type")=="Xp")]
        logs.append({"user": str(self.user), "user_id": self.user.id, "type": "Promote", "amount": 0,
                     "rank": self.target_rank[0] if self.target_rank[0]!="OFFICER" else "Officer",
                     "rank_name": self.target_rank[1] if self.target_rank[0]!="OFFICER" else "Officer",
                     "timestamp": ts, "logged_by": str(interaction.user), "logged_by_id": interaction.user.id})
        save_logs()
        promote_list.pop(self.user.id, None)
        promotions_data[str(self.user.id)] = {
            "rank": self.target_rank[0], "rank_name": self.target_rank[1],
            "timestamp": ts, "confirmed_by": str(interaction.user), "confirmed_by_id": interaction.user.id}
        save_promotions()
        embed = discord.Embed(title="Promotion Confirmed", color=discord.Color.gold())
        embed.add_field(name="User", value=self.user.mention)
        if self.target_rank[0]=="OFFICER":
            embed.add_field(name="Status", value="He is officer from now on", inline=False)
        else:
            embed.add_field(name="New Rank", value=f"{self.target_rank[0]} - {self.target_rank[1]}", inline=False)
        embed.set_footer(text=f"Confirmed by: {interaction.user}")
        await interaction.response.edit_message(embed=embed, view=None)


@tree.command(name="alogs", description="Show all logs (paginated)")
async def alogs(interaction: discord.Interaction):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    if not logs: await interaction.response.send_message("No logs yet."); return
    per_page = 5; total_pages = max(1, (len(logs)+per_page-1)//per_page)
    v = LogsView(total_pages)
    await interaction.response.send_message(embed=v.get_embed(), view=v)


@tree.command(name="logs", description="Show logs made by a specific user")
@app_commands.describe(user="User")
async def logs_by_user(interaction: discord.Interaction, user: discord.Member):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    ul = [e for e in logs if e.get("logged_by_id")==user.id]
    if not ul: await interaction.response.send_message(f"No logs by {user.mention}."); return
    embed = discord.Embed(title=f"Logs by {user.display_name}", color=discord.Color.purple())
    embed.set_thumbnail(url=user.display_avatar.url)
    for i, e in enumerate(ul[-10:], 1):
        embed.add_field(name=f"{i}. {e.get('user','Unknown')}",
                        value=f"Type: {e.get('type','-')} | Amount: {e.get('amount',0)} | Date: <t:{e.get('timestamp',0)}:F>",
                        inline=False)
    embed.set_footer(text=f"Total by {user.display_name}: {len(ul)}")
    await interaction.response.send_message(embed=embed)


@tree.command(name="userlog", description="Show logs received by a user")
@app_commands.describe(user="User")
async def userlog(interaction: discord.Interaction, user: discord.Member):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    ul = [e for e in logs if e.get("user_id")==user.id]
    if not ul: await interaction.response.send_message(f"No logs for {user.mention}."); return
    embed = discord.Embed(title=f"Logs for {user.display_name}", color=discord.Color.orange())
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="Total Xp",  value=str(sum(int(e.get("amount",0)) for e in ul if e.get("type")=="Xp")))
    embed.add_field(name="Total Txp", value=str(sum(int(e.get("amount",0)) for e in ul if e.get("type")=="Txp")))
    embed.add_field(name="Total Qxp", value=str(sum(int(e.get("amount",0)) for e in ul if e.get("type")=="Qxp")))
    embed.add_field(name="Recent Logs", value="Latest entries", inline=False)
    for e in ul[-5:]:
        embed.add_field(name=f"{e.get('type','-')} - {e.get('amount',0)}",
                        value=f"<t:{e.get('timestamp',0)}:F> • {e.get('logged_by','-')}", inline=False)
    await interaction.response.send_message(embed=embed)


@tree.command(name="userloglist", description="Show XP totals for all users")
async def userloglist(interaction: discord.Interaction):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    if not logs: await interaction.response.send_message("No logs yet."); return
    totals: dict = {}
    for e in logs:
        uid = int(e.get("user_id", 0))
        totals.setdefault(uid, {"user": e.get("user", str(uid)), "Xp": 0, "Txp": 0, "Qxp": 0})
        t = str(e.get("type",""))
        if t in ("Xp","Txp","Qxp"):
            totals[uid][t] += int(e.get("amount",0))
    embed = discord.Embed(title="User XP List", color=discord.Color.gold())
    for d in totals.values():
        embed.add_field(name=str(d["user"]), value=f"Xp: {d['Xp']} | Txp: {d['Txp']} | Qxp: {d['Qxp']}", inline=False)
    await interaction.response.send_message(embed=embed)


@tree.command(name="promotelist", description="Show promotion-eligible users")
async def promotelist(interaction: discord.Interaction):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.ban_members:
        await interaction.response.send_message("You need Ban Members permission.", ephemeral=True); return
    uids = {int(e.get("user_id",0)) for e in logs if int(e.get("user_id",0))>0}
    eligible = []
    for uid in uids:
        rank, _ = check_promote_status(uid)
        if rank:
            user_str = next((str(e.get("user")) for e in logs if e.get("user_id")==uid), str(uid))
            eligible.append((user_str, rank, get_xp_total(uid), get_txp_total(uid)))
    if not eligible: await interaction.response.send_message("No eligible users."); return
    embed = discord.Embed(title="Promotion List", color=discord.Color.gold())
    for us, rank, xp, txp in eligible:
        embed.add_field(name=us, value=f"{rank[0]} - {rank[1]} | Xp: {xp} | Txp: {txp}", inline=False)
    await interaction.response.send_message(embed=embed)


@tree.command(name="promotecheck", description="Check and confirm promotion for a user")
@app_commands.describe(user="User")
async def promotecheck(interaction: discord.Interaction, user: discord.Member):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.ban_members:
        await interaction.response.send_message("You need Ban Members permission.", ephemeral=True); return
    xp, txp = get_xp_total(user.id), get_txp_total(user.id)
    if txp >= 10:
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.ban_members:
            await interaction.response.send_message("You need Ban Members permission.", ephemeral=True); return
        target_rank, rank_type = ("OFFICER","Officer",0), "officer"
    else:
        rank, rank_type = check_promote_status(user.id)
        if not rank:
            await interaction.response.send_message(f"{user.mention} not eligible. Xp: {xp} | Txp: {txp}"); return
        target_rank = rank
    promote_list[user.id] = target_rank
    embed = discord.Embed(title=f"Promotion Check — {user.display_name}", color=discord.Color.gold())
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="User", value=user.mention)
    embed.add_field(name="Xp",  value=str(xp))
    embed.add_field(name="Txp", value=str(txp))
    if target_rank[0]=="OFFICER":
        embed.add_field(name="Status", value="He is officer from now on", inline=False)
    else:
        embed.add_field(name="Eligible For", value=f"{target_rank[0]} - {target_rank[1]}", inline=False)
    await interaction.response.send_message(embed=embed, view=PromoteConfirmView(user, target_rank, rank_type or "xp"))


# ===========================================================================
# SERVER STATS
# ===========================================================================
@tree.command(name="server-stats", description="Show detailed 30-day server analytics")
async def server_stats(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    if not interaction.guild: return
    from stats_tracker import get_30day_stats as _g30, count_unique_users as _cuu
    s = _g30(interaction.guild.id)
    guild = interaction.guild
    now = datetime.now(UTC)
    total_members = guild.member_count or 0
    joins = s.get("member_join", 0)
    leaves = s.get("member_leave", 0)
    warns = s.get("warn_issued", 0)
    bl_add = s.get("blacklist_added", 0)
    bl_rem = s.get("blacklist_removed", 0)
    warned_ppl = _cuu(interaction.guild.id, "warn_issued", 720)
    bl_ppl = _cuu(interaction.guild.id, "blacklist_added", 720)
    net = joins - leaves
    e = discord.Embed(title="📊 Server Analytics", color=discord.Color.teal(), timestamp=now)
    e.set_thumbnail(url=guild.icon.url if guild.icon else None)
    e.add_field(name="👥 Members", value=f"**{total_members}** total", inline=False)
    e.add_field(name="📥 Joined (30d)", value=f"+{joins}", inline=True)
    e.add_field(name="📤 Left (30d)", value=f"-{leaves}", inline=True)
    e.add_field(name="📊 Net Change", value=("+" if net>=0 else "")+str(net), inline=True)
    e.add_field(name=f"⚠️ Warns (30d)", value=str(warns), inline=True)
    e.add_field(name=f"🚫 Blacklisted (30d)", value=f"+{bl_add} / -{bl_rem}", inline=True)
    e.add_field(name="👤 Unique warned", value=str(warned_ppl), inline=True)
    e.add_field(name="👤 Unique blacklisted", value=str(bl_ppl), inline=True)
    e.set_footer(text="Data since analytics system was installed")
    await interaction.followup.send(embed=e, ephemeral=True)

# ===========================================================================
# VERSION + HELP
# ===========================================================================
@tree.command(name="version", description="Show bot version")
async def version(interaction: discord.Interaction):
    embed = discord.Embed(title="Bot Logger", color=discord.Color.blurple())
    embed.add_field(name="Version",     value="4.1.0")
    embed.add_field(name="Last Update", value="2026-05-12", inline=False)
    embed.set_footer(text="TTS · XP · Patrol · Training · Giveaway · Raid · EXP System · Massban · Blacklist · Recruit")
    await interaction.response.send_message(embed=embed, ephemeral=True)


HELP_PAGES = [
    {
        "title": "📖 Help — Page 1/5 — TTS & Moderation",
        "fields": [
            ("/join",    "Join your voice channel and start reading this text channel."),
            ("/languages","Change YOUR personal TTS language."),
            ("/skip",    "Clear all queued TTS messages and stop playback."),
            ("/mute",    "Toggle mute."),
            ("/leave",   "Leave voice and reset TTS state."),
            ("/warn",    "Warn a user."),
            ("/unwarn",  "Remove the latest warning."),
            ("/change_activity", "Change the bot's activity status."),
        ],
    },
    {
        "title": "📖 Help — Page 2/5 — Old XP & Logs",
        "fields": [
            ("/log",          "Add an XP log (Xp/Txp/Qxp)."),
            ("/removeexp",    "Remove XP from a user."),
            ("/resetuser",    "Reset all XP for a user (hicom only)."),
            ("/alogs",        "Show all logs (paginated)."),
            ("/logs",         "Show logs created by a specific user."),
            ("/userlog",      "Show logs received by a user."),
            ("/userloglist",  "Show XP totals for all users."),
            ("/promotelist",  "Show promotion-eligible users."),
            ("/promotecheck", "Check and confirm promotion."),
        ],
    },
    {
        "title": "📖 Help — Page 3/5 — Patrol · Training · Giveaway · Raid",
        "fields": [
            ("/patrol",   "Start a patrol/event log wizard → logs to patrol channel."),
            ("/training", "Start a training/event log wizard → logs to training channel."),
            ("/giveaway create",       "Create a giveaway."),
            ("/giveaway end",          "End a giveaway early."),
            ("/giveaway remove",       "Delete a giveaway."),
            ("/giveaway reroll",       "Reroll winners."),
            ("/giveaway add_ticket",   "Give a user extra tickets."),
            ("/giveaway remove_ticket","Remove extra tickets."),
            ("/shuffle",    "Randomly split VC members into SEA/PIRATES."),
            ("/start_raid", "Move role holders to their team VCs."),
            ("/sea",        "Assign member(s) to SEA."),
            ("/pirates",    "Assign member(s) to PIRATES."),
            ("/end_raid",   "Remove team roles and move everyone to lobby."),
        ],
    },
    {
        "title": "📖 Help — Page 4/5 — New EXP System & Recruit",
        "fields": [
            ("/profile",    "View your own EXP profile."),
            ("/add_task",   "Add a task entry — logger only."),
            ("/remove_exp", "Remove EXP from a user — logger only."),
            ("/give_exp",   "Give EXP to a user — logger only."),
            ("/quota",      "Apply -100 EXP quota penalty — logger only."),
            ("/calculate",  "Calculate and confirm recruits for a channel — logger only."),
            ("/search",      "Deep user dossier by numeric user ID (logger role only)."),
            ("/sync_slash",  "Re-push slash commands to Discord (app owner or panel bypass users)."),
        ],
    },
    {
        "title": "📖 Help — Page 5/5 — Ban Management & Blacklist",
        "fields": [
            ("/massban",       "Ban multiple users by ID."),
            ("/unmassban",     "Unban multiple users by ID."),
            ("/blacklist",     "Blacklist/unblacklist a user."),
            ("/blacklistview", "Show all currently blacklisted users."),
        ],
    },
]


def _build_help_embed(page_idx: int) -> discord.Embed:
    page  = HELP_PAGES[page_idx]
    embed = discord.Embed(title=page["title"], color=discord.Color.blurple())
    for name, value in page["fields"]:
        embed.add_field(name=name, value=value, inline=False)
    embed.set_footer(text=f"Bot Help • Page {page_idx+1}/{len(HELP_PAGES)}")
    return embed


class ConfirmCancelView(discord.ui.View):
    def __init__(self, user_id: int, on_confirm, on_cancel=None):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id

    @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.green)
    async def confirm_btn(self, interaction: discord.Interaction, _):
        self.disable_all()
        await interaction.response.edit_message(view=self)
        await self.on_confirm(interaction)

    @discord.ui.button(label="❌ Cancel", style=discord.ButtonStyle.red)
    async def cancel_btn(self, interaction: discord.Interaction, _):
        self.disable_all()
        await interaction.response.edit_message(content="❌ Cancelled.", embed=None, view=self)
        if self.on_cancel:
            await self.on_cancel(interaction)

    def disable_all(self):
        for child in self.children:
            child.disabled = True


class HelpView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.page = 0
        self._update_buttons()

    def _update_buttons(self):
        self.prev_btn.disabled = self.page == 0
        self.next_btn.disabled = self.page == len(HELP_PAGES) - 1
        self.page_label.label  = f"{self.page+1}/{len(HELP_PAGES)}"

    @discord.ui.button(label="◀", style=discord.ButtonStyle.grey)
    async def prev_btn(self, interaction: discord.Interaction, _):
        self.page -= 1; self._update_buttons()
        await interaction.response.edit_message(embed=_build_help_embed(self.page), view=self)

    @discord.ui.button(label="1/5", style=discord.ButtonStyle.grey, disabled=True)
    async def page_label(self, interaction: discord.Interaction, _):
        await interaction.response.defer()

    @discord.ui.button(label="▶", style=discord.ButtonStyle.grey)
    async def next_btn(self, interaction: discord.Interaction, _):
        self.page += 1; self._update_buttons()
        await interaction.response.edit_message(embed=_build_help_embed(self.page), view=self)


@tree.command(name="help", description="Show all commands (paginated)")
async def help_cmd(interaction: discord.Interaction):
    view = HelpView()
    await interaction.response.send_message(embed=_build_help_embed(0), view=view, ephemeral=True)

# ── Poll System ────────────────────────────────────────────────────────
_POLL_EMOJIS = ["🇦", "🇧", "🇨", "🇩", "🇪", "🇫", "🇬", "🇭", "🇮", "🇯"]
_poll_tasks: dict[int, asyncio.Task] = {}

@tree.command(name="poll", description="Create a timed poll")
@app_commands.describe(question="Poll question", option1="First option", option2="Second option",
                       option3="Third option (optional)", option4="Fourth option (optional)",
                       option5="Fifth option (optional)", duration="Duration in minutes (default: 5)")
async def poll_cmd(interaction: discord.Interaction, question: str, option1: str, option2: str,
                   option3: str | None = None, option4: str | None = None, option5: str | None = None,
                   duration: int = 5):
    if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
    await interaction.response.defer()
    if not interaction.guild:
        return await interaction.followup.send("Server only.", ephemeral=True)
    opts = [o for o in (option1, option2, option3, option4, option5) if o]
    if len(opts) < 2:
        return await interaction.followup.send("At least 2 options required.", ephemeral=True)
    if len(opts) > 10:
        return await interaction.followup.send("Maximum 10 options.", ephemeral=True)
    ends_at = int((datetime.now(UTC) + timedelta(minutes=duration)).timestamp())
    e = discord.Embed(title="📊 " + question, color=0x3498db,
                      description=f"Poll ends <t:{ends_at}:R>\n\n" +
                      "\n".join(f"{_POLL_EMOJIS[i]} {opt}" for i, opt in enumerate(opts)))
    e.set_footer(text=f"By {interaction.user.display_name}")
    msg = await interaction.followup.send(embed=e)
    for i in range(len(opts)):
        await msg.add_reaction(_POLL_EMOJIS[i])
    async def _end_poll():
        await asyncio.sleep(duration * 60)
        try:
            msg = await msg.channel.fetch_message(msg.id)
        except:
            return
        results = {}
        for r in msg.reactions:
            if r.emoji in _POLL_EMOJIS[:len(opts)]:
                results[r.emoji] = r.count - 1
        total = sum(results.values()) or 1
        lines = []
        for i, opt in enumerate(opts):
            emoji = _POLL_EMOJIS[i]
            count = results.get(emoji, 0)
            bar_len = int(count / total * 15)
            lines.append(f"{emoji} {opt}: {'█'*bar_len}{'░'*(15-bar_len)} {count} ({int(count/total*100)}%)")
        e2 = discord.Embed(title=f"📊 Poll Results: {question}", color=0x2ecc71,
                           description="\n".join(lines))
        e2.set_footer(text=f"Total votes: {total}")
        try:
            await msg.edit(embed=e2)
        except:
            pass
    _poll_tasks[msg.id] = asyncio.create_task(_end_poll())

# ── Reminder System ────────────────────────────────────────────────────
_reminder_tasks: dict[str, asyncio.Task] = {}

def _parse_duration(text: str) -> int | None:
    text = text.strip().lower()
    import re as _re
    m = _re.match(r"(\d+)\s*(s|sec|seconds?|m|min|minutes?|h|hours?|d|days?)$", text)
    if not m:
        return None
    val = int(m.group(1))
    unit = m.group(2)[0]
    multipliers = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return val * multipliers.get(unit, 1)

@tree.command(name="remind", description="Set a personal reminder")
@app_commands.describe(duration="e.g. 30s, 5m, 1h, 2d", text="Reminder message")
async def remind_cmd(interaction: discord.Interaction, duration: str, text: str):
    await interaction.response.defer(ephemeral=True)
    seconds = _parse_duration(duration)
    if not seconds or seconds < 10:
        return await interaction.followup.send("Invalid duration. Use e.g. `30s`, `5m`, `1h`, `2d` (min 10s).", ephemeral=True)
    if seconds > 86400 * 30:
        return await interaction.followup.send("Max 30 days.", ephemeral=True)
    remind_ts = int((datetime.now(UTC) + timedelta(seconds=seconds)).timestamp())
    key = f"{interaction.user.id}_{int(time.time())}"
    await interaction.followup.send(f"✅ I'll remind you <t:{remind_ts}:R>", ephemeral=True)
    async def _remind():
        await asyncio.sleep(seconds)
        try:
            user = interaction.user
            e = discord.Embed(title="⏰ Reminder", description=text, color=0xf1c40f)
            e.set_footer(text=f"Set <t:{int(datetime.now(UTC).timestamp())}:R>")
            await user.send(embed=e)
        except:
            pass
        _reminder_tasks.pop(key, None)
    _reminder_tasks[key] = asyncio.create_task(_remind())


# ===========================================================================
# COOKIE SYSTEM
# ===========================================================================

COOKIE_COOLDOWN = 7200  # 2 hours in seconds

COOKIE_PHRASES = [
    "{} gave {} a warm, freshly baked cookie! 🍪",
    "{} handed {} a delicious chocolate chip cookie! 🍪",
    "{} tossed {} a cookie! Catch! 🍪",
    "{} baked a cookie just for {}! How sweet! 🍪",
    "{} surprised {} with a cookie out of nowhere! 🍪",
    "{} shared a cookie with {}! Sharing is caring! 🍪",
    "{} gave {} a giant cookie! Hope you're hungry! 🍪",
    "{} slipped a cookie into {}'s pocket when they weren't looking! 🍪",
    "{} and {} are now cookie buddies! 🍪",
    "{} awarded {} a gourmet cookie! 🍪",
]


def _load_cookie_data() -> dict:
    return _load_cookie_data_db()


def _save_cookie_data(data: dict) -> None:
    _save_cookie_data_db(data)


@tree.command(name="cookie", description="Give a cookie to someone or check your cookie count")
@app_commands.describe(member="Who gets the cookie (leave empty to check your count)")
async def cookie(interaction: discord.Interaction, member: discord.Member | None = None):
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message("Server only.", ephemeral=True)
        return

    data = _load_cookie_data()
    cookies = data.setdefault("cookies", {})
    uid = str(interaction.user.id)

    if member is None:
        entry = cookies.get(uid, {"given": 0})
        await interaction.response.send_message(
            f"You have given **{entry['given']}** cookie(s) so far! 🍪",
            ephemeral=True,
        )
        return

    if member.id == interaction.user.id:
        await interaction.response.send_message("You can't give a cookie to yourself!", ephemeral=True)
        return

    if member.bot:
        await interaction.response.send_message("Bots don't eat cookies!", ephemeral=True)
        return

    entry = cookies.setdefault(uid, {"given": 0, "last_give": 0})
    now = datetime.now(UTC).timestamp()
    remaining = COOKIE_COOLDOWN - (now - entry.get("last_give", 0))

    if remaining > 0:
        next_ok = int(entry.get("last_give", 0) + COOKIE_COOLDOWN)
        await interaction.response.send_message(
            f"You can give another cookie <t:{next_ok}:R>.",
            ephemeral=True,
        )
        return

    entry["given"] += 1
    entry["last_give"] = now
    entry["username"] = str(interaction.user)
    _save_cookie_data(data)

    phrase = random.choice(COOKIE_PHRASES).format(interaction.user.mention, member.mention)
    await interaction.response.send_message(phrase)


# ===========================================================================
# ENTRY POINT
# ===========================================================================
bot.run(TOKEN)