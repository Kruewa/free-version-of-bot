from __future__ import annotations
import time
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QLineEdit, QComboBox, QTextEdit, QSizePolicy
)
from PyQt6.QtCore import Qt, QTimer
from ..database import get_servers, get_guild_config, get_cached_channels, push_command, get_command_history, get_server_name
from ..ui_helpers import (
    glass_card, page_title, section_title, muted_label, green_button, accent_button,
    ghost_button, danger_button, styled_combo, styled_entry, hsep, StatusBar,
    TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ACCENT, CARD_BG, SURFACE
)

DASHBOARD_COMMANDS = [
    ("🤖 Bot Control", [
        ("ping",           "Bot latency test",           False),
        ("sync_slash",     "Re-sync slash commands",     False),
        ("change_activity","Set bot activity as text",   False),
    ]),
    ("🎁 Giveaway", [
        ("giveaway_end",   "End giveaway by message ID", True),
    ]),
    ("🎫 Ticket System", [
        ("send_ticket_embed", "Send ticket button to channel", True),
    ]),
]


class CommandCenterPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._current_guild = None
        self._current_channel = None
        self._build_ui()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        left = glass_card()
        left.setFixedWidth(320)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 16, 16, 16)
        left_layout.setSpacing(8)

        page_title("⚡  Command Center", left).setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_layout.addWidget(hsep())

        self._server_info = QLabel("")
        self._server_info.setStyleSheet(f"color: {ACCENT}; font-size: 11px; padding: 4px 0;")
        left_layout.addWidget(self._server_info)

        muted_label("Target Channel:", left)
        self._channel_menu = styled_combo(left)
        self._channel_menu.currentTextChanged.connect(self._on_channel_change)
        left_layout.addWidget(self._channel_menu)

        left_layout.addWidget(hsep())

        muted_label("Extra Param:", left)
        self._param_entry = styled_entry("message / activity / msg ID...", left)
        left_layout.addWidget(self._param_entry)

        left_layout.addWidget(hsep())
        section_title("📜 History", left)
        self._history_box = QTextEdit()
        self._history_box.setReadOnly(True)
        self._history_box.setStyleSheet(f"""
            QTextEdit {{
                background-color: rgba(0,0,0,0.3); color: {TEXT_SECONDARY};
                border: 1px solid rgba(255,255,255,0.07); border-radius: 8px;
                font-family: monospace; font-size: 10px; padding: 8px;
            }}
        """)
        self._history_box.setFixedHeight(200)
        left_layout.addWidget(self._history_box, 1)

        root.addWidget(left)

        right_scroll = QWidget()
        right_scroll.setStyleSheet("background: transparent;")
        right_layout = QVBoxLayout(right_scroll)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        for group_name, cmds in DASHBOARD_COMMANDS:
            card = glass_card()
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(16, 12, 16, 12)
            c_layout.setSpacing(6)

            section_title(group_name, card)
            for cmd, desc, needs_param in cmds:
                row = QWidget()
                row.setStyleSheet("background: transparent;")
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setSpacing(8)

                cmd_lbl = QLabel(cmd)
                cmd_lbl.setStyleSheet(f"color: #ccc; font-size: 13px; font-weight: 600;")
                cmd_lbl.setFixedWidth(130)
                desc_lbl = muted_label(desc)
                row_layout.addWidget(cmd_lbl)
                row_layout.addWidget(desc_lbl, 1)

                btn = accent_button("▶ Run")
                btn.setFixedWidth(60)
                btn.clicked.connect(lambda checked, c=cmd: self._run_command(c))
                row_layout.addWidget(btn)

                c_layout.addWidget(row)

            right_layout.addWidget(card)

        right_layout.addStretch()

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(right_scroll)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        root.addWidget(sa, 1)

        self._status_bar = StatusBar(self)
        root.addWidget(self._status_bar)

        self._channel_ids = {}

    def on_show(self):
        guild_id = getattr(self.app, '_selected_guild_id', None)
        if guild_id:
            self._current_guild = guild_id
            gname = get_server_name(guild_id)
            self._server_info.setText(f"📌 Server: {gname} ({guild_id})")
            self._server_info.show()
            self._load_channels(guild_id)
        else:
            self._current_guild = None
            self._server_info.setText("📌 No server selected. Go to Servers page first.")
            self._server_info.show()
            self._channel_menu.clear()
            self._channel_menu.addItem("None")
            self._current_channel = 0
        self._refresh_history()

    def _on_global_server_changed(self, guild_id):
        self._guild_id = guild_id
        self.on_show()

    def _load_channels(self, gid):
        ch_names = ["None"]
        self._channel_ids = {"None": 0}
        cached = get_cached_channels(gid)
        for ch in cached:
            icon = {"text": "#", "voice": "🔊", "category": "📁", "forum": "📋"}.get(ch.get("channel_type", "text"), "#")
            label = f"{icon}{ch['name']} ({ch['channel_id']})"
            ch_names.append(label)
            self._channel_ids[label] = ch["channel_id"]

        cfg = get_guild_config(gid)
        for k, v in cfg.items():
            if v and k.endswith("_channel") and int(v) not in self._channel_ids.values():
                label = f"⚙️{k}: {v}"
                ch_names.append(label)
                self._channel_ids[label] = int(v)

        self._channel_menu.clear()
        self._channel_menu.addItems(ch_names)
        self._channel_menu.setCurrentText("None")
        self._current_channel = 0

    def _on_channel_change(self, val):
        self._current_channel = self._channel_ids.get(val, 0)

    def _run_command(self, cmd: str):
        guild_id = self._current_guild or 0
        channel_id = self._current_channel or 0
        params = {}
        extra = self._param_entry.text().strip()
        if extra:
            params["message"] = extra
        push_command(guild_id, channel_id, cmd, params)
        ts = time.strftime("%H:%M:%S")
        self._history_box.insertPlainText(f"[{ts}] ✅ Queued: {cmd}\n")
        self._param_entry.clear()
        self._status_bar.set(f"✅ {cmd} queued!", GREEN)
        QTimer.singleShot(3000, lambda: self._status_bar.set("✅ Ready"))

    def _refresh_history(self):
        self._history_box.clear()
        history = get_command_history(30)
        for h in reversed(history):
            icon = {"done": "✅", "failed": "❌", "pending": "⏳"}.get(h.get("status", ""), "❓")
            ts = time.strftime("%H:%M:%S", time.localtime(h.get("created_at", 0)))
            self._history_box.insertPlainText(f"[{ts}] {icon} {h['command']} → {h.get('result','...')[:50]}\n")
