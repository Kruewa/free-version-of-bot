from __future__ import annotations
import threading
import urllib.request
import json
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QLineEdit, QMessageBox, QTabWidget, QCheckBox
)
from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap

import os, sys
if getattr(sys, 'frozen', False):
    _SERVER_ICON_FILE = os.path.join(sys._MEIPASS, "noFilter (2).webp")
else:
    _SERVER_ICON_FILE = os.path.join(os.path.dirname(__file__), "..", "..", "noFilter (2).webp")
from ..database import (
    get_servers, get_guild_config, save_guild_config,
    get_key_activation, activate_key, kick_bot,
    get_all_bot_status, get_roles_count, _get_core,
    set_roblox_group_id, get_server_name,
)
from config import _int as _env_int
from ..ui_helpers import (
    glass_card, page_title, muted_label, green_button, danger_button,
    accent_button, ghost_button, stat_card, hsep, TEXT_PRIMARY, TEXT_SECONDARY,
    GREEN, RED, ORANGE, ACCENT, CARD_BG, CARD_BORDER
)
from config import MAIN_BOT_INVITE, MUSIC_BOT_INVITE, TTS_BOT_INVITE, ROBLOX_GROUP_ID

BOT_TYPES = ["Main Bot", "Music Bot", "TTS Bot"]

INVITE_URLS: dict[str, str] = {
    "Main Bot": MAIN_BOT_INVITE,
    "Music Bot": MUSIC_BOT_INVITE,
    "TTS Bot": TTS_BOT_INVITE,
}

_COLORS = ["#5E5CE6", "#30D158", "#FF9F0A", "#FF453A", "#70AD47", "#5B9BD5", "#ED7D31", "#FFC000", "#4472C4"]


def _server_color(gid: int) -> str:
    return _COLORS[gid % len(_COLORS)]


