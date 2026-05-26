"""Ticket system with buttons and modals."""
import discord
from discord import app_commands, ui
from typing import Optional, Callable, Awaitable
import asyncio
import contextlib
import os
import re
from datetime import datetime
from guild_configs import get_guild_config, update_guild_config
from core_db import add_ticket_db, close_ticket_db, delete_ticket_db, get_ticket_by_channel_db, save_ticket_message_db, get_ticket_messages_db


class TicketModal(discord.ui.Modal, title="Create a Support Ticket"):
    """Modal for creating a ticket."""
    
    subject = discord.ui.TextInput(
        label="Subject",
        placeholder="Brief description of your issue...",
        max_length=100,
        required=True
    )
    
    description = discord.ui.TextInput(
        label="Description",
        placeholder="Detailed description of your issue...",
        style=discord.TextStyle.long,
        max_length=1000,
        required=True
    )
    
    async def on_submit(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("❌ This command can only be used in a server.", ephemeral=True)
            return
        
        config = get_guild_config(guild.id)
        category_id = config.get("ticket_category")
        staff_roles = config.get("staff_roles", [])
        
        if not category_id:
            await interaction.response.send_message(
                "❌ Ticket system is not configured. Please ask an admin to run `/setup`.",
                ephemeral=True
            )
            return
        
        category = guild.get_channel(category_id)
        if not category:
            await interaction.response.send_message("❌ Ticket category not found.", ephemeral=True)
            return
        
        # Prepare permission overwrites
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True),  # Bot access
        }
        
        # Add staff roles
        for role_id in staff_roles:
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        
        # Create ticket channel with permissions
        ticket_name = f"ticket-{interaction.user.name.lower()[:20]}"
        try:
            ticket_channel = await guild.create_text_channel(
                ticket_name,
                category=category,
                topic=f"Ticket by {interaction.user.mention} | Subject: {self.subject.value}",
                overwrites=overwrites
            )
        except Exception as e:
            await interaction.response.send_message(f"❌ Could not create ticket: {e}", ephemeral=True)
            return
        
        # Record ticket in database
        add_ticket_db(guild.id, ticket_channel.id, interaction.user.id, interaction.user.name)

        # Create initial message with close button
        embed = discord.Embed(
            title=f"🎫 Ticket: {self.subject.value}",
            description=self.description.value,
            color=discord.Color.blue()
        )
        embed.set_author(name=interaction.user.name, icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="User ID", value=interaction.user.id, inline=False)
        embed.set_footer(text="Click the button below to close this ticket")
        
        staff_mention = ""
        if staff_roles:
            mentions = []
            for role_id in staff_roles:
                role = guild.get_role(role_id)
                if role:
                    mentions.append(role.mention)
            if mentions:
                staff_mention = " " + " ".join(mentions)
        
        try:
            await ticket_channel.send(f"🔔 New ticket opened!{staff_mention}", embed=embed, view=TicketView())
        except Exception as e:
            print(f"Error sending ticket message: {e}")
        
        # Respond to user
        await interaction.response.send_message(
            f"✅ Your ticket has been created: {ticket_channel.mention}",
            ephemeral=True
        )


class TicketButton(discord.ui.Button):
    """Button for opening a ticket."""
    
    def __init__(self):
        super().__init__(
            label="Create Support Ticket",
            style=discord.ButtonStyle.blurple,
            emoji="🎫",
            custom_id="ticket_create"
        )
    
    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(TicketModal())


