"""Slash /search — deep member dossier with heuristic community-rules hints (English only)."""
from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import discord
from discord import app_commands
from discord.utils import escape_markdown

from config import WARNS_FILE, BLACKLIST_FILE, LOGS_FILE, EXP_FILE, BYPASS_ID
from core_db import load_json_replacement

COMMUNITY_RULES_DOC = (
    "https://docs.google.com/document/d/1R7gvch_Li0clbiN0Sk16t9NhZ26-5Khq1eTDPsY9aRs/edit"
)

# Sampling caps (Discord has no total message count API — these are partial samples).
_MAX_TEXT_CHANNELS = 18
_MAX_HISTORY_PER_CHANNEL = 280
_HISTORY_SEMAPHORE = 4
_MAX_WARNABLE_HITS_TOTAL = 24
_MAX_MATCHES_PER_MESSAGE = 4


@dataclass(frozen=True)
class _WarnRule:
    """Human-readable rule tag + one or more regex patterns (case-insensitive)."""

    label: str
    patterns: tuple[str, ...]


# Heuristic pool: SEA Discord rules (1–10) + community rules (11–19) spirit. Not exhaustive; many false positives/negatives.
_WARN_RULES: tuple[_WarnRule, ...] = (
    _WarnRule(
        "Discord Rule 1 — NSFW / sexualized / disturbing",
        (
            r"\b(?:nsfw|nudes?|naked|porn|porno|hentai|onlyfans|rule\s*34|r34|erp|sex\s*tape)\b",
            r"\b(?:blowjob|handjob|cumshot|dildo|vibrator|orgy|gangbang)\b",
            r"\b(?:loli|shota)\b",
            r"\b(?:gore|guro|snuff)\s*(?:video|pic|porn)?\b",
            r"\bfurry\s*(?:porn|nsfw|yiff)\b",
        ),
    ),
    _WarnRule(
        "Discord Rule 3 — spam / flood",
        (
            r"(.)\1{12,}",
            r"(?:\b(?:lol|lmao|w|owo)\b\s*){8,}",
            r"\bwall\s*of\s*text\b",
        ),
    ),
    _WarnRule(
        "Discord Rule 4 — unauthorized advertising",
        (
            r"\bjoin\s+(?:my|our)\s+(?:server|discord|dc|group)\b",
            r"\b(?:advertising|promoting)\s+(?:my|our)\s+(?:group|game|server)\b",
            r"(?:discord\.gg|dsc\.gg)/[a-z0-9]+\s*(?:join|nitro|free)",
            r"\bfree\s+nitro\b",
            r"\bnitro\s*generator\b",
        ),
    ),
    _WarnRule(
        "Discord Rule 5 — sensitive topics (religion/politics flame)",
        (
            r"\b(?:kill\s+all|death\s+to)\s+(?:muslims?|jews?|christians?|atheists?)\b",
            r"\b(?:hitler|nazi|holocaust)\s+(?:was\s+right|did\s+nothing\s+wrong)\b",
        ),
    ),
    _WarnRule(
        "Discord Rule 8 — harassment / bullying",
        (
            r"\b(?:fuck|screw)\s+(?:you|u|off)\b",
            r"\bfuck\s+your\s+mother\b",
            r"\bfuck\s+(?:yo|your)\s+mom\b",
            r"\b(?:kill|murder)\s+(?:yourself|urself|your\s+self)\b",
            r"\b(?:kys|neck\s*yourself)\b",
            r"\b(?:hope\s+you\s+die|die\s+in\s+a\s+fire|go\s+die)\b",
            r"\b(?:ugliest|stupidest)\s+(?:person|retard)\b",
            r"\b(?:fatass|landwhale|whore|slut)\b",
            r"\bretard(?:ed)?\b",
        ),
    ),
    _WarnRule(
        "Discord Rule 9 — privacy / doxxing",
        (
            r"\b(?:doxx?|doxing)\b",
            r"\b(?:leak(?:ed)?|post)\s+(?:your|his|her)\s+(?:ip|face|address|password)\b",
            r"\b(?:ip\s*grabber|ip\s*logger|grab\s*ips)\b",
            r"\b(?:swatting|swat\s*him|swat\s*her)\b",
        ),
    ),
    _WarnRule(
        "Rule 11 — discrimination / slurs (heuristic)",
        (
            r"\b(?:n[i1]gg[ae]r|n[i1]gga|faggot|fag(?!\w)|tranny|dyke)\b",
            r"\b(?:ching\s*chong|chink|raghead|towelhead)\b",
            r"\b(?:go\s+back\s+to\s+your\s+country|speak\s+english\s+or\s+leave)\b",
            r"\b(?:rape\s+you|raping)\b",
        ),
    ),
    _WarnRule(
        "Rule 12 — harmful content / malware / screamers",
        (
            r"\b(?:ear\s*rape|earrape)\b",
            r"\b(?:pc\s*crash|crash\s*your\s*pc|virus|ransomware|keylogger)\b",
            r"\b(?:malware|trojan|stealer)\b",
            r"\.exe\b(?!\s*(?:is|was|has)\b)",
            r"\b(?:free\s*vbucks|free\s*robux)\s*(?:generator|hack)\b",
        ),
    ),
    _WarnRule(
        "Rule 13 / 10 — alternate accounts",
        (
            r"\b(?:my|this\s+is\s+my)\s+alt\b",
            r"\b(?:ban\s*evad|evad(?:e|ing)\s+ban|on\s+my\s+alt)\b",
            r"\b(?:second|backup)\s+discord\s+account\b",
        ),
    ),
    _WarnRule(
        "Rule 15 — toxicity toward community or staff",
        (
            r"\b(?:mods?|admins?|staff)\s+(?:are|is)\s+(?:trash|dogshit|shit|useless|corrupt)\b",
            r"\b(?:fuck)\s+(?:the\s+)?(?:mods?|admins?|staff|officers?|owners?)\b",
            r"\b(?:this\s+)?(?:server|community)\s+(?:is\s+)?(?:trash|dead|dogshit)\b",
        ),
    ),
    _WarnRule(
        "Rule 16 — self-harm encouragement / threats",
        (
            r"\b(?:cut\s+yourself|slit\s+your\s+wrists?)\b",
            r"\b(?:drink\s+bleach|hang\s+yourself)\b",
            r"\b(?:end\s+it\s+all|unalive\s+yourself)\b",
        ),
    ),
    _WarnRule(
        "Rule 17 / 18 — abusive or spam pings (heuristic)",
        (
            r"<@&\d+>\s*<@&\d+>\s*<@&\d+>",
            r"(?:<@!?\d+>\s*){5,}",
            r"\b(?:ghost\s*ping|spam\s*ping|mass\s*ping)\b",
        ),
    ),
    _WarnRule(
        "Rule 19 — sexualized minor / condo-type content (Roblox)",
        (
            r"\bcondo\s*(?:game|games)?\b",
            r"\b(?:roblox)\s+sex\b",
            r"\b(?:consent|age)\s*bypass\b",
            r"\b(?:c\.p|child\s*porn|minor\s*sex)\b",
        ),
    ),
    _WarnRule(
        "Roblox / Discord ToS references (Rule 14 spirit)",
        (
            r"\b(?:tos\s*violation|breaking\s*tos|against\s*discord\s*tos)\b",
            r"\b(?:exploit|executor)\s*(?:script|download)\b",
        ),
    ),
)

