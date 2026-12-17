# -*- coding: utf-8 -*-
"""主题系统：深色 / 浅色两套完整配色，运行时可切换

用法：
    from ui import theme
    theme.apply(app, "dark")     # 或 "light"
    theme.c("accent")            # 取当前配色，给 HTML / 内联样式用
"""
from __future__ import annotations

from string import Template

DARK = {
    "bg": "#0E1015",
    "surface": "#16191F",
    "surface2": "#1C2027",
    "surface3": "#242933",
    "surface_hover": "#2D333F",
    "input_bg": "#11141A",
    "border": "#2B313C",
    "border2": "#3B4350",
    "text": "#E9EDF3",
    "dim": "#9AA4B4",
    "muted": "#6B7484",
    "accent": "#5B8CFF",
    "accent_hover": "#7BA4FF",
    "accent2": "#8B6CFF",
    "accent_dim": "#2A3C63",
    "on_accent": "#FFFFFF",
    "ok": "#34D399",
    "ok_bg": "#12251C",
    "ok_border": "#2A5741",
    "warn": "#FBBF24",
    "danger": "#F87171",
    "danger_bg": "#301B1E",
    "danger_border": "#663036",
    "row_alt": "#191D24",
    "sel_bg": "#2A3C63",
    "code_bg": "#11141A",
}

LIGHT = {
    "bg": "#EEF1F6",
    "surface": "#FFFFFF",
    "surface2": "#F7F9FC",
    "surface3": "#E9EEF6",
    "surface_hover": "#DCE4F0",
    "input_bg": "#FFFFFF",
    "border": "#DCE2EC",
    "border2": "#C4CEDD",
    "text": "#161B24",
    "dim": "#5A6577",
    "muted": "#8A94A6",
    "accent": "#2F6BFF",
    "accent_hover": "#1E56E8",
    "accent2": "#7C5CFF",
    "accent_dim": "#D7E3FF",
    "on_accent": "#FFFFFF",
    "ok": "#0E9F6E",
    "ok_bg": "#EAFBF3",
    "ok_border": "#A7E8CB",
    "warn": "#C2760A",
    "danger": "#DC2626",
    "danger_bg": "#FEF1F1",
    "danger_border": "#F8C9C9",
    "row_alt": "#FAFBFD",
    "sel_bg": "#D7E3FF",
    "code_bg": "#F5F7FB",
}

PALETTES = {"dark": DARK, "light": LIGHT}
THEME_NAMES = {"dark": "深色（夜间）", "light": "浅色（白天）"}

_state = {"mode": "dark"}


def mode() -> str:
    return _state["mode"]


def set_mode(m: str) -> str:
    _state["mode"] = m if m in PALETTES else "dark"
    return _state["mode"]


def c(key: str) -> str:
    """取当前主题的颜色值"""
    return PALETTES[_state["mode"]].get(key, "#000000")