class TicketSetupMessageModal(discord.ui.Modal, title="Edit Ticket Message"):
    """Modal for editing the ticket embed message."""
    def __init__(self, current_message: str = "", original_message=None):
        super().__init__()
        self.message_input = discord.ui.TextInput(
            label="Welcome Message",
            default=current_message or "Click the button below to create a support ticket...",
            style=discord.TextStyle.long,
            max_length=1000,
            required=True
        )
        self.add_item(self.message_input)
        self._original_message = original_message

    async def on_submit(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("❌ This can only be used in a server.", ephemeral=True)
            return
        update_guild_config(guild.id, "ticket_message", self.message_input.value)
        await interaction.response.send_message("✅ Ticket message updated!", ephemeral=True)
        if self._original_message:
            config = get_guild_config(guild.id)
            embed = _build_setup_embed(config)
            with contextlib.suppress(Exception):
                await self._original_message.edit(embed=embed)


def _build_setup_embed(config: dict) -> discord.Embed:
    """Build the setup panel embed from config."""
    is_open = config.get("ticket_system_open", True)
    channel_id = config.get("ticket_setup_channel")
    category_id = config.get("ticket_category")
    message = config.get("ticket_message", "Click the button below to create a support ticket...")

    channel = f"<#{channel_id}>" if channel_id else "`Not set`"
    category = f"<#{category_id}>" if category_id else "`Not set`"
    status = "🟢 Open" if is_open else "🔴 Closed"

    embed = discord.Embed(
        title="🎫 Ticket System Setup",
        description=(
            f"**Status:** {status}\n"
            f"**Channel:** {channel}\n"
            f"**Category:** {category}\n\n"
            f"**Message:**\n{message}"
        ),
        color=discord.Color.green() if is_open else discord.Color.red()
    )
    embed.set_footer(text="Use the buttons below to configure and deploy the ticket system.")
    return embed


class TicketSetupPanelView(discord.ui.View):
    """Persistent setup panel with toggle, edit, and done buttons."""
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="System: Open", style=discord.ButtonStyle.green, custom_id="ticket_setup_toggle")
    async def toggle_system(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("❌ Guild not found.", ephemeral=True)
            return
        config = get_guild_config(guild.id)
        is_open = config.get("ticket_system_open", True)
        new_status = not is_open
        update_guild_config(guild.id, "ticket_system_open", new_status)

        button.label = "System: Closed" if new_status else "System: Open"
        button.style = discord.ButtonStyle.red if not new_status else discord.ButtonStyle.green

        embed = _build_setup_embed(get_guild_config(guild.id))
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Edit Message", style=discord.ButtonStyle.blurple, custom_id="ticket_setup_edit")
    async def edit_message(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("❌ Guild not found.", ephemeral=True)
            return
        config = get_guild_config(guild.id)
        current = config.get("ticket_message", "")
        modal = TicketSetupMessageModal(current, original_message=interaction.message)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="✅ Done — Send to Channel", style=discord.ButtonStyle.green, custom_id="ticket_setup_done")
    async def done(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("❌ Guild not found.", ephemeral=True)
            return
        config = get_guild_config(guild.id)
        channel_id = config.get("ticket_setup_channel")
        if not channel_id:
            await interaction.response.send_message(
                "❌ `ticket_setup_channel` is not configured! Use `/setup` to set it first.",
                ephemeral=True
            )
            return

        channel = guild.get_channel(int(channel_id))
        if not channel:
            await interaction.response.send_message("❌ Configured channel not found!", ephemeral=True)
            return

        is_open = config.get("ticket_system_open", True)
        ticket_message = config.get("ticket_message", "Click the button below to create a support ticket...")

        embed = discord.Embed(
            title="🎫 Support Tickets",
            description=ticket_message,
            color=discord.Color.green() if is_open else discord.Color.red()
        )

        await channel.send(embed=embed, view=TicketSetupView())

        await interaction.response.send_message(f"✅ Ticket embed sent to {channel.mention}!", ephemeral=True)


class TicketDeleteView(discord.ui.View):
    """View for deleting a closed ticket."""
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Delete Ticket", style=discord.ButtonStyle.red, emoji="🗑️", custom_id="ticket_delete_persistent")
    async def delete_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.guild is None or interaction.channel is None:
            return
        config = get_guild_config(interaction.guild.id)
        staff_roles = config.get("staff_roles", [])
        is_staff = any(role.id in staff_roles for role in interaction.user.roles)
        if not is_staff:
            await interaction.response.send_message("❌ Only staff can delete this ticket.", ephemeral=True)
            return
        await interaction.response.defer()
        ticket = get_ticket_by_channel_db(interaction.channel.id)
        if ticket:
            delete_ticket_db(ticket["id"])
        try:
            await interaction.channel.send(f"🗑️ Ticket deleted by {interaction.user.mention}.")
            await asyncio.sleep(1)
            await interaction.channel.delete()
        except Exception as e:
            print(f"Error deleting ticket: {e}")


class TicketView(discord.ui.View):
    """Persistent view with ticket management buttons."""
    
    def __init__(self):
        super().__init__(timeout=None)  # None = persistent, no timeout
    
    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.red, emoji="🔒", custom_id="ticket_close_persistent")
    async def close_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Close ticket button."""
        if interaction.channel is None or interaction.guild is None:
            return
        
        config = get_guild_config(interaction.guild.id)
        staff_roles = config.get("staff_roles", [])
        is_staff = any(role.id in staff_roles for role in interaction.user.roles)
        is_owner = interaction.channel.topic and str(interaction.user.id) in interaction.channel.topic
        
        if not (is_staff or is_owner):
            await interaction.response.send_message("❌ Only staff or ticket owner can close this.", ephemeral=True)
            return
        
        await interaction.response.defer()

        # ── Save transcript before closing ──
        channel = interaction.channel
        guild = interaction.guild
        ticket = get_ticket_by_channel_db(channel.id)

        transcript_lines = []
        transcript_lines.append(f"Ticket Transcript — {channel.name}")
        transcript_lines.append(f"Channel: {channel.name} (ID: {channel.id})")
        transcript_lines.append(f"Server: {guild.name} (ID: {guild.id})")
        transcript_lines.append(f"{'='*60}")
        transcript_lines.append("")

        if ticket:
            t_id = ticket["id"]
            try:
                messages = []
                async for msg in channel.history(limit=None, oldest_first=True):
                    messages.append(msg)

                for msg in messages:
                    author = msg.author
                    content = msg.clean_content or "[embed/sticker/system]"
                    attachment_urls = ", ".join(a.url for a in msg.attachments) if msg.attachments else ""
                    ts_str = msg.created_at.strftime("%Y-%m-%d %H:%M:%S")
                    line = f"[{ts_str}] {author.name} (ID: {author.id}): {content}"
                    if attachment_urls:
                        line += f" [Attachments: {attachment_urls}]"
                    transcript_lines.append(line)

                    save_ticket_message_db(
                        t_id, author.id, author.name,
                        msg.clean_content or "",
                        ", ".join(a.url for a in msg.attachments) if msg.attachments else "",
                    )

            except Exception as e:
                transcript_lines.append(f"[Error fetching messages: {e}]")

            transcript_lines.append("")
            transcript_lines.append(f"{'='*60}")
            transcript_lines.append(f"Closed by: {interaction.user.name} (ID: {interaction.user.id})")

            os.makedirs("transcripts", exist_ok=True)
            fname = f"transcripts/ticket-{channel.id}-{int(datetime.now().timestamp())}.txt"
            try:
                with open(fname, "w", encoding="utf-8") as f:
                    f.write("\n".join(transcript_lines))
                close_ticket_db(channel.id, fname)
            except Exception as e:
                print(f"Error writing transcript: {e}")
        else:
            transcript_lines.append("[Ticket not found in database — saving raw log]")
            try:
                messages = []
                async for msg in channel.history(limit=None, oldest_first=True):
                    messages.append(msg)
                for msg in messages:
                    ts_str = msg.created_at.strftime("%Y-%m-%d %H:%M:%S")
                    transcript_lines.append(f"[{ts_str}] {msg.author.name}: {msg.clean_content}")
            except Exception as e:
                transcript_lines.append(f"[Error: {e}]")
            os.makedirs("transcripts", exist_ok=True)
            fname = f"transcripts/ticket-{channel.id}-{int(datetime.now().timestamp())}.txt"
            try:
                with open(fname, "w", encoding="utf-8") as f:
                    f.write("\n".join(transcript_lines))
            except Exception as e:
                print(f"Error writing raw transcript: {e}")

        owner_id = None
        if interaction.channel.topic:
            owner_match = re.search(r"<@!?(\d+)>", interaction.channel.topic)
            if owner_match:
                owner_id = int(owner_match.group(1))

        if owner_id:
            owner_member = interaction.guild.get_member(owner_id)
            if owner_member:
                with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                    await interaction.channel.set_permissions(
                        owner_member,
                        read_messages=False,
                        send_messages=False,
                    )

        staff_mentions = []
        for role_id in staff_roles:
            role = interaction.guild.get_role(role_id)
            if role:
                staff_mentions.append(role.mention)
        mention_text = " " + " ".join(staff_mentions) if staff_mentions else ""

        try:
            await interaction.channel.send(
                f"🔒 Ticket closed by {interaction.user.mention}.{mention_text} \n" \
                "Staff, should this channel be deleted? Press the button below when ready.",
                view=TicketDeleteView(),
            )
        except Exception as e:
            print(f"Error sending ticket delete prompt: {e}")
        
        await interaction.followup.send("✅ Ticket closed. The ticket opener can no longer see this channel.", ephemeral=True)


class TicketSetupView(discord.ui.View):
    """Persistent view with ticket setup button."""
    def __init__(self):
        super().__init__(timeout=None)  # None = no timeout, persistent
    
    @discord.ui.button(label="Create Support Ticket", style=discord.ButtonStyle.blurple, emoji="🎫", custom_id="ticket_create_persistent")
    async def create_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Create ticket button."""
        if interaction.guild:
            config = get_guild_config(interaction.guild.id)
            if not config.get("ticket_system_open", True):
                await interaction.response.send_message(
                    "🔴 Tickets are currently closed. Please try again later.",
                    ephemeral=True
                )
                return
        await interaction.response.send_modal(TicketModal())


async def setup_ticket_button(channel: discord.TextChannel) -> bool:
    """Setup ticket button in a channel."""
    try:
        config = get_guild_config(channel.guild.id)
        ticket_message = config.get("ticket_message", "Click the button below to create a support ticket. Our staff will assist you as soon as possible.")
        is_open = config.get("ticket_system_open", True)
        
        embed = discord.Embed(
            title="🎫 Support Tickets",
            description=ticket_message,
            color=discord.Color.green() if is_open else discord.Color.red()
        )
        await channel.send(embed=embed, view=TicketSetupView())
        return True
    except Exception as e:
        print(f"Error setting up ticket button: {e}")
        return False


def setup_ticket_cog(tree: app_commands.CommandTree):
    """Register ticket commands with the bot."""
    
    # Create ticket command group
    ticket_group = app_commands.Group(name="ticket", description="Ticket system commands")
    staff_group = app_commands.Group(name="staff", description="Manage staff roles for tickets", parent=ticket_group)
    
    @ticket_group.command(name="setup", description="Open the ticket system setup panel (admin only)")
    @app_commands.checks.has_permissions(administrator=True)
    async def ticket_setup(interaction: discord.Interaction):
        """Open the interactive ticket setup panel."""
        if not interaction.guild:
            await interaction.response.send_message("❌ This command can only be used in a server.", ephemeral=True)
            return

        config = get_guild_config(interaction.guild.id)
        embed = _build_setup_embed(config)
        await interaction.response.send_message(embed=embed, view=TicketSetupPanelView())

    @ticket_group.command(name="test", description="Send a test ticket button (admin only)")
    @app_commands.checks.has_permissions(administrator=True)
    async def ticket_test(interaction: discord.Interaction):
        """Send test ticket setup button."""
        if not interaction.channel:
            await interaction.response.send_message("❌ Channel not found.", ephemeral=True)
            return
        
        success = await setup_ticket_button(interaction.channel)
        if success:
            await interaction.response.send_message("✅ Ticket button sent.", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Failed to send ticket button.", ephemeral=True)
    
    @staff_group.command(name="add", description="Add a staff role for tickets (admin only)")
    @app_commands.checks.has_permissions(administrator=True)
    async def staff_role_add(interaction: discord.Interaction, role: discord.Role):
        """Add a staff role to the ticket system."""
        if not interaction.guild:
            await interaction.response.send_message("❌ This command can only be used in a server.", ephemeral=True)
            return
        
        config = get_guild_config(interaction.guild.id)
        staff_roles = config.get("staff_roles", [])
        
        if role.id in staff_roles:
            await interaction.response.send_message(f"⚠️ {role.mention} is already a staff role.", ephemeral=True)
            return
        
        staff_roles.append(role.id)
        update_guild_config(interaction.guild.id, "staff_roles", staff_roles)
        
        await interaction.response.send_message(f"✅ Added {role.mention} as a staff role.", ephemeral=True)
    
    @staff_group.command(name="remove", description="Remove a staff role for tickets (admin only)")
    @app_commands.checks.has_permissions(administrator=True)
    async def staff_role_remove(interaction: discord.Interaction, role: discord.Role):
        """Remove a staff role from the ticket system."""
        if not interaction.guild:
            await interaction.response.send_message("❌ This command can only be used in a server.", ephemeral=True)
            return
        
        config = get_guild_config(interaction.guild.id)
        staff_roles = config.get("staff_roles", [])
        
        if role.id not in staff_roles:
            await interaction.response.send_message(f"⚠️ {role.mention} is not a staff role.", ephemeral=True)
            return
        
        staff_roles.remove(role.id)
        update_guild_config(interaction.guild.id, "staff_roles", staff_roles)
        
        await interaction.response.send_message(f"✅ Removed {role.mention} from staff roles.", ephemeral=True)
    
    @staff_group.command(name="list", description="List all staff roles for tickets")
    async def staff_role_list(interaction: discord.Interaction):
        """List current staff roles."""
        if not interaction.guild:
            await interaction.response.send_message("❌ This command can only be used in a server.", ephemeral=True)
            return
        
        config = get_guild_config(interaction.guild.id)
        staff_roles = config.get("staff_roles", [])
        
        if not staff_roles:
            await interaction.response.send_message("📭 No staff roles configured yet. Use `/ticket staff add` to add one.", ephemeral=True)
            return
        
        roles_list = []
        for role_id in staff_roles:
            role = interaction.guild.get_role(role_id)
            if role:
                roles_list.append(role.mention)
        
        if roles_list:
            embed = discord.Embed(
                title="👥 Staff Roles",
                description="\n".join(roles_list),
                color=discord.Color.green()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message("⚠️ Some staff roles are missing from the server.", ephemeral=True)
    
    # Add group to tree (staff_group is already part of ticket_group)
    tree.add_command(ticket_group)