_COMPILED_RULE_PATTERNS: list[tuple[str, re.Pattern[str]]] = []
for wr in _WARN_RULES:
    for pat in wr.patterns:
        try:
            _COMPILED_RULE_PATTERNS.append((wr.label, re.compile(pat, re.IGNORECASE)))
        except re.error:
            continue


def configure_user_search(**kwargs) -> None:
    pass


def _load_json(path: str, default: Any) -> Any:
    return load_json_replacement(path, default)


def _fmt_dt(dt: datetime | None) -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _account_age_risk(created: datetime | None) -> str | None:
    if created is None:
        return None
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    age = datetime.now(UTC) - created
    if age.days < 3:
        return "Very new Discord account (< 3 days) — higher alt / ban-evasion risk (heuristic)."
    if age.days < 14:
        return "Discord account under two weeks old — mild elevated risk (heuristic)."
    return None


def _find_warnable_spans(text: str) -> list[tuple[int, int, str, str]]:
    """Return (start, end, rule_label, matched_text) for non-overlapping-ish matches."""
    if not text or not text.strip():
        return []
    spans: list[tuple[int, int, str, str]] = []
    used: list[tuple[int, int]] = []

    def overlaps(a0: int, a1: int, b0: int, b1: int) -> bool:
        return not (a1 <= b0 or b1 <= a0)

    for rule, rx in _COMPILED_RULE_PATTERNS:
        for m in rx.finditer(text):
            s, e = m.start(), m.end()
            if any(overlaps(s, e, u0, u1) for u0, u1 in used):
                continue
            spans.append((s, e, rule, m.group(0)))
            used.append((s, e))
    spans.sort(key=lambda x: x[0])
    return spans


