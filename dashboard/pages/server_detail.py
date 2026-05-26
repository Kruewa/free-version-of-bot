from __future__ import annotations
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QLineEdit, QMessageBox, QSizePolicy
)
from PyQt6.QtCore import Qt, QTimer
from ..database import get_guild_config, save_guild_config
from ..ui_helpers import (
    glass_card, page_title, muted_label, green_button, accent_button,
    ghost_button, hsep, TEXT_PRIMARY, TEXT_SECONDARY, GREEN, CARD_BG, SURFACE
)

FIELD_LABELS = {
    "ticket_setup_channel":    "Ticket Setup Channel ID",
    "ticket_category":         "Ticket Category ID",
    "ticket_log_channel":      "Ticket Log Channel ID",
    "patrol_log_channel":      "Patrol Log Channel ID",
    "training_log_channel":    "Training Log Channel ID",
    "recruit_channel":         "Recruit Channel ID",
    "recruit_role":            "Recruit Role ID",
    "warn_log_channel":        "Warn Log Channel ID",
    "admin_log_channel":       "Admin Log Channel ID",
    "leaderboard_log_channel": "Leaderboard Log Channel ID",
    "roblox_status_channel":   "Roblox Status Channel ID",
    "ticket_message":          "Ticket Welcome Message",
}
FIELD_KEYS = list(FIELD_LABELS.keys())


class ServerDetailPage(QWidget):
    def __init__(self, app, guild_id: int = 0):
        super().__init__()
        self.app = app
        self._guild_id = guild_id
        self._entries: dict[str, QLineEdit] = {}
        self._build_ui()
        if guild_id:
            self.load(guild_id)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(18)

        top = QWidget()
        top.setStyleSheet("background: transparent;")
        t_layout = QHBoxLayout(top)
        t_layout.setContentsMargins(0, 0, 0, 0)
        self._title_label = page_title("⚙️  Server Settings")
        t_layout.addWidget(self._title_label)
        t_layout.addStretch()
        back_btn = ghost_button("← Back to Servers")
        back_btn.clicked.connect(lambda: self.app.show_page("Servers"))
        t_layout.addWidget(back_btn)
        root.addWidget(top)

        scroll_inner = QWidget()
        scroll_inner.setStyleSheet("background: transparent;")
        si_layout = QVBoxLayout(scroll_inner)
        si_layout.setContentsMargins(0, 0, 0, 0)
        si_layout.setSpacing(10)

        card = glass_card()
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(20, 16, 20, 16)
        c_layout.setSpacing(8)

        for key in FIELD_KEYS:
            label = FIELD_LABELS[key]
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(12)
            lbl = QLabel(label + ":")
            lbl.setStyleSheet(f"color: #ccc; font-size: 13px;")
            lbl.setFixedWidth(220)
            entry = QLineEdit()
            entry.setStyleSheet(f"""
                QLineEdit {{
                    background-color: rgba(0,0,0,0.4); color: {TEXT_PRIMARY};
                    border: 1px solid rgba(255,255,255,0.1); border-radius: 6px;
                    padding: 6px 10px; font-size: 13px;
                }}
            """)
            row_layout.addWidget(lbl)
            row_layout.addWidget(entry, 1)
            c_layout.addWidget(row)
            self._entries[key] = entry

        si_layout.addWidget(card)
        si_layout.addStretch()

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(scroll_inner)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        root.addWidget(sa, 1)

        bottom = QWidget()
        bottom.setStyleSheet("background: transparent;")
        b_layout = QHBoxLayout(bottom)
        b_layout.setContentsMargins(0, 0, 0, 0)
        save_btn = green_button("💾 Save Settings")
        save_btn.clicked.connect(self._save)
        b_layout.addWidget(save_btn)
        self._status_label = QLabel("")
        self._status_label.setStyleSheet(f"color: {GREEN}; font-size: 12px;")
        b_layout.addWidget(self._status_label)
        b_layout.addStretch()
        root.addWidget(bottom)

    def load(self, guild_id: int):
        self._guild_id = guild_id
        cfg = get_guild_config(guild_id)
        self._title_label.setText(f"⚙️  Server Settings — ID: {guild_id}")
        for key, entry in self._entries.items():
            val = cfg.get(key, "")
            entry.setText(str(val) if val is not None else "")
        self._status_label.setText("")

    def _save(self):
        if not self._guild_id:
            return
        cfg = get_guild_config(self._guild_id)
        for key, entry in self._entries.items():
            raw = entry.text().strip()
            if raw:
                try: cfg[key] = int(raw)
                except: cfg[key] = raw
            else:
                cfg[key] = None
        save_guild_config(self._guild_id, cfg)
        self._status_label.setText("✅ Saved!")
        QTimer.singleShot(2000, lambda: self._status_label.setText(""))

    def on_show(self):
        pass
