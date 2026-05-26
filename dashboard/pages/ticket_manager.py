from __future__ import annotations
import os
import threading
import subprocess
from datetime import datetime
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QSizePolicy, QMessageBox
)
from PyQt6.QtCore import Qt, QTimer
from ..database import get_servers, get_ticket_summary, get_tickets, close_ticket, delete_ticket, get_ticket_messages, get_server_name
from ..ui_helpers import (
    glass_card, page_title, section_title, muted_label, stat_card,
    green_button, accent_button, ghost_button, hsep,
    TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ORANGE, ACCENT, CARD_BG, SURFACE
)

TRANSCRIPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "transcripts")


class TicketManagerPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.setSpacing(16)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        title = page_title("Ticket Manager")
        h_layout.addWidget(title)
        h_layout.addStretch()
        refresh_btn = ghost_button("Refresh")
        refresh_btn.clicked.connect(self._refresh)
        h_layout.addWidget(refresh_btn)
        root.addWidget(header)

        self._server_info = QLabel("")
        self._server_info.setStyleSheet(f"color: {ACCENT}; font-size: 11px; padding: 4px 0;")
        root.addWidget(self._server_info)

        self._stats_row = QWidget()
        self._stats_row.setStyleSheet("background: transparent;")
        self._sr_layout = QHBoxLayout(self._stats_row)
        self._sr_layout.setContentsMargins(0, 0, 0, 0)
        self._sr_layout.setSpacing(12)
        root.addWidget(self._stats_row)

        card = glass_card()
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(0)

        hdr = QWidget()
        hdr.setStyleSheet("background: rgba(255,255,255,0.04); border-radius: 14px 14px 0 0;")
        hdr_layout = QHBoxLayout(hdr)
        hdr_layout.setContentsMargins(16, 10, 16, 10)
        for col in ["Server", "Channel", "User", "Status", "Created", "Actions"]:
            lbl = QLabel(col)
            lbl.setStyleSheet(f"color: #aaaacc; font-size: 11px; font-weight: 600;")
            stretch = 2 if col == "Actions" else 1
            hdr_layout.addWidget(lbl, stretch)
        c_layout.addWidget(hdr)
        c_layout.addWidget(hsep())

        self._ticket_list = QWidget()
        self._ticket_list.setStyleSheet("background: transparent;")
        self._ticket_layout = QVBoxLayout(self._ticket_list)
        self._ticket_layout.setContentsMargins(0, 0, 0, 0)
        self._ticket_layout.setSpacing(0)
        self._ticket_layout.addStretch()

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self._ticket_list)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        c_layout.addWidget(sa, 1)
        root.addWidget(card, 1)

        self._refresh()

    def _refresh(self):
        threading.Thread(target=self._load_data, daemon=True).start()

    def _on_global_server_changed(self, guild_id):
        self._guild_id = guild_id
        self._refresh()

    def _load_data(self):
        servers = get_servers()
        guild_id = getattr(self.app, '_selected_guild_id', None)
        summary = get_ticket_summary(guild_id)
        tickets = get_tickets(guild_id)

        def update():
            if guild_id:
                gname = get_server_name(guild_id)
                self._server_info.setText(f"📌 Showing tickets for: {gname} ({guild_id})")
                self._server_info.show()
            else:
                self._server_info.setText("📌 Showing tickets for: All Servers")
                self._server_info.show()

            for i in reversed(range(self._sr_layout.count())):
                w = self._sr_layout.itemAt(i)
                if w and w.widget(): w.widget().deleteLater()

            stat_items = [
                ("Total", str(summary.get("total", 0)), "#5B9BD5"),
                ("Open", str(summary.get("open", 0)), GREEN),
                ("Closed", str(summary.get("total", 0) - summary.get("open", 0)), RED),
            ]
            for label, val, color in stat_items:
                self._sr_layout.addWidget(stat_card(self._stats_row, label, val, color), 1)

            for i in reversed(range(self._ticket_layout.count())):
                item = self._ticket_layout.itemAt(i)
                if item and item.widget(): item.widget().deleteLater()

            if not tickets:
                lbl = muted_label("No tickets found.", self._ticket_list)
                self._ticket_layout.insertWidget(self._ticket_layout.count() - 1, lbl)
                return

            for idx, t in enumerate(tickets):
                row = QFrame()
                bg = "rgba(255,255,255,0.02)" if idx % 2 == 0 else "transparent"
                row.setStyleSheet(f"background: {bg};")
                row.setMinimumHeight(44)
                rl = QHBoxLayout(row)
                rl.setContentsMargins(16, 0, 16, 0)
                rl.setSpacing(0)

                guild_name = f"Server {t.get('guild_id', '?')}"
                for s in servers:
                    if s["guild_id"] == t.get("guild_id"):
                        guild_name = s.get("config", {}).get("guild_name", "") or f"Server {t['guild_id']}"
                        break

                channel_id = t.get("channel_id", "?")
                user_name = t.get("user_name", "") or str(t.get("user_id", "?"))
                status = t.get("status", "?")
                created_ts = t.get("created_at", "")
                if isinstance(created_ts, (int, float)):
                    created_str = datetime.fromtimestamp(created_ts).strftime("%Y-%m-%d %H:%M")
                elif isinstance(created_ts, str) and created_ts:
                    try:
                        created_str = datetime.fromisoformat(created_ts.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
                    except:
                        created_str = created_ts[:16] if len(created_ts) >= 16 else created_ts
                else:
                    created_str = ""

                status_color = GREEN if status == "open" else (RED if status == "closed" else ORANGE)
                tid = t["id"]

                server_lbl = QLabel(guild_name[:30])
                server_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px;")
                rl.addWidget(server_lbl, 1)

                chan_lbl = QLabel(str(channel_id)[:20])
                chan_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px;")
                rl.addWidget(chan_lbl, 1)

                user_lbl = QLabel(user_name[:30])
                user_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px;")
                rl.addWidget(user_lbl, 1)

                status_lbl = QLabel(status)
                status_lbl.setStyleSheet(f"color: {status_color}; font-size: 11px; font-weight: 600;")
                rl.addWidget(status_lbl, 1)

                created_lbl = QLabel(created_str)
                created_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
                rl.addWidget(created_lbl, 1)

                actions_w = QWidget()
                actions_w.setStyleSheet("background: transparent;")
                al = QHBoxLayout(actions_w)
                al.setContentsMargins(0, 0, 0, 0)
                al.setSpacing(4)

                transcript_file = t.get("transcript_file", "")
                if transcript_file and os.path.exists(transcript_file):
                    view_btn = QPushButton("View")
                    view_btn.setStyleSheet(f"""
                        QPushButton {{ background: rgba(94,92,230,0.2); color: {ACCENT};
                            border: none; border-radius: 10px; padding: 4px 10px;
                            font-size: 10px; font-weight: 600; }}
                        QPushButton:hover {{ background: rgba(94,92,230,0.35); }}
                    """)
                    view_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    view_btn.clicked.connect(lambda checked, tf=transcript_file: self._view_transcript(tf))
                    al.addWidget(view_btn)

                if status == "open":
                    close_btn = QPushButton("Close")
                    close_btn.setStyleSheet(f"""
                        QPushButton {{ background: rgba(255,69,58,0.2); color: {RED};
                            border: none; border-radius: 10px; padding: 4px 10px;
                            font-size: 10px; font-weight: 600; }}
                        QPushButton:hover {{ background: rgba(255,69,58,0.35); }}
                    """)
                    close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    close_btn.clicked.connect(lambda checked, ch=channel_id: self._close_ticket_action(ch))
                    al.addWidget(close_btn)

                del_btn = QPushButton("Delete")
                del_btn.setStyleSheet(f"""
                    QPushButton {{ background: rgba(255,69,58,0.15); color: {ORANGE};
                        border: none; border-radius: 10px; padding: 4px 10px;
                        font-size: 10px; font-weight: 600; }}
                    QPushButton:hover {{ background: rgba(255,69,58,0.3); }}
                """)
                del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                del_btn.clicked.connect(lambda checked, tkid=tid: self._delete_ticket_action(tkid))
                al.addWidget(del_btn)

                al.addStretch()
                rl.addWidget(actions_w, 2)

                self._ticket_layout.insertWidget(self._ticket_layout.count() - 1, row)

        QTimer.singleShot(0, update)

    def _view_transcript(self, path: str):
        if not os.path.exists(path):
            QMessageBox.information(self, "Transcript", "Transcript file not found.")
            return
        try:
            if os.name == "nt":
                os.startfile(path)
            else:
                subprocess.run(["xdg-open", path], check=False)
        except Exception as e:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()
                QMessageBox.information(self, "Transcript", content[:5000])
            except Exception as e2:
                QMessageBox.warning(self, "Error", f"Could not open transcript: {e2}")

    def _close_ticket_action(self, channel_id):
        ret = QMessageBox.question(self, "Close Ticket", "Mark this ticket as closed in the database?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            try:
                close_ticket(channel_id)
                QMessageBox.information(self, "Done", "Ticket marked as closed.")
                self._refresh()
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Could not close ticket: {e}")

    def _delete_ticket_action(self, ticket_id):
        ret = QMessageBox.question(self, "Delete Ticket", "Permanently delete this ticket and its messages from the database?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            try:
                delete_ticket(ticket_id)
                QMessageBox.information(self, "Done", "Ticket deleted from database.")
                self._refresh()
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Could not delete ticket: {e}")

    def on_show(self):
        self._refresh()