class ServerListPage(QWidget):
    data_loaded = pyqtSignal()
    _roblox_member_count = None

    def __init__(self, app):
        super().__init__()
        self.app = app
        self._server_containers: dict[int, QWidget] = {}
        self._bot_status_cache: dict[str, str] = {}
        self._cached_servers = []
        self._cached_member_counts = {}
        self._cached_channel_counts = {}
        self._build_ui()
        self.data_loaded.connect(self._on_data_loaded)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.setSpacing(16)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        title = page_title("🌐  Server Selection")
        h_layout.addWidget(title)
        h_layout.addStretch()

        self._clear_btn = ghost_button("✕ Clear Selection")
        self._clear_btn.clicked.connect(self._clear_selection)
        self._clear_btn.setVisible(False)
        h_layout.addWidget(self._clear_btn)

        refresh_btn = ghost_button("🔄 Refresh")
        refresh_btn.clicked.connect(self.on_show)
        h_layout.addWidget(refresh_btn)
        root.addWidget(header)

        self._container = QWidget()
        self._container.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(self._container)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(6)
        self._list_layout.addStretch()

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self._container)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        root.addWidget(sa, 1)

    def on_show(self):
        threading.Thread(target=self._load_data, daemon=True).start()

    def _load_data(self):
        try:
            servers = get_servers()
            with _get_core() as db:
                mc = dict(db.execute(
                    "SELECT guild_id, COUNT(*) FROM member_cache GROUP BY guild_id").fetchall())
                cc = dict(db.execute(
                    "SELECT guild_id, COUNT(*) FROM channel_cache GROUP BY guild_id").fetchall())
            bot_status_list = get_all_bot_status()
            self._bot_status_cache = {bs["bot_name"]: bs["status"] for bs in bot_status_list}
            self._cached_servers = servers
            self._cached_member_counts = mc
            self._cached_channel_counts = cc
            if ServerListPage._roblox_member_count is None:
                ServerListPage._roblox_member_count = self._fetch_roblox_count()
        except Exception as e:
            print(f"[ServerListPage] _load_data error: {e}")
        self.data_loaded.emit()

    def _fetch_roblox_count(self) -> str:
        try:
            req = urllib.request.urlopen(
                f"https://groups.roblox.com/v1/groups/{ROBLOX_GROUP_ID}", timeout=5)
            data = json.loads(req.read())
            count = data.get("memberCount", 0)
            return f"{count:,}"
        except Exception:
            return "N/A"

    def _on_data_loaded(self):
        for i in reversed(range(self._list_layout.count())):
            item = self._list_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()
        self._server_containers.clear()

        selected_id = getattr(self.app, '_selected_guild_id', None)
        self._clear_btn.setVisible(selected_id is not None)

        servers = self._cached_servers
        mc = self._cached_member_counts
        cc = self._cached_channel_counts

        if not servers:
            lbl = muted_label("No servers found.")
            lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 16px;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._list_layout.insertWidget(0, lbl)
            self._list_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            return

        roblox_count = ServerListPage._roblox_member_count or "N/A"
        for srv in servers:
            gid = srv["guild_id"]
            cfg = srv["config"]
            is_selected = (gid == selected_id)
            rbx = roblox_count if gid == _env_int("ROBLOX_GUILD_ID") else "—"
            container = self._build_server_card(gid, cfg, mc.get(gid, 0), rbx, is_selected)
            self._server_containers[gid] = container
            self._list_layout.insertWidget(self._list_layout.count() - 1, container)

    def _build_server_card(self, gid, cfg, member_count, roblox_count, is_selected):
        card = glass_card()
        if is_selected:
            card.setStyleSheet(card.styleSheet() + f"QFrame#glassCard {{ border: 2px solid {ACCENT}; }}")
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        c_layout = QHBoxLayout(card)
        c_layout.setContentsMargins(18, 14, 18, 14)
        c_layout.setSpacing(14)

        icon = QLabel()
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setFixedSize(50, 50)

        if gid == _env_int("ROBLOX_GUILD_ID") and os.path.isfile(_SERVER_ICON_FILE):
            pixmap = QPixmap(_SERVER_ICON_FILE)
            if not pixmap.isNull():
                pixmap = pixmap.scaled(50, 50, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                icon.setPixmap(pixmap)
                icon.setStyleSheet("border-radius: 12px;")
            else:
                icon.setText("🌐")
                icon.setStyleSheet(f"font-size: 26px; background: rgba(255,255,255,0.06); border-radius: 12px; min-width: 50px; min-height: 50px;")
        else:
            icon_hash = cfg.get("icon_hash", "")
            if icon_hash:
                icon_url = f"https://cdn.discordapp.com/icons/{gid}/{icon_hash}.png?size=64"
                icon.setStyleSheet(f"""
                    background-image: url({icon_url});
                    background-position: center;
                    background-repeat: no-repeat;
                    background-size: cover;
                    border-radius: 12px;
                    min-width: 50px; min-height: 50px;
                """)
            else:
                first = (get_server_name(gid) or f"{gid}")[0].upper()
                color = _server_color(gid)
                icon.setText(first)
                icon.setStyleSheet(f"""
                    color: #ffffff; font-size: 22px; font-weight: 700;
                    background: {color};
                    border-radius: 12px;
                    min-width: 50px; min-height: 50px;
                """)
        c_layout.addWidget(icon)

        info = QWidget()
        info.setStyleSheet("background: transparent;")
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(0, 0, 0, 0)
        info_layout.setSpacing(2)

        name = get_server_name(gid)
        name_lbl = QLabel(name)
        name_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 15px; font-weight: 600;")
        name_lbl.setWordWrap(True)
        info_layout.addWidget(name_lbl)

        id_lbl = QLabel(str(gid))
        id_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        info_layout.addWidget(id_lbl)

        if roblox_count != "—":
            detail_text = f"👥 {member_count} members  ·  🎮 {roblox_count} Roblox members"
        else:
            detail_text = f"👥 {member_count} members"
        detail_lbl = QLabel(detail_text)
        detail_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        info_layout.addWidget(detail_lbl)

        c_layout.addWidget(info, 1)

        any_online = any(
            self._bot_status_cache.get(bot) == "online" for bot in BOT_TYPES)
        dot_color = GREEN if any_online else ORANGE
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {dot_color}; font-size: 16px;")
        c_layout.addWidget(dot)

        if is_selected:
            sel_badge = QLabel("✓ SELECTED")
            sel_badge.setStyleSheet(f"""
                QLabel {{
                    color: {ACCENT}; font-size: 10px; font-weight: 700;
                    background: {ACCENT}22; border-radius: 8px;
                    padding: 2px 10px;
                }}
            """)
            c_layout.addWidget(sel_badge)

        card.mousePressEvent = lambda e, g=gid, n=name: self._select_server(g, n)

        return card

    def _select_server(self, guild_id: int, name: str):
        self.app.select_server(guild_id, name)
        self.on_show()

    def _clear_selection(self):
        self.app.clear_server_selection()
        self.on_show()
