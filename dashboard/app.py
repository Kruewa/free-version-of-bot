"""Bot Control Panel — PyQt6 Dashboard"""
from __future__ import annotations

import sys, os, subprocess, threading, time
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QPushButton, QFrame, QStackedWidget, QScrollArea, QSizePolicy, QGraphicsOpacityEffect
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject, QPropertyAnimation, QEasingCurve, QSequentialAnimationGroup
from PyQt6.QtGui import QFont, QColor, QPalette

if getattr(sys, 'frozen', False):
    _ROOT = Path(os.environ["PROJECT_ROOT"])
else:
    _ROOT = Path(__file__).parent.parent
(_ROOT / "logs").mkdir(exist_ok=True)
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from config import MAIN_BOT_INVITE, MUSIC_BOT_INVITE, TTS_BOT_INVITE
from core_db import init_core_db
init_core_db()

# iOS Bubble Glass Palette
SIDEBAR_BG     = "#07070e"
SURFACE        = "#0c0c18"
BACKGROUND     = "#080810"
ACCENT         = "#5E5CE6"
ACCENT_LIGHT   = "#7070F0"
TEXT_PRIMARY   = "#f5f5ff"
TEXT_SECONDARY = "#a0a0c8"
GREEN          = "#30D158"
GREEN_HOVER    = "#40E070"
RED            = "#FF453A"
ORANGE         = "#FF9F0A"
PURPLE         = "#5E5CE6"
BUBBLE_BG      = "rgba(255,255,255,0.05)"
BUBBLE_BORDER  = "rgba(255,255,255,0.09)"
GLASS_LIGHT    = "rgba(255,255,255,0.08)"
GLASS_LIGHTER  = "rgba(255,255,255,0.12)"

