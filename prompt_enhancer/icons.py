"""Programmatic app and system tray icon generator."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
)


def create_app_icon(size: int = 64) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    margin = size * 0.04
    radius = size * 0.24
    rect = QRectF(margin, margin, size - margin * 2, size - margin * 2)

    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0.0, QColor("#3b6cff"))
    gradient.setColorAt(1.0, QColor("#6c4dff"))

    bg = QPainterPath()
    bg.addRoundedRect(rect, radius, radius)
    painter.fillPath(bg, gradient)

    # Subtle top sheen border
    painter.setPen(QColor(255, 255, 255, 45))
    painter.drawPath(bg)

    # Crisp 4-point sparkle in the center
    cx = size * 0.48
    cy = size * 0.50
    outer = size * 0.30
    inner = size * 0.085

    def sparkle_path(x: float, y: float, r_out: float, r_in: float) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(x, y - r_out)
        path.quadTo(x + r_in * 0.65, y - r_in * 0.65, x + r_out, y)
        path.quadTo(x + r_in * 0.65, y + r_in * 0.65, x, y + r_out)
        path.quadTo(x - r_in * 0.65, y + r_in * 0.65, x - r_out, y)
        path.quadTo(x - r_in * 0.65, y - r_in * 0.65, x, y - r_out)
        path.closeSubpath()
        return path

    painter.fillPath(sparkle_path(cx, cy, outer, inner), QColor("#ffffff"))
    # Small secondary accent sparkle in top-right
    painter.fillPath(
        sparkle_path(size * 0.72, size * 0.26, size * 0.095, size * 0.03),
        QColor(255, 255, 255, 220),
    )

    painter.end()
    return QIcon(pixmap)
