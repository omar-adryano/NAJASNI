"""Render the نجسني application icon (PNG + multi-resolution ICO).

The mark is a gold notification bell with a spark on a dark rounded tile,
matching the in-app gold-on-dark identity.  Everything is drawn from vector
paths with Qt, so the generated assets are reproducible and royalty-free.

Run from the project root:

    python scripts/generate_icons.py
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)

ROOT = Path(__file__).resolve().parents[1]
ICONS_DIR = ROOT / "assets" / "icons"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def render_mark(size: int) -> QImage:
    """Draw the bell mark at ``size`` x ``size`` pixels."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / 64.0, size / 64.0)

    gold = QLinearGradient(QPointF(8, 8), QPointF(56, 56))
    gold.setColorAt(0.0, QColor("#F8E19A"))
    gold.setColorAt(0.5, QColor("#E2B64C"))
    gold.setColorAt(1.0, QColor("#B58A2E"))

    # Dark tile with a gold border.
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(2, 2, 60, 60), 18, 18)
    painter.fillPath(tile, QColor("#111319"))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(gold, 2.0))
    painter.drawPath(tile)

    # Bell body.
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
    painter.setBrush(gold)
    painter.drawPath(bell)

    # Top knob, clapper and spark.
    painter.setBrush(QColor("#E9C15C"))
    painter.drawEllipse(QPointF(32, 12.6), 3.2, 3.2)
    painter.setBrush(QColor("#F9E7A8"))
    painter.drawEllipse(QPointF(32, 50), 3.6, 3.6)
    painter.drawEllipse(QPointF(50.5, 14.5), 3.4, 3.4)

    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("Could not encode PNG image")
    return bytes(buffer.data())


def write_ico(path: Path, images: list[QImage]) -> None:
    """Write a Windows ICO container with PNG-compressed entries."""
    payloads = [png_bytes(image) for image in images]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = []
    for image, payload in zip(images, payloads):
        dimension = 0 if image.width() >= 256 else image.width()
        entries.append(
            struct.pack(
                "<BBBBHHII",
                dimension,
                dimension,
                0,
                0,
                1,
                32,
                len(payload),
                offset,
            )
        )
        offset += len(payload)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(header + b"".join(entries) + b"".join(payloads))
    os.replace(temp, path)


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(["generate-icons"])
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    images = [render_mark(size) for size in ICO_SIZES]
    write_ico(ICONS_DIR / "app_icon.ico", images)
    render_mark(256).save(str(ICONS_DIR / "app_icon.png"), "PNG")
    print(f"Wrote {ICONS_DIR / 'app_icon.ico'} ({len(images)} sizes)")
    print(f"Wrote {ICONS_DIR / 'app_icon.png'} (256x256)")
    del app
    return 0


if __name__ == "__main__":
    sys.exit(main())
