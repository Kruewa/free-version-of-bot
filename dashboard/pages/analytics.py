from __future__ import annotations
import threading
import urllib.request
import json
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QSizePolicy
)
from PyQt6.QtCore import Qt, pyqtSignal
from ..database import get_servers, get_members, get_cached_channels, get_server_name
from ..ui_helpers import (
    glass_card, page_title, muted_label, stat_card, ghost_button,
    hsep, TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ACCENT, CARD_BG, SURFACE
)
from config import ROBLOX_GROUP_ID
from config import _int as _env_int

_ROBLOX_GUILD_ID = _env_int("ROBLOX_GUILD_ID")


class AnalyticsPage(QWidget):
    data_loaded = pyqtSignal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self._roblox_count = None
        self._roblox_value_label = None
        self._build_ui()
        self.data_loaded.connect(self._on_roblox_loaded)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(18)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.addWidget(page_title("📊  Server Analytics"))
        h_layout.addStretch()
        refresh_btn = ghost_button("🔄 Refresh")
        refresh_btn.clicked.connect(self._refresh)
        h_layout.addWidget(refresh_btn)
        root.addWidget(header)

        self._server_info = QLabel("")
        self._server_info.setStyleSheet(f"color: {ACCENT}; font-size: 11px; padding: 4px 0;")
        root.addWidget(self._server_info)

        self._grid = QWidget()
        self._grid.setStyleSheet("background: transparent;")
        self._grid_layout = QVBoxLayout(self._grid)
        self._grid_layout.setContentsMargins(0, 0, 0, 0)
        self._grid_layout.setSpacing(8)
        self._grid_layout.addStretch()

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self._grid)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        root.addWidget(sa, 1)

        self._refresh()

    def _refresh(self):
        for i in reversed(range(self._grid_layout.count())):
            item = self._grid_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        guild_id = getattr(self.app, '_selected_guild_id', None)
        servers = get_servers()

        if guild_id:
            servers = [s for s in servers if s.get("guild_id") == guild_id]
            gname = get_server_name(guild_id)
            self._server_info.setText(f"📌 Analytics for: {gname} ({guild_id})")
        else:
            self._server_info.setText("📌 Analytics for: All Servers (select a server to narrow)")
        self._server_info.show()

        if not servers:
            lbl = muted_label("No servers found.")
            lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 16px;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._grid_layout.insertWidget(0, lbl)
            return

        guild_data = []
        total_members = 0
        total_channels = 0

        for srv in servers:
            gid = srv.get("guild_id") or srv.get("id")
            if not gid:
                continue
            try:
                gid = int(gid)
            except:
                continue

            name = srv.get("name") or srv.get("guild_name") or f"Server {gid}"
            members = get_members(gid)
            channels = get_cached_channels(gid)
            member_count = len(members)
            channel_count = len(channels)
            total_members += member_count
            total_channels += channel_count
            guild_data.append((name, member_count, channel_count))

        summary_card = glass_card()
        summary_layout = QHBoxLayout(summary_card)
        summary_layout.setContentsMargins(18, 14, 18, 14)
        summary_layout.setSpacing(10)

        self._roblox_value_label = None
        show_roblox = (guild_id == _ROBLOX_GUILD_ID)
        if show_roblox:
            roblox_value = self._roblox_count if self._roblox_count is not None else "Loading..."
            roblox_card = QFrame(summary_card)
            roblox_card.setObjectName("statCard")
            roblox_layout = QVBoxLayout(roblox_card)
            roblox_layout.setContentsMargins(16, 12, 16, 12)
            roblox_layout.setSpacing(6)
            roblox_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            roblox_label = QLabel("🎮 Roblox Group")
            roblox_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            roblox_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; font-weight: 600;")
            self._roblox_value_label = QLabel(roblox_value)
            self._roblox_value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._roblox_value_label.setStyleSheet("color: #FF0055; font-size: 24px; font-weight: 700;")
            roblox_layout.addWidget(roblox_label)
            roblox_layout.addWidget(self._roblox_value_label)
            summary_layout.addWidget(roblox_card, 1)
            if self._roblox_count is None:
                threading.Thread(target=self._fetch_roblox_count, daemon=True).start()

        summary_items = [
            ("🖥️ Servers", str(len(guild_data)), ACCENT),
            ("👥 Members", str(total_members), GREEN),
            ("📁 Channels", str(total_channels), "#70AD47"),
        ]
        for label, val, color in summary_items:
            summary_layout.addWidget(stat_card(summary_card, label, val, color), 1)

        self._grid_layout.insertWidget(self._grid_layout.count() - 1, summary_card)

        for name, member_count, channel_count in guild_data:
            card = glass_card()
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(18, 14, 18, 14)
            c_layout.setSpacing(10)

            title = QLabel(f"🌐  {name}")
            title.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 17px; font-weight: 600;")
            c_layout.addWidget(title)

            items = [
                ("👥 Members", str(member_count), GREEN),
                ("📁 Channels", str(channel_count), ACCENT),
            ]
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(10)
            for label, val, color in items:
                row_layout.addWidget(stat_card(row, label, val, color), 1)
            c_layout.addWidget(row)

            self._grid_layout.insertWidget(self._grid_layout.count() - 1, card)

    def _fetch_roblox_count(self):
        try:
            req = urllib.request.urlopen(
                f"https://groups.roblox.com/v1/groups/{ROBLOX_GROUP_ID}", timeout=5)
            data = json.loads(req.read())
            count = data.get("memberCount", 0)
            self._roblox_count = f"{count:,}"
        except Exception:
            self._roblox_count = "N/A"
        self.data_loaded.emit()

    def _on_roblox_loaded(self):
        if self._roblox_value_label is not None:
            self._roblox_value_label.setText(self._roblox_count)

    def _on_global_server_changed(self, guild_id):
        self._guild_id = guild_id
        self._refresh()

    def on_show(self):
        self._refresh()
