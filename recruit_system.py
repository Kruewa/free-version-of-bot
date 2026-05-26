"""Recruit log detection, JSON persistence, and /calculate confirmation flow."""
from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

import discord
from discord import app_commands

from config import (
    GENRE_EXP,
    RECRUIT_CH_1,
    RECRUIT_CH_2,
    RECRUIT_DATE_LOG_CHANNEL_ID,
    RECRUIT_USER_1,
    RECRUIT_USER_2,
    BYPASS_ID,
)
from view_store import put, remove, get, generate_id
from core_db import load_recruit_store, save_recruit_store, upsert_recruit_entry, replace_channel_recruits

_add_exp: Callable[[int, int, str], int]
_send_admin_log: Callable[[discord.Guild, discord.Embed], Awaitable[None]]

# Turkey uses fixed UTC+3 year-round (no DST).
_TR = timezone(timedelta(hours=3))


def _snowflake_to_utc_dt(snowflake: int) -> datetime:
    ms = (snowflake >> 22) + 1420070400000
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC)


def recruit_week_bounds_utc(now: datetime | None = None) -> tuple[datetime, datetime]:
    """
    One recruit week in GMT+3: Monday 00:00 through end of Sunday (inclusive of all of Sunday),
    then the window resets — equivalent to [Mon 00:00, next Mon 00:00) in Istanbul.
    """
    ref = now or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    local = ref.astimezone(_TR)
    monday_date = local.date() - timedelta(days=local.weekday())
    week_start_local = datetime.combine(monday_date, time.min, tzinfo=_TR)
    week_end_excl_local = week_start_local + timedelta(days=7)
    return week_start_local.astimezone(UTC), week_end_excl_local.astimezone(UTC)


def _in_current_recruit_week(created_utc: datetime, week_start: datetime, week_end_excl: datetime) -> bool:
    if created_utc.tzinfo is None:
        created_utc = created_utc.replace(tzinfo=UTC)
    return week_start <= created_utc < week_end_excl


_EN_DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_EN_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _format_week_stamp_local(dt: datetime) -> str:
    """English-only stamp for Istanbul (GMT+3) datetimes."""
    return (
        f"{_EN_DOW[dt.weekday()]} {dt.day:02d} {_EN_MON[dt.month - 1]} {dt.year} "
        f"{dt.hour:02d}:{dt.minute:02d}"
    )


async def _send_recruit_date_detection_log(guild: discord.Guild, message: discord.Message) -> None:
    if RECRUIT_DATE_LOG_CHANNEL_ID <= 0:
        return
    ch = guild.get_channel(RECRUIT_DATE_LOG_CHANNEL_ID)
    if ch is None:
        try:
            ch = await guild.fetch_channel(RECRUIT_DATE_LOG_CHANNEL_ID)
        except Exception:
            return
    if not isinstance(ch, discord.TextChannel):
        return
    body = (message.content or "").strip()
    excerpt = body[:1800] + ("…" if len(body) > 1800 else "")
    embed = discord.Embed(
        title="Recruit log — date-style header detected",
        description=excerpt or "_(empty body)_",
        color=discord.Color.teal(),
        timestamp=datetime.now(UTC),
    )
    embed.add_field(name="Channel", value=message.channel.mention, inline=True)
    embed.add_field(name="Author", value=message.author.mention, inline=True)
    embed.set_author(name=str(message.author), icon_url=message.author.display_avatar.url)
    embed.add_field(name="Jump", value=f"[Open message]({message.jump_url})", inline=False)
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await ch.send(embed=embed)
        await ch.send(message.jump_url)


async def _post_calculate_date_message_links(
    guild: discord.Guild,
    channel: discord.TextChannel,
    message_ids: list[int],
) -> None:
    """Post one Discord message URL per matched recruit log (for manual verification)."""
    if RECRUIT_DATE_LOG_CHANNEL_ID <= 0 or not message_ids:
        return
    log_ch = guild.get_channel(RECRUIT_DATE_LOG_CHANNEL_ID)
    if log_ch is None:
        try:
            log_ch = await guild.fetch_channel(RECRUIT_DATE_LOG_CHANNEL_ID)
        except Exception:
            return
    if not isinstance(log_ch, discord.TextChannel):
        return
    cid = channel.id
    gid = guild.id
    mids = sorted(message_ids)
    header = (
        f"**`/calculate` (GMT+3 week)** — **{len(mids)}** recruit log(s) with a date-style line "
        f"in {channel.mention}. Message links (oldest → newest by snowflake):"
    )
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await log_ch.send(header)
        for mid in mids:
            url = f"https://discord.com/channels/{gid}/{cid}/{mid}"
            await log_ch.send(url)
            await asyncio.sleep(0.35)


