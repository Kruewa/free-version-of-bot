"""Key activation system — per-guild license key check. Each key can be used on one server only."""
from __future__ import annotations

import discord
from discord import app_commands

from config import VALID_KEYS
from core_db import is_guild_activated_db, is_key_used_db, activate_guild_db, save_keys, load_keys


def reset_activations() -> None:
    save_keys({"activated": {}, "used_keys": {}})


def is_guild_activated(guild_id: int) -> bool:
    return is_guild_activated_db(guild_id)


def is_key_used(key: str) -> int | None:
    return is_key_used_db(key)


def activate_guild(guild_id: int, key: str) -> None:
    activate_guild_db(guild_id, key)


def register_key_commands(tree: app_commands.CommandTree) -> None:
    @tree.command(name="key", description="Activate the bot for this server with your license key")
    @app_commands.describe(key="Your license key")
    async def key_cmd(interaction: discord.Interaction, key: str):
        if not interaction.guild:
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return

        if is_guild_activated(interaction.guild.id):
            await interaction.response.send_message(
                "✅ This server is already activated. All commands are unlocked.",
                ephemeral=True,
            )
            return

        key = key.strip()
        if key not in VALID_KEYS:
            await interaction.response.send_message(
                "❌ Invalid license key. Please check the key and try again.",
                ephemeral=True,
            )
            return

        used_on = is_key_used(key)
        if used_on is not None:
            await interaction.response.send_message(
                "❌ This license key is already in use on another server. Each key can only be used once.",
                ephemeral=True,
            )
            return

        activate_guild(interaction.guild.id, key)
        await interaction.response.send_message(
            "✅ **License key accepted!** All commands are now unlocked for this server.",
            ephemeral=False,
        )
