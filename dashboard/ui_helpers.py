"""Enhanced UI Helpers — iOS Bubble Glass Glassmorphism Theme with Animations"""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QScrollArea, QComboBox, QLineEdit, QSlider, QSizePolicy, QGraphicsOpacityEffect
)
from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, pyqtSignal
from PyQt6.QtGui import QFont

# ════════════════════════════════════════════════════════════════════════════════
# iOS Bubble Glass Color Palette
# ════════════════════════════════════════════════════════════════════════════════

TEXT_PRIMARY   = "#f5f5ff"
TEXT_SECONDARY = "#a0a0c8"
ACCENT         = "#5E5CE6"
ACCENT_HOVER   = "#7070F0"
ACCENT_LIGHT   = "#7070F0"
CARD_BG        = "rgba(255,255,255,0.05)"
CARD_BORDER    = "rgba(255,255,255,0.09)"
GREEN          = "#30D158"
GREEN_HOVER    = "#40E070"
RED            = "#FF453A"
ORANGE         = "#FF9F0A"
PURPLE         = "#5E5CE6"
SURFACE        = "#0c0c18"
GLASS_LIGHT    = "rgba(255,255,255,0.08)"
GLASS_LIGHTER  = "rgba(255,255,255,0.12)"


# ════════════════════════════════════════════════════════════════════════════════
# Core Factories
# ════════════════════════════════════════════════════════════════════════════════

def glass_card(parent: QWidget | None = None, radius: int = 20) -> QFrame:
    """Create a frosted glass card with rounded corners (iOS style, 20px default)."""
    card = QFrame(parent)
    card.setObjectName("glassCard")
    card.setStyleSheet(f"""
        QFrame#glassCard {{
            border-radius: {radius}px;
        }}
    """)
    return card


def stat_card(parent: QWidget, label: str, value: str = "0",
              color: str = GREEN, icon: str = "") -> QFrame:
    """Create a stat card with label, value, and optional icon."""
    card = QFrame(parent)
    card.setObjectName("statCard")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(6)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    
    if icon:
        icon_lbl = QLabel(icon)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("font-size: 24px;")
        layout.addWidget(icon_lbl)
    
    lbl = QLabel(label)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; font-weight: 600;")
    
    val = QLabel(value)
    val.setAlignment(Qt.AlignmentFlag.AlignCenter)
    val.setStyleSheet(f"color: {color}; font-size: 24px; font-weight: 700;")
    
    layout.addWidget(lbl)
    layout.addWidget(val)
    return card


def page_title(text: str, parent: QWidget | None = None) -> QLabel:
    """Create a large page title label (28px, bold)."""
    lbl = QLabel(text, parent)
    lbl.setObjectName("pageTitle")
    return lbl


def section_title(text: str, parent: QWidget | None = None) -> QLabel:
    """Create a section title label (15px, semi-bold)."""
    lbl = QLabel(text, parent)
    lbl.setObjectName("sectionTitle")
    return lbl


def muted_label(text: str, parent: QWidget | None = None) -> QLabel:
    """Create a muted text label (12px, secondary color)."""
    lbl = QLabel(text, parent)
    lbl.setObjectName("muted")
    return lbl


def badge(text: str, color: str = ACCENT, parent: QWidget | None = None) -> QLabel:
    """Create a pill-shaped badge (border-radius: 99px)."""
    badge = QLabel(text, parent)
    badge.setStyleSheet(f"""
        QLabel {{
            background: rgba(94,92,230,0.15);
            color: {color};
            border: 1px solid rgba(94,92,230,0.25);
            border-radius: 99px;
            padding: 4px 12px;
            font-size: 11px;
            font-weight: 600;
        }}
    """)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return badge


# ════════════════════════════════════════════════════════════════════════════════
# Button Factories
# ════════════════════════════════════════════════════════════════════════════════