def _snippet_with_highlight(text: str, start: int, end: int, pad: int = 72) -> str:
    """Context window around match; match shown in **bold** (markdown), rest escaped."""
    lo = max(0, start - pad)
    hi = min(len(text), end + pad)
    chunk = text[lo:hi]
    rs = start - lo
    re_ = end - lo
    pre_c = chunk[:rs]
    mid_c = chunk[rs:re_]
    post_c = chunk[re_:]
    prefix = ("…" if lo > 0 else "") + escape_markdown(pre_c)
    mid = escape_markdown(mid_c)
    suffix = escape_markdown(post_c) + ("…" if hi < len(text) else "")
    return f"{prefix}**{mid}**{suffix}"


def _scan_profile_warnables(blob: str) -> list[str]:
    """Short bullet lines for nickname/activity/blob (no message links)."""
    spans = _find_warnable_spans(blob)
    lines: list[str] = []
    seen_rule: set[str] = set()
    for s, e, rule, _mt in spans[:12]:
        if rule in seen_rule:
            continue
        seen_rule.add(rule)
        lines.append(f"• **{rule}** — `{_snippet_with_highlight(blob, s, e, pad=48)}`")
    return lines


async def _scan_channel_stats(
    channel: discord.TextChannel,
    target_id: int,
    sem: asyncio.Semaphore,
    hits_out: list[dict[str, str]],
) -> tuple[int, int, list[str]]:
    own = 0
    mentions = 0
    snippets: list[str] = []
    async with sem:
        try:
            async for msg in channel.history(limit=_MAX_HISTORY_PER_CHANNEL):
                if msg.author.bot:
                    continue
                if msg.author.id == target_id:
                    own += 1
                    if msg.content and len(snippets) < 40:
                        snippets.append(msg.content[:400])
                    if (
                        msg.content
                        and len(hits_out) < _MAX_WARNABLE_HITS_TOTAL
                        and msg.guild
                    ):
                        spans = _find_warnable_spans(msg.content)
                        added = 0
                        for s, e, rule, _mt in spans:
                            if len(hits_out) >= _MAX_WARNABLE_HITS_TOTAL:
                                break
                            if added >= _MAX_MATCHES_PER_MESSAGE:
                                break
                            hits_out.append(
                                {
                                    "rule": rule,
                                    "snippet": _snippet_with_highlight(msg.content, s, e),
                                    "link": str(msg.jump_url),
                                    "channel": f"#{channel.name}",
                                    "matched": escape_markdown(msg.content[s:e]),
                                }
                            )
                            added += 1
                if msg.raw_mentions and target_id in msg.raw_mentions:
                    mentions += 1
                elif msg.content and re.search(rf"<@!?{target_id}>", msg.content):
                    mentions += 1
        except (discord.Forbidden, discord.HTTPException):
            return 0, 0, []
    return own, mentions, snippets


def _build_warnable_embed(hits: list[dict[str, str]]) -> discord.Embed | None:
    if not hits:
        return None
    emb = discord.Embed(
        title="Warnable content (sampled messages)",
        description=(
            "Automated pattern scan on **recent messages from this user only** in a limited channel sample. "
            "Not proof of a violation — staff must read context and "
            f"[full rules]({COMMUNITY_RULES_DOC})."
        ),
        color=discord.Color.dark_red(),
        timestamp=datetime.now(UTC),
    )
    for i, h in enumerate(hits[:6], 1):
        val = (
            f"**Rule:** {h['rule']}\n"
            f"**Channel:** {h['channel']}\n"
            f"**Excerpt:** {h['snippet']}\n"
            f"**Jump:** [Open message]({h['link']})"
        )
        if len(val) > 1020:
            val = val[:1017] + "…"
        emb.add_field(name=f"Hit {i}", value=val, inline=False)
    if len(hits) > 6:
        emb.set_footer(text=f"+ {len(hits) - 6} more hits omitted (showing 6). Total: {len(hits)}.")
    return emb


