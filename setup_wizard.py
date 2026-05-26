"""Interactive setup system — channel, role, and message configuration."""
from __future__ import annotations

import discord
from discord import app_commands
from guild_configs import get_guild_config, update_guild_config_bulk

# (key, label, description, field_type)
# field_type: 'channel' | 'category' | 'modal' | 'role'
SETTINGS = [
    ("ticket_setup_channel",  "Ticket Button Channel",  "Where the ticket button is posted",       "channel"),
    ("ticket_category",       "Ticket Category",        "Category where ticket channels are made", "category"),
    ("ticket_log_channel",    "Ticket Log Channel",     "Where closed ticket transcripts go",      "channel"),
    ("ticket_message",        "Ticket Welcome Message",  "Message shown inside new tickets",         "modal"),
    ("patrol_log_channel",    "Patrol Log Channel",     "Patrol training logs",                    "channel"),
    ("training_log_channel",  "Training Log Channel",   "Training logs",                           "channel"),
    ("recruit_channel",       "Recruit Channel",        "Recruitment channel",                     "channel"),
    ("recruit_role",          "Recruit Role",           "Role given to new recruits",               "role"),
    ("warn_log_channel",      "Warn Log Channel",       "Warn logs",                               "channel"),
    ("admin_log_channel",     "Admin Log Channel",      "Admin action logs",                       "channel"),
    ("leaderboard_log_channel", "Leaderboard Log Channel","Leaderboard updates",                   "channel"),
    ("roblox_status_channel", "Roblox Status Channel",  "Roblox tracker status (voice channel)",    "voice"),
]

SETTING_BY_KEY = {k: (k, l, d, t) for k, l, d, t in SETTINGS}

FIELD_CHOICES = [
    app_commands.Choice(name=f"{label}", value=key)
    for key, label, _, t in SETTINGS
    if t in ("channel", "category", "voice")
]


class TicketMessageModal(discord.ui.Modal, title="Ticket Welcome Message"):
    message = discord.ui.TextInput(
        label="Welcome Message",
        style=discord.TextStyle.paragraph,
        placeholder="Click the button below to create a support ticket...",
        max_length=1000,
        required=True)

    def __init__(self, guild_id: int, current_message: str):
        super().__init__()
        self.guild_id = guild_id
        self.message.default = current_message

    async def on_submit(self, interaction: discord.Interaction):
        update_guild_config_bulk(self.guild_id, {"ticket_message": self.message.value})
        await interaction.response.send_message(
            f"✅ **Ticket Welcome Message** updated!", ephemeral=True)


class SetupSelect(discord.ui.Select):
    def __init__(self, guild: discord.Guild):
        options = []
        for key, label, desc, ftype in SETTINGS:
            cfg = get_guild_config(guild.id)
            val = cfg.get(key)
            emoji = "✅" if val else "❌"
            if ftype == "modal":
                emoji = "✅" if cfg.get("ticket_message") else "❌"
            opts_label = label[:100]
            opts_desc = (desc[:50] + "...") if len(desc) > 50 else desc
            options.append(discord.SelectOption(
                label=f"{emoji} {opts_label}", value=key,
                description=opts_desc))
        super().__init__(placeholder="Select a setting to configure...",
                         options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        key = self.values[0]
        _, label, _, ftype = SETTING_BY_KEY[key]
        cfg = get_guild_config(interaction.guild.id)
        if ftype == "modal":
            modal = TicketMessageModal(interaction.guild.id,
                                       cfg.get("ticket_message", ""))
            await interaction.response.send_modal(modal)
            return
        if ftype == "role":
            view = RolePickerView(interaction.guild, key, label, interaction.user.id)
            await interaction.response.edit_message(
                content=f"**{label}** — Select a role:",
                view=view, embed=None)
            return
        if ftype == "voice":
            view = VoicePickerView(interaction.guild, key, label, interaction.user.id)
            await interaction.response.edit_message(
                content=f"**{label}** — Select a voice channel:",
                view=view, embed=None)
            return
        is_cat = ftype == "category"
        view = ChannelPickerView(interaction.guild, key, label, is_cat,
                                 interaction.user.id)
        await interaction.response.edit_message(
            content=f"**{label}** — Select a {'category' if is_cat else 'channel'}:",
            view=view, embed=None)


class SetupView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=120)
        self.add_item(SetupSelect(guild))
        done = discord.ui.Button(label="Done", style=discord.ButtonStyle.success, row=1)
        async def done_cb(interaction: discord.Interaction):
            cfg = get_guild_config(guild.id)
            configured = sum(1 for k, _, _, _ in SETTINGS if cfg.get(k))
            total = len(SETTINGS)
            await interaction.response.edit_message(
                content=f"✅ Setup closed. **{configured}/{total}** settings configured.\n"
                        "Use `/setup` again anytime to change them.",
                view=None, embed=None)
        done.callback = done_cb
        self.add_item(done)


