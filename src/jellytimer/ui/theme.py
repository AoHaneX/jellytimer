"""Reef look and feel: colours from the design tokens (copy 0.2.0-draft), QSS, fonts, background, icons."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import cache, lru_cache

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from ..i18n import tr
from ..paths import asset

__all__ = [
    "tr",
    "tokens",
    "stylesheet",
    "load_fonts",
    "title_font",
    "style_title",
    "app_icon",
    "pixmap",
    "nav_icon",
]

FALLBACK = {
    "surface.window": "#00192d", "surface.panel": "rgba(2, 20, 38, 218)", "surface.input": "#102b48",
    "surface.dialog": "#061d30", "text.primary": "#e8edff", "text.secondary": "#acbce4", "text.disabled": "#7b92ad",
    "text.accent": "#21dafa", "border.panel": "#164969", "border.input": "#214967", "border.focus": "#27e0ff",
    "button.default.background": "#0a2a47", "button.default.border": "#215777", "button.hover.background": "#12476a",
    "button.hover.border": "#23caec", "button.primary.start": "#08bfed", "button.primary.end": "#0876ff",
    "button.primary.border": "#19dcff", "button.action.background": "#1bc5eb", "button.action.text": "#001a2a",
    "button.disabled.background": "#14354d", "button.disabled.border": "#204762", "navigation.selected.background":
    "rgba(6, 63, 102, 220)", "navigation.selected.border": "#13caed", "navigation.selected.text": "#27dcff",
    "navigation.hover.background": "rgba(12, 54, 85, 210)", "progress.track": "#112f4e", "progress.fill": "#16c7ea",
    "selection.list.background": "#114f70", "selection.list.text": "#4ce3ff", "selection.input": "#087cac",
    "scrollbar.handle": "#235b78", "tooltip.background": "#08253d", "tooltip.text": "#d8eeff", "tooltip.border": "#2d718b",
}  # fmt: skip
# Not part of the tokens (no semantic status colours yet, see design-system.md "unresolved"): local choices.
SUCCESS, WARNING, DANGER = "#5fe3a1", "#f3a63f", "#ff6b81"
# First file found wins: a JellyTimer-specific background takes precedence over the common ocean one.
BACKGROUND_FILES = ("jellytimer.webp", "jellytimer.png", "jellytimer.jpeg", "ocean.jpeg", "ocean.png", "ocean.webp")
ICON_CYAN = "#26d6ff"  # Shrimp'It gui/theme.py icon() default colour, as in the other apps
BRASS, COPPER = "#cd8115", "#a33f0e"


@lru_cache(maxsize=1)
def _tokens() -> dict[str, str]:
    colors = dict(FALLBACK)
    try:
        raw = json.loads(asset("design", "design-tokens.json").read_text(encoding="utf-8"))["colors"]
        colors.update({k: v["qss"] for k, v in raw.items() if "qss" in v})
    except (OSError, KeyError, ValueError):
        pass  # the bundled copy is checked by the tests; the fallback keeps the UI usable
    return colors


def tokens(name: str) -> str:
    return _tokens().get(name, FALLBACK.get(name, "#ffffff"))


def load_fonts() -> str:
    """Register Chakra Petch (OFL, bundled) and return the title family, Consolas when unavailable."""
    font_id = QFontDatabase.addApplicationFont(str(asset("fonts", "chakra-petch-bold.ttf")))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    global _TITLE
    _TITLE = families[0] if families else "Consolas"
    return _TITLE


_TITLE = "Consolas"


def title_font(pixel_size: int) -> QFont:
    font = QFont(_TITLE)
    font.setPixelSize(pixel_size)
    font.setBold(True)
    return font


def style_title(widget, pixel_size: int) -> None:
    """Title look for a QLabel; a widget stylesheet is needed because the application one sets font sizes."""
    widget.setStyleSheet(f"font-family: '{_TITLE}'; font-size: {pixel_size}px; font-weight: 700;")


def pixmap(*parts: str) -> QPixmap:
    return QPixmap(str(asset(*parts)))


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addFile(str(asset("branding", f"icon-{size}.png")))
    return icon


def stylesheet() -> str:
    t = tokens
    check = str(asset("icons", "check.png")).replace("\\", "/")
    arrow_up = str(asset("icons", "arrow-up.png")).replace("\\", "/")
    arrow_down = str(asset("icons", "arrow-down.png")).replace("\\", "/")
    return f"""
