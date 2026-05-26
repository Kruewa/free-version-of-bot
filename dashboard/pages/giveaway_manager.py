from __future__ import annotations
import os
import threading
import time
import random
from datetime import datetime
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QSizePolicy, QMessageBox, QComboBox,
    QDialog, QLineEdit, QSpinBox, QFormLayout, QDialogButtonBox
)
from PyQt6.QtCore import Qt, QTimer
from ..database import (
    get_servers, get_giveaways, end_giveaway, delete_giveaway,
    push_command, get_cached_channels, get_server_name
)
from ..ui_helpers import (
    glass_card, page_title, section_title, muted_label, stat_card,
    green_button, accent_button, ghost_button, danger_button, hsep,
    TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ORANGE, ACCENT, CARD_BG, SURFACE
)

_DB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "database")


class CreateGiveawayDialog(QDialog):
    def __init__(self, parent, guild_id: int, channels: list[dict]):
        super().__init__(parent)
        self.setWindowTitle("Create Giveaway")
        self.setMinimumWidth(400)
        self.setStyleSheet(f"""
            QDialog {{ background: {SURFACE}; }}
            QLabel {{ color: {TEXT_PRIMARY}; font-size: 13px; }}
            QLineEdit, QSpinBox {{
                background: rgba(255,255,255,0.05); color: {TEXT_PRIMARY};
                border: 1px solid rgba(255,255,255,0.09); border-radius: 10px;
                padding: 8px 12px; font-size: 13px;
            }}
        """)
        self.guild_id = guild_id
        self._result_data = None

        layout = QFormLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        self._prize = QLineEdit()
        self._prize.setPlaceholderText("e.g. Nitro Classic")
        layout.addRow("Prize:", self._prize)

        self._winners = QSpinBox()
        self._winners.setMinimum(1)
        self._winners.setMaximum(100)
        self._winners.setValue(1)
        layout.addRow("Winners:", self._winners)

        self._channel = QComboBox()
        self._channel_map = {}
        for ch in channels:
            cid = ch.get("channel_id") or ch.get("id", 0)
            cname = ch.get("name", f"Channel {cid}")
            self._channel.addItem(f"#{cname} ({cid})")
            self._channel_map[cid] = cname
            self._channel.setItemData(self._channel.count() - 1, cid)
        layout.addRow("Channel:", self._channel)

        self._duration = QLineEdit()
        self._duration.setPlaceholderText("e.g. 1h, 30m, 2d")
        layout.addRow("Duration:", self._duration)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_ok)
        buttons.rejected.connect(self.reject)
        buttons.setStyleSheet(f"""
            QPushButton {{ background: {ACCENT}; color: white; border-radius: 10px;
                padding: 8px 20px; font-weight: 600; }}
            QPushButton:hover {{ background: #7070F0; }}
        """)
        layout.addRow(buttons)

    def _on_ok(self):
        prize = self._prize.text().strip()
        if not prize:
            QMessageBox.warning(self, "Validation", "Prize is required.")
            return
        duration = self._duration.text().strip()
        if not duration:
            QMessageBox.warning(self, "Validation", "Duration is required (e.g. 1h).")
            return
        idx = self._channel.currentIndex()
        if idx < 0:
            QMessageBox.warning(self, "Validation", "Select a channel.")
            return
        channel_id = self._channel.itemData(idx)
        if not isinstance(channel_id, int):
            try:
                channel_id = int(channel_id)
            except (ValueError, TypeError):
                QMessageBox.warning(self, "Validation", "Invalid channel.")
                return
        self._result_data = {
            "prize": prize,
            "winners": self._winners.value(),
            "channel_id": channel_id,
            "duration": duration,
        }
        self.accept()

    def result_data(self):
        return self._result_data


class GiveawayManagerPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._giveaways = []
        self._build_ui()
        os.makedirs(_DB_DIR, exist_ok=True)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.setSpacing(16)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        title = page_title("Giveaway Manager")
        h_layout.addWidget(title)
        h_layout.addStretch()
        create_btn = accent_button("+ Create Giveaway")
        create_btn.clicked.connect(self._create_giveaway)
        h_layout.addWidget(create_btn)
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
        for col in ["Prize", "Host", "Entries", "Status", "Created", "Actions"]:
            lbl = QLabel(col)
            lbl.setStyleSheet(f"color: #aaaacc; font-size: 11px; font-weight: 600;")
            stretch = 2 if col == "Actions" else 1
            hdr_layout.addWidget(lbl, stretch)
        c_layout.addWidget(hdr)
        c_layout.addWidget(hsep())

        self._list_widget = QWidget()
        self._list_widget.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(0)
        self._list_layout.addStretch()

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self._list_widget)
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
        guild_id = getattr(self.app, '_selected_guild_id', None)
        giveaways = get_giveaways(guild_id)

        def update():
            if guild_id:
                gname = get_server_name(guild_id)
                self._server_info.setText(f"📌 Showing giveaways for: {gname} ({guild_id})")
                self._server_info.show()
            else:
                self._server_info.setText("📌 Showing giveaways for: All Servers")
                self._server_info.show()

            for i in reversed(range(self._sr_layout.count())):
                w = self._sr_layout.itemAt(i)
                if w and w.widget(): w.widget().deleteLater()

            active = [g for g in giveaways if g.get("status", "active") == "active"]
            ended = [g for g in giveaways if g.get("status", "active") != "active"]
            stat_items = [
                ("Total", str(len(giveaways)), "#5B9BD5"),
                ("Active", str(len(active)), GREEN),
                ("Ended", str(len(ended)), RED),
            ]
            for label, val, color in stat_items:
                self._sr_layout.addWidget(stat_card(self._stats_row, label, val, color), 1)

            for i in reversed(range(self._list_layout.count())):
                item = self._list_layout.itemAt(i)
                if item and item.widget(): item.widget().deleteLater()

            if not giveaways:
                lbl = muted_label("No giveaways found.", self._list_widget)
                self._list_layout.insertWidget(self._list_layout.count() - 1, lbl)
                return

            self._giveaways = giveaways
            for idx, g in enumerate(giveaways):
                row = QFrame()
                bg = "rgba(255,255,255,0.02)" if idx % 2 == 0 else "transparent"
                row.setStyleSheet(f"background: {bg};")
                row.setMinimumHeight(44)
                rl = QHBoxLayout(row)
                rl.setContentsMargins(16, 0, 16, 0)
                rl.setSpacing(0)

                prize = g.get("prize", "?")
                host_name = g.get("host_name", "") or str(g.get("host_id", ""))[:10]
                entries = g.get("entries", 0)
                status = g.get("status", "active")
                created_raw = g.get("created_at", "")
                if isinstance(created_raw, str) and created_raw:
                    try:
                        created_str = datetime.fromisoformat(created_raw.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
                    except:
                        created_str = created_raw[:16] if len(created_raw) >= 16 else created_raw
                elif isinstance(created_raw, (int, float)):
                    created_str = datetime.fromtimestamp(created_raw).strftime("%Y-%m-%d %H:%M")
                else:
                    created_str = ""

                gid = g["id"]
                status_color = GREEN if status == "active" else RED

                prize_lbl = QLabel(str(prize)[:40])
                prize_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px;")
                rl.addWidget(prize_lbl, 1)

                host_lbl = QLabel(host_name[:30])
                host_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
                rl.addWidget(host_lbl, 1)

                entries_lbl = QLabel(str(entries))
                entries_lbl.setStyleSheet(f"color: {ORANGE}; font-size: 11px; font-weight: 600;")
                rl.addWidget(entries_lbl, 1)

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

                if status == "active":
                    end_btn = QPushButton("End")
                    end_btn.setStyleSheet(f"""
                        QPushButton {{ background: rgba(255,69,58,0.2); color: {RED};
                            border: none; border-radius: 10px; padding: 4px 10px;
                            font-size: 10px; font-weight: 600; }}
                        QPushButton:hover {{ background: rgba(255,69,58,0.35); }}
                    """)
                    end_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    end_btn.clicked.connect(lambda checked, ga=g: self._end_action(ga))
                    al.addWidget(end_btn)

                del_btn = QPushButton("Delete")
                del_btn.setStyleSheet(f"""
                    QPushButton {{ background: rgba(255,69,58,0.15); color: {ORANGE};
                        border: none; border-radius: 10px; padding: 4px 10px;
                        font-size: 10px; font-weight: 600; }}
                    QPushButton:hover {{ background: rgba(255,69,58,0.3); }}
                """)
                del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                del_btn.clicked.connect(lambda checked, ga_id=gid: self._delete_action(ga_id))
                al.addWidget(del_btn)

                al.addStretch()
                rl.addWidget(actions_w, 2)

                self._list_layout.insertWidget(self._list_layout.count() - 1, row)

        QTimer.singleShot(0, update)

    def _create_giveaway(self):
        guild_id = getattr(self.app, '_selected_guild_id', None)
        if not guild_id:
            QMessageBox.warning(self, "No Server", "Select a server first (click Servers in sidebar).")
            return
        channels = get_cached_channels(guild_id)
        if not channels:
            QMessageBox.warning(self, "No Channels",
                                "No cached channels found for this server. Sync members/channels first.")
            return
        dlg = CreateGiveawayDialog(self, guild_id, channels)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.result_data()
            if data:
                try:
                    push_command(
                        guild_id,
                        data["channel_id"],
                        "giveaway_create",
                        {
                            "prize": data["prize"],
                            "winners": data["winners"],
                            "duration": data["duration"],
                        },
                    )
                    QMessageBox.information(
                        self, "Command Queued",
                        f"Giveaway creation command queued for #{data.get('channel_name', data['channel_id'])}.\n"
                        "The bot will process it shortly."
                    )
                    self._refresh()
                except Exception as e:
                    QMessageBox.warning(self, "Error", f"Failed to queue command: {e}")

    def _end_action(self, ga: dict):
        ret = QMessageBox.question(
            self, "End Giveaway",
            f"End giveaway for **{ga.get('prize', '?')}**?\n"
            "This will pick winners and announce results via the bot.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ret != QMessageBox.StandardButton.Yes:
            return
        try:
            msg_id = ga.get("message_id", 0)
            channel_id = ga.get("channel_id", 0)
            guild_id = ga.get("guild_id", 0)
            if msg_id:
                push_command(guild_id, channel_id, "giveaway_end", {"message_id": str(msg_id)})
            end_giveaway(ga["id"], "")
            QMessageBox.information(self, "Done", "Giveaway ended. Bot will announce results shortly.")
            self._refresh()
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not end giveaway: {e}")

    def _delete_action(self, giveaway_id: int):
        ret = QMessageBox.question(
            self, "Delete Giveaway",
            "Permanently delete this giveaway from the database?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ret == QMessageBox.StandardButton.Yes:
            try:
                delete_giveaway(giveaway_id)
                QMessageBox.information(self, "Done", "Giveaway deleted from database.")
                self._refresh()
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Could not delete giveaway: {e}")

    def on_show(self):
        self._refresh()
