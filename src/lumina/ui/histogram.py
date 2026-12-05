"""A histogram of red, green and blue, with a triangle in each top corner lit when that end
is clipped: the left one for the shadows (a colour at 0), the right one for the highlights
(a colour at 255), in the colours that clip there. Shown over the live view's frame (#59)
and at the top of the Develop panel (#81), where a click on a triangle turns the clipping
warning on the photo on or off.
"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from lumina.integration import style

# The share of the pixels at an end of a colour before its triangle lights up
CLIPPED = 0.002
# The histogram's size, unscaled: (width, height); a width of None follows the layout
_SIZE = (200, 90)
# The triangles' side and the space inside the edge, unscaled
_TRIANGLE = 11
_INSET = 6
_COLOURS = ("red", "green", "blue")


def clipped(red, green, blue):
    """Which colours are clipped at each end, from their 256 counts: (shadows,
    highlights), each a tuple of the names of `_COLOURS` with at least CLIPPED of the
    pixels at 0, or at 255."""
    ends = ([], [])
    for name, counts in zip(_COLOURS, (red, green, blue), strict=True):
        total = sum(counts)
        if not total:
            continue
        for end, index in ((0, 0), (1, 255)):
            if counts[index] / total >= CLIPPED:
                ends[end].append(name)
    return tuple(ends[0]), tuple(ends[1])


class Histogram(QWidget):
    """The histogram of three colours' counts (`set_counts`). With `clickable`, a click on
    either triangle emits `warning_clicked`, and `set_warning` shows whether the warning
    is on; without, it lets the mouse through to what is under it. Over a photo it is
    see-through; in a panel (`in_panel`) it is a raised control."""

    warning_clicked = Signal()

    def __init__(
        self, parent=None, clickable=False, width=_SIZE[0], height=_SIZE[1], in_panel=False
    ):
        super().__init__(parent)
        self.in_panel = in_panel
        self.counts = None
        self.ends = ((), ())
        self.warning = False
        self.clickable = clickable
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("Click a corner, or press J, to show where the photo is clipped")
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        def size():
            if width is None:
                self.setFixedHeight(style.px(height))
            else:
                self.setFixedSize(style.px(width), style.px(height))

        style.follow_density(self, size)

    def set_counts(self, red=None, green=None, blue=None):
        """Show the 256 counts of each colour; no counts, an empty histogram."""
        self.counts = None if red is None else (red, green, blue)
        self.ends = clipped(red, green, blue) if red is not None else ((), ())
        self.update()

    def set_look(self, look):
        """Show the live view's `Look` of a frame (core/live.py)."""
        if look is None:
            self.set_counts()
        else:
            self.set_counts(look.red, look.green, look.blue)

    def set_warning(self, on):
        self.warning = on
        self.update()

    def triangles(self):
        """The corners' triangles, as polygons in the widget's coordinates: (shadows,
        highlights)."""
        inner = self._inner()
        side = style.px(_TRIANGLE)
        left, right, top = inner.left(), inner.right(), inner.top()
        shadows = (QPointF(left, top), QPointF(left + side, top), QPointF(left, top + side))
        highlights = (QPointF(right, top), QPointF(right - side, top), QPointF(right, top + side))
        return shadows, highlights

    def _inner(self):
        inset = style.px(_INSET)
        return QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)

    def mousePressEvent(self, event):
        if self.clickable and event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            # A little more than the triangle itself, so it is easy to hit
            reach = style.px(_TRIANGLE + _INSET)
            if point.y() <= reach and (point.x() <= reach or point.x() >= self.width() - reach):
                self.warning_clicked.emit()
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        if self.in_panel:
            fill = style.layer("raised")
        else:
            fill = QColor(style.color("background"))
            fill.setAlphaF(0.75)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(area, style.radius("small"), style.radius("small"))
        if self.counts is not None:
            self._paint_counts(painter, self._inner())
        self._paint_triangles(painter)
        painter.end()

    def _paint_counts(self, painter, inner):
        channels = tuple(zip(self.counts, _COLOURS, strict=True))
        # One scale for all three: a square root keeps the shape visible beside a spike at
        # black or white, which is left out of the scale
        top = max(max(counts[1:-1]) for counts, _name in channels) ** 0.5 or 1.0
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for counts, name in channels:
            path = QPainterPath(QPointF(inner.left(), inner.bottom()))
            for index, count in enumerate(counts):
                height = min((float(count) ** 0.5) / top, 1.0)
                path.lineTo(
                    inner.left() + index / 255 * inner.width(),
                    inner.bottom() - height * inner.height(),
                )
            path.lineTo(inner.right(), inner.bottom())
            path.closeSubpath()
            colour = QColor(style.palette_color(name))
            colour.setAlphaF(0.6)
            painter.setBrush(colour)
            painter.drawPath(path)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def _paint_triangles(self, painter):
        for corner, names in zip(self.triangles(), self.ends, strict=True):
            path = QPainterPath(corner[0])
            for point in corner[1:]:
                path.lineTo(point)
            path.closeSubpath()
            if names:
                # The colours that clip there, added: red and green show as yellow, all
                # three as white
                painter.setBrush(_mixed(names))
            else:
                unlit = QColor(style.color("textPrimary"))
                unlit.setAlphaF(0.25)
                painter.setBrush(unlit)
            if self.warning:
                painter.setPen(QPen(QColor(style.color("textPrimary")), style.px(1.5)))
            else:
                painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(path)


def _mixed(names):
    # The palette's colours of `names`, added channel by channel
    red = green = blue = 0
    for name in names:
        colour = QColor(style.palette_color(name))
        red, green, blue = red + colour.red(), green + colour.green(), blue + colour.blue()
    return QColor(min(red, 255), min(green, 255), min(blue, 255))
