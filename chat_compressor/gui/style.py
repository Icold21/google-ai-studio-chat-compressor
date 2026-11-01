"""Light and dark themes for the GUI."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtGui import QColor, QPalette

LIGHT = {
    "bg": "#F6F8FC",
    "card": "#FFFFFF",
    "border": "#DADCE0",
    "text": "#202124",
    "muted": "#5F6368",
    "accent": "#1A73E8",
    "accent_hover": "#1765CC",
    "accent_soft": "#E8F0FE",
    "success": "#137333",
    "danger": "#C5221F",
    "field": "#FFFFFF",
    "on_accent": "#FFFFFF",
}

DARK = {
    "bg": "#17181A",
    "card": "#202124",
    "border": "#3C4043",
    "text": "#E8EAED",
    "muted": "#9AA0A6",
    "accent": "#8AB4F8",
    "accent_hover": "#AECBFA",
    "accent_soft": "#283142",
    "success": "#81C995",
    "danger": "#F28B82",
    "field": "#2A2B2E",
    "on_accent": "#17181A",
}


def is_dark_palette(palette) -> bool:
    """Detect a dark system theme from the current palette."""
    try:
        return palette.color(QPalette.ColorRole.Window).lightness() < 128
    except Exception:  # noqa: BLE001
        return False


def _dark_palette() -> QPalette:
    c = DARK
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: c["bg"],
        QPalette.ColorRole.WindowText: c["text"],
        QPalette.ColorRole.Base: c["card"],
        QPalette.ColorRole.AlternateBase: c["field"],
        QPalette.ColorRole.ToolTipBase: c["card"],
        QPalette.ColorRole.ToolTipText: c["text"],
        QPalette.ColorRole.Text: c["text"],
        QPalette.ColorRole.Button: c["field"],
        QPalette.ColorRole.ButtonText: c["text"],
        QPalette.ColorRole.BrightText: "#FFFFFF",
        QPalette.ColorRole.Highlight: c["accent"],
        QPalette.ColorRole.HighlightedText: "#17181A",
        QPalette.ColorRole.PlaceholderText: c["muted"],
    }
    for role, value in roles.items():
        palette.setColor(role, QColor(value))
    return palette


def apply_theme(app, dark: bool) -> None:
    """Apply both the palette (for popups) and the stylesheet."""
    if dark:
        app.setPalette(_dark_palette())
    else:
        app.setPalette(app.style().standardPalette())
    app.setStyleSheet(stylesheet(dark))


def stylesheet(dark: bool = False) -> str:
    c = DARK if dark else LIGHT
    assets = Path(__file__).parent / "assets"
    check_icon = (assets / ("check-dark.svg" if dark else "check-light.svg")).as_posix()
    return f"""
    QWidget {{
        background-color: {c['bg']};
        color: {c['text']};
        font-size: 13px;
    }}
    QScrollArea, QScrollArea > QWidget > QWidget {{
        background: transparent;
        border: none;
    }}
    QLabel, QCheckBox, QRadioButton {{
        background: transparent;
    }}
    QWidget#plain {{
        background: transparent;
    }}
    QLabel#title {{
        font-size: 22px;
        font-weight: 600;
        color: {c['text']};
    }}
    QLabel#subtitle {{
        color: {c['muted']};
        font-size: 12px;
    }}
    QLabel#hint {{
        color: {c['muted']};
        font-size: 11px;
    }}
    QLabel#status {{
        color: {c['muted']};
    }}
    QLabel#info {{
        background-color: {c['card']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 10px 12px;
        color: {c['text']};
    }}
    QGroupBox {{
        background-color: {c['card']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        margin-top: 8px;
        padding: 10px 10px 8px 10px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        top: 2px;
        padding: 0 6px;
        color: {c['muted']};
        font-weight: 600;
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {c['field']};
        border: 1px solid {c['border']};
        border-radius: 7px;
        padding: 6px 8px;
        selection-background-color: {c['accent']};
        selection-color: {c['on_accent']};
        min-height: 20px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {c['accent']};
    }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
        color: {c['muted']};
        background-color: {c['bg']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 20px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {c['card']};
        color: {c['text']};
        border: 1px solid {c['border']};
        selection-background-color: {c['accent']};
        selection-color: {c['on_accent']};
        outline: none;
    }}
    QPushButton {{
        background-color: {c['field']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 7px 14px;
        min-height: 20px;
    }}
    QPushButton:hover {{
        border-color: {c['accent']};
    }}
    QPushButton:disabled {{
        color: {c['muted']};
        border-color: {c['border']};
    }}
    QPushButton#primary {{
        background-color: {c['accent']};
        border: 1px solid {c['accent']};
        color: {c['on_accent']};
        font-weight: 600;
        padding: 9px 22px;
    }}
    QPushButton#primary:hover {{
        background-color: {c['accent_hover']};
    }}
    QPushButton#primary:disabled {{
        background-color: {c['border']};
        border-color: {c['border']};
        color: {c['muted']};
    }}
    QPushButton#danger {{
        color: {c['danger']};
    }}
    QProgressBar {{
        border: 1px solid {c['border']};
        border-radius: 6px;
        background-color: {c['card']};
        height: 14px;
        text-align: center;
        font-size: 10px;
        color: {c['muted']};
    }}
    QProgressBar::chunk {{
        border-radius: 5px;
        background-color: {c['accent']};
    }}
    QPlainTextEdit {{
        background-color: {c['card']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        font-family: "Cascadia Mono", "Consolas", "Menlo", monospace;
        font-size: 11px;
        color: {c['muted']};
        padding: 6px;
    }}
    QCheckBox, QRadioButton {{
        spacing: 10px;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border: 1px solid {c['border']};
        border-radius: 4px;
        background-color: {c['field']};
    }}
    QCheckBox::indicator:hover {{
        border-color: {c['accent']};
    }}
    QCheckBox::indicator:checked {{
        border: 1px solid {c['accent']};
        background-color: {c['accent']};
        image: url("{check_icon}");
    }}
    QRadioButton::indicator {{
        width: 15px;
        height: 15px;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {c['border']};
        border-radius: 5px;
        min-height: 24px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QToolTip {{
        background-color: {c['card']};
        color: {c['text']};
        border: 1px solid {c['border']};
        padding: 4px;
    }}
    """