* {{ font-family: "Segoe UI"; font-size: 13px; color: {t("text.primary")}; }}
QWidget#root {{ background: {t("surface.window")}; }}
QDialog, QMessageBox {{ background: {t("surface.dialog")}; }}
QLabel {{ background: transparent; }}
QLabel[muted="true"] {{ color: {t("text.secondary")}; }}
QLabel[role="section"] {{ font-size: 17px; font-weight: 600; }}
QLabel[role="accent"] {{ color: {t("text.accent")}; }}
QLabel[role="stat"] {{ color: {t("text.accent")}; font-size: 22px; font-weight: 600; }}
QLabel[role="day"] {{ border-radius: 13px; color: {t("text.disabled")}; font-size: 12px; font-weight: 600; }}
QLabel[role="day"][on="true"] {{ background: {t("navigation.selected.background")}; color: {t("navigation.selected.text")};
    border: 1px solid {t("navigation.selected.border")}; }}
QFrame#panel, QFrame#card {{ background: {t("surface.panel")}; border: 1px solid {t("border.panel")}; border-radius: 15px; }}
QFrame#card[selected="true"] {{ border: 2px solid {t("border.focus")}; }}
QFrame#card[state="finished"] {{ border: 2px solid {WARNING}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QPushButton, QToolButton {{ background: {t("button.default.background")}; border: 1px solid {t("button.default.border")};
  border-radius: 9px; padding: 8px 14px; }}
QPushButton:hover, QToolButton:hover {{ background: {t("button.hover.background")}; border-color: {t("button.hover.border")}; }}
QPushButton:focus, QToolButton:focus {{ border: 2px solid {t("border.focus")}; }}
QPushButton:disabled, QToolButton:disabled {{ background: {t("button.disabled.background")};
  border-color: {t("button.disabled.border")}; color: {t("text.disabled")}; }}
QPushButton[role="primary"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t("button.primary.start")},
  stop:1 {t("button.primary.end")}); border: 1px solid {t("button.primary.border")}; font-weight: 600; padding: 10px 16px; }}
