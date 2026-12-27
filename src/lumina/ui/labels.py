"""Colour labels: their names and colours, the dot on a thumbnail and in the menu."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from lumina.core.dbtypes import LABELS, NO_LABEL
from lumina.integration import style

# Not the theme's: a red label is red whatever the theme's colours are, as a photo's own
# colours are. Mid tones, which show on a light and a dark background
COLOURS = {
    "red": QColor(229, 57, 53),
    "yellow": QColor(242, 196, 15),
    "green": QColor(67, 160, 71),
    "blue": QColor(41, 121, 255),
    "purple": QColor(156, 77, 204),
}

# The keys 6 to 9, after the stars' 1 to 5; purple has none
KEYS = {
    "red": Qt.Key.Key_6,
    "yellow": Qt.Key.Key_7,
    "green": Qt.Key.Key_8,
    "blue": Qt.Key.Key_9,
}
assert tuple(COLOURS) == LABELS


def text(label):
    """ "Red label"; nothing for none."""
    return f"{label.capitalize()} label" if label else ""


def icon(label, ratio=1.0):
    """A dot of the label's colour, for its place in the menu; no icon for none."""
    if label == NO_LABEL:
        return QIcon()
    side = style.px(16)
    pixmap = QPixmap(round(side * ratio), round(side * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(COLOURS[label])
    margin = side * 0.15
    painter.drawEllipse(QRectF(0, 0, side, side).adjusted(margin, margin, -margin, -margin))
    painter.end()
    return QIcon(pixmap)


def paint_dot(painter, photo_rect, label):
    """The label's dot at the right of a thumbnail, above the place of the flag's badge, so
    it is in the same place with a flag or without and leaves the stars their room. On a
    disc of the window's card colour, so it shows on any photo. Nothing for no label, or
    when the thumbnail is too small for it."""
    if label not in COLOURS:
        return
    # As the flag's badge below it and the warning's above it have them
    badge = style.px(22)
    inset = style.px(4)
    side = style.px(16)
    if photo_rect.width() < badge + 2 * inset or photo_rect.height() < 2 * badge + side + 4 * inset:
        return
    disc = QRectF(0, 0, side, side)
    disc.moveCenter(photo_rect.bottomRight())
    disc.translate(-inset - badge / 2, -2 * inset - badge - side / 2)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    background = style.layer("card")
    background.setAlphaF(0.9)
    painter.setBrush(background)
    painter.drawEllipse(disc)
    ring = style.px(2)
    painter.setBrush(COLOURS[label])
    painter.drawEllipse(disc.adjusted(ring, ring, -ring, -ring))
    painter.restore()