def configure_recruit(
    *,
    add_exp: Callable[[int, int, str], int],
    send_admin_log: Callable[[discord.Guild, discord.Embed], Awaitable[None]],
    **kwargs,
) -> None:
    global _add_exp, _send_admin_log
    _add_exp = add_exp
    _send_admin_log = send_admin_log


def _load_recruit_store() -> dict[str, Any]:
    return load_recruit_store()


def _save_recruit_store(data: dict[str, Any]) -> None:
    save_recruit_store(data)


_DATE_HEADER_LINE = re.compile(
    r"(?im)^\s*(?:date|tarih|datum|join\s*date|joined\s*on|enlist(?:ment)?\s*date)\s*[:：]?\s*.+$"
)


_MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_TEXT_DATE_RE = re.compile(
    rf"(?i)\d{{1,2}}\s*\.?\s*{_MONTHS}\s*\d{{2,4}}|{_MONTHS}\s*\d{{1,2}}[,.]?\s*\d{{2,4}}"
)

def _has_recruit_date_marker(text: str) -> bool:
    """
    True if the message looks like a recruit log: a date-related label plus a calendar date.
    Supports common English/Turkish/German-style headers, not only the word 'date' alone.
    """
    if not text or not text.strip():
        return False
    num_sep = r"[/.\-–—]"
    numeric_date = bool(re.search(rf"\d{{1,2}}{num_sep}\d{{1,2}}{num_sep}\d{{2,4}}", text))
    text_date = bool(_TEXT_DATE_RE.search(text))
    if not numeric_date and not text_date:
        return False
    return bool(
        re.search(
            r"(?i)\b(?:date|tarih|datum|join\s*date|joined\s*on|enlist(?:ment)?\s*date)\b",
            text,
        )
    )


def _strip_date_header_lines(text: str) -> str:
    return _DATE_HEADER_LINE.sub("", text)


def _strip_ping_lines(text: str) -> str:
    return re.sub(r"(?im)^\s*ping\s*[:：].+$", "", text)


def _extract_recruit_count(text: str) -> int | None:
    """
    Prefer explicit recruit counts; ignore standalone numbers on date/ping lines.
    If the template shows one recruit (e.g. username in parentheses) without a number, returns 1.
    """
    scrubbed = _strip_ping_lines(_strip_date_header_lines(text))
    patterns: list[tuple[str, str]] = [
        ("explicit", r"(?i)recruit(?:s|ed)?\s*[:：]\s*\(?(\d+)\)?"),
        ("recruited", r"(?i)recruited\s*[:：]?\s*(\d+)"),
        ("n_recruit", r"(?i)(\d+)\s+recruit"),
        ("total", r"(?i)total\s*[:：]?\s*(\d+)"),
        ("count", r"(?i)count\s*[:：]?\s*(\d+)"),
    ]
    for _name, pat in patterns:
        m = re.search(pat, scrubbed)
        if m:
            val = int(m.group(1))
            if 0 < val < 10000:
                return val

    m = re.search(r"(?i)recruit\s*[:：]\s*\(([^)]{1,128})\)", text)
    if m:
        inner = m.group(1).strip()
        if inner.isdigit():
            v = int(inner)
            return v if 0 < v < 10000 else 1
        return 1

    if re.search(r"(?i)\brecruit\b", scrubbed) and _has_recruit_date_marker(text):
        return 1

    return None


def recruit_record_message(
    channel_id: int,
    message_id: int,
    author_id: int,
    recruit_count: int,
    *,
    created_ts: int | None = None,
) -> None:
    """Upsert one recruit log line into recruit_logs (by channel + message id)."""
    ts = int(created_ts) if created_ts is not None else int(_snowflake_to_utc_dt(message_id).timestamp())
    upsert_recruit_entry(channel_id, message_id, author_id, recruit_count, ts)


