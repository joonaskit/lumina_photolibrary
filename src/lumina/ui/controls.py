"""A labelled slider for an edit value: moves preview, letting go commits. Its value can
be typed (a click on it) and dragged finely (with Shift). And what keeps a scroll down a
panel of them from moving them on the way."""

import re

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from lumina.integration import style

# How long after a key or the wheel moved the slider the change is committed
_SETTLE_MS = 400
# Dragged with Shift held, the handle moves this many times slower than the pointer
FINE = 10
# A number in what is typed: "+0.7", "-12", ".5", "3,5" (a decimal comma), "0.7 EV"
_NUMBER = re.compile(r"[-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)")


def parse_value(text):
    """The number typed in `text`, or None when there is none."""
    found = _NUMBER.search(text)
    if found is None:
        return None
    return float(found.group().replace(",", "."))


def pass_wheel(widget, event):
    """Scroll the scroll area `widget` is in with a wheel `event` it does not take."""
    parent = widget.parentWidget()
    while parent is not None and not isinstance(parent, QAbstractScrollArea):
        parent = parent.parentWidget()
    if parent is None:
        # On to the parents
        event.ignore()
    else:
        QApplication.sendEvent(parent.viewport(), event)


class _WheelGuard(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            pass_wheel(watched, event)
            return True
        return False


def wheel_when_focused(widget):
    """Let `widget` (a slider, a combo box) take the wheel only once it has the focus,
    clicked or tabbed to: a wheel over it otherwise scrolls what it is in, and a scroll
    down a panel does not change each control it passes. The wheel no longer gives it
    the focus either."""
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    guard = _WheelGuard(widget)
    widget.installEventFilter(guard)
    return guard


class ScrollStrip(QWidget):
    """A thin strip down the side of a scrolled panel with nothing in it to hit: the
    pointer rests there while the wheel scrolls the panel. Part of the card, with a
    hint of it under the pointer."""

    # Unscaled, before the density
    WIDTH = 20

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setToolTip("Scroll here to leave the controls as they are")
        style.follow_density(self, lambda: self.setFixedWidth(style.gap(self.WIDTH)))

    def event(self, event):
        if event.type() in (QEvent.Type.HoverEnter, QEvent.Type.HoverLeave):
            self.update()
        return super().event(event)

    def wheelEvent(self, event):
        pass_wheel(self, event)

    def paintEvent(self, _event):
        if not self.underMouse():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = self.palette().color(QPalette.ColorRole.WindowText)
        colour.setAlphaF(0.06)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        inset = style.gap(4)
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        radius = min(style.radius("small"), rect.width() / 2)
        painter.drawRoundedRect(rect, radius, radius)


class ValueSlider(QWidget):
    # While dragging, and as keys or the wheel move it: the value
    moved = Signal(float)
    # The change is done (let go, settled, or reset by a double click): the value
    committed = Signal(float)

    def __init__(self, title, low, high, default=0.0, step=0.01, decimals=2, unit="", parent=None):
        super().__init__(parent)
        self._step, self._decimals, self._unit = step, decimals, unit
        self.default = default
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        style.follow_density(self, lambda: layout.setSpacing(style.gap(2)))
        row = QHBoxLayout()
        self.title = QLabel(title)
        self.value_label = QLabel()
        self.value_label.setObjectName("secondary")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.value_label.setToolTip("Click to type a value")
        self.value_label.setCursor(Qt.CursorShape.IBeamCursor)
        self.value_label.installEventFilter(self)
        # Where a value is typed, in the label's place while it is
        self.editor = QLineEdit()
        self.editor.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.editor.hide()
        self.editor.installEventFilter(self)
        self.editor.returnPressed.connect(lambda: self._finish_typing(True))
        style.follow_density(self, lambda: self.editor.setFixedWidth(style.px(72)))
        row.addWidget(self.title)
        row.addStretch(1)
        row.addWidget(self.value_label)
        row.addWidget(self.editor)
        layout.addLayout(row)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(low / step), round(high / step))
        self.slider.setSingleStep(1)
        self.slider.setPageStep(max(1, round((high - low) / step / 20)))
        self.slider.setToolTip("Double-click to reset; hold Shift while dragging for fine steps")
        # Around zero: no fill from the left end, which would read as "half on"
        self.slider.setProperty("bipolar", low < 0 < high)
        self.slider.installEventFilter(self)
        self.title.installEventFilter(self)
        wheel_when_focused(self.slider)
        layout.addWidget(self.slider)
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(_SETTLE_MS)
        self._settle.timeout.connect(lambda: self.committed.emit(self.value()))
        self.slider.valueChanged.connect(self._on_changed)
        self.slider.sliderReleased.connect(lambda: self.committed.emit(self.value()))
        # A drag taken over from the slider, for fine steps: (pointer x, value, fine)
        # where its pace last changed; None while the slider drags by itself
        self._drag = None
        self._last_x = 0.0
        self._typing = False
        self.set_value(default)

    def value(self):
        return round(self.slider.value() * self._step, 6)

    def set_value(self, value):
        """Show `value`, signalling nothing."""
        self.slider.blockSignals(True)
        self.slider.setValue(round(value / self._step))
        self.slider.blockSignals(False)
        self._show()

    def _show(self):
        value = self.value()
        sign = "+" if value > 0 and self.slider.minimum() < 0 else ""
        self.value_label.setText(f"{sign}{value:.{self._decimals}f}{self._unit}")

    def _on_changed(self, _raw):
        self._show()
        self.moved.emit(self.value())
        if not self.slider.isSliderDown():
            # A key, the wheel or a click beside the handle: done once it settles
            self._settle.start()

    # Typing a value

    def start_typing(self):
        """Put a field where the value is, to type one in: Enter (or clicking away) sets
        it, Escape leaves it as it was."""
        if self._typing:
            return
        self._typing = True
        self._settle.stop()
        self.editor.setText(f"{self.value():.{self._decimals}f}")
        self.value_label.hide()
        self.editor.show()
        self.editor.setFocus(Qt.FocusReason.MouseFocusReason)
        self.editor.selectAll()

    def _finish_typing(self, keep):
        # Hiding the field moves the focus, which finishes it again: once is enough
        if not self._typing:
            return
        self._typing = False
        text = self.editor.text()
        self.editor.hide()
        self.value_label.show()
        typed = parse_value(text) if keep else None
        if typed is None:
            return
        low = self.slider.minimum() * self._step
        high = self.slider.maximum() * self._step
        before = self.value()
        self.set_value(min(max(typed, low), high))
        if self.value() != before:
            self.moved.emit(self.value())
            self.committed.emit(self.value())

    # Dragging finely

    def _fine_move(self, event):
        """A move of the pointer while the handle is dragged: with Shift held, or once it
        has been, the drag is this one's, at a tenth of the pace while Shift is held.
        Returns whether the move was taken."""
        fine = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        x, last, self._last_x = event.position().x(), self._last_x, event.position().x()
        if self._drag is None:
            if not fine:
                return False
            # From where the pointer was at the last move, with the value it gave
            self._drag = (last, self.slider.value(), fine)
        start_x, start_value, was_fine = self._drag
        if fine != was_fine:
            # The pace changes from there, not from where the drag began
            self._drag = (last, self.slider.value(), fine)
            start_x, start_value = last, self.slider.value()
        span = self.slider.maximum() - self.slider.minimum()
        per_pixel = span / max(1, self.slider.width()) / (FINE if fine else 1)
        self.slider.setValue(round(start_value + (x - start_x) * per_pixel))
        return True

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.value_label:
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self.start_typing()
                return True
            return False
        if watched is self.editor:
            if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self._finish_typing(False)
                return True
            if kind == QEvent.Type.FocusOut:
                self._finish_typing(True)
            return False
        if watched is self.slider:
            if kind == QEvent.Type.MouseButtonPress:
                self._drag, self._last_x = None, event.position().x()
            elif kind == QEvent.Type.MouseMove and self.slider.isSliderDown():
                return self._fine_move(event)
            elif kind == QEvent.Type.MouseButtonRelease:
                self._drag = None
        if kind == QEvent.Type.MouseButtonDblClick:
            self._settle.stop()
            self.set_value(self.default)
            self.moved.emit(self.value())
            self.committed.emit(self.value())
            return True
        return False