class ChannelPicker(discord.ui.Select):
    def __init__(self, guild: discord.Guild, key: str, label: str, is_category: bool, user_id: int):
        self._key = key
        self._label = label
        self._user_id = user_id
        channels = guild.categories if is_category else guild.text_channels
        options = []
        for ch in channels[:25]:
            options.append(discord.SelectOption(
                label=f"#{ch.name}", value=str(ch.id),
                description=f"ID: {ch.id}"))
        if not options:
            options.append(discord.SelectOption(
                label="No available channels", value="0",
                description="Create a channel first"))
        placeholder = f"Select a {'category' if is_category else 'channel'}..."
        super().__init__(placeholder=placeholder, options=options,
                         min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self._user_id:
            await interaction.response.send_message("This isn't your menu.", ephemeral=True)
            return
        ch_id = int(self.values[0])
        if ch_id == 0:
            await interaction.response.edit_message(content="❌ No channel available.", view=None)
            return
        ch = interaction.guild.get_channel(ch_id)
        update_guild_config_bulk(interaction.guild.id, {self._key: ch_id})
        await self._back_to_menu(interaction, f"✅ **{self._label}** → {ch.mention if ch else f'`{ch_id}`'}", interaction.guild)

    async def _back_to_menu(self, interaction, msg, guild):
        embed = await _build_status_embed(guild)
        await interaction.response.edit_message(
            content=msg,
            embed=embed,
            view=SetupView(guild))


class ChannelPickerView(discord.ui.View):
    def __init__(self, guild: discord.Guild, key: str, label: str, is_category: bool, user_id: int):
        super().__init__(timeout=120)
        self.add_item(ChannelPicker(guild, key, label, is_category, user_id))
        back = discord.ui.Button(label="Back", style=discord.ButtonStyle.secondary, row=1)
        async def back_cb(interaction: discord.Interaction):
            if interaction.user.id == user_id:
                embed = await _build_status_embed(guild)
                await interaction.response.edit_message(content=None, embed=embed, view=SetupView(guild))
        back.callback = back_cb
        self.add_item(back)


class VoicePicker(discord.ui.Select):
    def __init__(self, guild: discord.Guild, key: str, label: str, user_id: int):
        self._key = key
        self._label = label
        self._user_id = user_id
        channels = guild.voice_channels
        options = []
        for ch in channels[:25]:
            options.append(discord.SelectOption(
                label=f"🔊 {ch.name}", value=str(ch.id),
                description=f"ID: {ch.id}"))
        if not options:
            options.append(discord.SelectOption(
                label="No voice channels available", value="0",
                description="Create one first"))
        super().__init__(placeholder="Select a voice channel...",
                         options=options, min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self._user_id:
            await interaction.response.send_message("This isn't your menu.", ephemeral=True)
            return
        ch_id = int(self.values[0])
        if ch_id == 0:
            await interaction.response.edit_message(content="❌ No channel available.", view=None)
            return
        ch = interaction.guild.get_channel(ch_id)
        update_guild_config_bulk(interaction.guild.id, {self._key: ch_id})
        embed = await _build_status_embed(interaction.guild)
        await interaction.response.edit_message(
            content=f"✅ **{self._label}** → {ch.mention if ch else f'`{ch_id}`'}",
            embed=embed,
            view=SetupView(interaction.guild))


class VoicePickerView(discord.ui.View):
    def __init__(self, guild: discord.Guild, key: str, label: str, user_id: int):
        super().__init__(timeout=120)
        self.add_item(VoicePicker(guild, key, label, user_id))
        back = discord.ui.Button(label="Back", style=discord.ButtonStyle.secondary, row=1)
        async def back_cb(interaction: discord.Interaction):
            if interaction.user.id == user_id:
                embed = await _build_status_embed(guild)
                await interaction.response.edit_message(content=None, embed=embed, view=SetupView(guild))
        back.callback = back_cb
        self.add_item(back)


class RolePicker(discord.ui.RoleSelect):
    def __init__(self, guild: discord.Guild, key: str, label: str, user_id: int):
        self._key = key
        self._label = label
        self._user_id = user_id
        super().__init__(placeholder="Select a role...", min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self._user_id:
            await interaction.response.send_message("This isn't your menu.", ephemeral=True)
            return
        role = self.values[0]
        update_guild_config_bulk(interaction.guild.id, {self._key: role.id})
        embed = await _build_status_embed(interaction.guild)
        await interaction.response.edit_message(
            content=f"✅ **{self._label}** → {role.mention} (`{role.id}`)",
            embed=embed,
            view=SetupView(interaction.guild))


class RolePickerView(discord.ui.View):
    def __init__(self, guild: discord.Guild, key: str, label: str, user_id: int):
        super().__init__(timeout=120)
        self.add_item(RolePicker(guild, key, label, user_id))
        back = discord.ui.Button(label="Back", style=discord.ButtonStyle.secondary, row=1)
        async def back_cb(interaction: discord.Interaction):
            if interaction.user.id == user_id:
                embed = await _build_status_embed(guild)
                await interaction.response.edit_message(content=None, embed=embed, view=SetupView(guild))
        back.callback = back_cb
        self.add_item(back)


async def _build_status_embed(guild: discord.Guild) -> discord.Embed:
    cfg = get_guild_config(guild.id)
    configured = sum(1 for k, _, _, _ in SETTINGS if cfg.get(k))
    total = len(SETTINGS)
    embed = discord.Embed(
        title="⚙️ Guild Setup Wizard",
        description=f"**{configured}/{total} settings configured**",
        color=discord.Color.blue())
    for key, label, desc, ftype in SETTINGS:
        val = cfg.get(key)
        if ftype == "modal":
            text = "✅ Set" if val else "❌"
        elif ftype == "role":
            if val:
                role = guild.get_role(int(val))
                text = f"{role.mention}" if role else f"`{val}`"
            else:
                text = "❌"
        else:
            if val:
                ch = guild.get_channel(int(val))
                text = f"{ch.mention}" if ch else f"`{val}`"
            else:
                text = "❌"
        embed.add_field(name=label, value=text, inline=True)
    return embed


async def setup_commands(tree: app_commands.CommandTree):
    """Register interactive /setup, /setup-channels, and /setup-status."""

    @tree.command(name="setup", description="Interactive guild configuration wizard")
    @app_commands.checks.has_permissions(administrator=True)
    async def setup_cmd(interaction: discord.Interaction):
        embed = await _build_status_embed(interaction.guild)
        await interaction.response.send_message(embed=embed, view=SetupView(interaction.guild),
                                                ephemeral=False)

    @tree.command(name="setup-channels", description="Quick-set a channel setting by name")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        field="Which setting to configure",
        channel="The channel or category to assign"
    )
    async def setup_channels(
        interaction: discord.Interaction,
        field: str,
        channel: discord.abc.GuildChannel,
    ):
        valid_keys = {k for k, _, _, t in SETTINGS if t in ("channel", "category", "voice")}
        if field not in valid_keys:
            await interaction.response.send_message(
                "❌ Invalid field. Use `/setup` for the interactive wizard.", ephemeral=True)
            return
        _, label, _, ftype = SETTING_BY_KEY[field]
        if ftype == "category" and not isinstance(channel, discord.CategoryChannel):
            await interaction.response.send_message(
                "❌ That field requires a **Category**, not a text channel.", ephemeral=True)
            return
        if ftype == "channel" and not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "❌ That field requires a **Text Channel**, not a category.", ephemeral=True)
            return
        if ftype == "voice" and not isinstance(channel, discord.VoiceChannel):
            await interaction.response.send_message(
                "❌ That field requires a **Voice Channel**.", ephemeral=True)
            return
        update_guild_config_bulk(interaction.guild.id, {field: channel.id})
        await interaction.response.send_message(
            f"✅ `{label}` → {channel.mention} (`{channel.id}`)", ephemeral=True)

    @setup_channels.autocomplete("field")
    async def field_autocomplete(interaction: discord.Interaction, current: str):
        return [c for c in FIELD_CHOICES if current.lower() in c.name.lower()]

    @tree.command(name="setup-status", description="View current guild configuration")
    @app_commands.checks.has_permissions(administrator=True)
    async def setup_status(interaction: discord.Interaction):
        embed = discord.Embed(title="⚙️ Guild Configuration", color=discord.Color.blue())
        cfg = get_guild_config(interaction.guild.id)
        for key, label, desc, ftype in SETTINGS:
            val = cfg.get(key)
            if ftype == "modal":
                text = "✅ Set" if val else "❌ Not set"
            elif ftype == "role":
                if val:
                    role = interaction.guild.get_role(int(val))
                    text = f"{role.mention} (`{val}`)" if role else f"`{val}`"
                else:
                    text = "❌ Not set"
            else:
                if val:
                    ch = interaction.guild.get_channel(int(val))
                    text = f"{ch.mention} (`{val}`)" if ch else f"`{val}`"
                else:
                    text = "❌ Not set"
            embed.add_field(name=label, value=text, inline=False)
        embed.set_footer(text="Use /setup for interactive wizard")
        await interaction.response.send_message(embed=embed, ephemeral=True)