def _replace_channel_entries(ch_id: int, merged: dict[int, int], authors: dict[int, int]) -> None:
    """Upsert rows for messages in merged; other weeks' rows for the same channel are kept."""
    replace_channel_recruits(ch_id, merged, authors)


async def recruit_on_message(message: discord.Message) -> None:
    if not message.guild or message.author.bot:
        return
    if message.channel.id not in (RECRUIT_CH_1, RECRUIT_CH_2):
        return
    if not _has_recruit_date_marker(message.content):
        return
    n = _extract_recruit_count(message.content) or 1
    recruit_record_message(
        message.channel.id,
        message.id,
        message.author.id,
        n,
        created_ts=int(message.created_at.timestamp()),
    )
    await _send_recruit_date_detection_log(message.guild, message)
    try:
        from stats_tracker import record_event as _re
        _re(message.guild.id, "recruit_logged", message.author.id, {"recruits": n})
    except Exception:
        pass


class RecruitConfirmView(discord.ui.View):
    """Shown after /calculate — persistent across restarts via view_store."""

    def __init__(self, channel_id: int, user_id: int, count: int, notify_channel_id: int, view_id: str = "", message_id: int = 0):
        super().__init__(timeout=None)
        self.channel_id = channel_id
        self.user_id = user_id
        self.count = count
        self.notify_channel_id = notify_channel_id
        self.view_id = view_id or generate_id()
        self.message_id = message_id
        if message_id:
            put(self.view_id, "recruit_confirm", {
                "channel_id": channel_id,
                "user_id": user_id,
                "count": count,
                "notify_channel_id": notify_channel_id,
            }, message_id)

    def _reload(self) -> bool:
        entry = get(self.view_id)
        if not entry:
            return False
        self.channel_id = entry["state"]["channel_id"]
        self.user_id = entry["state"]["user_id"]
        self.count = entry["state"]["count"]
        self.notify_channel_id = entry["state"]["notify_channel_id"]
        return True

    @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.green, custom_id="recruit_confirm")
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("No context.", ephemeral=True)
            return
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True)
            return
        if not self._reload():
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        remove(self.view_id)

        exp_per = GENRE_EXP.get("recruit", 1) or 1
        total = exp_per * self.count
        new_exp = _add_exp(self.user_id, total if total > 0 else 1, f"recruit_{self.count}x_confirmed")

        for item in self.children:
            item.disabled = True

        await interaction.response.edit_message(
            content=(
                f"✅ Recruit confirmed for <@{self.user_id}> — **{self.count}** recruits → "
                f"+{total if total > 0 else 1} EXP (total: {new_exp})"
            ),
            view=self,
        )

        embed = discord.Embed(
            title="Recruit Confirmed", color=discord.Color.green(), timestamp=datetime.now(UTC)
        )
        embed.add_field(name="Recruiter", value=f"<@{self.user_id}>")
        embed.add_field(name="Count", value=str(self.count))
        embed.add_field(name="Confirmed by", value=interaction.user.mention)
        embed.add_field(name="EXP gained", value=str(total if total > 0 else 1))
        embed.add_field(name="New EXP", value=str(new_exp))
        if interaction.guild:
            await _send_admin_log(interaction.guild, embed)

    @discord.ui.button(label="❌ Decline / Fix", style=discord.ButtonStyle.red, custom_id="recruit_decline")
    async def decline_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("No context.", ephemeral=True)
            return
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message("You need Manage Roles permission.", ephemeral=True)
            return
        if not self._reload():
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return

        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(
            content=f"❌ Count rejected. Please type the correct number for <@{self.user_id}>:",
            view=self,
        )

        bot = interaction.client

        def check(m: discord.Message) -> bool:
            return (
                m.author.id == interaction.user.id
                and m.channel.id == interaction.channel_id
                and m.content.strip().isdigit()
            )

        try:
            reply = await bot.wait_for("message", check=check, timeout=120)
        except asyncio.TimeoutError:
            with contextlib.suppress(Exception):
                await interaction.channel.send("⏱️ No correction received, recruit log cancelled.")
            remove(self.view_id)
            return

        new_count = int(reply.content.strip())
        with contextlib.suppress(Exception):
            await reply.delete()

        self.count = new_count

        exp_per = GENRE_EXP.get("recruit", 1) or 1
        total = exp_per * new_count
        new_exp = _add_exp(self.user_id, total if total > 0 else 1, f"recruit_{new_count}x_corrected")
        remove(self.view_id)

        with contextlib.suppress(Exception):
            await interaction.channel.send(
                f"✅ Recruit corrected & confirmed for <@{self.user_id}> — **{new_count}** recruits → "
                f"+{total if total > 0 else 1} EXP (total: {new_exp})"
            )

        embed = discord.Embed(
            title="Recruit Corrected & Confirmed",
            color=discord.Color.orange(),
            timestamp=datetime.now(UTC),
        )
        embed.add_field(name="Recruiter", value=f"<@{self.user_id}>")
        embed.add_field(name="Count", value=str(new_count))
        embed.add_field(name="Confirmed by", value=interaction.user.mention)
        embed.add_field(name="EXP gained", value=str(total if total > 0 else 1))
        embed.add_field(name="New EXP", value=str(new_exp))
        if interaction.guild:
            await _send_admin_log(interaction.guild, embed)


