from __future__ import annotations
import os
import sys
from datetime import datetime
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QTextEdit, QTabWidget, QSizePolicy
)
from PyQt6.QtCore import Qt, QTimer
from ..database import get_servers
from ..ui_helpers import (
    glass_card, page_title, section_title, muted_label, accent_button,
    ghost_button, danger_button, stat_card, hsep, StatusBar,
    TEXT_PRIMARY, TEXT_SECONDARY, GREEN, RED, ORANGE, ACCENT, CARD_BG, SURFACE
)

if getattr(sys, 'frozen', False):
    BASE_DIR = Path(os.environ["PROJECT_ROOT"])
else:
    BASE_DIR = Path(__file__).resolve().parent.parent.parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILES = {
    "Main Bot": LOG_DIR / "main_bot.log",
    "Music Bot": LOG_DIR / "music_bot.log",
    "TTS Bot": LOG_DIR / "tts_bot.log",
}

MAX_LINES = 50


class DebugConsolePage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._build_ui()
        self._refresh_all()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.setSpacing(14)

        header = QWidget()
        header.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.addWidget(page_title("🛠  Debug Console"))
        root.addWidget(header)

        servers = get_servers()

        stats_row = QWidget()
        stats_row.setStyleSheet("background: transparent;")
        sr_layout = QHBoxLayout(stats_row)
        sr_layout.setContentsMargins(0, 0, 0, 0)
        sr_layout.setSpacing(12)

        stat_data = [
            ("Servers",     str(len(servers)), "#5B9BD5"),
            ("Bot Status",  "Running",         GREEN),
        ]
        for label, val, color in stat_data:
            sr_layout.addWidget(stat_card(stats_row, label, val, color), 1)
        root.addWidget(stats_row)

        actions_row = QWidget()
        actions_row.setStyleSheet("background: transparent;")
        ar_layout = QHBoxLayout(actions_row)
        ar_layout.setContentsMargins(0, 0, 0, 0)
        ar_layout.setSpacing(10)
        refresh_btn = accent_button("🔄 Refresh All")
        refresh_btn.clicked.connect(self._refresh_all)
        clear_btn = danger_button("🗑 Clear All Logs")
        clear_btn.clicked.connect(self._clear_all)
        ar_layout.addWidget(refresh_btn)
        ar_layout.addWidget(clear_btn)
        ar_layout.addStretch()
        root.addWidget(actions_row)

        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(f"""
            QTabWidget {{ background: transparent; border: none; }}
            QTabWidget::pane {{ background: rgba(0,0,0,0.2); border: 1px solid rgba(255,255,255,0.07);
                                border-radius: 12px; padding: 4px; }}
            QTabBar::tab {{ background: rgba(255,255,255,0.05); color: {TEXT_SECONDARY};
                            border: none; padding: 8px 20px; font-size: 12px; font-weight: 600;
                            border-radius: 8px; margin-right: 4px; }}
            QTabBar::tab:selected {{ background: {ACCENT}; color: #fff; }}
            QTabBar::tab:hover {{ background: rgba(255,255,255,0.1); }}
        """)

        self._editors: dict[str, QTextEdit] = {}
        for bot_name in LOG_FILES:
            editor = self._make_editor()
            self._tabs.addTab(editor, bot_name)
            self._editors[bot_name] = editor

        root.addWidget(self._tabs, 1)

        auto_lbl = muted_label("Auto-refreshes every 10s")
        root.addWidget(auto_lbl)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh_all)
        self._timer.start(10000)

    def _make_editor(self) -> QTextEdit:
        editor = QTextEdit()
        editor.setReadOnly(True)
        editor.setStyleSheet(f"""
            QTextEdit {{
                background-color: rgba(0,0,0,0.3); color: {TEXT_SECONDARY};
                border: none; border-radius: 8px;
                font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
                font-size: 11px; padding: 10px;
            }}
        """)
        return editor

    def _read_log(self, bot_name: str) -> list[str]:
        path = LOG_FILES.get(bot_name)
        if not path or not path.exists():
            return [f"[{datetime.now():%H:%M:%S}] No log file found for {bot_name}."]
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            return lines[-MAX_LINES:]
        except Exception as e:
            return [f"[{datetime.now():%H:%M:%S}] Error reading {path}: {e}"]

    def _refresh_all(self):
        for bot_name, editor in self._editors.items():
            lines = self._read_log(bot_name)
            text = "".join(lines)
            if text != editor.toPlainText():
                editor.setText(text)
                editor.verticalScrollBar().setValue(
                    editor.verticalScrollBar().maximum()
                )

    def _clear_all(self):
        for bot_name, editor in self._editors.items():
            editor.clear()
            editor.append(f"[{datetime.now():%H:%M:%S}] [INFO] Console cleared for {bot_name}.")

    def on_show(self):
        self._refresh_all()
