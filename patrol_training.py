"""Patrol and training log wizard: multi-step channel flow and log channel posts."""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import re
import sqlite3
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiohttp
import discord
from discord import app_commands

from config import PATROL_LOG_CHANNEL_ID, TRAINING_LOG_CHANNEL_ID, BYPASS_ID, ADMIN_LOG_CHANNEL_ID
from view_store import put, remove, get, generate_id

# Injected from bot after startup (avoids circular imports)
_add_exp: Callable[[int, int, str], int]
_send_admin_log: Callable[[discord.Guild, discord.Embed], Awaitable[None]]
_XP_SET_ROLES: list[int]

_CORE_DB = Path(os.getenv("CORE_DB_PATH", str(Path(__file__).parent / "core.db")))


def _save_event_log(data: dict) -> int:
    conn = sqlite3.connect(str(_CORE_DB))
    try:
        conn.execute("""INSERT INTO event_logs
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
        conn.commit()
        return conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    finally:
        conn.close()


def _give_attendee_exp(session: dict, guild: discord.Guild, event_log_id: int = 0) -> list[str]:
    """Give 1 XP to each attendee who doesn't have XP/TXP/QXP set roles. Returns list of user IDs who got XP."""
    raw = session.get("attendees", "")
    ids = re.findall(r"<@!?(\d+)>", raw)
    given = []
    ts = int(time.time())
    conn = sqlite3.connect(str(_CORE_DB))
    try:
        for uid_str in ids:
            member = guild.get_member(int(uid_str))
            if not member:
                continue
            if any(role.id in _XP_SET_ROLES for role in member.roles):
                continue
            _add_exp(int(uid_str), 1, "attendee_patrol_training")
            conn.execute(
                "INSERT INTO logs (user, user_id, type, amount, timestamp, logged_by, logged_by_id) VALUES (?,?,?,?,?,?,?)",
                (str(member), int(uid_str), "Xp", 1, ts, "event_auto", 0)
            )
            given.append(uid_str)
        conn.commit()
    finally:
        conn.close()
    return given


def _log_to_admin(guild: discord.Guild, title: str, lines: list[str], color: int = 0x5865F2):
    """Send a log embed to ADMIN_LOG_CHANNEL_ID."""
    import discord as _d
    ch = guild.get_channel(ADMIN_LOG_CHANNEL_ID) if ADMIN_LOG_CHANNEL_ID else None
    if not ch:
        try:
            from bot import bot as _bot
            ch = _bot.get_channel(ADMIN_LOG_CHANNEL_ID) if ADMIN_LOG_CHANNEL_ID else None
        except:
            pass
    if not ch:
        return
    with contextlib.suppress(Exception):
        from discord import Embed, Color as _C
        embed = Embed(title=title, description="\n".join(lines), color=_C.from_str(f"#{color:06x}"), timestamp=datetime.now(UTC))
        import asyncio as _a
        _a.ensure_future(ch.send(embed=embed))


def _add_event_xp_log_entry(user_id: int, user_name: str, amount: int, reason: str):
    """Add an Xp entry to the logs table."""
    conn = sqlite3.connect(str(_CORE_DB))
    try:
        conn.execute(
            "INSERT INTO logs (user, user_id, type, amount, timestamp, logged_by, logged_by_id) VALUES (?,?,?,?,?,?,?)",
            (user_name, user_id, "Xp", amount, int(time.time()), reason, 0)
        )
        conn.commit()
    finally:
        conn.close()


def _process_event_confirm(guild_id: int, event_log_id: int, confirmed_by: str) -> dict:
    """Process event confirm: give XP to attendees + logger. Returns summary dict."""
    conn = sqlite3.connect(str(_CORE_DB))
    try:
        row = conn.execute("SELECT * FROM event_logs WHERE id=?", (event_log_id,)).fetchone()
        if not row:
            return {"error": "Event log not found"}
        if row["confirmed"]:
            return {"error": "Already confirmed"}

        # Parse attendee IDs from attendees field
        attendee_ids = re.findall(r"<@!?(\d+)>", row["attendees"])
        logger_id = row["logged_by_id"]
        logger_name = row["logged_by_name"]
        event_type = row["event_type"]
        log_type = row["log_type"]
        ts = int(time.time())

        given = []
        for uid_str in attendee_ids:
            uid = int(uid_str)
            _add_exp(uid, 1, f"{log_type}_attendee_confirm")
            conn.execute(
                "INSERT INTO logs (user, user_id, type, amount, timestamp, logged_by, logged_by_id) VALUES (?,?,?,?,?,?,?)",
                (f"User {uid}", uid, "Xp", 1, ts, f"event_confirm_{event_log_id}", 0)
            )
            given.append(uid_str)

        # Also give XP to the logger
        _add_exp(logger_id, 1, f"{log_type}_logger_confirm")
        conn.execute(
            "INSERT INTO logs (user, user_id, type, amount, timestamp, logged_by, logged_by_id) VALUES (?,?,?,?,?,?,?)",
            (logger_name or f"User {logger_id}", logger_id, "Xp", 1, ts, f"event_confirm_{event_log_id}", 0)
        )

        # Mark confirmed
        conn.execute("UPDATE event_logs SET confirmed=1, confirmed_by=? WHERE id=?", (confirmed_by, event_log_id))
        conn.commit()

        return {"status": "confirmed", "attendees_given": len(given), "logger_id": logger_id,
                "event_type": event_type, "event_id": event_log_id}
    finally:
        conn.close()


def _process_event_delete(guild_id: int, event_log_id: int) -> dict:
    """Process event delete: revoke XP from attendees + logger. Returns summary dict."""
    conn = sqlite3.connect(str(_CORE_DB))
    try:
        row = conn.execute("SELECT * FROM event_logs WHERE id=?", (event_log_id,)).fetchone()
        if not row:
            return {"error": "Event log not found"}

        attendee_ids = re.findall(r"<@!?(\d+)>", row["attendees"])
        logger_id = row["logged_by_id"]
        logger_name = row["logged_by_name"]
        event_type = row["event_type"]
        log_type = row["log_type"]
        was_confirmed = row["confirmed"]
        ts = int(time.time())

        revoked = []
        for uid_str in attendee_ids:
            uid = int(uid_str)
            _add_exp(uid, -1, f"{log_type}_attendee_revoke")
            conn.execute(
                "INSERT INTO logs (user, user_id, type, amount, timestamp, logged_by, logged_by_id) VALUES (?,?,?,?,?,?,?)",
                (f"User {uid}", uid, "Xp", -1, ts, f"event_revoke_{event_log_id}", 0)
            )
            revoked.append(uid_str)

        # Also revoke logger XP if was confirmed
        if was_confirmed:
            _add_exp(logger_id, -1, f"{log_type}_logger_revoke")
            conn.execute(
                "INSERT INTO logs (user, user_id, type, amount, timestamp, logged_by, logged_by_id) VALUES (?,?,?,?,?,?,?)",
                (logger_name or f"User {logger_id}", logger_id, "Xp", -1, ts, f"event_revoke_{event_log_id}", 0)
            )

        # Delete the event log row
        conn.execute("DELETE FROM event_logs WHERE id=?", (event_log_id,))
        conn.commit()

        return {"status": "deleted", "attendees_revoked": len(revoked), "logger_id": logger_id,
                "event_type": event_type, "event_id": event_log_id, "was_confirmed": was_confirmed,
                "message_link": row["message_link"]}
    finally:
        conn.close()


def configure_patrol_training(
    *,
    add_exp: Callable[[int, int, str], int],
    send_admin_log: Callable[[discord.Guild, discord.Embed], Awaitable[None]],
    xp_set_roles: list[int] | None = None,
    **kwargs,
) -> None:
    global _add_exp, _send_admin_log, _XP_SET_ROLES
    _add_exp = add_exp
    _send_admin_log = send_admin_log
    _XP_SET_ROLES = xp_set_roles or []


patrol_sessions: dict[int, dict[str, Any]] = {}

MENTION_RE = re.compile(r"<@!?(\d+)>")
ID_RE = re.compile(r"<@!?(\d+)>")
DATE_RE = re.compile(r"^\d{2}/\d{2}/(\d{2}|\d{4})$")

DEFAULT_DIVISION = "[SEA] Aerial Aggressor Squadron"

STEP_ORDER_PATROL = ["host", "cohost", "attendees", "pass", "link", "date", "ss"]
# Same as patrol, then training-only fields. host_pick = buttons; host_mention = after "Someone else".
STEP_ORDER_TRAINING = [
    "host_pick",
    "host_mention",
    "cohost",
    "attendees",
    "pass",
    "link",
    "date",
    "duration",
    "map_name",
    "base",
    "ss",
]

TRAINING_BUTTON_STEPS = frozenset({"host_pick", "base"})

STEP_PROMPTS_PATROL = {
    "host": "**Step 1/7 — Host**\n> Mention **one person** with `@`.",
    "cohost": "**Step 2/7 — Co-host**\n> Mention **one person** with `@`, or type `no`.",
    "attendees": "**Step 3/7 — Attendees**\n> Mention all attendees with `@`.",
    "pass": "**Step 4/7 — Pass**\n> Type `all` or mention people who passed with `@`.",
    "link": "**Step 5/7 — Link to Event**\n> Paste the Discord message link.",
    "date": "**Step 6/7 — Date**\n> Format: `DD/MM/YY` or `DD/MM/YYYY` — example: `30/04/26` or `30/04/2026`",
    "ss": "**Step 7/7 — Screenshot**\n> Upload the screenshot as a **file attachment** (required).",
}

STEP_PROMPTS_TRAINING = {
    "host_mention": "**Who is the host?**\n> Mention exactly **one** person with `@`. If you add more than one mention, you will be asked to try again.",
    "cohost": "**Co-host**\n> Mention **one person** with `@`, or type `no`.",
    "attendees": "**Attendees**\n> Mention all attendees with `@`.",
    "pass": "**Pass**\n> Type `all` or mention people who passed with `@`.",
    "link": "**Link to event**\n> Paste the Discord message link.",
    "date": "**Date**\n> Format: `DD/MM/YY` or `DD/MM/YYYY` — example: `30/04/26` or `30/04/2026`",
    "duration": "**Duration**\n> Minutes only (whole number). Example: `36` is logged as **36 Minutes** (no conversion to hours).",
    "map_name": "**Map name**\n> Type the map name.",
    "ss": "**Screenshot**\n> Upload a **file attachment** only (required). Links are not accepted.",
}


def count_mentions(text: str) -> int:
    return len(MENTION_RE.findall(text))


def extract_ids_from_mentions(text: str) -> list[str]:
    return ID_RE.findall(text)


def build_patrol_plain_text(session: dict, author: discord.Member) -> str:
    event_type = session.get("event_type", "Patrol")
    lines = [
        f"{event_type} over",
        "",
        f"host: {session.get('host', '—')}",
        f"co-host: {session.get('cohost', '—')}",
        f"attendees: {session.get('attendees', '—')}",
        f"pass: {session.get('pass', '—')}",
        "",
        f"division: {DEFAULT_DIVISION}",
        f"link to event: {session.get('link', '—')}",
        f"date: {session.get('date', '—')}",
        f"5+ attendees: {session.get('five_plus', 'no')}",
        "",
        f"Logged by: {author.mention}",
    ]
    return "\n".join(lines)


def build_training_plain_text(session: dict, author: discord.Member) -> str:
    """Same layout as patrol, with duration, map name, and base before 5+ attendees."""
    event_type = session.get("event_type", "Training")
    mins = int(session.get("duration_minutes", 0) or 0)
    duration_line = f"{mins} Minutes" if mins > 0 else "—"
    lines = [
        f"{event_type} over",
        "",
        f"host: {session.get('host', '—')}",
        f"co-host: {session.get('cohost', '—')}",
        f"attendees: {session.get('attendees', '—')}",
        f"pass: {session.get('pass', '—')}",
        "",
        f"division: {DEFAULT_DIVISION}",
        f"link to event: {session.get('link', '—')}",
        f"date: {session.get('date', '—')}",
        f"duration: {duration_line}",
        f"map name: {session.get('map_name', '—')}",
        f"base: {session.get('base', '—')}",
        f"5+ attendees: {session.get('five_plus', 'no')}",
        "",
        f"Logged by: {author.mention}",
    ]
    return "\n".join(lines)


def build_copy_text(session: dict) -> str:
    if session.get("log_type") == "training":
        mins = int(session.get("duration_minutes", 0) or 0)
        duration_line = f"{mins} Minutes" if mins > 0 else "—"
        return (
            f"{session.get('event_type', 'Training')} over\n\n"
            f"division: {DEFAULT_DIVISION}\n"
            f"link to event: {session.get('link', '—')}\n"
            f"date: {session.get('date', '—')}\n"
            f"duration: {duration_line}\n"
            f"map name: {session.get('map_name', '—')}\n"
            f"base: {session.get('base', '—')}\n"
            f"5+ attendees: {session.get('five_plus', 'no')}\n"
        )
    event_type = session.get("event_type", "Patrol")
    return (
        f"{event_type} over\n\n"
        f"division: {DEFAULT_DIVISION}\n"
        f"link to event: {session.get('link', '—')}\n"
        f"date: {session.get('date', '—')}\n"
        f"5+ attendees: {session.get('five_plus', 'no')}\n"
    )


def build_participants_text(session: dict) -> str:
    ids = extract_ids_from_mentions(session.get("attendees", ""))
    return ", ".join(ids) if ids else "No attendee IDs found."


async def _download_attachment_to_session(session: dict, att: discord.Attachment) -> None:
    session["ss_url"] = att.url
    session["ss_proxy"] = att.proxy_url
    session["ss_filename"] = att.filename or "screenshot.png"
    session["ss_bytes"] = None
    for url_try in (att.url, att.proxy_url):
        if not url_try:
            continue
        try:
            async with aiohttp.ClientSession() as http:
                async with http.get(url_try, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                    if resp.status == 200:
                        session["ss_bytes"] = await resp.read()
                        break
        except Exception:
            continue


async def _send_training_prompt(
    channel: discord.TextChannel, owner_id: int, session: dict[str, Any], step: str
) -> discord.Message:
    if step == "host_pick":
        return await channel.send(
            "**Who is the host?**\n> Use the buttons below.",
            view=TrainingHostWhoView(owner_id),
        )
    if step == "base":
        return await channel.send(
            "**Base**\n> Use the buttons below.",
            view=TrainingBaseView(owner_id),
        )
    text = STEP_PROMPTS_TRAINING.get(step)
    if not text:
        raise KeyError(f"Missing training prompt for step {step!r}")
    return await channel.send(text)


def _shared_field_error(session: dict, step: str, content: str) -> str | None:
    """cohost, attendees, pass, link, date — same rules as patrol. Returns error message or None if OK."""
    if step == "cohost":
        if content.lower() == "no":
            session["cohost"] = "no"
        elif count_mentions(content) == 1:
            session["cohost"] = content
        else:
            return "Mention **one person** with `@` or type `no`."
        return None
    if step == "attendees":
        n = count_mentions(content)
        if n == 0:
            return "Mention at least one attendee with `@`."
        session["attendees"] = content
        session["attendee_count"] = n
        return None
    if step == "pass":
        if not content:
            return "Type `all` or mention people with `@`."
        session["pass"] = content
        return None
    if step == "link":
        if "discord.com/channels/" not in content:
            return "Please paste a valid Discord message link."
        session["link"] = content
        return None
    if step == "date":
        if not DATE_RE.match(content):
            return "Wrong format. Use `DD/MM/YY` or `DD/MM/YYYY` — example: `30/04/26`"
        session["date"] = content
        return None
    return f"Unknown step {step!r}"


async def _advance_training_after_base_button(interaction: discord.Interaction, owner_id: int, label: str) -> None:
    session = patrol_sessions.get(owner_id)
    if not session or session.get("log_type") != "training":
        await interaction.response.send_message("Session expired or invalid.", ephemeral=True)
        return
    if session.get("channel_id") != interaction.channel_id or session.get("step") != "base":
        await interaction.response.send_message("This prompt is no longer active.", ephemeral=True)
        return

    channel = interaction.channel
    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message("Use a text channel.", ephemeral=True)
        return

    await interaction.response.edit_message(content=label, view=None)

    step_order = STEP_ORDER_TRAINING
    idx = step_order.index("base")
    next_step = step_order[idx + 1]
    session["step"] = next_step

    old_id = session.get("prompt_msg_id")
    if old_id and old_id != interaction.message.id:
        with contextlib.suppress(Exception):
            await (await channel.fetch_message(old_id)).delete()

    new_prompt = await _send_training_prompt(channel, owner_id, session, next_step)
    session["prompt_msg_id"] = new_prompt.id


class TrainingHostWhoView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=None)
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("This is not your session.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Me", style=discord.ButtonStyle.green, custom_id="train_host_me")
    async def me_btn(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = patrol_sessions.get(self.author_id)
        if not session or session.get("step") != "host_pick":
            await interaction.response.send_message("This prompt is no longer active.", ephemeral=True)
            return
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("You must use this in a server.", ephemeral=True)
            return

        session["host"] = interaction.user.mention
        session["step"] = "cohost"
        await interaction.response.edit_message(content=STEP_PROMPTS_TRAINING["cohost"], view=None)
        session["prompt_msg_id"] = interaction.message.id

    @discord.ui.button(label="Someone else", style=discord.ButtonStyle.blurple, custom_id="train_host_other")
    async def someone_else_btn(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = patrol_sessions.get(self.author_id)
        if not session or session.get("step") != "host_pick":
            await interaction.response.send_message("This prompt is no longer active.", ephemeral=True)
            return

        session["step"] = "host_mention"
        await interaction.response.edit_message(content=STEP_PROMPTS_TRAINING["host_mention"], view=None)
        session["prompt_msg_id"] = interaction.message.id


class TrainingBaseView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=None)
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("This is not your session.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="yes", style=discord.ButtonStyle.green, custom_id="train_base_yes")
    async def yes_btn(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = patrol_sessions.get(self.author_id)
        if not session or session.get("step") != "base":
            await interaction.response.send_message("This prompt is no longer active.", ephemeral=True)
            return
        session["base"] = "yes"
        await _advance_training_after_base_button(interaction, self.author_id, "✅ **Base:** yes")

    @discord.ui.button(label="no", style=discord.ButtonStyle.grey, custom_id="train_base_no")
    async def no_btn(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        session = patrol_sessions.get(self.author_id)
        if not session or session.get("step") != "base":
            await interaction.response.send_message("This prompt is no longer active.", ephemeral=True)
            return
        session["base"] = "no"
        await _advance_training_after_base_button(interaction, self.author_id, "✅ **Base:** no")


class PatrolConfirmView(discord.ui.View):
    def __init__(self, logger_uid: int, copy_text: str, participants_text: str, view_id: str = ""):
        super().__init__(timeout=None)
        self.logger_uid = logger_uid
        self.copy_text = copy_text
        self.participants_text = participants_text
        self.view_id = view_id or generate_id()
        self._confirmed = False

    def _reload(self) -> bool:
        entry = get(self.view_id)
        if not entry:
            return False
        self.logger_uid = entry["state"]["logger_uid"]
        self.copy_text = entry["state"].get("copy_text", "")
        self.participants_text = entry["state"].get("participants_text", "")
        return True

    @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.green, custom_id="patrol_confirm_btn")
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("No context.", ephemeral=True)
            return
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True)
            return
        if not self._reload():
            await interaction.response.send_message("Already confirmed.", ephemeral=True)
            return
        if self._confirmed:
            await interaction.response.send_message("Already confirmed.", ephemeral=True)
            return
        self._confirmed = True
        remove(self.view_id)
        button.disabled = True
        button.label = "✅ Confirmed"
        for item in self.children:
            item.disabled = True
        new_exp = _add_exp(self.logger_uid, 1, "patrol_confirmed")
        log_embed = discord.Embed(
            title="Patrol Confirmed", color=discord.Color.green(), timestamp=datetime.now(UTC)
        )
        log_embed.add_field(name="Logger", value=f"<@{self.logger_uid}>")
        log_embed.add_field(name="Confirmed by", value=interaction.user.mention)
        log_embed.add_field(name="New EXP", value=str(new_exp))
        if interaction.guild:
            await _send_admin_log(interaction.guild, log_embed)
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(
            f"✅ Confirmed! <@{self.logger_uid}> +1 EXP (total: {new_exp})", ephemeral=False
        )
        if interaction.guild:
            try:
                from stats_tracker import record_event as _re
                _re(interaction.guild.id, "patrol_confirmed", self.logger_uid)
            except Exception:
                pass

    @discord.ui.button(label="📋 Copy", style=discord.ButtonStyle.blurple, custom_id="patrol_copy_btn")
    async def copy_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(f"```\n{self.copy_text}\n```", ephemeral=True)

    @discord.ui.button(label="👥 Participants", style=discord.ButtonStyle.grey, custom_id="patrol_participants_btn")
    async def participants_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            f"Participant IDs:\n```\n{self.participants_text}\n```", ephemeral=True
        )


async def handle_patrol_message(message: discord.Message) -> None:
    session = patrol_sessions.get(message.author.id)
    if not session or session.get("channel_id") != message.channel.id:
        return
    step = session["step"]
    content = message.content.strip()
    channel = message.channel

    is_training = session.get("log_type") == "training"
    step_prompts = STEP_PROMPTS_TRAINING if is_training else STEP_PROMPTS_PATROL
    step_order = STEP_ORDER_TRAINING if is_training else STEP_ORDER_PATROL

    error: str | None = None

    if is_training and step in TRAINING_BUTTON_STEPS:
        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await message.delete()
        await channel.send(
            f"{message.author.mention} Use the **buttons** on the bot message above for this step.",
            delete_after=12,
        )
        return

    if step == "ss":
        if message.attachments:
            await _download_attachment_to_session(session, message.attachments[0])
            if session.get("ss_bytes") is None:
                error = "Could not download the attachment. Try another image or format."
        else:
            error = "You must upload the screenshot as a **file attachment** (links are not accepted)."

        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await message.delete()
    else:
        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await message.delete()

        if is_training:
            if step == "host_mention":
                n = count_mentions(content)
                if n == 0:
                    error = "You must mention exactly **one** person with `@` for the host."
                elif n > 1:
                    error = "Only **one** @ mention is allowed for the host. Remove extra mentions and try again."
                else:
                    session["host"] = content
            elif step == "duration":
                if not content.isdigit():
                    error = "Send minutes as a whole number only (e.g. `36`)."
                else:
                    n = int(content)
                    if n < 1 or n > 10080:
                        error = "Use a realistic minute count (1–10080)."
                    else:
                        session["duration_minutes"] = n
            elif step == "map_name":
                if len(content) < 1:
                    error = "Please enter a map name."
                else:
                    session["map_name"] = content
            elif step in ("cohost", "attendees", "pass", "link", "date"):
                error = _shared_field_error(session, step, content)
        else:
            if step == "host":
                if count_mentions(content) != 1:
                    error = "Please mention **exactly one person** with `@`."
                else:
                    session["host"] = content
            elif step in ("cohost", "attendees", "pass", "link", "date"):
                err = _shared_field_error(session, step, content)
                if err:
                    error = err

    if error:
        old_id = session.get("prompt_msg_id")
        if old_id:
            with contextlib.suppress(Exception):
                await (await channel.fetch_message(old_id)).delete()
        if is_training and step in TRAINING_BUTTON_STEPS:
            new_prompt = await _send_training_prompt(channel, message.author.id, session, step)
        elif is_training and step in STEP_PROMPTS_TRAINING:
            new_prompt = await channel.send(f"❌ {error}\n\n{STEP_PROMPTS_TRAINING[step]}")
        else:
            new_prompt = await channel.send(f"❌ {error}\n\n{step_prompts[step]}")
        session["prompt_msg_id"] = new_prompt.id
        return

    idx = step_order.index(step)
    next_step = step_order[idx + 1] if idx + 1 < len(step_order) else None
    session["step"] = next_step or "done"

    old_id = session.get("prompt_msg_id")
    if old_id:
        with contextlib.suppress(Exception):
            await (await channel.fetch_message(old_id)).delete()

    if next_step:
        if is_training:
            new_prompt = await _send_training_prompt(channel, message.author.id, session, next_step)
        else:
            new_prompt = await channel.send(step_prompts[next_step])
        session["prompt_msg_id"] = new_prompt.id
    else:
        session["five_plus"] = "5+" if session.get("attendee_count", 0) >= 5 else "no"
        await finish_patrol_log(message, session)


async def finish_patrol_log(message: discord.Message, session: dict[str, Any]) -> None:
    author = message.author
    patrol_sessions.pop(author.id, None)

    log_type = session.get("log_type", "patrol")
    if log_type == "training":
        plain_text = build_training_plain_text(session, author)
    else:
        plain_text = build_patrol_plain_text(session, author)
    copy_text = build_copy_text(session)
    participants_text = build_participants_text(session)
    event_type = session.get("event_type", "Patrol" if log_type == "patrol" else "Training")

    target_channel_id = PATROL_LOG_CHANNEL_ID if log_type == "patrol" else TRAINING_LOG_CHANNEL_ID
    guild = message.guild
    if guild is None:
        return
    log_channel = guild.get_channel(target_channel_id)
    if not log_channel:
        try:
            log_channel = await guild.fetch_channel(target_channel_id)
        except Exception:
            err = await message.channel.send("❌ Log channel not found!")
            await asyncio.sleep(6)
            with contextlib.suppress(Exception):
                await err.delete()
            return

    ss_bytes = session.get("ss_bytes")
    ss_filename = session.get("ss_filename", "screenshot.png")
    sent = False

    if ss_bytes:
        try:
            msg = await log_channel.send(
                plain_text,
                file=discord.File(fp=io.BytesIO(ss_bytes), filename=ss_filename),
            )
            sent = True
        except Exception as err:
            print(f"SS send from bytes failed: {err}")

    if not sent:
        msg = await log_channel.send(
            plain_text + "\n\n*(No screenshot file could be sent — please re-run the log and attach an image.)*"
        )

    # Save to event_logs DB
    mins = int(session.get("duration_minutes", 0) or 0)
    _save_event_log({
        "guild_id": guild.id,
        "log_type": log_type,
        "event_type": event_type,
        "host": session.get("host", ""),
        "cohost": session.get("cohost", ""),
        "attendees": session.get("attendees", ""),
        "pass_field": session.get("pass", ""),
        "link": session.get("link", ""),
        "date": session.get("date", ""),
        "duration": f"{mins} Minutes" if mins > 0 else "",
        "map_name": session.get("map_name", ""),
        "base": session.get("base", ""),
        "logged_by_id": author.id,
        "logged_by_name": str(author),
        "message_link": msg.jump_url if msg else "",
    })

    # Auto-give 1 XP to attendees (without XP set perms)
    given = _give_attendee_exp(session, guild)
    if given:
        print(f"[event_log] Auto XP given to {len(given)} attendees: {given}")

    with contextlib.suppress(Exception):
        reply_ch = message.channel
        confirm = await reply_ch.send(f"✅ {author.mention} Log sent to <#{target_channel_id}>!")
        await asyncio.sleep(6)
        with contextlib.suppress(Exception):
            await confirm.delete()


class EventTypeView(discord.ui.View):
    def __init__(self, author_id: int, log_type: str):
        super().__init__(timeout=None)
        self.author_id = author_id
        self.log_type = log_type

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("This is not your session.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Patrol", style=discord.ButtonStyle.blurple)
    async def patrol_btn(self, interaction: discord.Interaction, _):
        await self._start(interaction, "Patrol")

    @discord.ui.button(label="Event", style=discord.ButtonStyle.grey)
    async def event_btn(self, interaction: discord.Interaction, _):
        await self._start(interaction, "Event")

    async def _start(self, interaction: discord.Interaction, event_type: str):
        self.stop()
        step_prompts = STEP_PROMPTS_PATROL
        await interaction.response.edit_message(content=step_prompts["host"], view=None)
        msg = await interaction.original_response()
        patrol_sessions[interaction.user.id] = {
            "event_type": event_type,
            "log_type": self.log_type,
            "step": "host",
            "channel_id": interaction.channel_id,
            "prompt_msg_id": msg.id,
        }


class TrainingTypeView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=None)
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("This is not your session.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Training", style=discord.ButtonStyle.green)
    async def training_btn(self, interaction: discord.Interaction, _):
        await self._start(interaction, "Training")

    @discord.ui.button(label="Event", style=discord.ButtonStyle.grey)
    async def event_btn(self, interaction: discord.Interaction, _):
        await self._start(interaction, "Event")

    async def _start(self, interaction: discord.Interaction, event_type: str):
        self.stop()
        await interaction.response.edit_message(
            content="**Who is the host?**\n> Use the buttons below.",
            view=TrainingHostWhoView(interaction.user.id),
        )
        msg = await interaction.original_response()
        patrol_sessions[interaction.user.id] = {
            "event_type": event_type,
            "log_type": "training",
            "channel_id": interaction.channel_id,
            "step": "host_pick",
            "prompt_msg_id": msg.id,
        }


def register_patrol_training_commands(tree: app_commands.CommandTree) -> None:
    @tree.command(name="patrol", description="Start a patrol/event log")
    async def patrol_cmd(interaction: discord.Interaction):
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return
        patrol_sessions.pop(interaction.user.id, None)
        await interaction.response.send_message(
            "**Select log type:**",
            view=EventTypeView(interaction.user.id, log_type="patrol"),
        )

    @tree.command(name="training", description="Start a training/event log")
    async def training_cmd(interaction: discord.Interaction):
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True); return
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return
        patrol_sessions.pop(interaction.user.id, None)
        await interaction.response.send_message(
            "**Select log type:**",
            view=TrainingTypeView(interaction.user.id),
        )
