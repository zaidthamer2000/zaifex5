"""ZAIDEX colours and the Qt stylesheet (Dark Premium by default, with a light variant)."""
from __future__ import annotations

from string import Template

PALETTES = {
    "dark": dict(
        bg="#0B1020", surface="#11182A", surface2="#172036", border="#222D48", hover="#1B2744",
        text="#F8FAFC", muted="#94A3B8",
        purple="#8B5CF6", blue="#3B82F6", cyan="#22D3EE",
        purple_l="#A78BFA", blue_l="#60A5FA", cyan_l="#67E8F9",
        accent="#8B5CF6", accent2="#3B82F6",
        good="#34D399", warn="#FBBF24", bad="#F87171",
        image="#22D3EE", document="#3B82F6", video="#8B5CF6", audio="#E879F9", tool="#94A3B8",
        tint="rgba(139,92,246,0.16)", onaccent="#FFFFFF", glow="#8B5CF6"),
    "light": dict(
        bg="#F4F6FB", surface="#FFFFFF", surface2="#EEF1F8", border="#DCE2EF", hover="#E8ECF6",
        text="#0F172A", muted="#64748B",
        purple="#7C3AED", blue="#2563EB", cyan="#0891B2",
        purple_l="#8B5CF6", blue_l="#3B82F6", cyan_l="#06B6D4",
        accent="#7C3AED", accent2="#2563EB",
        good="#059669", warn="#B45309", bad="#DC2626",
        image="#0891B2", document="#2563EB", video="#7C3AED", audio="#C026D3", tool="#64748B",
        tint="rgba(124,58,237,0.12)", onaccent="#FFFFFF", glow="#7C3AED"),
}
_current = "dark"


def set_current(name: str) -> None:
    global _current
    _current = name if name in PALETTES else "dark"


def current() -> str:
    return _current


def palette(name: str = "") -> dict:
    return PALETTES.get(name or _current, PALETTES["dark"])


