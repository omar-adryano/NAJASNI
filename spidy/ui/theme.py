"""Visual design tokens, typography helpers and the application stylesheet."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from spidy.utils import paths

# ----------------------------------------------------------------- palette
BG = "#0B0D11"
SIDEBAR_BG = "#0E1015"
CARD_BG = "#12151B"
CARD_RAISED = "#171A21"
BORDER = "#222630"
BORDER_STRONG = "#2D323E"
GOLD = "#E2B64C"
GOLD_BRIGHT = "#F4D47C"
GOLD_DEEP = "#B58A2E"
TEXT = "#F4F1E8"
TEXT_SOFT = "#C4C6CE"
MUTED = "#858A98"
SUCCESS = "#7CDB9B"
DANGER = "#E38888"

UI_FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Tahoma", "Arial"]
DISPLAY_FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI Semibold", "Segoe UI", "Tahoma"]
MESSAGE_FONT_FAMILIES = [
    "Segoe UI Variable Text",
    "Segoe UI",
    "Tahoma",
    "Segoe UI Emoji",
    "Segoe UI Symbol",
]


# --------------------------------------------------------------- typography
def make_font(
    pixel_size: int,
    *,
    weight: QFont.Weight = QFont.Weight.Normal,
    families: Optional[list[str]] = None,
    letter_spacing: Optional[float] = None,
) -> QFont:
    font = QFont()
    font.setFamilies(families or UI_FONT_FAMILIES)
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    if letter_spacing is not None:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, letter_spacing)
    return font


def display_font(pixel_size: int, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
    return make_font(pixel_size, weight=weight, families=DISPLAY_FONT_FAMILIES)


def message_font(pixel_size: int = 18, weight: QFont.Weight = QFont.Weight.Medium) -> QFont:
    return make_font(pixel_size, weight=weight, families=MESSAGE_FONT_FAMILIES)


# -------------------------------------------------------------------- icons
def fallback_pixmap(size: int = 64) -> QPixmap:
    """Draw the نجسني bell mark in code so missing assets are harmless."""
    size = max(16, int(size))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    scale = size / 64.0
    painter.scale(scale, scale)

    gradient = QLinearGradient(QPointF(8, 8), QPointF(56, 56))
    gradient.setColorAt(0.0, QColor("#F8E19A"))
    gradient.setColorAt(0.5, QColor("#E2B64C"))
    gradient.setColorAt(1.0, QColor("#B58A2E"))

    tile = QPainterPath()
    tile.addRoundedRect(QRectF(2, 2, 60, 60), 18, 18)
    painter.fillPath(tile, QColor("#111319"))
    painter.setPen(QPen(gradient, 2.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(tile)

    bell = QPainterPath(QPointF(32, 15))
    bell.cubicTo(QPointF(22.5, 15), QPointF(18, 22), QPointF(18, 31))
    bell.lineTo(18, 38)
    bell.cubicTo(QPointF(18, 41), QPointF(16, 43), QPointF(13.5, 44.5))
    bell.cubicTo(QPointF(12.6, 45), QPointF(13, 46.5), QPointF(14.2, 46.5))
    bell.lineTo(49.8, 46.5)
    bell.cubicTo(QPointF(51, 46.5), QPointF(51.4, 45), QPointF(50.5, 44.5))
    bell.cubicTo(QPointF(48, 43), QPointF(46, 41), QPointF(46, 38))
    bell.lineTo(46, 31)
    bell.cubicTo(QPointF(46, 22), QPointF(41.5, 15), QPointF(32, 15))
    bell.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawPath(bell)

    painter.setBrush(QColor("#E9C15C"))
    painter.drawEllipse(QPointF(32, 12.6), 3.2, 3.2)
    painter.setBrush(QColor("#F9E7A8"))
    painter.drawEllipse(QPointF(32, 50), 3.6, 3.6)
    painter.drawEllipse(QPointF(50.5, 14.5), 3.4, 3.4)
    painter.end()
    return pixmap


def fallback_icon(size: int = 64) -> QIcon:
    return QIcon(fallback_pixmap(size))


def load_pixmap(name: str, width: int, height: Optional[int] = None) -> QPixmap:
    """Load an icon asset as a pixmap with a graceful fallback."""
    height = height or width
    icon = load_icon(name)
    pixmap = icon.pixmap(width, height)
    if pixmap.isNull():
        return fallback_pixmap(max(width, height))
    return pixmap


def load_icon(name: str = "app_icon.ico") -> QIcon:
    path = paths.icon_path(name)
    if path.exists():
        icon = QIcon(str(path))
        if not icon.isNull():
            return icon
    return fallback_icon(64)


# -------------------------------------------------------------- stylesheet
def build_stylesheet() -> str:
    return f"""
    * {{
        outline: none;
    }}
    QMainWindow, QWidget#AppRoot {{
        background-color: {BG};
    }}
    QWidget {{
        color: {TEXT};
        font-family: "Segoe UI";
        font-size: 13px;
    }}
    QToolTip {{
        background-color: #1A1D25;
        color: {TEXT};
        border: 1px solid {BORDER_STRONG};
        padding: 6px 8px;
        border-radius: 6px;
    }}

    /* ---------------------------------------------------------- sidebar */
    QFrame#Sidebar {{
        background-color: {SIDEBAR_BG};
        border-right: 1px solid #1B1E26;
    }}
    QLabel[variant="brandTitle"] {{
        color: #FBF8F0;
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 19px;
        font-weight: 800;
    }}
    QLabel[variant="brandAccent"] {{
        color: {GOLD_BRIGHT};
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 19px;
        font-weight: 800;
    }}
    QLabel[variant="brandTagline"] {{
        color: #6F7482;
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel[variant="sideSection"] {{
        color: #636876;
        font-size: 10px;
        font-weight: 700;
    }}
    QPushButton[variant="nav"] {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 12px;
        color: #9CA1AE;
        font-size: 14px;
        font-weight: 600;
        text-align: left;
        padding: 11px 14px;
        icon-size: 18px;
    }}
    QPushButton[variant="nav"]:hover {{
        background-color: #151821;
        color: #EAE6DC;
    }}
    QPushButton[variant="nav"]:checked {{
        background-color: #1B1913;
        border: 1px solid #3A3220;
        color: {GOLD_BRIGHT};
    }}
    QFrame#SidebarStatus {{
        background-color: #13161C;
        border: 1px solid #20242D;
        border-radius: 14px;
    }}
    QLabel[variant="sideStatusTitle"] {{
        color: {TEXT};
        font-size: 13px;
        font-weight: 700;
    }}
    QLabel[variant="sideStatusDetail"] {{
        color: {MUTED};
        font-size: 11px;
    }}
    QLabel[variant="sideFooter"] {{
        color: #585D6A;
        font-size: 11px;
    }}

    /* ----------------------------------------------------------- buttons */
    QPushButton[variant="primary"] {{
        background-color: {GOLD};
        color: #171207;
        border: 1px solid #F0CA6C;
        border-radius: 12px;
        padding: 12px 22px;
        font-size: 13px;
        font-weight: 700;
        min-height: 18px;
    }}
    QPushButton[variant="primary"]:hover {{
        background-color: #EDC662;
        border-color: #F7DB91;
    }}
    QPushButton[variant="primary"]:pressed {{
        background-color: #CBA13E;
    }}
    QPushButton[variant="primary"]:disabled {{
        background-color: #393326;
        border-color: #393326;
        color: #83775D;
    }}
    QPushButton[variant="secondary"] {{
        background-color: #171A21;
        color: #EDE9DF;
        border: 1px solid {BORDER_STRONG};
        border-radius: 12px;
        padding: 11px 18px;
        font-size: 13px;
        font-weight: 600;
        min-height: 18px;
    }}
    QPushButton[variant="secondary"]:hover {{
        background-color: #1D212A;
        border-color: #4A432F;
        color: {GOLD_BRIGHT};
    }}
    QPushButton[variant="secondary"]:pressed {{
        background-color: #12151B;
    }}
    QPushButton[variant="secondary"]:disabled {{
        color: #5E6370;
        border-color: #20242D;
        background-color: #12151B;
    }}
    QPushButton[variant="ghost"] {{
        background-color: transparent;
        color: #A4A8B4;
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 9px 14px;
        font-weight: 600;
    }}
    QPushButton[variant="ghost"]:hover {{
        background-color: #171A21;
        color: {TEXT};
    }}
    QPushButton[variant="ghost"]:disabled {{
        color: #505562;
    }}
    QPushButton[variant="sidebarTest"] {{
        background-color: #17150F;
        color: {GOLD_BRIGHT};
        border: 1px solid #3B3220;
        border-radius: 12px;
        padding: 11px 14px;
        text-align: left;
        font-size: 13px;
        font-weight: 700;
        icon-size: 17px;
    }}
    QPushButton[variant="sidebarTest"]:hover {{
        background-color: #211D13;
        border-color: {GOLD_DEEP};
    }}
    QPushButton[variant="danger"] {{
        background-color: #211416;
        color: #F0A9A9;
        border: 1px solid #4B292D;
        border-radius: 12px;
        padding: 11px 18px;
        font-size: 13px;
        font-weight: 700;
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: #2B181B;
        border-color: #7B3C43;
        color: #FFD0D0;
    }}
    QPushButton[variant="dangerSolid"] {{
        background-color: #C95858;
        color: #1B0B0B;
        border: 1px solid #E07A7A;
        border-radius: 12px;
        padding: 11px 20px;
        font-size: 13px;
        font-weight: 700;
    }}
    QPushButton[variant="dangerSolid"]:hover {{
        background-color: #D96A6A;
    }}

    /* ------------------------------------------------------------- cards */
    QFrame[card="true"] {{
        background-color: {CARD_BG};
        border: 1px solid {BORDER};
        border-radius: 18px;
    }}
    QFrame[statCard="true"] {{
        background-color: #11141A;
        border: 1px solid {BORDER};
        border-radius: 16px;
    }}
    QFrame#HeroCard {{
        background-color: #15140F;
        border: 1px solid #39311F;
        border-radius: 22px;
    }}
    QFrame[innerCard="true"] {{
        background-color: #0E1116;
        border: 1px solid #1E222B;
        border-radius: 12px;
    }}
    QFrame[role="separator"] {{
        background-color: #20242D;
        border: none;
        min-height: 1px;
        max-height: 1px;
    }}
    QFrame#AccentBar {{
        background-color: {GOLD};
        border: none;
        border-radius: 2px;
    }}

    /* ------------------------------------------------------------ labels */
    QLabel[variant="pageTitle"] {{
        color: #FBF8F0;
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 27px;
        font-weight: 700;
    }}
    QLabel[variant="pageSubtitle"] {{
        color: {MUTED};
        font-size: 13px;
    }}
    QLabel[variant="eyebrow"] {{
        color: {GOLD};
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel[variant="heroEyebrow"] {{
        color: #C9A64D;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel[variant="heroTitle"] {{
        color: #FCF9F1;
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 25px;
        font-weight: 700;
    }}
    QLabel[variant="heroSubtitle"] {{
        color: #A7A8AC;
        font-size: 13px;
    }}
    QLabel[variant="heroCountdown"] {{
        color: {GOLD_BRIGHT};
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 43px;
        font-weight: 700;
    }}
    QLabel[variant="heroCountdownLabel"] {{
        color: #A29C8C;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[variant="heroSchedule"] {{
        color: #807B6D;
        font-size: 12px;
    }}
    QLabel[variant="statLabel"] {{
        color: #7E8492;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel[variant="statValue"] {{
        color: #F8F5EC;
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 24px;
        font-weight: 700;
    }}
    QLabel[variant="statHint"] {{
        color: #6F7482;
        font-size: 11px;
    }}
    QLabel[variant="sectionTitle"] {{
        color: #F7F3EA;
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 16px;
        font-weight: 700;
    }}
    QLabel[variant="sectionSubtitle"] {{
        color: {MUTED};
        font-size: 12px;
    }}
    QLabel[variant="rowTitle"] {{
        color: #EFEBE1;
        font-size: 14px;
        font-weight: 600;
    }}
    QLabel[variant="rowHelper"] {{
        color: #7E8391;
        font-size: 12px;
    }}
    QLabel[variant="muted"] {{
        color: {MUTED};
        font-size: 12px;
    }}
    QLabel[variant="footerNote"] {{
        color: #6A6F7C;
        font-size: 12px;
    }}
    QLabel[variant="path"] {{
        color: #9BA0AD;
        font-size: 11px;
    }}
    QLabel[variant="pillRunning"] {{
        color: #9BE8B6;
        background-color: #11251B;
        border: 1px solid #234A35;
        border-radius: 13px;
        padding: 5px 12px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel[variant="pillPaused"] {{
        color: #D9BC77;
        background-color: #231E12;
        border: 1px solid #463B22;
        border-radius: 13px;
        padding: 5px 12px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel[variant="notice"] {{
        color: #C8A755;
        background-color: #1E1A10;
        border: 1px solid #3A3120;
        border-radius: 10px;
        padding: 8px 12px;
        font-size: 12px;
    }}

    /* ------------------------------------------------------------ inputs */
    QFrame#NumberStepper {{
        background-color: #0C0E13;
        border: 1px solid #2A2E3A;
        border-radius: 11px;
    }}
    QFrame#NumberStepper:disabled {{
        background-color: #0E1015;
        border-color: #1D2028;
    }}
    QPushButton#StepperButton {{
        background-color: transparent;
        border: none;
        border-radius: 8px;
        color: #D7D2C6;
        font-family: "Segoe UI";
        font-size: 18px;
        font-weight: 600;
        min-width: 30px;
        max-width: 30px;
        min-height: 30px;
        max-height: 30px;
        padding: 0px;
    }}
    QPushButton#StepperButton:hover {{
        background-color: #1D212B;
        color: {GOLD_BRIGHT};
    }}
    QPushButton#StepperButton:pressed {{
        background-color: #12151B;
    }}
    QPushButton#StepperButton:disabled {{
        color: #464B57;
    }}
    QSpinBox#StepperValue {{
        background-color: transparent;
        border: none;
        color: {TEXT};
        font-size: 15px;
        font-weight: 700;
        min-width: 42px;
        max-width: 58px;
        padding: 0px;
        selection-background-color: {GOLD};
        selection-color: #171207;
    }}
    QSpinBox#StepperValue:disabled {{
        color: #5B606C;
    }}
    QLabel#StepperSuffix {{
        color: #8C91A0;
        font-size: 12px;
        font-weight: 600;
        padding-right: 8px;
    }}
    QLabel#StepperSuffix:disabled {{
        color: #4F5460;
    }}

    /* ---------------------------------------------------------- scrolling */
    QScrollArea {{
        background-color: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px 0px 2px 0px;
    }}
    QScrollBar::handle:vertical {{
        background: #2A2E39;
        border-radius: 4px;
        min-height: 36px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #3B4050;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}

    /* ---------------------------------------------------------- tray menu */
    QMenu {{
        background-color: #14171E;
        border: 1px solid #2B303C;
        border-radius: 10px;
        padding: 8px;
        color: #F1EDE3;
        font-family: "Segoe UI";
        font-size: 13px;
    }}
    QMenu::item {{
        padding: 9px 30px 9px 14px;
        border-radius: 7px;
        margin: 1px 0px;
    }}
    QMenu::item:selected {{
        background-color: #242017;
        color: {GOLD_BRIGHT};
    }}
    QMenu::item:disabled {{
        color: #5F6470;
    }}
    QMenu::separator {{
        height: 1px;
        background: #272B35;
        margin: 6px 8px;
    }}

    /* ---------------------------------------------------------- messages */
    QFrame[messageRow="true"] {{
        background-color: #0E1116;
        border: 1px solid #1E222B;
        border-radius: 12px;
    }}
    QFrame[messageRow="true"]:hover {{
        border-color: #2C3140;
    }}
    QLabel[variant="badge"] {{
        color: #C9A64D;
        background-color: #1E1A10;
        border: 1px solid #3A3120;
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel[variant="badgeAdult"] {{
        color: #F0A9A9;
        background-color: #2A1A1D;
        border: 1px solid #503036;
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel[variant="categoryArabic"] {{
        color: #8C91A0;
        font-family: "Segoe UI", "Tahoma";
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="rowGhost"] {{
        background-color: transparent;
        color: #A4A8B4;
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 6px 11px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="rowGhost"]:hover {{
        background-color: #1A1E27;
        color: {TEXT};
    }}
    QPushButton[variant="rowDanger"] {{
        background-color: transparent;
        color: #D98C8C;
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 6px 11px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="rowDanger"]:hover {{
        background-color: #251518;
        color: #FFD0D0;
    }}
    QPushButton[variant="chip"], QPushButton[variant="chipAdult"] {{
        background-color: #10131A;
        color: #A4A8B4;
        border: 1px solid #242833;
        border-radius: 14px;
        padding: 6px 13px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="chip"]:hover {{
        background-color: #171A21;
        border-color: #3B3A3A;
        color: {TEXT};
    }}
    QPushButton[variant="chip"]:checked {{
        background-color: #1B1913;
        border-color: #4A3E22;
        color: {GOLD_BRIGHT};
    }}
    QPushButton[variant="chipAdult"]:hover {{
        background-color: #1C1417;
        border-color: #4B292D;
        color: #F6C6C6;
    }}
    QPushButton[variant="chipAdult"]:checked {{
        background-color: #2A1A1D;
        border-color: #6A373E;
        color: #FFD0D0;
    }}
    QLineEdit#MessageSearch {{
        background-color: #0C0E13;
        color: {TEXT};
        border: 1px solid #2A2E3A;
        border-radius: 11px;
        padding: 10px 14px;
        font-size: 13px;
        selection-background-color: {GOLD};
        selection-color: #171207;
    }}
    QLineEdit#MessageSearch:focus {{
        border-color: #6A5A30;
    }}
    QPlainTextEdit#MessageTextEdit {{
        background-color: #0C0E13;
        color: {TEXT};
        border: 1px solid #2A2E3A;
        border-radius: 11px;
        padding: 9px 11px;
        font-family: "Segoe UI", "Tahoma";
        font-size: 15px;
        selection-background-color: {GOLD};
        selection-color: #171207;
    }}
    QPlainTextEdit#MessageTextEdit:focus {{
        border-color: #6A5A30;
    }}
    QComboBox#CategoryCombo, QComboBox#SoundCombo {{
        background-color: #0C0E13;
        color: {TEXT};
        border: 1px solid #2A2E3A;
        border-radius: 11px;
        padding: 9px 14px;
        font-size: 13px;
    }}
    QComboBox#CategoryCombo:hover, QComboBox#CategoryCombo:focus,
    QComboBox#SoundCombo:hover, QComboBox#SoundCombo:focus {{
        border-color: #6A5A30;
    }}
    QComboBox#CategoryCombo::drop-down, QComboBox#SoundCombo::drop-down {{
        border: none;
        width: 30px;
    }}
    QComboBox#CategoryCombo QAbstractItemView, QComboBox#SoundCombo QAbstractItemView {{
        background-color: #14171E;
        color: {TEXT};
        border: 1px solid #2B303C;
        border-radius: 8px;
        padding: 4px;
        outline: none;
        selection-background-color: #242017;
        selection-color: {GOLD_BRIGHT};
    }}

    /* ------------------------------------------------------------- audio */
    QSlider#VolumeSlider {{
        min-height: 22px;
    }}
    QSlider#VolumeSlider::groove:horizontal {{
        height: 6px;
        background: #232733;
        border-radius: 3px;
    }}
    QSlider#VolumeSlider::sub-page:horizontal {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #B58A2E, stop:1 #F4D47C);
        border-radius: 3px;
    }}
    QSlider#VolumeSlider::add-page:horizontal {{
        background: #232733;
        border-radius: 3px;
    }}
    QSlider#VolumeSlider::handle:horizontal {{
        background: {GOLD_BRIGHT};
        border: 1px solid #8A6A22;
        width: 16px;
        height: 16px;
        margin: -6px 0px;
        border-radius: 9px;
    }}
    QSlider#VolumeSlider::handle:horizontal:hover {{
        background: #FFF0C2;
    }}
    QSlider#VolumeSlider::handle:horizontal:disabled {{
        background: #5B606C;
        border-color: #3A3F4C;
    }}
    QListWidget#MusicList {{
        background-color: #0C0E13;
        color: {TEXT};
        border: 1px solid #1E222B;
        border-radius: 12px;
        padding: 6px;
        outline: none;
        font-size: 13px;
    }}
    QListWidget#MusicList::item {{
        padding: 8px 10px;
        border-radius: 8px;
        margin: 1px 0px;
    }}
    QListWidget#MusicList::item:hover {{
        background-color: #171A21;
    }}
    QListWidget#MusicList::item:selected {{
        background-color: #242017;
        color: {GOLD_BRIGHT};
    }}
    QScrollArea#MessageList {{
        background-color: transparent;
        border: none;
    }}
    QFrame#EditorPanel {{
        background-color: #13161C;
        border: 1px solid #2C313D;
        border-radius: 18px;
    }}
    QLabel#FieldLabel {{
        color: #7E8492;
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#FieldCounter {{
        color: #6F7482;
        font-size: 11px;
    }}
    QLabel#EditorError {{
        color: #F0A9A9;
        background-color: #251518;
        border: 1px solid #5A3036;
        border-radius: 8px;
        padding: 6px 10px;
        font-size: 12px;
    }}

    /* ------------------------------------------------------------- dialog */
    QDialog#ConfirmDialog {{
        background-color: #12151B;
    }}
    QLabel#DialogTitle {{
        color: #FAF7EF;
        font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 18px;
        font-weight: 700;
    }}
    QLabel#DialogBody {{
        color: #A8ACB8;
        font-size: 13px;
    }}
    """


def apply_letter_spacing(label, spacing: float) -> None:
    """Set absolute letter spacing on a QLabel while keeping its font."""
    font = label.font()
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    label.setFont(font)


def set_variant(widget, variant: str) -> None:
    """Assign a dynamic ``variant`` property consumed by the stylesheet."""
    widget.setProperty("variant", variant)