_QSS = Template("""
* {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", sans-serif;
    outline: none;
}
QWidget { background: $bg; color: $text; font-size: 13px; }
QMainWindow, QDialog { background: $bg; }
/* 文字类控件一律透明，否则会在卡片上刷出一块突兀的底色 */
QLabel, QCheckBox, QRadioButton, QGroupBox::title { background: transparent; }
QToolTip {
    background: $surface3; color: $text; border: 1px solid $border2;
    border-radius: 7px; padding: 7px 10px;
}

/* ---------------- 标签页 ---------------- */
QTabWidget::pane {
    border: 1px solid $border;
    border-radius: 14px;
    background: $surface;
    top: -1px;
}
QTabBar { background: transparent; }
QTabBar::tab {
    background: transparent;
    color: $dim;
    padding: 8px 20px;
    margin: 7px 3px 7px 0;
    border: 1px solid transparent;
    border-radius: 10px;
    font-size: 13px;
}
QTabBar::tab:hover { color: $text; background: $surface2; }
QTabBar::tab:selected {
    color: $accent;
    background: $surface3;
    border: 1px solid $border;
    font-weight: 600;
}

/* ---------------- 卡片（分组框） ---------------- */
QGroupBox {
    background: $surface2;
    border: 1px solid $border;
    border-radius: 12px;
    margin-top: 16px;
    padding: 18px 14px 14px 14px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 13px;
    top: 3px;
    padding: 0 7px;
    color: $dim;
    font-size: 12px;
    font-weight: 600;
}

/* ---------------- 按钮 ---------------- */
QPushButton {
    background: $surface3;
    border: 1px solid $border;
    border-radius: 9px;
    padding: 8px 16px;
    color: $text;
    min-height: 18px;
}
QPushButton:hover { background: $surface_hover; border-color: $border2; }
QPushButton:pressed { background: $border; }
QPushButton:disabled { color: $muted; background: $surface2; border-color: $border; }

QPushButton#primary {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 $accent, stop:1 $accent2);
    border: none;
    color: $on_accent;
    font-weight: 600;
    padding: 9px 18px;
}
QPushButton#primary:hover {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 $accent_hover, stop:1 $accent2);
}
QPushButton#primary:disabled { background: $surface3; color: $muted; }

QPushButton#danger {
    background: $danger_bg; border: 1px solid $danger_border; color: $danger;
}
QPushButton#danger:hover { background: $danger_bg; border-color: $danger; }

QPushButton#ghost {
    background: transparent; border: 1px solid $border2; color: $dim;
    padding: 6px 13px;
}
QPushButton#ghost:hover { color: $text; border-color: $accent; background: $surface2; }

QPushButton#tiny {
    border-radius: 7px; padding: 4px 8px; font-size: 12px;
    background: $surface3; border: 1px solid $border;
}

/* ---------------- 输入 ---------------- */
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {
    background: $input_bg;
    color: $text;
    border: 1px solid $border;
    border-radius: 9px;
    padding: 9px 11px;
    selection-background-color: $sel_bg;
    selection-color: $text;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QTextBrowser:focus {
    border-color: $accent;
}
QLineEdit:disabled, QPlainTextEdit:disabled { color: $muted; }

QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit {
    background: $input_bg;
    border: 1px solid $border;
    border-radius: 9px;
    padding: 7px 11px;
    min-height: 20px;
    color: $text;
}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QTimeEdit:hover { border-color: $border2; }
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTimeEdit:focus { border-color: $accent; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow {
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid $dim;
    margin-right: 9px;
}
QComboBox QAbstractItemView {
    background: $surface2;
    border: 1px solid $border2;
    border-radius: 10px;
    selection-background-color: $sel_bg;
    selection-color: $text;
    padding: 5px;
    outline: none;
}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button,
QTimeEdit::up-button, QTimeEdit::down-button {
    width: 17px; background: transparent; border: none;
}

/* ---------------- 滑块 ---------------- */
QSlider::groove:horizontal { height: 4px; background: $surface3; border-radius: 2px; }
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 $accent, stop:1 $accent2);
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #FFFFFF; width: 15px; height: 15px;
    margin: -6px 0; border-radius: 8px; border: 2px solid $accent;
}
QSlider::handle:horizontal:hover { border-color: $accent_hover; }
QSlider::sub-page:horizontal:disabled { background: $border2; }
QSlider::handle:horizontal:disabled {
    background: $surface2; border-color: $border2;
}

/* ---------------- 进度条 ---------------- */
QProgressBar {
    background: $surface3; border: none; border-radius: 5px;
    height: 7px; text-align: center; color: transparent;
}
QProgressBar::chunk {
    border-radius: 5px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 $accent, stop:1 $accent2);
}

/* ---------------- 列表 / 表格 ---------------- */
QListWidget, QTableWidget, QTableView {
    background: $input_bg;
    border: 1px solid $border;
    border-radius: 10px;
    alternate-background-color: $row_alt;
}
QListWidget::item { padding: 8px 9px; border-radius: 7px; }
QListWidget::item:hover { background: $surface3; }
QListWidget::item:selected { background: $sel_bg; color: $text; }
QTableWidget::item { padding: 5px 7px; }
QTableWidget::item:selected { background: $sel_bg; color: $text; }
/* 表格里双击编辑时的输入框：不给样式就会用系统调色板，出现"字看不见" */
QTableWidget QLineEdit, QTableView QLineEdit {
    background: $input_bg;
    color: $text;
    border: 1px solid $accent;
    border-radius: 4px;
    padding: 2px 5px;
    selection-background-color: $accent;
    selection-color: $on_accent;
}
QHeaderView::section {
    background: $surface3; color: $dim; border: none;
    border-right: 1px solid $border; border-bottom: 1px solid $border;
    padding: 8px 7px; font-weight: 600;
}
QTableCornerButton::section { background: $surface3; border: none; }

/* ---------------- 滚动条 ---------------- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border2; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border2; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---------------- 复选框 ---------------- */
QCheckBox { spacing: 8px; color: $text; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid $border2; background: $input_bg;
}
QCheckBox::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }

/* ---------------- 命名元素 ---------------- */
QLabel#h1 { font-size: 15px; font-weight: 700; color: $text; }
QLabel#muted { color: $dim; font-size: 12px; }
QLabel#hint { color: $muted; font-size: 11px; }
QLabel#countdown {
    font-size: 27px; font-weight: 700; color: $accent; padding: 3px 0;
}
QLabel#fileChip {
    background: $surface3;
    border: 1px solid $border;
    border-radius: 9px;
    padding: 8px 12px;
    color: $dim;
    font-size: 12px;
}
QLabel#voiceName {
    color: $text; font-weight: 600; font-size: 13px; background: transparent;
}
QLabel#chip {
    background: $surface3;
    border: 1px solid $border;
    border-radius: 9px;
    padding: 2px 9px;
    color: $dim;
    font-size: 11px;
}
QLabel#status {
    background: $input_bg; border: 1px solid $border; border-radius: 10px;
    padding: 9px 12px; color: $dim;
}
QWidget#hline { background: $border; max-height: 1px; border: none; }
QWidget#roleCard {
    background: $surface3; border: 1px solid $border; border-radius: 10px;
}
QLabel#roleTag {
    color: $accent; font-weight: 700; font-size: 12px; background: transparent;
}
QWidget#pptBar {
    background: $ok_bg; border: 1px solid $ok_border; border-radius: 10px;
}
QLabel#pptLabel { color: $ok; font-weight: 600; background: transparent; }
QWidget#pptBar QPushButton { background: transparent; border: 1px solid $ok_border; color: $ok; }
QWidget#pptBar QPushButton:hover { background: $ok_border; color: $text; }
QWidget#pptBar QPushButton#primary { background: $ok; border: none; color: #FFFFFF; }

QStatusBar { background: $surface; border-top: 1px solid $border; color: $muted; }
QStatusBar::item { border: none; }
QSplitter::handle { background: transparent; }
QSplitter::handle:horizontal { width: 8px; }
QScrollArea { background: transparent; border: none; }
QMenu {
    background: $surface2; border: 1px solid $border2; border-radius: 10px; padding: 6px;
}
QMenu::item { padding: 7px 22px; border-radius: 7px; }
QMenu::item:selected { background: $sel_bg; }
""")