def accent_button(text: str, parent: QWidget | None = None) -> QPushButton:
    """Create a primary accent button (purple, 22px border-radius)."""
    btn = QPushButton(text, parent)
    btn.setObjectName("bubbleBtn")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def green_button(text: str, parent: QWidget | None = None) -> QPushButton:
    """Create a green success button (22px border-radius)."""
    btn = QPushButton(text, parent)
    btn.setObjectName("greenBtn")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def danger_button(text: str, parent: QWidget | None = None) -> QPushButton:
    """Create a red danger button (22px border-radius)."""
    btn = QPushButton(text, parent)
    btn.setObjectName("dangerBtn")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def ghost_button(text: str, parent: QWidget | None = None) -> QPushButton:
    """Create a transparent ghost button (22px border-radius)."""
    btn = QPushButton(text, parent)
    btn.setObjectName("ghostBtn")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


# ════════════════════════════════════════════════════════════════════════════════
# Input Factories
# ════════════════════════════════════════════════════════════════════════════════

def styled_entry(placeholder: str = "", parent: QWidget | None = None) -> QLineEdit:
    """Create a glass-styled text entry (14px border-radius)."""
    entry = QLineEdit(parent)
    entry.setPlaceholderText(placeholder)
    entry.setStyleSheet(f"""
        QLineEdit {{
            background-color: {CARD_BG};
            color: {TEXT_PRIMARY};
            border: 1px solid {CARD_BORDER};
            border-radius: 14px;
            padding: 9px 14px;
            font-size: 13px;
            font-weight: 500;
            selection-background-color: {ACCENT_LIGHT};
        }}
        QLineEdit:focus {{
            border: 1.5px solid {ACCENT};
            background-color: rgba(255,255,255,0.08);
        }}
    """)
    return entry


def styled_combo(parent: QWidget | None = None) -> QComboBox:
    """Create a glass-styled combo box (14px border-radius)."""
    cb = QComboBox(parent)
    cb.setStyleSheet(f"""
        QComboBox {{
            background-color: {CARD_BG};
            color: {TEXT_PRIMARY};
            border: 1px solid {CARD_BORDER};
            border-radius: 14px;
            padding: 8px 12px;
            font-size: 13px;
            font-weight: 500;
            min-width: 140px;
        }}
        QComboBox:hover {{
            border: 1px solid {ACCENT_LIGHT};
            background-color: rgba(255,255,255,0.08);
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
            background-color: #14142e;
            color: {TEXT_PRIMARY};
            border: 1px solid {CARD_BORDER};
            border-radius: 14px;
            selection-background-color: {ACCENT};
            outline: none;
            padding: 6px;
        }}
    """)
    return cb


def styled_slider(orientation: Qt.Orientation = Qt.Orientation.Horizontal,
                  parent: QWidget | None = None) -> QSlider:
    """Create a glass-styled slider."""
    s = QSlider(orientation, parent)
    s.setStyleSheet(f"""
        QSlider::groove:horizontal {{
            height: 5px;
            background: {CARD_BG};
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
    """)
    return s


# ════════════════════════════════════════════════════════════════════════════════
# Layout & Container Factories
# ════════════════════════════════════════════════════════════════════════════════

def hsep(parent: QWidget | None = None) -> QFrame:
    """Create a horizontal separator line."""
    sep = QFrame(parent)
    sep.setObjectName("hSep")
    sep.setFrameShape(QFrame.Shape.HLine)
    sep.setFixedHeight(1)
    return sep


def scroll_area(inner: QWidget, parent: QWidget | None = None) -> QScrollArea:
    """Create a transparent scroll area."""
    sa = QScrollArea(parent)
    sa.setWidgetResizable(True)
    sa.setWidget(inner)
    sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    inner.setStyleSheet("background: transparent;")
    return sa


def make_error_page(parent: QWidget, message: str) -> QWidget:
    """Create an error page display."""
    w = QWidget(parent)
    layout = QVBoxLayout(w)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl = QLabel(f"⚠  Error: {message}")
    lbl.setStyleSheet(f"color: {RED}; font-size: 14px;")
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setWordWrap(True)
    layout.addWidget(lbl)
    return w


# ════════════════════════════════════════════════════════════════════════════════
# Advanced Components with Animations
# ════════════════════════════════════════════════════════════════════════════════

class StatusBar(QFrame):
    """Enhanced status bar with animated status updates."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statusBar")
        self.setFixedHeight(32)
        self.setStyleSheet(f"""
            QFrame#statusBar {{
                background-color: rgba(0,0,0,0.3);
                border-top: 1px solid {CARD_BORDER};
            }}
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)
        self._label = QLabel("✅ Ready")
        self._label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px; font-weight: 500;")
        layout.addWidget(self._label)
        layout.addStretch()

    def set(self, text: str, color: str = TEXT_SECONDARY):
        """Update status text and color."""
        self._label.setText(text)
        self._label.setStyleSheet(f"color: {color}; font-size: 10px; font-weight: 500;")