_QSS = Template("""
* { font-family: "Segoe UI", "Noto Sans", "Tahoma", "Arial"; font-size: 10.5pt; color: $text; }
QMainWindow, QDialog { background: $bg; }
QWidget { background: transparent; }
QLabel { background: transparent; }
QLabel#Muted { color: $muted; }
QLabel#H1 { font-size: 22pt; font-weight: 700; }
QLabel#H2 { font-size: 13.5pt; font-weight: 600; }
QLabel#Section { color: $muted; font-size: 8.5pt; font-weight: 700; }
QLabel#Wordmark { font-size: 30pt; font-weight: 800; }
QLabel#Tagline { color: $muted; font-size: 9pt; font-weight: 600; }
QLabel#Badge { background: $tint; color: $purple_l; border-radius: 9px; padding: 2px 9px; font-weight: 600; }
QLabel#Good { color: $good; font-weight: 600; }
QLabel#Bad { color: $bad; font-weight: 600; }

QFrame#Card { background: $surface; border: 1px solid $border; border-radius: 16px; }
QFrame#FileCard, QFrame#ResultCard { background: $surface; border: 1px solid $border; border-radius: 14px; }
QFrame#DropZone { background: $surface; border: 2px dashed $border; border-radius: 22px; }
QFrame#DropZone:hover, QFrame#DropZone[hover="true"] { border-color: $cyan; background: $tint; }
QFrame#Sidebar { background: $surface; }
QFrame#Toast { background: $surface2; border: 1px solid $border; border-radius: 14px; }
QFrame#Toast[kind="success"] { border-color: $good; }
QFrame#Toast[kind="error"] { border-color: $bad; }
QFrame#Toast[kind="info"] { border-color: $blue; }

QPushButton { background: $surface2; border: 1px solid $border; border-radius: 11px; padding: 8px 16px; }
QPushButton:hover { background: $hover; border-color: $purple; }
QPushButton:pressed { background: $surface; }
QPushButton:disabled { color: $muted; background: $surface; border-color: $border; }
QPushButton#Primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $purple, stop:0.55 $blue, stop:1 $cyan);
    color: $onaccent; border: none; border-radius: 15px; padding: 15px 30px; font-size: 13pt; font-weight: 700; }
QPushButton#Primary:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $purple_l, stop:0.55 $blue_l, stop:1 $cyan_l); }
QPushButton#Primary:pressed { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $purple, stop:1 $blue); }
QPushButton#Primary:disabled { background: $surface2; color: $muted; }
QPushButton#Ghost { background: transparent; border: none; color: $muted; padding: 6px 10px; }
QPushButton#Ghost:hover { color: $cyan; background: transparent; }
QPushButton#Icon { background: transparent; border: none; padding: 6px 9px; border-radius: 10px; }
QPushButton#Icon:hover { background: $hover; }
QPushButton#Remove { background: transparent; border: none; color: $muted; font-size: 12pt; padding: 2px 8px; }
QPushButton#Remove:hover { color: $bad; }
QPushButton#NavItem { background: transparent; border: none; border-radius: 12px; padding: 10px 14px; text-align: left; color: $muted; font-weight: 600; }
QPushButton#NavItem:hover { background: $hover; color: $text; }
QPushButton#NavItem:checked { background: $tint; color: $text; }
QPushButton#NavItem[compact="true"] { padding: 10px 0; text-align: center; }
QPushButton#Link { background: $surface; border: 1px solid $border; border-radius: 14px; padding: 14px 18px; text-align: left; font-weight: 600; }
QPushButton#Link:hover { border-color: $cyan; background: $hover; }

QPushButton[chip="true"] { background: $surface; border: 1.5px solid $border; border-radius: 13px; padding: 10px 14px; font-weight: 600; text-align: left; }
QPushButton[chip="true"]:hover { background: $hover; }
QPushButton[chip="true"]:checked { background: $tint; border-width: 2px; }
QPushButton[chip="true"][cat="image"]:checked { border-color: $image; color: $image; }
QPushButton[chip="true"][cat="document"]:checked { border-color: $document; color: $document; }
QPushButton[chip="true"][cat="video"]:checked { border-color: $video; color: $video; }
QPushButton[chip="true"][cat="audio"]:checked { border-color: $audio; color: $audio; }
QPushButton[chip="true"][cat="tool"]:checked { border-color: $cyan; color: $cyan; }
QPushButton[chip="true"][cat="image"] { border-left: 4px solid $image; }
QPushButton[chip="true"][cat="document"] { border-left: 4px solid $document; }
QPushButton[chip="true"][cat="video"] { border-left: 4px solid $video; }
QPushButton[chip="true"][cat="audio"] { border-left: 4px solid $audio; }
QPushButton[chip="true"][cat="tool"] { border-left: 4px solid $tool; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: $surface2; border: 1px solid $border; border-radius: 10px; padding: 6px 10px; min-height: 22px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: $cyan; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox QAbstractItemView { background: $surface; border: 1px solid $border; selection-background-color: $tint; selection-color: $purple_l; outline: 0; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 6px; border: 1.5px solid $border; background: $surface2; }
QCheckBox::indicator:checked { background: $purple; border-color: $purple; }

QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: $surface2; }
QSlider::sub-page:horizontal { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $purple, stop:1 $cyan); border-radius: 3px; }
QSlider::handle:horizontal { width: 18px; height: 18px; margin: -7px 0; border-radius: 9px; background: $surface; border: 2px solid $cyan; }

QProgressBar { background: $surface2; border: none; border-radius: 4px; height: 8px; max-height: 8px; text-align: center; color: transparent; }
QProgressBar::chunk { border-radius: 4px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $purple, stop:0.55 $blue, stop:1 $cyan); }

QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { height: 0; background: none; }
QTableWidget { background: $surface; border: 1px solid $border; border-radius: 12px; gridline-color: $border; selection-background-color: $tint; selection-color: $text; }
QListWidget, QPlainTextEdit { background: $surface; border: 1px solid $border; border-radius: 12px; padding: 4px; selection-background-color: $tint; selection-color: $text; }
QListWidget::item { border-radius: 10px; padding: 6px; color: $muted; }
QListWidget::item:selected { background: $tint; color: $text; border: 1px solid $purple; }
QListWidget::item:hover { background: $hover; }
QPlainTextEdit:focus { border-color: $cyan; }
QHeaderView::section { background: $surface2; border: none; padding: 6px 8px; color: $muted; font-weight: 600; }
QToolTip { background: $surface2; color: $text; border: 1px solid $border; padding: 4px 8px; }
""")


def qss(theme: str = "dark") -> str:
    return _QSS.substitute(PALETTES.get(theme, PALETTES["dark"]))


def resolve(theme: str, system_is_dark: bool) -> str:
    return ("dark" if system_is_dark else "light") if theme == "auto" else (theme if theme in PALETTES else "dark")