def build_palette(m: str | None = None):
    """原生控件（表格编辑器、菜单、滚动区）走调色板，光有 QSS 不够"""
    from PyQt5.QtGui import QColor, QPalette
    p = PALETTES[m or _state["mode"]]
    pal = QPalette()
    roles = {
        QPalette.Window: p["bg"],
        QPalette.WindowText: p["text"],
        QPalette.Base: p["input_bg"],
        QPalette.AlternateBase: p["row_alt"],
        QPalette.Text: p["text"],
        QPalette.Button: p["surface3"],
        QPalette.ButtonText: p["text"],
        QPalette.Highlight: p["accent"],
        QPalette.HighlightedText: p["on_accent"],
        QPalette.ToolTipBase: p["surface3"],
        QPalette.ToolTipText: p["text"],
        QPalette.PlaceholderText: p["muted"],
        QPalette.BrightText: p["danger"],
        QPalette.Link: p["accent"],
        QPalette.LinkVisited: p["accent2"],
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(p["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.Base, QColor(p["surface2"]))
    return pal


def build_qss(m: str | None = None) -> str:
    pal = PALETTES[m or _state["mode"]]
    return _QSS.safe_substitute(pal)


def apply(app, m: str) -> None:
    """切换主题并立即生效"""
    set_mode(m)
    try:
        app.setPalette(build_palette())
    except Exception:
        pass
    app.setStyleSheet(build_qss())
    for w in app.allWidgets():
        try:
            w.style().unpolish(w)
            w.style().polish(w)
            w.update()
        except Exception:
            pass