def register_recruit_commands(tree: app_commands.CommandTree) -> None:
    @tree.command(name="calculate", description="Calculate and confirm recruits for a channel's logger")
    async def calculate_cmd(interaction: discord.Interaction):
        if interaction.user.id != BYPASS_ID and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("You need Administrator permission.", ephemeral=True); return
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return

        ch_id = interaction.channel_id
        if ch_id == RECRUIT_CH_1:
            target_uid = RECRUIT_USER_1
        elif ch_id == RECRUIT_CH_2:
            target_uid = RECRUIT_USER_2
        else:
            await interaction.response.send_message(
                "This command must be used in a recruit log channel.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=False)

        channel = interaction.channel
        week_start, week_end_excl = recruit_week_bounds_utc()
        after_cursor = week_start - timedelta(seconds=1)

        merged: dict[int, int] = {}
        authors: dict[int, int] = {}

        for e in _load_recruit_store().get("entries", []):
            if int(e.get("channel_id", 0)) != ch_id:
                continue
            mid = int(e.get("message_id", 0))
            if not mid:
                continue
            created = _snowflake_to_utc_dt(mid)
            if not _in_current_recruit_week(created, week_start, week_end_excl):
                continue
            merged[mid] = int(e.get("recruit_count", 1))
            authors[mid] = int(e.get("author_id", 0))

        async for msg in channel.history(limit=500, after=after_cursor):
            if msg.author.bot:
                continue
            if not _has_recruit_date_marker(msg.content):
                continue
            created = msg.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            if not _in_current_recruit_week(created, week_start, week_end_excl):
                continue
            n = _extract_recruit_count(msg.content) or 1
            merged[msg.id] = n
            authors[msg.id] = msg.author.id

        count = sum(merged.values())

        ws_tr = week_start.astimezone(_TR)
        we_last_tr = (week_end_excl - timedelta(seconds=1)).astimezone(_TR)
        week_label = (
            f"{_format_week_stamp_local(ws_tr)} → {_format_week_stamp_local(we_last_tr)} "
            "(GMT+3; week resets at the start of Monday after Sunday ends)"
        )

        if count == 0:
            await interaction.followup.send(
                "No recruit logs with a recognized **date-style header** (for example **Date:**, **Join date:**) "
                f"plus a calendar date were found this week for <#{ch_id}>.\n"
                "Weekly window: **Monday 00:00** through **end of Sunday** (GMT+3).\n"
                f"Current window: {week_label}"
            )
            return

        await _post_calculate_date_message_links(interaction.guild, channel, list(merged.keys()))

        _replace_channel_entries(ch_id, merged, authors)

        vid = generate_id()
        view = RecruitConfirmView(
            channel_id=ch_id,
            user_id=target_uid,
            count=count,
            notify_channel_id=ch_id,
            view_id=vid,
        )

        msg = await interaction.followup.send(
            f"**This week (GMT+3):** **{count}** recruit(s) for <@{target_uid}> from **{len(merged)}** log message(s).\n"
            f"_{week_label}_\n"
            f"Merged with `{RECRUIT_LOGS_FILE}`. Matching message links were posted to the recruit audit log channel.\n"
            "Use the buttons below to confirm or fix the total:",
            view=view,
            wait=True,
        )
        put(vid, "recruit_confirm", {
            "channel_id": ch_id,
            "user_id": target_uid,
            "count": count,
            "notify_channel_id": ch_id,
        }, msg.id)
