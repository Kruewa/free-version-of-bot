"""Leaderboard system — goldbar/transport/pizza with buttons, amount modal, and multi-SS support."""
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiohttp
import discord
from discord import app_commands

from config import LEADERBOARD_LOG_CHANNEL_ID, BYPASS_ID
from view_store import put, remove, get, generate_id
from core_db import load_leaderboard_store, save_leaderboard_store, add_leaderboard_entry, get_leaderboard_stats

_send_admin_log: Callable[[discord.Guild, discord.Embed], Awaitable[None]]


# ── Store (SQLite via core_db) ───────────────────────────────────────────────

def _load_store() -> dict[str, Any]:
    return load_leaderboard_store()


def _save_store(data: dict[str, Any]) -> None:
    save_leaderboard_store(data)


def _record_entry(lb_type: str, user_id: int, amount: int, confirmed_by: int) -> None:
    add_leaderboard_entry(lb_type, user_id, amount, confirmed_by)


def _get_user_stats(user_id: int) -> dict[str, int]:
    return get_leaderboard_stats(user_id)


# ── Injection ─────────────────────────────────────────────────────────────────

def configure_leaderboard(
    *,
    send_admin_log: Callable[[discord.Guild, discord.Embed], Awaitable[None]],
    **kwargs,
) -> None:
    global _send_admin_log
    _send_admin_log = send_admin_log


# ── Type Buttons ─────────────────────────────────────────────────────────────

class LeaderboardTypeView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Goldbar", style=discord.ButtonStyle.secondary, emoji="🟡")
    async def goldbar_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(LeaderboardModal("goldbar"))

    @discord.ui.button(label="Transport", style=discord.ButtonStyle.secondary, emoji="🚤")
    async def transport_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(LeaderboardModal("transport"))

    @discord.ui.button(label="Pizza", style=discord.ButtonStyle.secondary, emoji="🍕")
    async def pizza_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(LeaderboardModal("pizza"))


# ── Amount Modal ─────────────────────────────────────────────────────────────

