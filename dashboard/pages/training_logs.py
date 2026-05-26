from __future__ import annotations
from datetime import datetime, timedelta
from collections import Counter
import matplotlib
matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QComboBox, QSizePolicy, QApplication,
    QMessageBox
)
from PyQt6.QtCore import Qt, QTimer
from ..database import get_event_logs, confirm_event_log, delete_event_log, push_command, get_server_name
from ..ui_helpers import (
    glass_card, page_title, section_title, muted_label, stat_card,
    accent_button, green_button, ghost_button, styled_combo, hsep, StatusBar,
    TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ACCENT, CARD_BG, SURFACE
)

_CLIP = (
    "QPushButton {{"
    "background: rgba(94,92,230,0.2); color: {TEXT_PRIMARY};"
    "border: 1px solid rgba(94,92,230,0.3); border-radius: 14px;"
    "padding: 2px 8px; font-size: 12px;"
    "}}"
    "QPushButton:hover {{"
    "background: rgba(94,92,230,0.45); color: #ffffff;"
    "}}"
).format(TEXT_PRIMARY=TEXT_PRIMARY)

_CONFIRM = (
    "QPushButton {{"
    "background: rgba(46,204,113,0.25); color: {TEXT_PRIMARY};"
    "border: 1px solid rgba(46,204,113,0.4); border-radius: 14px;"
    "padding: 2px 10px; font-size: 11px;"
    "}}"
    "QPushButton:hover {{"
    "background: rgba(46,204,113,0.5); color: #ffffff;"
    "}}"
).format(TEXT_PRIMARY=TEXT_PRIMARY)

_CONFIRMED = (
    "QPushButton {{"
    "background: rgba(46,204,113,0.3); color: #2ecc71;"
    "border: 1px solid rgba(46,204,113,0.5); border-radius: 14px;"
    "padding: 2px 10px; font-size: 11px;"
    "}}"
).format(TEXT_PRIMARY=TEXT_PRIMARY)

_DEL = (
    "QPushButton {{"
    "background: rgba(231,76,60,0.25); color: {TEXT_PRIMARY};"
    "border: 1px solid rgba(231,76,60,0.4); border-radius: 14px;"
    "padding: 2px 8px; font-size: 12px;"
    "}}"
    "QPushButton:hover {{"
    "background: rgba(231,76,60,0.5); color: #ffffff;"
    "}}"
).format(TEXT_PRIMARY=TEXT_PRIMARY)


class ChartWidget(FigureCanvasQTAgg):
    def __init__(self, parent=None):
        self.fig = Figure(figsize=(8, 3), dpi=100, facecolor="#1a1a2e")
        super().__init__(self.fig)
        self.setParent(parent)
        self.setStyleSheet("background: transparent; border: none;")

    def plot_daily(self, logs):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        now = datetime.now()
        dates = []
        for l in logs:
            ts = l.get("created_at", 0)
            if ts:
                dates.append(datetime.fromtimestamp(ts).strftime("%Y-%m-%d"))
        if not dates:
            self.draw(); return
        counts = Counter(dates)
        sorted_dates = sorted(counts.keys())[-14:]
        ax.bar(range(len(sorted_dates)), [counts[d] for d in sorted_dates],
               color="#5B9BD5", edgecolor="white", linewidth=0.5)
        ax.set_xticks(range(len(sorted_dates)))
        ax.set_xticklabels([d[-5:] for d in sorted_dates], fontsize=8, rotation=45)
        ax.set_ylabel("Entries", fontsize=10, color="#aaa")
        ax.set_title("Daily Event Activity (Last 14 Days)", fontsize=13, color="white")
        ax.tick_params(colors="gray")
        for spine in ax.spines.values(): spine.set_color("#333")
        self.fig.tight_layout()
        self.draw()

    def plot_types(self, logs):
        self.fig.clear()
        ax = self.fig.add_subplot(111)
        types = Counter(l.get("event_type", "Unknown") for l in logs)
        colors = ["#5B9BD5", "#ED7D31", "#70AD47", "#FFC000", "#4472C4"]
        wedges, texts, autotexts = ax.pie(
            list(types.values()), labels=list(types.keys()),
            autopct="%1.0f%%", colors=colors[:len(types)],
            textprops={"fontsize": 9, "color": "white"})
        ax.set_title("Event Type Distribution", fontsize=13, color="white")
        self.fig.tight_layout()
        self.draw()


class TrainingLogsPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.setSpacing(12)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        title = page_title("📊  Event Logs (Patrol / Training)")
        h_layout.addWidget(title)
        h_layout.addStretch()
        refresh_btn = ghost_button("🔄 Refresh")
        refresh_btn.clicked.connect(self._refresh)
        h_layout.addWidget(refresh_btn)
        root.addWidget(header)

        self._server_info = QLabel("")
        self._server_info.setStyleSheet(f"color: {ACCENT}; font-size: 11px; padding: 4px 0;")
        root.addWidget(self._server_info)

        filter_card = glass_card()
        fl_layout = QHBoxLayout(filter_card)
        fl_layout.setContentsMargins(18, 10, 18, 10)
        fl_layout.setSpacing(12)
        muted_label("Type:", filter_card)
        self._filter_combo = styled_combo(filter_card)
        self._filter_combo.addItems(["All", "Patrol", "Training", "Event"])
        self._filter_combo.currentTextChanged.connect(lambda _: self._refresh())
        fl_layout.addWidget(self._filter_combo)
        muted_label("Chart:", filter_card)
        self._chart_combo = styled_combo(filter_card)
        self._chart_combo.addItems(["Daily Activity", "Type Distribution"])
        self._chart_combo.currentTextChanged.connect(lambda _: self._refresh())
        fl_layout.addWidget(self._chart_combo)
        fl_layout.addStretch()
        root.addWidget(filter_card)

        stats_row = QWidget()
        stats_row.setStyleSheet("background: transparent;")
        sr_layout = QHBoxLayout(stats_row)
        sr_layout.setContentsMargins(0, 0, 0, 0)
        sr_layout.setSpacing(10)
        self._stat_widgets = {}
        for label in ["Total Events", "Patrol", "Training", "Confirmed"]:
            sc = stat_card(stats_row, label, "0")
            sr_layout.addWidget(sc, 1)
            self._stat_widgets[label] = sc.findChildren(QLabel)[1]
        root.addWidget(stats_row)

        self._chart = ChartWidget()
        self._chart.setMinimumHeight(180)
        root.addWidget(self._chart)

        self._scroll_inner = QWidget()
        self._scroll_inner.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(self._scroll_inner)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)
        self._list_layout.addStretch()

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self._scroll_inner)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        root.addWidget(sa, 1)

        self._status_bar = StatusBar(self)
        root.addWidget(self._status_bar)

    def _clear_list(self):
        for i in reversed(range(self._list_layout.count())):
            item = self._list_layout.itemAt(i)
            if item and item.widget():
                item.widget().deleteLater()

    def _refresh(self):
        self._clear_list()

        guild_id = getattr(self.app, '_selected_guild_id', None)
        if guild_id:
            gname = get_server_name(guild_id)
            self._server_info.setText(f"📌 Event logs for: {gname} ({guild_id})")
        else:
            self._server_info.setText("📌 Event logs for: All Servers")
        self._server_info.show()

        logs = get_event_logs()

        if guild_id:
            logs = [l for l in logs if l.get("guild_id") == guild_id]

        filter_val = self._filter_combo.currentText()
        if filter_val == "Patrol":
            logs = [l for l in logs if l.get("log_type") == "patrol"]
        elif filter_val == "Training":
            logs = [l for l in logs if l.get("log_type") == "training"]
        elif filter_val == "Event":
            logs = [l for l in logs if l.get("log_type") in ("patrol", "training")]

        total_patrol = sum(1 for l in logs if l.get("log_type") == "patrol")
        total_training = sum(1 for l in logs if l.get("log_type") == "training")
        total_confirmed = sum(1 for l in logs if l.get("confirmed"))

        self._stat_widgets["Total Events"].setText(str(len(logs)))
        self._stat_widgets["Patrol"].setText(str(total_patrol))
        self._stat_widgets["Training"].setText(str(total_training))
        self._stat_widgets["Confirmed"].setText(str(total_confirmed))

        chart_type = self._chart_combo.currentText()
        if chart_type == "Daily Activity":
            self._chart.plot_daily(logs)
        else:
            self._chart.plot_types(logs)

        header_row = QWidget()
        header_row.setStyleSheet(f"background: {CARD_BG}; border-radius: 6px;")
        hr_layout = QHBoxLayout(header_row)
        hr_layout.setContentsMargins(12, 6, 12, 6)
        cols = ["Type", "Event", "Host", "Attendees", "Date", "By", "Link", "Status", ""]
        for col in cols:
            lbl = QLabel(col)
            lbl.setStyleSheet("color: #aaa; font-size: 11px; font-weight: 600;")
            hr_layout.addWidget(lbl, 1)
        self._list_layout.insertWidget(self._list_layout.count() - 1, header_row)

        for l in logs[:100]:
            row = QWidget()
            row.setStyleSheet("background: rgba(255,255,255,0.02); border-radius: 4px;")
            row.setFixedHeight(34)
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(12, 0, 12, 0)
            r_layout.setSpacing(0)

            log_type = l.get("log_type", "-").title()
            event_type = l.get("event_type", "-")
            host = l.get("host", "-")[:20]
            attendees_raw = l.get("attendees", "")
            at_ids = attendees_raw.split() if attendees_raw else []
            at_count = len([a for a in at_ids if a.startswith("<@")])
            attendees_display = f"{at_count} users" if at_count else "-"
            date_str = l.get("date", "-")
            by_name = l.get("logged_by_name", "-")[:16]
            confirmed = l.get("confirmed", 0)
            msg_link = l.get("message_link", "")

            for val in [log_type, event_type, host, attendees_display, date_str, by_name]:
                lbl = QLabel(val)
                lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px;")
                r_layout.addWidget(lbl, 1)

            if msg_link:
                link_btn = QPushButton("🔗")
                link_btn.setStyleSheet(_CLIP)
                link_btn.setFixedWidth(28)
                link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                link_btn.clicked.connect(lambda checked, lnk=msg_link: self._copy_link(lnk))
                r_layout.addWidget(link_btn)
            else:
                lbl = QLabel("-")
                lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
                r_layout.addWidget(lbl)

            if confirmed:
                status_lbl = QLabel("✅")
                status_lbl.setStyleSheet("color: #2ecc71; font-size: 13px;")
                r_layout.addWidget(status_lbl)
            else:
                cf_btn = QPushButton("✓")
                cf_btn.setStyleSheet(_CONFIRM)
                cf_btn.setFixedWidth(30)
                cf_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                cf_btn.clicked.connect(lambda checked, eid=l["id"], etype=event_type: self._confirm_log(eid, etype))
                r_layout.addWidget(cf_btn)

            del_btn = QPushButton("🗑")
            del_btn.setStyleSheet(_DEL)
            del_btn.setFixedWidth(28)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda checked, eid=l["id"], lnk=msg_link: self._delete_log(eid, lnk))
            r_layout.addWidget(del_btn)

            self._list_layout.insertWidget(self._list_layout.count() - 1, row)

    def _copy_link(self, link: str):
        QApplication.clipboard().setText(link)
        self._status_bar.set("🔗 Message link copied!", GREEN)
        QTimer.singleShot(3000, lambda: self._status_bar.set("✅ Ready"))

    def _confirm_log(self, log_id: int, event_type: str):
        confirm_event_log(log_id, "dashboard")
        push_command(0, 0, "event_confirm", {"guild_id": 0, "event_log_id": log_id, "confirmed_by": "dashboard"})
        self._status_bar.set(f"✅ {event_type} #{log_id} confirm command pushed!", GREEN)
        QTimer.singleShot(500, self._refresh)

    def _delete_log(self, log_id: int, msg_link: str):
        reply = QMessageBox.question(
            self, "Delete Event Log",
            f"Delete event log #{log_id}?\nThis will also revoke XP and delete the Discord post." if msg_link else f"Delete event log #{log_id}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        msg_link = delete_event_log(log_id)
        push_command(0, 0, "event_delete", {"guild_id": 0, "event_log_id": log_id})
        self._status_bar.set(f"🗑 Delete command pushed for event #{log_id}", RED)
        QTimer.singleShot(500, self._refresh)

    def _on_global_server_changed(self, guild_id):
        self._guild_id = guild_id
        self._refresh()

    def on_show(self):
        self._refresh()