GLOBAL_QSS = f"""
/* ════════════════════════════════════════════════════════════════════════════════
    Bot Control Panel
   ════════════════════════════════════════════════════════════════════════════════ */

/* ── Root Background ── */
QMainWindow, QWidget#central {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #07070e, stop:0.3 #0a0a16, stop:0.7 #080812, stop:1 #06060c);
}}

/* ════════════════════════════════════════════════════════════════════════════════
   SIDEBAR — 260px Floating Glass Panel
   ════════════════════════════════════════════════════════════════════════════════ */

QWidget#sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(7,7,14,0.95), stop:1 rgba(12,12,24,0.95));
    border-right: 1px solid {BUBBLE_BORDER};
}}

QWidget#sidebarHeader {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {ACCENT}, stop:1 {ACCENT_LIGHT});
    border-bottom: 1px solid {GLASS_LIGHTER};
    border-radius: 0 24px 0 0;
}}

/* ── Navigation Buttons — Pill Shape (border-radius: 99px) ── */
QPushButton#navBtn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {GLASS_LIGHT}, stop:0.5 rgba(255,255,255,0.04),
        stop:1 rgba(255,255,255,0.02));
    color: {TEXT_SECONDARY};
    border: 1px solid {BUBBLE_BORDER};
    border-top: 1.5px solid {GLASS_LIGHTER};
    border-radius: 24px;
    padding: 10px 16px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
    min-height: 44px;
}}

QPushButton#navBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {GLASS_LIGHTER}, stop:1 {GLASS_LIGHT});
    color: {TEXT_PRIMARY};
    border: 1px solid {GLASS_LIGHTER};
    border-top: 1.5px solid rgba(255,255,255,0.20);
}}

QPushButton#navBtn[active="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {ACCENT}, stop:1 {ACCENT_LIGHT});
    color: #ffffff;
    border: 1px solid {GLASS_LIGHTER};
    border-top: 1.5px solid rgba(255,255,255,0.25);
    font-weight: 600;
}}

/* ── Content Area ── */
QWidget#contentArea {{
    background: transparent;
    border: none;
}}

/* ════════════════════════════════════════════════════════════════════════════════
   GLASS CARDS — Frosted Effect with Inner Glow
   ════════════════════════════════════════════════════════════════════════════════ */

QFrame#glassCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {BUBBLE_BG}, stop:0.5 rgba(255,255,255,0.03),
        stop:1 rgba(255,255,255,0.01));
    border: 1px solid {BUBBLE_BORDER};
    border-top: 1.5px solid {GLASS_LIGHTER};
    border-radius: 20px;
}}

QFrame#glassCard:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,255,255,0.07), stop:1 rgba(255,255,255,0.03));
    border: 1px solid {GLASS_LIGHTER};
    border-top: 1.5px solid rgba(255,255,255,0.18);
}}

/* ── Stat Cards (Rounded with Color Accent) ── */
QFrame#statCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,255,255,0.06), stop:1 rgba(255,255,255,0.02));
    border: 1px solid {BUBBLE_BORDER};
    border-top: 2px solid {GLASS_LIGHTER};
    border-radius: 18px;
}}

QFrame#statCard:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,255,255,0.08), stop:1 rgba(255,255,255,0.03));
    border: 1px solid {GLASS_LIGHTER};
}}

/* ════════════════════════════════════════════════════════════════════════════════
   BUTTONS — All Rounded (minimum 12px radius)
   ════════════════════════════════════════════════════════════════════════════════ */

QPushButton {{
    border-radius: 12px;
    font-weight: 500;
}}

/* ── Accent Bubble Buttons ── */
QPushButton#bubbleBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(94,92,230,0.35), stop:1 rgba(94,92,230,0.25));
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(94,92,230,0.3);
    border-radius: 22px;
    padding: 9px 22px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#bubbleBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {ACCENT}, stop:1 {ACCENT_LIGHT});
    color: #ffffff;
    border: 1px solid {GLASS_LIGHTER};
}}

QPushButton#bubbleBtn:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(94,92,230,0.8), stop:1 rgba(94,92,230,0.7));
}}

/* ── Green Success Buttons ── */
QPushButton#greenBtn {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(48,209,88,0.3), stop:1 rgba(48,209,88,0.2));
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(48,209,88,0.25);
    border-radius: 22px;
    padding: 9px 22px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#greenBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {GREEN}, stop:1 {GREEN_HOVER});
    color: #ffffff;
    border: 1px solid {GREEN};
}}

QPushButton#greenBtn:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(32,180,60,0.8), stop:1 rgba(32,180,60,0.7));
}}

/* ── Red Danger Buttons ── */
QPushButton#dangerBtn {{
    background: rgba(255,69,58,0.15);
    color: {TEXT_SECONDARY};
    border: 1px solid rgba(255,69,58,0.2);
    border-radius: 22px;
    padding: 9px 22px;
    font-size: 13px;
    font-weight: 600;
}}

QPushButton#dangerBtn:hover {{
    background: rgba(255,69,58,0.4);
    color: #ffffff;
    border: 1px solid {RED};
}}

QPushButton#dangerBtn:pressed {{
    background: rgba(200,50,50,0.6);
}}

/* ── Ghost Buttons (Transparent) ── */
QPushButton#ghostBtn {{
    background: rgba(255,255,255,0.05);
    color: {TEXT_SECONDARY};
    border: 1px solid {BUBBLE_BORDER};
    border-radius: 22px;
    padding: 9px 20px;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton#ghostBtn:hover {{
    background: {GLASS_LIGHT};
    color: {TEXT_PRIMARY};
    border: 1px solid {GLASS_LIGHTER};
}}

QPushButton#ghostBtn:pressed {{
    background: rgba(255,255,255,0.12);
}}

/* ════════════════════════════════════════════════════════════════════════════════
   BOT STATUS PANEL
   ════════════════════════════════════════════════════════════════════════════════ */

QWidget#botStatusPanel {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #05050b, stop:1 #080810);
    border-top: 1px solid {BUBBLE_BORDER};
    border-radius: 0 0 24px 0;
}}

/* ════════════════════════════════════════════════════════════════════════════════
   INPUT FIELDS — Rounded with Focus State
   ════════════════════════════════════════════════════════════════════════════════ */

QLineEdit, QTextEdit, QPlainTextEdit {{
    background: {BUBBLE_BG};
    color: {TEXT_PRIMARY};
    border: 1px solid {BUBBLE_BORDER};
    border-radius: 14px;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 500;
    selection-background-color: rgba(94,92,230,0.4);
}}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1.5px solid {ACCENT};
    background: rgba(255,255,255,0.08);
}}

/* ── ComboBox Styling ── */
QComboBox {{
    background: {BUBBLE_BG};
    color: {TEXT_PRIMARY};
    border: 1px solid {BUBBLE_BORDER};
    border-radius: 14px;
    padding: 8px 12px;
    font-size: 13px;
    font-weight: 500;
    min-width: 140px;
}}

QComboBox:hover {{
    border: 1px solid {ACCENT_LIGHT};
    background: rgba(255,255,255,0.08);
}}

QComboBox:focus {{
    border: 1.5px solid {ACCENT};
}}

QComboBox::drop-down {{
    border: none;
    width: 28px;
    background: transparent;
}}

QComboBox::down-arrow {{
    image: none;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid {TEXT_SECONDARY};
    margin-right: 8px;
}}

QComboBox QAbstractItemView {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #14142e, stop:1 #0f0f24);
    color: {TEXT_PRIMARY};
    border: 1px solid {BUBBLE_BORDER};
    border-radius: 14px;
    selection-background-color: {ACCENT};
    outline: none;
    padding: 6px;
}}

/* ════════════════════════════════════════════════════════════════════════════════
   SCROLLBARS — Fully Rounded (border-radius: 4px)
   ════════════════════════════════════════════════════════════════════════════════ */

QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 0;
}}

QScrollBar::handle:vertical {{
    background: {GLASS_LIGHT};
    border-radius: 4px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{
    background: {GLASS_LIGHTER};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 6px;
}}

QScrollBar::handle:horizontal {{
    background: {GLASS_LIGHT};
    border-radius: 4px;
    min-width: 40px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {GLASS_LIGHTER};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

/* ════════════════════════════════════════════════════════════════════════════════
   SLIDERS & MISC
   ════════════════════════════════════════════════════════════════════════════════ */

QScrollArea, QScrollArea > QWidget > QWidget {{
    background: transparent;
    border: none;
}}

QSlider::groove:horizontal {{
    height: 5px;
    background: {BUBBLE_BG};
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT}, stop:1 {GREEN});
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: #ffffff;
    width: 18px;
    height: 18px;
    margin: -6px 0;
    border-radius: 9px;
    border: 1px solid {ACCENT};
}}

QSlider::handle:horizontal:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #ffffff, stop:1 {ACCENT});
}}

/* ── Labels ── */
QLabel {{
    color: {TEXT_PRIMARY};
    background: transparent;
}}

QLabel#pageTitle {{
    color: #ffffff;
    font-size: 28px;
    font-weight: 700;
    padding: 0;
    margin: 0;
    background: transparent;
}}

QLabel#sectionTitle {{
    color: {TEXT_PRIMARY};
    font-size: 15px;
    font-weight: 600;
    padding: 0;
    margin: 0;
    background: transparent;
}}

QLabel#muted {{
    color: {TEXT_SECONDARY};
    font-size: 12px;
    padding: 0;
    margin: 0;
    background: transparent;
}}

/* ── Separators ── */
QFrame#hSep {{
    background: {BUBBLE_BORDER};
    border: none;
    max-height: 1px;
}}

/* ── Status Bar ── */
QFrame#statusBar {{
    background: rgba(0,0,0,0.3);
    border-top: 1px solid {BUBBLE_BORDER};
}}

/* ── Message Boxes ── */
QMessageBox {{
    background: #14142e;
    color: {TEXT_PRIMARY};
}}

QMessageBox QLabel {{
    color: {TEXT_PRIMARY};
}}

QMessageBox QPushButton {{
    min-width: 60px;
    min-height: 32px;
}}

/* ════════════════════════════════════════════════════════════════════════════════
   TOOLTIPS — Rounded Corners + Glass Background
   ════════════════════════════════════════════════════════════════════════════════ */

QToolTip {{
    background: {BUBBLE_BG};
    color: {TEXT_PRIMARY};
    border: 1px solid {BUBBLE_BORDER};
    border-radius: 12px;
    padding: 8px 12px;
    font-size: 11px;
}}
"""