class LeaderboardModal(discord.ui.Modal, title="Leaderboard Entry"):
    def __init__(self, lb_type: str):
        super().__init__()
        self.lb_type = lb_type
        self.amount = discord.ui.TextInput(
            label="Amount",
            placeholder="e.g. 5",
            min_length=1,
            max_length=10,
            required=True,
        )
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("Server only.", ephemeral=True)
            return
        try:
            amt = int(self.amount.value.strip())
            if amt <= 0:
                raise ValueError
        except ValueError:
            await interaction.response.send_message("Invalid amount. Enter a positive number.", ephemeral=True)
            return

        await interaction.response.send_message(
            f"{interaction.user.mention} Please upload your **screenshot(s)** as file attachments below. "
            "You can upload multiple files in one message.\n\n"
            "Type `cancel` to abort.",
            ephemeral=False,
        )

        bot = interaction.client

        def check(m: discord.Message) -> bool:
            return (
                m.author.id == interaction.user.id
                and m.channel.id == interaction.channel_id
            )

        try:
            reply = await bot.wait_for("message", check=check, timeout=300)
        except asyncio.TimeoutError:
            with contextlib.suppress(Exception):
                await interaction.channel.send("⏱️ Timed out. Leaderboard entry cancelled.")
            return

        content = reply.content.strip().lower() if reply.content else ""
        if content == "cancel":
            with contextlib.suppress(Exception):
                await reply.delete()
            await interaction.channel.send("Leaderboard entry cancelled.")
            return

        attachments = reply.attachments
        if not attachments:
            await interaction.channel.send(
                "No files detected. Please run `/leaderboard` again and attach screenshot(s) this time."
            )
            return

        await interaction.channel.send(f"Downloading {len(attachments)} screenshot(s)...")

        ss_list: list[dict[str, Any]] = []
        for att in attachments:
            data = None
            for url_try in (att.url, att.proxy_url):
                if not url_try:
                    continue
                try:
                    async with aiohttp.ClientSession() as http:
                        async with http.get(url_try, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                            if resp.status == 200:
                                data = await resp.read()
                                break
                except Exception:
                    continue
            ss_list.append({
                "data": data,
                "filename": att.filename or "screenshot.png",
                "url": att.url,
            })

        with contextlib.suppress(Exception):
            await reply.delete()

        vid = generate_id()
        view = LeaderboardConfirmView(
            submitter=interaction.user,
            lb_type=self.lb_type,
            amount=amt,
            ss_list=ss_list,
            view_id=vid,
        )
        embed = discord.Embed(
            title="New Leaderboard Entry — Pending Approval",
            color=discord.Color.blue(),
            timestamp=datetime.now(UTC),
        )
        embed.add_field(name="Type", value=self.lb_type.capitalize(), inline=True)
        embed.add_field(name="Amount", value=str(amt), inline=True)
        embed.add_field(name="Submitted by", value=interaction.user.mention, inline=True)
        embed.add_field(name="Screenshots", value=f"{len(ss_list)} file(s) attached", inline=True)
        if ss_list:
            embed.add_field(name="Preview", value="\n".join(s["url"] for s in ss_list[:5]), inline=False)
        msg = await interaction.channel.send(embed=embed, view=view)
        put(vid, "leaderboard_confirm", {
            "submitter_id": interaction.user.id,
            "lb_type": self.lb_type,
            "amount": amt,
            "ss_count": len(ss_list),
        }, msg.id)


# ── Confirm / Decline ────────────────────────────────────────────────────────

EXPECTED_LOG_CHANNEL: int | None = None


async def _send_to_log_channel(
    guild: discord.Guild,
    lb_type: str,
    amount: int,
    submitter: discord.Member,
    confirmer: discord.Member,
    ss_list: list[dict[str, Any]],
) -> None:
    ch = guild.get_channel(LEADERBOARD_LOG_CHANNEL_ID)
    if ch is None:
        try:
            ch = await guild.fetch_channel(LEADERBOARD_LOG_CHANNEL_ID)
        except Exception:
            return
    if not isinstance(ch, discord.TextChannel):
        return

    text = (
        f"**Leaderboard Entry — Confirmed**\n"
        f"**Type:** {lb_type.capitalize()}\n"
        f"**Amount:** {amount}\n"
        f"**Submitted by:** {submitter.mention} ({submitter.id})\n"
        f"**Confirmed by:** {confirmer.mention} ({confirmer.id})"
    )

    files = [discord.File(fp=io.BytesIO(s["data"]), filename=s["filename"]) for s in ss_list if s["data"]]

    if files:
        for i in range(0, len(files), 10):
            batch = files[i:i + 10]
            try:
                await ch.send(text if i == 0 else "", files=batch)
            except Exception as err:
                print(f"Leaderboard log channel send failed: {err}")
    else:
        try:
            await ch.send(text + "\n\n*(No screenshot files could be attached.)*")
        except Exception as err:
            print(f"Leaderboard log channel send failed: {err}")


class LeaderboardConfirmView(discord.ui.View):
    def __init__(self, submitter: discord.Member | None, lb_type: str, amount: int,
                 ss_list: list[dict[str, Any]] | None = None, view_id: str = "",
                 submitter_id: int = 0, ss_count: int = 0):
        super().__init__(timeout=None)
        self.submitter = submitter
        self.submitter_id = submitter.id if submitter else submitter_id
        self.lb_type = lb_type
        self.amount = amount
        self.ss_list = ss_list or []
        self.ss_count = len(self.ss_list) or ss_count
        self.view_id = view_id or generate_id()
        self._done = False

    def _reload(self) -> bool:
        entry = get(self.view_id)
        if not entry:
            return False
        self.submitter_id = entry["state"]["submitter_id"]
        self.lb_type = entry["state"]["lb_type"]
        self.amount = entry["state"]["amount"]
        self.ss_count = entry["state"].get("ss_count", 0)
        self.ss_list = []
        return True

    @discord.ui.button(label="✅ Confirm", style=discord.ButtonStyle.green, custom_id="lb_confirm")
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
        if self._done:
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        self._done = True
        remove(self.view_id)

        _record_entry(self.lb_type, self.submitter_id, self.amount, interaction.user.id)

        for item in self.children:
            item.disabled = True

        embed = discord.Embed(
            title="Leaderboard Entry Confirmed",
            color=discord.Color.green(),
            timestamp=datetime.now(UTC),
        )
        embed.add_field(name="Type", value=self.lb_type.capitalize(), inline=True)
        embed.add_field(name="Amount", value=str(self.amount), inline=True)
        embed.add_field(name="Submitted by", value=f"<@{self.submitter_id}>", inline=True)
        embed.add_field(name="Confirmed by", value=interaction.user.mention, inline=True)

        await interaction.response.edit_message(embed=embed, view=self)

        if interaction.guild:
            await _send_admin_log(interaction.guild, embed)

    @discord.ui.button(label="❌ Decline", style=discord.ButtonStyle.red, custom_id="lb_decline")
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
        if self._done:
            await interaction.response.send_message("Already handled.", ephemeral=True)
            return
        self._done = True
        remove(self.view_id)

        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await interaction.response.defer()

        embed = discord.Embed(
            title="Leaderboard Entry Declined",
            color=discord.Color.red(),
            timestamp=datetime.now(UTC),
        )
        embed.add_field(name="Type", value=self.lb_type.capitalize(), inline=True)
        embed.add_field(name="Amount", value=str(self.amount), inline=True)
        embed.add_field(name="Submitted by", value=f"<@{self.submitter_id}>", inline=True)
        embed.add_field(name="Declined by", value=interaction.user.mention, inline=True)

        try:
            await interaction.edit_original_response(embed=embed, view=None)
        except Exception:
            pass

        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await interaction.followup.send(
                f"<@{self.submitter_id}> please be careful with your leaderboard entries. "
                "Double-check the amount and screenshots before submitting.",
                ephemeral=False,
            )

        if interaction.guild:
            await _send_admin_log(interaction.guild, embed)


# ── Commands ─────────────────────────────────────────────────────────────────

def register_leaderboard_commands(tree: app_commands.CommandTree) -> None:
    @tree.command(name="leaderboard", description="Add a leaderboard entry (goldbar/transport/pizza)")
    async def leaderboard_cmd(interaction: discord.Interaction):
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return
        await interaction.response.send_message(
            "Select the entry type:",
            view=LeaderboardTypeView(),
            ephemeral=False,
        )

    @tree.command(name="leaderboard_check", description="Check a user's leaderboard stats")
    @app_commands.describe(member="Member to check")
    async def leaderboard_check_cmd(interaction: discord.Interaction, member: discord.Member):
        if not interaction.guild:
            await interaction.response.send_message("Server only.", ephemeral=True)
            return
        stats = _get_user_stats(member.id)
        total = sum(stats.values())

        embed = discord.Embed(
            title=f"Leaderboard Stats — {member.display_name}",
            color=discord.Color.blue(),
            timestamp=datetime.now(UTC),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="🟡 Goldbar", value=str(stats["goldbar"]), inline=True)
        embed.add_field(name="🚤 Transport", value=str(stats["transport"]), inline=True)
        embed.add_field(name="🍕 Pizza", value=str(stats["pizza"]), inline=True)
        embed.add_field(name="Total", value=str(total), inline=False)

        await interaction.response.send_message(embed=embed, ephemeral=False)