def register_user_search_commands(tree: app_commands.CommandTree) -> None:
    @tree.command(
        name="search",
        description="Deep profile dossier for a user ID (logger / inspector role only)",
    )
    @app_commands.describe(
        user_id="Discord user ID — paste the full number as text (required; slash integers cannot fit snowflakes)"
    )
    async def search_cmd(interaction: discord.Interaction, user_id: str):
        if not interaction.guild:
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        if interaction.user.id != BYPASS_ID and not (interaction.user.guild_permissions.view_audit_log or interaction.user.guild_permissions.administrator):
            await interaction.response.send_message(
                "You need the **View Audit Log** permission to use this command.", ephemeral=True
            )
            return
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return

        raw = (user_id or "").strip()
        if not raw.isdigit():
            await interaction.response.send_message(
                "Enter a valid Discord user ID: **digits only** (copy the ID from Discord; do not use spaces or mentions).",
                ephemeral=True,
            )
            return
        if len(raw) < 15 or len(raw) > 22:
            await interaction.response.send_message(
                "That ID length does not look like a Discord snowflake (expected about 17–20 digits).",
                ephemeral=True,
            )
            return
        target_id = int(raw)

        await interaction.response.defer(ephemeral=True)

        guild = interaction.guild
        bot_member = guild.me
        assert bot_member is not None

        try:
            user = await interaction.client.fetch_user(target_id)
        except discord.NotFound:
            await interaction.followup.send("No Discord user exists with that ID.", ephemeral=True)
            return
        except discord.HTTPException as e:
            await interaction.followup.send(f"Failed to fetch user: `{e}`", ephemeral=True)
            return

        member: discord.Member | None = guild.get_member(target_id)
        if member is None:
            with contextlib.suppress(discord.NotFound, discord.HTTPException):
                member = await guild.fetch_member(target_id)

        text_channels = [
            c
            for c in guild.text_channels
            if c.permissions_for(bot_member).read_message_history
            and c.permissions_for(bot_member).view_channel
        ][: _MAX_TEXT_CHANNELS]

        warn_hits: list[dict[str, str]] = []
        sem = asyncio.Semaphore(_HISTORY_SEMAPHORE)
        tasks = [_scan_channel_stats(c, target_id, sem, warn_hits) for c in text_channels]
        results = await asyncio.gather(*tasks) if tasks else []

        total_msgs = sum(r[0] for r in results)
        total_mentions = sum(r[1] for r in results)
        all_snips: list[str] = []
        for _o, _m, sn in results:
            all_snips.extend(sn)

        profile_blob_parts: list[str] = []
        if member:
            profile_blob_parts.append(member.display_name or "")
            profile_blob_parts.append(member.name or "")
            if member.nick:
                profile_blob_parts.append(member.nick)
            for a in member.activities or []:
                profile_blob_parts.append(getattr(a, "name", "") or "")
                profile_blob_parts.append(str(getattr(a, "details", "") or ""))
                profile_blob_parts.append(str(getattr(a, "state", "") or ""))
        profile_blob_parts.append(user.name or "")
        profile_blob_parts.append(getattr(user, "global_name", None) or "")
        profile_blob_parts.extend(all_snips[:35])
        blob = "\n".join(p for p in profile_blob_parts if p)

        profile_warn_lines = _scan_profile_warnables(blob)

        warns_raw = _load_json(WARNS_FILE, {})
        gid = str(guild.id)
        mid = str(target_id)
        user_warns = []
        if isinstance(warns_raw, dict):
            user_warns = warns_raw.get(gid, {}).get(mid, []) or []

        bl = _load_json(BLACKLIST_FILE, {})
        is_bl = isinstance(bl, dict) and str(target_id) in bl

        exp_raw = _load_json(EXP_FILE, {})
        exp_entry = exp_raw.get(str(target_id), {}) if isinstance(exp_raw, dict) else {}
        exp_total = int(exp_entry.get("exp", 0)) if isinstance(exp_entry, dict) else 0

        logs_list = _load_json(LOGS_FILE, [])
        recv = 0
        given = 0
        if isinstance(logs_list, list):
            for row in logs_list:
                if not isinstance(row, dict):
                    continue
                if row.get("user_id") == target_id:
                    recv += 1
                if row.get("logged_by_id") == target_id:
                    given += 1

        e1 = discord.Embed(
            title="User dossier (inspector)",
            color=discord.Color.red() if is_bl else discord.Color.dark_teal(),
            timestamp=datetime.now(UTC),
        )
        if is_bl:
            e1.add_field(
                name="⚠️ BLACKLISTED USER — EXTREME CAUTION",
                value=(
                    "This user is on the **blacklist**. Exercise **extreme caution** when interacting. "
                    "Do not trust any information they provide. Verify everything manually. "
                    "If they have dangerous permissions, consider revoking them immediately."
                ),
                inline=False,
            )
        e1.set_thumbnail(url=user.display_avatar.url)
        e1.add_field(name="User ID", value=str(target_id), inline=True)
        e1.add_field(name="Username", value=str(user), inline=True)
        gn = getattr(user, "global_name", None) or "—"
        e1.add_field(name="Global display name", value=gn, inline=True)
        e1.add_field(name="Discord account created", value=_fmt_dt(user.created_at), inline=False)
        e1.add_field(name="Bot / system", value="Yes" if user.bot else "No", inline=True)
        e1.add_field(name="Blacklisted (bot list)", value="Yes" if is_bl else "No", inline=True)
        e1.add_field(name="Recorded warns (this server)", value=str(len(user_warns)), inline=True)

        if member:
            e1.add_field(name="Server member", value="Yes", inline=True)
            e1.add_field(name="Joined server at", value=_fmt_dt(member.joined_at), inline=True)
            e1.add_field(name="Nickname", value=member.nick or "—", inline=True)
            e1.add_field(name="Top role", value=member.top_role.mention if member.top_role else "—", inline=True)
            roles = ", ".join(r.mention for r in list(reversed(member.roles[1:]))[:15]) or "—"
            if len(member.roles) > 16:
                roles += f" … (+{len(member.roles) - 16} more)"
            e1.add_field(name="Roles", value=roles[:1024], inline=False)
            e1.add_field(name="Pending (membership screening)", value="Yes" if member.pending else "No", inline=True)
            e1.add_field(name="Timed out until", value=_fmt_dt(member.timed_out_until), inline=True)
            e1.add_field(name="Boosting since", value=_fmt_dt(member.premium_since), inline=True)
            risky_perms_list = [
                name for name, v in member.guild_permissions if v
                and name in ("administrator", "manage_guild", "manage_roles",
                             "manage_channels", "manage_messages", "kick_members",
                             "ban_members", "moderate_members", "mention_everyone",
                             "manage_webhooks", "manage_threads")
            ]
            if risky_perms_list:
                perms_display = "⚠️ " + "\n⚠️ ".join(name.replace("_", " ") for name in risky_perms_list)
            else:
                perms_display = "No dangerous permissions"
            e1.add_field(name="Key permissions (risky ⚠️)", value=perms_display[:1024], inline=False)
            vs = member.voice
            if vs and vs.channel:
                e1.add_field(name="Voice channel", value=vs.channel.mention, inline=True)
                e1.add_field(name="Mute / deaf (server)", value=f"mute={vs.mute} deaf={vs.deaf}", inline=True)
            if member.flags.value:
                e1.add_field(name="Member flags", value=str(member.flags)[:900], inline=False)
        else:
            e1.add_field(name="Server member", value="**Not in this server** (or not visible to the bot).", inline=False)

        pf = user.public_flags
        if pf.value:
            e1.add_field(name="User flags", value=str(pf)[:900], inline=False)

        risk = _account_age_risk(user.created_at)
        if risk:
            e1.add_field(name="Account-age note", value=risk, inline=False)

        e1.add_field(
            name="Avatar URL",
            value=user.display_avatar.url,
            inline=False,
        )
        banner = getattr(user, "banner", None)
        if banner:
            e2.set_image(url=banner.url)
            e2.add_field(name="Profile banner URL", value=banner.url, inline=False)

        e_warn = _build_warnable_embed(warn_hits)
        embeds: list[discord.Embed] = [e1]
        if e_warn is not None:
            embeds.append(e_warn)
        await interaction.followup.send(embeds=embeds, ephemeral=True)