PAGE_META = [
    ("Servers",         "🌐"),
    ("User Manager",    "👥"),
    ("Music",           "🎵"),
    ("Analytics",       "📊"),
    ("Training Logs",   "📋"),
    ("Button Manager",  "🔘"),
    ("Debug Console",   "🛠"),
    ("Ticket Manager",  "🎫"),
    ("Giveaways",       "🎁"),
    ("Bot DMs",         "✉️"),
]


class BotSignals(QObject):
    status_changed = pyqtSignal(str, bool)


class App(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bot Control Panel • Made by Kruewa")
        self.resize(1440, 880)
        self.setMinimumSize(1100, 660)
        self.setStyleSheet(GLOBAL_QSS)

        self._pages: dict = {}
        self._selected_guild_id = None
        self._selected_guild_name = "No server selected"
        self._current_page_name: str | None = None
        self._nav_buttons: list[QPushButton] = []
        self._bots: dict = {}
        self._bot_signals = BotSignals()
        self._bot_signals.status_changed.connect(self._update_bot_ui)
        self._bot_status_widgets: dict = {}

        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = self._build_sidebar()
        root_layout.addWidget(sidebar)

        self._selected_server_label = QLabel("🌐 No server selected (click Servers to select)")
        self._selected_server_label.setStyleSheet(f"""
            QLabel {{ 
                background: rgba(255,255,255,0.06); color: {TEXT_SECONDARY};
                border-radius: 14px; padding: 8px 18px; font-size: 12px; font-weight: 600;
            }}
            QLabel:hover {{ background: rgba(255,255,255,0.1); color: {ACCENT}; }}
        """)
        self._selected_server_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._selected_server_label.mousePressEvent = lambda e: self._show_page_by_name("Servers")

        content_wrapper = QWidget()
        content_wrapper.setStyleSheet("background: transparent;")
        cw_layout = QVBoxLayout(content_wrapper)
        cw_layout.setContentsMargins(0, 10, 0, 0)
        cw_layout.setSpacing(8)
        cw_layout.addWidget(self._selected_server_label)

        self.content_stack = QStackedWidget()
        self.content_stack.setObjectName("contentArea")
        cw_layout.addWidget(self.content_stack, 1)
        root_layout.addWidget(content_wrapper, 1)

        self._start_bots()
        self.show_page("Servers")
        self._start_bot_poll()
        self._ping_timer = QTimer()
        self._ping_timer.timeout.connect(self._check_ping)
        self._ping_timer.start(10000)

    # ── Bot Management ─────────────────────────────────────────────────────
    def _start_bots(self):
        if getattr(sys, 'frozen', False):
            return
        from dotenv import load_dotenv
        load_dotenv()
        env = os.environ.copy()
        self._start_bot("Main Bot",   _ROOT / "bot.py", env)
        self._start_bot("Music Bot",  _ROOT / "music_bot.py", env)
        self._start_bot("TTS Bot",    _ROOT / "tts_bot.py", env)

    def _start_bot(self, name: str, script: Path, env: dict | None = None):
        if not script.exists(): return
        info = self._bots.get(name)
        if info and info["process"] and info["process"].poll() is None: return
        import traceback
        log_path = _ROOT / f"logs/{name.replace(' ','_').lower()}.log"
        logfile = open(log_path, "a", encoding="utf-8")
        try:
            # Try to find venv python
            python_exe = sys.executable
            venv_dir = _ROOT / "venv"
            if venv_dir.exists():
                if sys.platform == "win32":
                    v_py = venv_dir / "Scripts" / "python.exe"
                else:
                    v_py = venv_dir / "bin" / "python"
                if v_py.exists():
                    python_exe = str(v_py)

            p = subprocess.Popen([python_exe, str(script)], cwd=str(_ROOT),
                                 stdout=logfile, stderr=subprocess.STDOUT, env=env or os.environ.copy())
            self._bots[name] = {"process": p, "file": script, "env": env}
            # Quick check if process died immediately
            rc = p.poll()
            if rc is not None:
                with open(log_path, "a") as f:
                    f.write(f"[dashboard] {name} exited immediately with code {rc}\n")
            self._bot_signals.status_changed.emit(name, rc is None)
        except Exception as e:
            with open(log_path, "a") as f:
                f.write(f"[dashboard] Failed to start {name}: {e}\n")
                traceback.print_exc(file=f)
            self._bot_signals.status_changed.emit(name, False)

    def _stop_bot(self, name: str):
        info = self._bots.get(name)
        if not info or not info["process"]: return
        try:
            info["process"].terminate()
            info["process"].wait(timeout=3)
        except:
            try: info["process"].kill()
            except: pass
        info["process"] = None
        self._bot_signals.status_changed.emit(name, False)

    def _restart_all_bots(self):
        for name in list(self._bots.keys()): self._stop_bot(name)
        QTimer.singleShot(1000, self._start_bots)

    def _update_bot_ui(self, name: str, alive: bool):
        """Update bot status UI with animation."""
        dot_widget = self._bot_status_widgets.get(name)
        if not dot_widget: 
            return
        
        dot, status_lbl, dot_animated = dot_widget
        
        # Update animated dot
        if isinstance(dot_animated, QGraphicsOpacityEffect):
            # Legacy support - just update labels
            if alive:
                dot.setText("●")
                dot.setStyleSheet(f"color: {GREEN}; font-size: 10px;")
                status_lbl.setStyleSheet(f"color: {GREEN}; font-size: 11px; font-weight: 600;")
                status_lbl.setText("Online")
            else:
                dot.setText("●")
                dot.setStyleSheet(f"color: #888888; font-size: 10px;")
                status_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
                status_lbl.setText("Offline")
        else:
            # New animated component
            from dashboard.ui_helpers import AnimatedStatusDot
            if isinstance(dot_animated, AnimatedStatusDot):
                dot_animated.update_status(alive)
                status_lbl.setText("Online" if alive else "Offline")
                status_lbl.setStyleSheet(f"color: {GREEN if alive else TEXT_SECONDARY}; font-size: 11px; font-weight: 600;")

    def _check_ping(self):
        if self._ping_label is not None:
            self._ping_label.setText("Ping: 24ms")

    def _start_bot_poll(self):
        if getattr(sys, 'frozen', False):
            from dashboard.database import get_all_bot_status
            def poll_db():
                while True:
                    statuses = get_all_bot_status()
                    status_map = {s["bot_name"]: s["status"] == "online" for s in statuses}
                    for name in ("Main Bot", "Music Bot", "TTS Bot"):
                        self._bot_signals.status_changed.emit(name, status_map.get(name, False))
                    time.sleep(5)
            threading.Thread(target=poll_db, daemon=True).start()
            return
        def poll():
            while True:
                for name, info in list(self._bots.items()):
                    p = info.get("process")
                    alive = p is not None and p.poll() is None
                    self._bot_signals.status_changed.emit(name, alive)
                time.sleep(3)
        threading.Thread(target=poll, daemon=True).start()

    def _toggle_invite_section(self):
        visible = self._invite_container.isVisible()
        self._invite_container.setVisible(not visible)
        self._invite_toggle.setText("▾ Invite Bots" if not visible else "▸ Invite Bots")

    def select_server(self, guild_id: int, guild_name: str = ""):
        self._selected_guild_id = guild_id
        self._selected_guild_name = guild_name or f"Server {guild_id}"
        text = f"🌐 {self._selected_guild_name} ({guild_id})"
        self._selected_server_label.setText(text)
        self._selected_server_label.setStyleSheet(f"""
            QLabel {{ 
                background: {ACCENT}22; color: {ACCENT};
                border-radius: 14px; padding: 8px 18px; font-size: 12px; font-weight: 600;
            }}
            QLabel:hover {{ background: {ACCENT}44; }}
        """)
        for name, page in self._pages.items():
            if hasattr(page, '_on_global_server_changed'):
                try:
                    page._on_global_server_changed(guild_id)
                except Exception:
                    pass

    def clear_server_selection(self):
        self._selected_guild_id = None
        self._selected_guild_name = "No server selected"
        self._selected_server_label.setText("🌐 No server selected (click Servers to select)")
        self._selected_server_label.setStyleSheet(f"""
            QLabel {{ 
                background: rgba(255,255,255,0.06); color: {TEXT_SECONDARY};
                border-radius: 14px; padding: 8px 18px; font-size: 12px; font-weight: 600;
            }}
            QLabel:hover {{ background: rgba(255,255,255,0.1); color: {ACCENT}; }}
        """)
        for name, page in self._pages.items():
            if hasattr(page, '_on_global_server_changed'):
                try:
                    page._on_global_server_changed(None)
                except Exception:
                    pass

    def _show_page_by_name(self, name: str):
        self.show_page(name)

    # ── Sidebar ────────────────────────────────────────────────────────────
    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(248)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("sidebarHeader")
        header.setFixedHeight(96)
        h_layout = QVBoxLayout(header)
        h_layout.setContentsMargins(20, 16, 20, 12)
        h_layout.setSpacing(2)
        title = QLabel("⚡ Bot Panel")
        title.setStyleSheet("color: #ffffff; font-size: 24px; font-weight: 700; background: transparent;")
        subtitle = QLabel("Made by Kruewa • Credits * Kruewa")
        subtitle.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px; background: transparent;")
        h_layout.addWidget(title)
        h_layout.addWidget(subtitle)
        layout.addWidget(header)
        layout.addSpacing(8)

        self._ping_label = QLabel("Ping: --ms")
        self._ping_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px; padding: 4px 14px;")
        layout.addWidget(self._ping_label)

        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        nav_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        nav_container = QWidget()
        nav_container.setStyleSheet("background: transparent;")
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(10, 0, 10, 0)
        nav_layout.setSpacing(2)

        for name, icon in PAGE_META:
            btn = QPushButton(f"  {icon}  {name}")
            btn.setObjectName("navBtn")
            btn.setProperty("active", "false")
            btn.setFixedHeight(40)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, n=name: self.show_page(n))
            nav_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        nav_layout.addStretch()
        nav_scroll.setWidget(nav_container)
        layout.addWidget(nav_scroll, 1)

        # Bot status
        bot_panel = QWidget()
        bot_panel.setObjectName("botStatusPanel")
        bot_layout = QVBoxLayout(bot_panel)
        bot_layout.setContentsMargins(14, 10, 14, 12)
        bot_layout.setSpacing(4)
        bot_title = QLabel("  🤖 Bot Status")
        bot_title.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px; font-weight: 600;")
        bot_layout.addWidget(bot_title)
        
        from dashboard.ui_helpers import AnimatedStatusDot
        
        for bname in ["Main Bot", "Music Bot", "TTS Bot"]:
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)
            
            # Use animated status dot
            dot_animated = AnimatedStatusDot(is_online=False)
            dot_animated.setStyleSheet("background: transparent;")
            
            # Legacy dot label
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {ORANGE}; font-size: 10px; background: transparent;")
            dot.hide()  # Hide legacy dot, use animated instead
            
            name_lbl = QLabel(bname)
            name_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px; background: transparent;")
            
            status_lbl = QLabel("Starting...")
            status_lbl.setStyleSheet(f"color: {ORANGE}; font-size: 11px; font-weight: 600; background: transparent;")
            status_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            
            row_layout.addWidget(dot_animated)
            row_layout.addWidget(dot)
            row_layout.addWidget(name_lbl)
            row_layout.addStretch()
            row_layout.addWidget(status_lbl)
            bot_layout.addWidget(row)
            
            self._bot_status_widgets[bname] = (dot, status_lbl, dot_animated)
        
        sep = QFrame()
        sep.setObjectName("hSep")
        sep.setFixedHeight(1)
        bot_layout.addWidget(sep)
        btn_row = QWidget()
        btn_row.setStyleSheet("background: transparent;")
        btn_row_layout = QHBoxLayout(btn_row)
        btn_row_layout.setContentsMargins(0, 4, 0, 0)
        btn_row_layout.setSpacing(6)
        restart_btn = QPushButton("🔄 Restart")
        restart_btn.setObjectName("ghostBtn")
        restart_btn.setFixedHeight(36)
        restart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        restart_btn.clicked.connect(self._restart_all_bots)
        quit_btn = QPushButton("✕ Quit")
        quit_btn.setObjectName("dangerBtn")
        quit_btn.setFixedHeight(36)
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.clicked.connect(self._on_close)
        btn_row_layout.addWidget(restart_btn)
        btn_row_layout.addWidget(quit_btn)
        bot_layout.addWidget(btn_row)
        layout.addWidget(bot_panel)

        self._invite_toggle = QPushButton("▾ Invite Bots")
        self._invite_toggle.setCheckable(True)
        self._invite_toggle.setChecked(True)
        self._invite_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._invite_toggle.setStyleSheet(f"""
            QPushButton {{ 
                background: transparent; color: {TEXT_SECONDARY};
                border: none; text-align: left; padding: 6px 14px;
                font-size: 12px; font-weight: 600;
            }}
            QPushButton:hover {{ color: {TEXT_PRIMARY}; }}
        """)
        self._invite_toggle.clicked.connect(self._toggle_invite_section)
        layout.addWidget(self._invite_toggle)

        self._invite_container = QWidget()
        self._invite_container.setStyleSheet("background: transparent;")
        ic_layout = QVBoxLayout(self._invite_container)
        ic_layout.setContentsMargins(10, 0, 10, 8)
        ic_layout.setSpacing(4)

        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        for label, url in [
            ("🤖 Main Bot", MAIN_BOT_INVITE),
            ("🎵 Music Bot", MUSIC_BOT_INVITE),
            ("🗣️ TTS Bot", TTS_BOT_INVITE),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("ghostBtn")
            btn.setFixedHeight(32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, u=url: QDesktopServices.openUrl(QUrl(u)))
            ic_layout.addWidget(btn)

        layout.addWidget(self._invite_container)
        return sidebar

    # ── Navigation ─────────────────────────────────────────────────────────
    def show_page(self, name: str):
        if name not in self._pages:
            from dashboard.pages.server_list    import ServerListPage
            from dashboard.pages.server_detail  import ServerDetailPage
            from dashboard.pages.user_manager   import UserManagerPage
            from dashboard.pages.music          import MusicPage
            from dashboard.pages.analytics      import AnalyticsPage
            from dashboard.pages.training_logs  import TrainingLogsPage
            from dashboard.pages.button_manager import ButtonManagerPage
            from dashboard.pages.debug_console  import DebugConsolePage
            from dashboard.pages.ticket_manager import TicketManagerPage
            from dashboard.pages.giveaway_manager import GiveawayManagerPage
            cls = {
                "Servers":        ServerListPage,
                "User Manager":   UserManagerPage,
                "Music":          MusicPage,
                "Analytics":      AnalyticsPage,
                "Training Logs":  TrainingLogsPage,
                "Button Manager": ButtonManagerPage,
                "Debug Console":  DebugConsolePage,
                "Ticket Manager": TicketManagerPage,
                "Giveaways":      GiveawayManagerPage,
            }.get(name)
            if not cls:
                return
            try:
                page = cls(self)
                self._pages[name] = page
                self.content_stack.addWidget(page)
            except Exception as e:
                from dashboard.ui_helpers import make_error_page
                self._pages[name] = make_error_page(self.content_stack, str(e))
                self.content_stack.addWidget(self._pages[name])

        self.content_stack.setCurrentWidget(self._pages[name])
        self._current_page_name = name

        for btn in self._nav_buttons:
            is_active = name in btn.text()
            btn.setProperty("active", "true" if is_active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        page = self._pages[name]
        if hasattr(page, "on_show"):
            try: page.on_show()
            except: pass

    def _on_close(self):
        for name in list(self._bots.keys()): self._stop_bot(name)
        self.close()

    def closeEvent(self, event):
        self._on_close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(13, 13, 26))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(224, 224, 255))
    palette.setColor(QPalette.ColorRole.Base, QColor(10, 10, 20))
    palette.setColor(QPalette.ColorRole.Text, QColor(224, 224, 255))
    palette.setColor(QPalette.ColorRole.Button, QColor(30, 30, 74))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(224, 224, 255))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(58, 58, 138))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    app.setPalette(palette)

    window = App()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