QPushButton[role="primary"]:disabled {{ color: #e6eef8; }}
QPushButton[role="action"] {{ background: {t("button.action.background")}; color: {t("button.action.text")};
  border: 1px solid {t("button.primary.border")}; font-weight: 700; padding: 10px 16px; }}
QPushButton[role="action"]:hover {{ background: {t("text.accent")}; }}
QPushButton[role="action"]:disabled {{ background: {t("button.disabled.background")}; color: {t("text.disabled")}; }}
QPushButton[role="danger"] {{ border-color: {DANGER}; }}
QPushButton[role="danger"]:hover {{ background: #4a1a2a; border-color: {DANGER}; }}
QPushButton[role="stop"] {{ background: #b3263f; border: 1px solid {DANGER}; color: #ffffff; }}
QPushButton[role="stop"]:hover {{ background: #cf2f4b; }}
QPushButton[role="stop"]:disabled {{ background: #4a1a2a; color: #f5e1e5; border-color: #5a2a3a; }}
QPushButton[role="flat"] {{ background: transparent; border: none; color: {t("text.muted")}; padding: 2px 8px; }}
QPushButton[role="flat"]:hover {{ color: {t("text.primary")}; }}
QFrame#drawer {{ background: {t("surface.window")}; border-left: 1px solid {t("border.panel")}; border-radius: 0px; }}
QPushButton[role="drawer"] {{ text-align: left; padding: 10px 12px; font-size: 14px; }}
QWidget#titlebar QToolButton {{ background: transparent; border: 1px solid transparent; padding: 4px; border-radius: 8px; }}
QWidget#titlebar QToolButton:hover {{ background: {t("navigation.hover.background")}; }}
QWidget#titlebar QToolButton:checked {{ background: {t("navigation.selected.background")}; border-color: {t("navigation.selected.border")}; }}
QWidget#tabbar {{ background: {t("surface.panel")}; border: 1px solid {t("border.panel")}; border-radius: 14px; }}
QToolButton[role="tab"] {{ background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 4px 1px;
  font-size: 11px; }}
QToolButton[role="tab"]:hover {{ background: {t("navigation.hover.background")}; }}
QToolButton[role="tab"]:checked {{ background: {t("navigation.selected.background")}; border-color: {t("navigation.selected.border")};
  color: {t("navigation.selected.text")}; }}
QToolButton[role="tab"][ghost="true"]:checked {{ background: transparent; border-color: transparent; }}
QToolButton::menu-indicator {{ image: none; }}
QPushButton[role="nav"] {{ text-align: left; background: transparent; border: 1px solid transparent; border-radius: 12px;
  padding: 10px 12px; font-size: 16px; }}
QPushButton[role="nav"]:hover {{ background: {t("navigation.hover.background")}; }}
QPushButton[role="nav"]:checked {{ background: {t("navigation.selected.background")};
  border: 1px solid {t("navigation.selected.border")}; color: {t("navigation.selected.text")}; }}
QPushButton[role="chip"] {{ border-radius: 14px; padding: 5px 12px; }}
QPushButton[role="chip"]:checked {{ background: {t("navigation.selected.background")};
  border-color: {t("navigation.selected.border")}; color: {t("navigation.selected.text")}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit, QTimeEdit, QTextEdit, QPlainTextEdit, QKeySequenceEdit {{
  background: {t("surface.input")}; border: 1px solid {t("border.input")}; border-radius: 7px; padding: 6px 9px;
  selection-background-color: {t("selection.input")}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus, QTextEdit:focus {{
  border: 1px solid {t("border.focus")}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {t("text.disabled")}; }}
QSpinBox, QDateEdit, QTimeEdit {{ padding-right: 24px; min-width: 40px; }}
QComboBox {{ min-width: 40px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 22px; border: none;
  background: transparent; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {t("navigation.hover.background")}; }}
QAbstractSpinBox::up-arrow {{ image: url({arrow_up}); width: 10px; height: 6px; }}
QAbstractSpinBox::down-arrow {{ image: url({arrow_down}); width: 10px; height: 6px; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ width: 26px; border: none; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({arrow_down}); width: 10px; height: 6px; }}
QComboBox QAbstractItemView, QMenu {{ background: {t("surface.dialog")}; border: 1px solid {t("border.panel")};
  selection-background-color: {t("selection.list.background")}; selection-color: {t("selection.list.text")}; outline: 0; }}
QMenu {{ padding: 4px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; margin: 1px 0; border-radius: 6px; background: transparent; }}
QMenu::item:selected {{ background: #0e4a6e; color: {t("text.primary")}; }}
QMenu::item:disabled {{ color: {t("text.disabled")}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {t("border.panel")}; margin: 4px 8px; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; background: {t("surface.input")};
  border: 1px solid {t("border.input")}; }}
QCheckBox::indicator:hover {{ border-color: {t("button.hover.border")}; }}
QCheckBox::indicator:checked {{ background: {t("progress.fill")}; border: 1px solid {t("border.focus")};
  image: url({check}); }}
QCheckBox::indicator:disabled {{ background: {t("button.disabled.background")}; border-color: #204762; }}
QCheckBox::indicator:checked:disabled {{ background: {t("text.disabled")}; }}
QCheckBox:focus {{ color: {t("text.accent")}; }}
QListWidget, QTableWidget, QTableView, QTreeWidget {{ background: rgba(2, 20, 38, 190); border: 1px solid {t("border.panel")};
  border-radius: 8px; gridline-color: {t("border.panel")}; alternate-background-color: rgba(17, 44, 73, 120); outline: 0; }}
QListWidget::item, QTableWidget::item {{ padding: 5px; }}
QListWidget::item:selected, QTableWidget::item:selected {{ background: {t("selection.list.background")};
  color: {t("selection.list.text")}; }}
QHeaderView::section {{ background: {t("surface.dialog")}; color: {t("text.secondary")}; border: none;
  border-bottom: 1px solid {t("border.panel")}; padding: 6px; font-weight: 600; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section:first {{ border-top-left-radius: 7px; }}
QHeaderView::section:last {{ border-top-right-radius: 7px; }}
QTableCornerButton::section {{ background: {t("surface.dialog")}; border: none; }}
QProgressBar {{ background: {t("progress.track")}; border: none; border-radius: 7px; min-height: 13px; max-height: 13px;
  text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {t("progress.fill")}; border-radius: 6px; }}
QSlider::groove:horizontal {{ height: 6px; background: {t("progress.track")}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {t("progress.fill")}; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {t("text.primary")};
  border: 2px solid {t("border.focus")}; }}
QSlider::handle:horizontal:disabled {{ background: {t("text.disabled")}; border-color: {t("button.disabled.border")}; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t("scrollbar.handle")}; border-radius: 5px; min-height: 28px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t("scrollbar.handle")}; border-radius: 5px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: {t("tooltip.background")}; color: {t("tooltip.text")}; border: 1px solid {t("tooltip.border")};
  padding: 4px 6px; }}
QGroupBox {{ border: 1px solid {t("border.panel")}; border-radius: 10px; margin-top: 12px; padding: 12px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; color: {t("text.secondary")}; }}
QCalendarWidget QWidget {{ background: {t("surface.dialog")}; }}
QCalendarWidget QAbstractItemView:enabled {{ selection-background-color: {t("selection.input")}; }}
"""


# --- navigation icons -----------------------------------------------------------------------------------------
@cache
def nav_icon(name: str) -> QIcon:
    """Bitmap of the suite: ``assets/icons/<name>.png`` (checked by ``--self-test``). Some are 2048 px wide: decoded once."""
    if name == "nap":  # the sleeping jellyfish of the application logo
        return app_icon()
    return QIcon(str(asset("icons", f"{name}.png")))


def warm_up_glyphs() -> None:
    """The first text with a symbol such as the favourite star makes Qt search every font for it: about 0.25 s, once.

    Done shortly after start, while nobody waits, instead of when the Programmes page or the icon choice first shows.
    """
    QFontMetricsF(QApplication.font()).horizontalAdvance("★☆☾♥")


def paint_window(
    widget: QWidget, illustrations: bool, scene: Callable[[QPainter, int, int], None] | None = None
) -> None:
    """Rounded frameless window: the background clipped to the rounded corners, then the panel border.

    ``scene`` draws a layered background itself (see ``seascape``); without it the picture covers the window."""
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.5, 0.5, widget.width() - 1, widget.height() - 1), 12, 12)
    painter.setClipPath(path)
    if scene is not None and illustrations:
        painter.fillRect(0, 0, widget.width(), widget.height(), QColor(tokens("surface.window")))
        scene(painter, widget.width(), widget.height())
    else:
        paint_background(painter, widget.width(), widget.height(), illustrations)
    painter.setClipping(False)
    painter.setPen(QPen(QColor(tokens("border.panel")), 1))
    painter.drawPath(path)


def paint_background(painter: QPainter, width: int, height: int, illustrations: bool) -> None:
    """Window background: the sea picture covered to the window, under a night-blue veil that keeps text readable."""
    painter.fillRect(0, 0, width, height, QColor(tokens("surface.window")))
    if illustrations:
        picture, _name = _background()
        if not picture.isNull():
            scale = max(width / picture.width(), height / picture.height())
            w, h = picture.width() * scale, picture.height() * scale
            # Charter: covers the window keeping its ratio, anchored left and centred vertically.
            painter.drawPixmap(QRectF(0, (height - h) / 2, w, h), picture, QRectF(picture.rect()))
    painter.fillRect(0, 0, width, height, QColor(0, 20, 38, 150 if illustrations else 255))


@cache
def backdrop(name: str) -> QPixmap:
    """A picture of ``assets/backgrounds`` made for one window (null when the file is missing)."""
    return QPixmap(str(asset("backgrounds", name)))


def paint_cover(painter: QPainter, name: str, width: int, height: int, veil: int = 140, rest_height: int = 0) -> None:
    """Cover the area with a picture, centred, under a night-blue veil (0-255) that keeps the text readable.

    ``rest_height`` is the height the window has at rest: the picture is scaled to cover that and pinned to the top,
    so a window that grows downwards uncovers more of the picture instead of zooming it (a picture too short for the
    grown window leaves the plain window colour at the bottom)."""
    picture = backdrop(name)
    if picture.isNull():
        return
    scale = max(width / picture.width(), (rest_height or height) / picture.height())
    w, h = picture.width() * scale, picture.height() * scale
    top = 0.0 if rest_height else (height - h) / 2
    painter.drawPixmap(QRectF((width - w) / 2, top, w, h), picture, QRectF(picture.rect()))
    painter.fillRect(0, 0, width, height, QColor(0, 20, 38, veil))


def paint_backdrop(widget: QWidget, name: str, veil: int = 140) -> None:
    """``paint_cover`` on a whole widget."""
    paint_cover(QPainter(widget), name, widget.width(), widget.height(), veil)


@lru_cache(maxsize=1)
def _background() -> tuple[QPixmap, str]:
    for name in BACKGROUND_FILES:
        picture = QPixmap(str(asset("backgrounds", name)))
        if not picture.isNull():
            return picture, name
    return QPixmap(), ""