class PageHeader(QFrame):
    """Page header with title and controls."""
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title_label = page_title(title)
        layout.addWidget(self.title_label)
        layout.addStretch()

    def set_title(self, text: str):
        """Update page title."""
        self.title_label.setText(text)


class AnimatedStatusDot(QLabel):
    """Animated status dot with pulse effect for bot status."""
    def __init__(self, is_online: bool = False, parent=None):
        super().__init__("●", parent)
        self.is_online = is_online
        self._pulse_anim = None
        self._opacity_effect = None
        self._setup_pulse()
        self.update_status(is_online)

    def update_status(self, is_online: bool):
        """Update status and trigger animation."""
        self.is_online = is_online
        if is_online:
            self.setStyleSheet(f"color: {GREEN}; font-size: 12px; font-weight: bold;")
            self._start_pulse()
        else:
            self.setStyleSheet(f"color: #888; font-size: 12px; font-weight: bold;")
            self._stop_pulse()

    def _setup_pulse(self):
        """Setup pulse animation."""
        if self._opacity_effect is None:
            self._opacity_effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(self._opacity_effect)

    def _start_pulse(self):
        """Start pulse animation (for online status)."""
        if self._pulse_anim and self._pulse_anim.state() == self._pulse_anim.State.Running:
            return
        
        if not self._opacity_effect:
            self._setup_pulse()
        
        self._pulse_anim = QPropertyAnimation(self._opacity_effect, b"opacity")
        self._pulse_anim.setDuration(1500)
        self._pulse_anim.setStartValue(1.0)
        self._pulse_anim.setEndValue(0.5)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        
        # Loop animation
        self._pulse_anim.finished.connect(self._on_pulse_finished)
        self._pulse_anim.start()

    def _stop_pulse(self):
        """Stop pulse animation."""
        if self._pulse_anim and self._pulse_anim.state() == self._pulse_anim.State.Running:
            self._pulse_anim.stop()
        if self._opacity_effect:
            self._opacity_effect.setOpacity(1.0)

    def _on_pulse_finished(self):
        """Repeat pulse animation."""
        if self.is_online:
            self._start_pulse()


class GlassPanel(QFrame):
    """Reusable glass panel with optional icon and title."""
    def __init__(self, title: str = "", icon: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("glassCard")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        
        if icon or title:
            header = QWidget()
            header.setStyleSheet("background: transparent;")
            h_layout = QHBoxLayout(header)
            h_layout.setContentsMargins(0, 0, 0, 0)
            h_layout.setSpacing(8)
            
            if icon:
                icon_lbl = QLabel(icon)
                icon_lbl.setStyleSheet("font-size: 20px;")
                h_layout.addWidget(icon_lbl)
            
            if title:
                title_lbl = section_title(title)
                h_layout.addWidget(title_lbl)
            
            h_layout.addStretch()
            layout.addWidget(header)
            layout.addWidget(hsep())
        
        self.content_layout = layout

    def set_content(self, widget: QWidget):
        """Add content widget to panel."""
        self.content_layout.addWidget(widget)


class AnimatedButton(QPushButton):
    """Button with smooth hover/press animations."""
    def __init__(self, text: str, style_type: str = "accent", parent=None):
        super().__init__(text, parent)
        self.style_type = style_type
        self._setup_style()
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _setup_style(self):
        """Setup button style based on type."""
        style_map = {
            "accent": "bubbleBtn",
            "green": "greenBtn",
            "danger": "dangerBtn",
            "ghost": "ghostBtn"
        }
        self.setObjectName(style_map.get(self.style_type, "bubbleBtn"))

    def enterEvent(self, event):
        """Smooth hover effect."""
        super().enterEvent(event)
        self.style().unpolish(self)
        self.style().polish(self)

    def leaveEvent(self, event):
        """Smooth leave effect."""
        super().leaveEvent(event)
        self.style().unpolish(self)
        self.style().polish(self)

