from __future__ import annotations
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QFrame
)
from PyQt6.QtCore import Qt
from ..database import get_server_name
from ..ui_helpers import (
    glass_card, page_title, muted_label, ghost_button, accent_button,
    hsep, TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ACCENT, CARD_BG
)

HEADERS = ["Custom ID", "Button Label", "View Class", "Category", "Style", "Status", "Action"]

CATEGORY_COLORS = {
    "Ticket":       ACCENT,
    "Recruit":      GREEN,
    "Patrol":       "#FF9F0A",
    "Leaderboard":  "#FF9F0A",
}

STYLE_COLORS = {
    "Green":   "#30D158",
    "Red":     "#FF453A",
    "Blurple": "#5E5CE6",
    "Grey":    "#8e8e93",
}

BUTTONS = [
    ("ticket_create_persistent", "Create Support Ticket", "TicketSetupView",       "Ticket",  "Blurple", True),
    ("ticket_close_persistent",  "Close Ticket",          "TicketView",             "Ticket",  "Red",     True),
    ("ticket_delete_persistent", "Delete Ticket",          "TicketDeleteView",       "Ticket",  "Red",     True),
    ("ticket_setup_toggle",      "System: Open/Closed",    "TicketSetupPanelView",   "Ticket",  "Green",   True),
    ("ticket_setup_edit",        "Edit Message",           "TicketSetupPanelView",   "Ticket",  "Blurple", True),
    ("ticket_setup_done",        "Done — Send to Channel", "TicketSetupPanelView",   "Ticket",  "Green",   True),
    ("recruit_confirm",          "Confirm",                "RecruitConfirmView",     "Recruit", "Green",   True),
    ("recruit_decline",          "Decline / Fix",          "RecruitConfirmView",     "Recruit", "Red",     True),
    ("patrol_confirm_btn",       "Confirm",                "PatrolConfirmView",      "Patrol",  "Green",   True),
    ("patrol_copy_btn",          "Copy",                   "PatrolConfirmView",      "Patrol",  "Blurple", True),
    ("patrol_participants_btn",  "Participants",           "PatrolConfirmView",      "Patrol",  "Grey",    True),
    ("lb_confirm",               "Confirm",                "LeaderboardConfirmView", "Leaderboard", "Green",  True),
    ("lb_decline",               "Decline",                "LeaderboardConfirmView", "Leaderboard", "Red",    True),
]


class ButtonManagerPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._status_labels: dict[str, QLabel] = {}
        self._toggle_buttons: dict[str, QPushButton] = {}
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.setSpacing(16)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        title = page_title("🔘  Button Manager")
        subtitle = muted_label("Persistent button views registered with the bot")
        h_layout.addWidget(title)
        h_layout.addStretch()
        h_layout.addWidget(subtitle)
        root.addWidget(header)

        self._server_info = QLabel("")
        self._server_info.setStyleSheet(f"color: {ACCENT}; font-size: 11px; padding: 4px 0;")
        root.addWidget(self._server_info)

        actions_row = QWidget()
        actions_row.setStyleSheet("background: transparent;")
        ar_layout = QHBoxLayout(actions_row)
        ar_layout.setContentsMargins(0, 0, 0, 0)
        refresh_btn = accent_button("🔄 Refresh")
        refresh_btn.clicked.connect(self._rebuild)
        ar_layout.addWidget(refresh_btn)
        ar_layout.addStretch()
        root.addWidget(actions_row)

        card = glass_card()
        self._card_layout = QVBoxLayout(card)
        self._card_layout.setContentsMargins(0, 0, 0, 0)
        self._card_layout.setSpacing(0)

        header_row = QWidget()
        header_row.setStyleSheet("background: rgba(255,255,255,0.04); border-radius: 14px 14px 0 0;")
        hr_layout = QHBoxLayout(header_row)
        hr_layout.setContentsMargins(16, 10, 16, 10)
        hr_layout.setSpacing(0)
        widths = [140, 160, 150, 100, 80, 70, 80]
        for col, w in zip(HEADERS, widths):
            lbl = QLabel(col)
            lbl.setStyleSheet("color: #aaaacc; font-size: 12px; font-weight: 600;")
            lbl.setFixedWidth(w)
            lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            hr_layout.addWidget(lbl)
        self._card_layout.addWidget(header_row)
        self._card_layout.addWidget(hsep())

        self._populate_rows()

        scroll_inner = QWidget()
        scroll_inner.setStyleSheet("background: transparent;")
        si_layout = QVBoxLayout(scroll_inner)
        si_layout.setContentsMargins(0, 0, 0, 0)
        si_layout.addWidget(card)
        si_layout.addStretch()
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(scroll_inner)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        root.addWidget(sa, 1)

    def _populate_rows(self):
        for i, (cid, label, view_cls, cat, style, status) in enumerate(BUTTONS):
            rr = QWidget()
            bg = "rgba(255,255,255,0.02)" if i % 2 == 0 else "transparent"
            rr.setStyleSheet(f"background: {bg};")

            rr_layout = QHBoxLayout(rr)
            rr_layout.setContentsMargins(16, 10, 16, 10)
            rr_layout.setSpacing(0)

            cid_lbl = QLabel(cid)
            cid_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; font-family: monospace;")
            cid_lbl.setFixedWidth(140)
            rr_layout.addWidget(cid_lbl)

            label_lbl = QLabel(label)
            label_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px;")
            label_lbl.setFixedWidth(160)
            rr_layout.addWidget(label_lbl)

            view_lbl = QLabel(view_cls)
            view_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; font-family: monospace;")
            view_lbl.setFixedWidth(150)
            rr_layout.addWidget(view_lbl)

            cat_color = CATEGORY_COLORS.get(cat, TEXT_SECONDARY)
            cat_lbl = QLabel(cat)
            cat_lbl.setStyleSheet(f"color: {cat_color}; font-size: 12px; font-weight: 600;")
            cat_lbl.setFixedWidth(100)
            rr_layout.addWidget(cat_lbl)

            style_color = STYLE_COLORS.get(style, TEXT_SECONDARY)
            style_lbl = QLabel(style)
            style_lbl.setStyleSheet(f"color: {style_color}; font-size: 12px; font-weight: 600;")
            style_lbl.setFixedWidth(80)
            rr_layout.addWidget(style_lbl)

            status_lbl = QLabel("Active" if status else "Disabled")
            status_lbl.setStyleSheet(f"color: {GREEN if status else RED}; font-size: 12px; font-weight: 600;")
            status_lbl.setFixedWidth(70)
            rr_layout.addWidget(status_lbl)
            self._status_labels[cid] = status_lbl

            toggle_btn = QPushButton("Disable" if status else "Enable")
            toggle_btn.setObjectName("ghostBtn")
            toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle_btn.setFixedWidth(80)
            toggle_btn.clicked.connect(lambda checked, k=cid: self._toggle(k))
            rr_layout.addWidget(toggle_btn)
            self._toggle_buttons[cid] = toggle_btn

            self._card_layout.addWidget(rr)

    def _rebuild(self):
        self._status_labels.clear()
        self._toggle_buttons.clear()
        if hasattr(self, '_card_layout'):
            while self._card_layout.count() > 2:
                item = self._card_layout.takeAt(self._card_layout.count() - 1)
                if item.widget():
                    item.widget().deleteLater()
        self._populate_rows()

    def _on_global_server_changed(self, guild_id):
        self._guild_id = guild_id
        if guild_id:
            gname = get_server_name(guild_id)
            self._server_info.setText(f"📌 Buttons registered for: {gname} ({guild_id})")
        else:
            self._server_info.setText("📌 Please select a server from the Servers page first.")
        self._server_info.show()

    def on_show(self):
        guild_id = getattr(self.app, '_selected_guild_id', None)
        if guild_id:
            gname = get_server_name(guild_id)
            self._server_info.setText(f"📌 Buttons registered for: {gname} ({guild_id})")
        else:
            self._server_info.setText("📌 Please select a server from the Servers page first.")
        self._server_info.show()
