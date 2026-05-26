from __future__ import annotations
import time
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QLineEdit, QTextEdit, QSizePolicy, QMessageBox,
    QApplication
)
from PyQt6.QtCore import Qt, QTimer
from ..database import get_servers, get_members, push_action, get_action_history, get_server_name
from ..ui_helpers import (
    glass_card, page_title, section_title, muted_label, green_button, accent_button,
    danger_button, ghost_button, styled_combo, styled_entry, hsep,
    TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ACCENT, CARD_BG, SURFACE
)

PAGE_SIZE = 50

_CLIP = (
    "QPushButton {{"
    "background: rgba(94,92,230,0.2); color: {TEXT_PRIMARY};"
    "border: 1px solid rgba(94,92,230,0.3); border-radius: 14px;"
    "padding: 4px 8px; font-size: 15px;"
    "}}"
    "QPushButton:hover {{"
    "background: rgba(94,92,230,0.45); color: #ffffff;"
    "}}"
).format(TEXT_PRIMARY=TEXT_PRIMARY)

_MASS_ON = (
    "QPushButton {{"
    "background: rgba(231,76,60,0.3); color: {TEXT_PRIMARY};"
    "border: 1px solid rgba(231,76,60,0.4); border-radius: 22px;"
    "padding: 6px 14px; font-size: 12px;"
    "}}"
    "QPushButton:hover {{"
    "background: rgba(231,76,60,0.5); color: #ffffff;"
    "}}"
).format(TEXT_PRIMARY=TEXT_PRIMARY)

_MASS_OFF = (
    "QPushButton {{"
    "background: rgba(94,92,230,0.2); color: {TEXT_PRIMARY};"
    "border: 1px solid rgba(94,92,230,0.3); border-radius: 22px;"
    "padding: 6px 14px; font-size: 12px;"
    "}}"
    "QPushButton:hover {{"
    "background: rgba(94,92,230,0.45); color: #ffffff;"
    "}}"
).format(TEXT_PRIMARY=TEXT_PRIMARY)


class UserManagerPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._current_guild = None
        self._selected_user = None
        self._page = 0
        self._filtered = []
        self._all_members = []
        self._mass_mode = False
        self._mass_ids = []
        self._build_ui()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        left = glass_card()
        left.setFixedWidth(340)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 16, 16, 16)
        left_layout.setSpacing(8)

        page_title("👥  User Manager", left).setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_layout.addWidget(hsep())

        self._server_info = QLabel("")
        self._server_info.setStyleSheet(f"color: {ACCENT}; font-size: 11px; padding: 4px 0;")
        left_layout.addWidget(self._server_info)

        self._search_entry = styled_entry("🔍 Search members...", left)
        self._search_entry.textChanged.connect(self._debounce_filter)
        left_layout.addWidget(self._search_entry)

        mass_row = QWidget()
        mass_row.setStyleSheet("background: transparent;")
        mr_layout = QHBoxLayout(mass_row)
        mr_layout.setContentsMargins(0, 0, 0, 0)
        mr_layout.setSpacing(6)
        self._mass_toggle = QPushButton("📋 MassID")
        self._mass_toggle.setStyleSheet(_MASS_OFF)
        self._mass_toggle.setCheckable(True)
        self._mass_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mass_toggle.clicked.connect(self._toggle_mass)
        self._mass_count = muted_label("0 selected", mass_row)
        self._mass_confirm = QPushButton("✅ Confirm")
        self._mass_confirm.setStyleSheet(_MASS_OFF)
        self._mass_confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mass_confirm.setVisible(False)
        self._mass_confirm.clicked.connect(self._confirm_mass)
        mr_layout.addWidget(self._mass_toggle)
        mr_layout.addWidget(self._mass_count, 1)
        mr_layout.addWidget(self._mass_confirm)
        left_layout.addWidget(mass_row)

        self._member_count_label = muted_label("Members: 0", left)
        left_layout.addWidget(self._member_count_label)

        self._member_scroll = QWidget()
        self._member_scroll.setStyleSheet("background: transparent;")
        self._member_layout = QVBoxLayout(self._member_scroll)
        self._member_layout.setContentsMargins(0, 0, 0, 0)
        self._member_layout.setSpacing(2)
        self._member_layout.addStretch()

        msa = QScrollArea()
        msa.setWidgetResizable(True)
        msa.setWidget(self._member_scroll)
        msa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        left_layout.addWidget(msa, 1)

        page_row = QWidget()
        page_row.setStyleSheet("background: transparent;")
        pr_layout = QHBoxLayout(page_row)
        pr_layout.setContentsMargins(0, 0, 0, 0)
        self._prev_btn = accent_button("◀ Prev")
        self._prev_btn.clicked.connect(self._prev_page)
        self._page_label = muted_label("0/0", page_row)
        self._page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._next_btn = accent_button("Next ▶")
        self._next_btn.clicked.connect(self._next_page)
        pr_layout.addWidget(self._prev_btn)
        pr_layout.addWidget(self._page_label, 1)
        pr_layout.addWidget(self._next_btn)
        left_layout.addWidget(page_row)

        root.addWidget(left)

        right = QWidget()
        right.setStyleSheet("background: transparent;")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        detail_card = glass_card()
        dc_layout = QVBoxLayout(detail_card)
        dc_layout.setContentsMargins(16, 12, 16, 12)
        dc_layout.setSpacing(4)

        self._avatar_label = QLabel("👤")
        self._avatar_label.setStyleSheet("font-size: 48px;")
        dc_layout.addWidget(self._avatar_label)

        self._name_label = QLabel("Select a user")
        self._name_label.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 18px; font-weight: 600;")
        dc_layout.addWidget(self._name_label)

        self._discord_tag = muted_label("", detail_card)
        dc_layout.addWidget(self._discord_tag)
        self._user_id_label = muted_label("", detail_card)
        dc_layout.addWidget(self._user_id_label)

        id_row = QWidget()
        id_row.setStyleSheet("background: transparent;")
        id_layout = QHBoxLayout(id_row)
        id_layout.setContentsMargins(0, 0, 0, 0)
        self._copy_id_btn = QPushButton("📋 Copy ID")
        self._copy_id_btn.setStyleSheet(_CLIP)
        self._copy_id_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_id_btn.clicked.connect(self._copy_selected_id)
        id_layout.addStretch()
        id_layout.addWidget(self._copy_id_btn)
        dc_layout.addWidget(id_row)

        right_layout.addWidget(detail_card)

        action_card = glass_card()
        ac_layout = QVBoxLayout(action_card)
        ac_layout.setContentsMargins(16, 12, 16, 12)
        ac_layout.setSpacing(8)

        section_title("⚡ Actions", action_card)
        self._reason_entry = styled_entry("Reason...", action_card)
        ac_layout.addWidget(self._reason_entry)

        btn_row = QWidget()
        btn_row.setStyleSheet("background: transparent;")
        br_layout = QHBoxLayout(btn_row)
        br_layout.setContentsMargins(0, 0, 0, 0)
        br_layout.setSpacing(6)

        action_colors = [("⚠️ Warn", "138,74,26", "warn"),
                         ("⏱ Timeout", "138,90,26", "timeout"),
                         ("👢 Kick", "106,45,45", "kick"),
                         ("🔨 Ban", "74,26,26", "ban")]
        for txt, rgb, atype in action_colors:
            btn = QPushButton(txt)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: rgba({rgb},0.25); color: {TEXT_PRIMARY};
                    border: 1px solid rgba({rgb},0.3); border-radius: 22px;
                    padding: 6px 12px; font-size: 11px;
                }}
                QPushButton:hover {{
                    background: rgba({rgb},0.5); color: #ffffff;
                    border: 1px solid rgba({rgb},0.5);
                }}
            """)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, a=atype: self._execute_action(a))
            br_layout.addWidget(btn, 1)
        ac_layout.addWidget(btn_row)

        timeout_row = QWidget()
        timeout_row.setStyleSheet("background: transparent;")
        tr_layout = QHBoxLayout(timeout_row)
        tr_layout.setContentsMargins(0, 0, 0, 0)
        tr_layout.setSpacing(6)
        tr_layout.addWidget(muted_label("Timeout (seconds):", timeout_row))
        self._timeout_entry = styled_entry("60", timeout_row)
        self._timeout_entry.setFixedWidth(80)
        tr_layout.addWidget(self._timeout_entry)
        tr_layout.addStretch()
        ac_layout.addWidget(timeout_row)
        right_layout.addWidget(action_card)

        log_card = glass_card()
        lc_layout = QVBoxLayout(log_card)
        lc_layout.setContentsMargins(16, 12, 16, 12)
        lc_layout.setSpacing(6)
        section_title("📜 Action History", log_card)

        self._log_text = QTextEdit()
        self._log_text.setReadOnly(True)
        self._log_text.setStyleSheet(f"""
            QTextEdit {{
                background-color: rgba(0,0,0,0.3); color: {TEXT_SECONDARY};
                border: 1px solid rgba(255,255,255,0.07); border-radius: 8px;
                font-family: monospace; font-size: 10px; padding: 8px;
            }}
        """)
        lc_layout.addWidget(self._log_text, 1)
        right_layout.addWidget(log_card, 1)

        root.addWidget(right, 1)

    def on_show(self):
        guild_id = getattr(self.app, '_selected_guild_id', None)
        if guild_id:
            self._current_guild = guild_id
            gname = get_server_name(guild_id)
            self._server_info.setText(f"📌 Server: {gname} ({guild_id})")
            self._server_info.show()
        else:
            self._current_guild = None
            self._server_info.setText("📌 No server selected. Go to Servers page first.")
            self._server_info.show()
            self._clear_ui()
            return
        self._all_members = get_members(self._current_guild)
        self._filter_members()
        self._refresh_log()

    def _clear_ui(self):
        for i in reversed(range(self._member_layout.count())):
            item = self._member_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()
        self._name_label.setText("Select a user")
        self._discord_tag.setText("")
        self._user_id_label.setText("")
        self._log_text.clear()
        self._member_count_label.setText("Members: 0")
        self._page_label.setText("0/0 (0)")
        self._filtered = []
        self._all_members = []

    def _on_global_server_changed(self, guild_id):
        self._guild_id = guild_id
        self.on_show()

    def _debounce_filter(self):
        if hasattr(self, '_filter_timer'):
            self._filter_timer.stop()
        self._filter_timer = QTimer()
        self._filter_timer.setSingleShot(True)
        self._filter_timer.timeout.connect(self._filter_members)
        self._filter_timer.start(250)

    def _filter_members(self):
        query = self._search_entry.text().lower()
        self._filtered = self._all_members
        if query:
            self._filtered = [m for m in self._all_members
                              if query in m.get("name", "").lower()
                              or query in m.get("display_name", "").lower()
                              or query in str(m.get("user_id", ""))]
        self._page = 0
        self._render_page()

    def _render_page(self):
        for i in reversed(range(self._member_layout.count())):
            item = self._member_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

        total = len(self._filtered)
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        start = self._page * PAGE_SIZE
        end = min(start + PAGE_SIZE, total)
        page_items = self._filtered[start:end]

        self._page_label.setText(f"{self._page + 1}/{total_pages} ({total})")
        self._prev_btn.setEnabled(self._page > 0)
        self._next_btn.setEnabled(end < total)
        self._member_count_label.setText(f"Members: {total}")

        for m in page_items:
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{
                    background-color: rgba(255,255,255,0.03);
                    border: 1px solid rgba(255,255,255,0.06);
                    border-radius: 12px;
                }}
            """)
            card.setMinimumHeight(52)
            cl = QHBoxLayout(card)
            cl.setContentsMargins(14, 8, 14, 8)
            cl.setSpacing(10)

            icon = QLabel("👤")
            icon.setStyleSheet("font-size: 20px;")
            cl.addWidget(icon)

            info = QWidget()
            info.setStyleSheet("background: transparent;")
            il = QVBoxLayout(info)
            il.setContentsMargins(0, 0, 0, 0)
            il.setSpacing(1)
            name_lbl = QLabel(m.get("display_name", "?"))
            name_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 13px; font-weight: 600;")
            il.addWidget(name_lbl)
            tag_lbl = QLabel(f"{m.get('name', '?')}  |  ID: {m.get('user_id', '?')}")
            tag_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px;")
            il.addWidget(tag_lbl)
            cl.addWidget(info, 1)

            copy_btn = QPushButton("📋")
            copy_btn.setStyleSheet(_CLIP)
            copy_btn.setFixedWidth(32)
            copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            copy_btn.clicked.connect(lambda checked, uid=m.get("user_id", ""): self._copy_id(uid))
            cl.addWidget(copy_btn)

            sel_btn = QPushButton("Select")
            sel_btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {ACCENT}; color: white;
                    border: none; border-radius: 16px; padding: 5px 14px; font-size: 11px;
                }}
                QPushButton:hover {{ background-color: #4a4aba; }}
            """)
            sel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            sel_btn.clicked.connect(lambda checked, u=m: self._select_user(u))
            cl.addWidget(sel_btn)

            self._member_layout.insertWidget(self._member_layout.count() - 1, card)

    def _prev_page(self):
        if self._page > 0:
            self._page -= 1
            self._render_page()

    def _next_page(self):
        total = len(self._filtered)
        if (self._page + 1) * PAGE_SIZE < total:
            self._page += 1
            self._render_page()

    def _select_user(self, member_dict):
        uid = member_dict.get("user_id", "")
        if self._mass_mode:
            if uid in self._mass_ids:
                self._mass_ids.remove(uid)
                self._log_text.append(f"[{time.strftime('%H:%M:%S')}] ➖ Unselected: {uid}")
            else:
                self._mass_ids.append(uid)
                self._log_text.append(f"[{time.strftime('%H:%M:%S')}] ➕ Selected: {uid}")
            self._mass_count.setText(f"{len(self._mass_ids)} selected")
            return
        self._selected_user = member_dict
        self._name_label.setText(member_dict.get("display_name", "?"))
        self._discord_tag.setText(member_dict.get("name", "?"))
        self._user_id_label.setText(f"ID: {member_dict.get('user_id', '?')}")
        self._reason_entry.clear()

    def _copy_id(self, uid):
        clipboard = QApplication.clipboard()
        clipboard.setText(str(uid))
        self._log_text.append(f"[{time.strftime('%H:%M:%S')}] 📋 Copied ID: {uid}")

    def _copy_selected_id(self):
        if self._selected_user:
            self._copy_id(self._selected_user.get("user_id", ""))

    def _toggle_mass(self, checked):
        self._mass_mode = checked
        if checked:
            self._mass_toggle.setStyleSheet(_MASS_ON)
            self._mass_confirm.setVisible(True)
            self._mass_ids.clear()
            self._mass_count.setText("0 selected")
        else:
            self._mass_toggle.setStyleSheet(_MASS_OFF)
            self._mass_confirm.setVisible(False)
            self._mass_ids.clear()
            self._mass_count.setText("0 selected")

    def _confirm_mass(self):
        if not self._mass_ids:
            QMessageBox.information(self, "MassID", "No IDs selected.")
            return
        result = " ".join(str(uid) for uid in self._mass_ids)
        clipboard = QApplication.clipboard()
        clipboard.setText(result)
        QMessageBox.information(
            self, "MassID",
            f"Copied {len(self._mass_ids)} IDs to clipboard:\n\n{result}"
        )
        self._log_text.append(f"[{time.strftime('%H:%M:%S')}] 📋 MassID: copied {len(self._mass_ids)} IDs")
        self._mass_ids.clear()
        self._mass_count.setText("0 selected")

    def _execute_action(self, action_type: str):
        if not self._selected_user or not self._current_guild:
            return
        uid = self._selected_user.get("user_id")
        uname = self._selected_user.get("name", "?")
        reason = self._reason_entry.text().strip() or "Action via dashboard"
        duration = 0
        if action_type == "timeout":
            try: duration = int(self._timeout_entry.text())
            except: duration = 60
        push_action(self._current_guild, uid, uname, action_type, reason, duration)
        self._log_text.append(
            f"[{time.strftime('%H:%M:%S')}] ✅ Queued: {action_type.upper()} {uname}")
        self._reason_entry.clear()

    def _refresh_log(self):
        self._log_text.clear()
        if not self._current_guild:
            return
        history = get_action_history(self._current_guild, 50)
        for h in reversed(history):
            icon = {"done": "✅", "failed": "❌", "pending": "⏳"}.get(h.get("status", ""), "❓")
            self._log_text.append(
                f"{icon} {h.get('action_type','?').upper()} {h.get('user_name','?')} "
                f"- {h.get('reason','')[:40]} [{h.get('status','?')}]")
