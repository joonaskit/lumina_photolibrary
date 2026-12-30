"""The Develop view: the photo on the left, the edit's controls in a card on the right.

Every control previews while it moves and commits when it is let go (see
qt_models/develop.py). The crop is set on the photo itself: with Crop on, the
whole photo is shown and the crop is a frame over it, with handles at its corners
and edges; dragging inside it moves it.
"""

import os
from dataclasses import replace

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from lumina.core.edit.params import (
    BAND_FIELDS,
    BANDS,
    BASIC,
    BASIC_FIELDS,
    BLENDING,
    COLOUR,
    COLOUR_FIELDS,
    DEFAULT_BLENDING,
    DEFAULT_FEATHER,
    DEFAULT_GRAIN_SIZE,
    DEFAULT_MIDPOINT,
    DEFAULT_NOISE_DETAIL,
    DEFAULT_SHARPEN_DETAIL,
    DEFAULT_SHARPEN_RADIUS,
    DESATURATION,
    EXPOSURE,
    GRADING,
    HSL,
    HUE,
    LENS,
    MATTE_BLACK,
    MATTE_WHITE,
    MIX,
    PERCENT,
    PERSPECTIVE,
    PRESENCE,
    PRESENCE_FIELDS,
    RANGES,
    SHARPEN_AMOUNT,
    SHARPEN_RADIUS,
    STRAIGHTEN,
    VIGNETTE,
    WARMTH,
    WHEEL,
    WHEEL_FIELDS,
    Crop,
    Curves,
    Matte,
    Params,
)
from lumina.integration import style
from lumina.qt_models import develop
from lumina.ui import mask_frame, settings
from lumina.ui.controls import ScrollStrip, ValueSlider, wheel_when_focused
from lumina.ui.crop_frame import dragged, dragged_to_ratio, reshaped
from lumina.ui.curve_editor import CurveEditor
from lumina.ui.flow_layout import FlowLayout
from lumina.ui.histogram import Histogram
from lumina.ui.image_view import ImageView
from lumina.ui.lens_dialog import LensDialog
from lumina.ui.masks_panel import MasksPanel
from lumina.ui.preset_dialog import PresetDialog
from lumina.ui.ratio_dialog import RatioDialog
from lumina.ui.style_dialog import StyleDialog, ask_on_clash

PANEL_WIDTH = 320
# The handles' size and how near the pointer must be to take one, unscaled
_HANDLE = 7
_GRAB = 12
# Milliseconds the zoom and the place stay as they are before the part of the photo in
# view is rendered
_REGION_DELAY = 80
_CHANNELS = (("rgb", "RGB"), ("red", "R"), ("green", "G"), ("blue", "B"))
_BANDS = tuple(zip(BANDS, "ROYGABPM", strict=True))
# The colour of a band's button border: its hue, as the band acts on it, in the middle
# of the range of strengths. A hue is the band's meaning, not a theme colour
_BAND_COLOUR = (0.65, 0.9)
# How much of its colour fills the band button that is chosen
_TINT = 0.45
_RANGES = tuple((name, name.capitalize()) for name in RANGES)
# The crop's aspect ratios: what is shown, and the long side over the short (a number),
# "original" (the photo's own), "custom" (asked for) or None (free)
_ASPECTS = (
    ("Free", None),
    ("Original", "original"),
    ("1:1", 1.0),
    ("4:5", 5 / 4),
    ("3:2", 3 / 2),
    ("16:9", 16 / 9),
    ("Custom…", "custom"),
)
# The panel's sections in their default order: (name, heading). The user may reorder and
# hide them (ui/settings.py, the settings window) and collapse them on the panel
SECTIONS = (
    ("presets", "PRESETS"),
    ("profile", "PROFILE"),
    ("light", "LIGHT"),
    ("curve", "TONE CURVE"),
    ("presence", "PRESENCE"),
    ("sharpening", "SHARPENING"),
    ("noise", "NOISE REDUCTION"),
    ("white_balance", "WHITE BALANCE"),
    ("colour", "COLOUR"),
    ("hsl", "HSL"),
    ("monochrome", "BLACK & WHITE"),
    ("grading", "COLOUR GRADING"),
    ("matte", "MATTE"),
    ("vignette", "VIGNETTE"),
    ("grain", "GRAIN"),
    ("masks", "LOCAL ADJUSTMENTS"),
    ("lens", "LENS"),
    ("crop", "CROP & ROTATE"),
    ("history", "HISTORY"),
    ("snapshots", "SNAPSHOTS"),
    ("settings", "SETTINGS"),
)
# The history's and the snapshots' lists show this many rows before they scroll
_LIST_ROWS = 8
SECTION_NAMES = tuple(name for name, _title in SECTIONS)
# The fields of the edit (`Params`) each section's controls set: what its Reset puts back
# as a new edit starts, and what marks its heading when it differs from that. The
# masks are marked but have no Reset (each has its own delete; Reset leaves them alone)
SECTION_FIELDS = {
    "profile": ("profile",),
    "light": ("exposure", "basic"),
    "curve": ("curves",),
    "presence": ("presence",),
    "sharpening": ("sharpening",),
    "noise": ("noise",),
    "white_balance": ("temperature", "tint"),
    "colour": ("colour",),
    "hsl": ("hsl",),
    "monochrome": ("monochrome",),
    "grading": ("grading",),
    "matte": ("matte",),
    "vignette": ("vignette",),
    "grain": ("grain",),
    "masks": ("masks",),
    "lens": ("lens",),
    "crop": (
        "rotate",
        "flip_horizontal",
        "flip_vertical",
        "perspective",
        "straighten",
        "crop",
    ),
}
_NOT_RESET = frozenset({"masks"})
# What to click next while making a profile from a colour target
_CHECKER_HELP = (
    "Click the middle of the dark skin patch (top left, the target read as printed).",
    "Now the bluish green patch (top right).",
    "Now the black patch (bottom right).",
    "Now the white patch (bottom left).",
    "Check the squares sit inside the patches, then Make Profile. Click again to start over.",
)
# How many squares the grid shown while straightening makes along the photo's short side
_GRID = 8


class _Section(QWidget):
    """A heading that folds its controls away when clicked, and the controls under it
    (`body`, a layout). Hidden or folded, the controls keep their values. While they
    change the photo the heading is marked, and a Reset beside it (if `resettable`)
    puts them back."""

    toggled = Signal(bool)
    reset_requested = Signal()

    def __init__(self, title, resettable=False, parent=None):
        super().__init__(parent)
        self.title = title
        self.changed = False
        self.header = QToolButton()
        self.header.setObjectName("sectionHeader")
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.clicked.connect(lambda: self.set_collapsed(not self.collapsed))
        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.collapsed = False
        self.reset_button = QPushButton("Reset")
        self.reset_button.setObjectName("link")
        self.reset_button.setToolTip(f"Put {title.lower()} back as a new edit starts")
        self.reset_button.clicked.connect(self.reset_requested)
        self.reset_button.hide()
        self.resettable = resettable
        # Inside the heading, at its right end, so the heading's text stays where it is
        # whether Reset shows or not
        inside = QHBoxLayout(self.header)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addStretch(1)
        inside.addWidget(self.reset_button)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.header)
        outer.addWidget(self.content)
        style.follow_density(self, self._space)
        self._show_header()

    def _space(self):
        self.layout().setSpacing(style.gap(10))
        self.body.setSpacing(style.gap(10))

    def _show_header(self):
        mark = "  •" if self.changed else ""
        self.header.setText(f"{'▸' if self.collapsed else '▾'}  {self.title}{mark}")
        self.header.setToolTip("Changed from where a new edit starts" if self.changed else "")

    def set_changed(self, changed):
        """Mark the heading (and offer Reset) while the section changes the photo."""
        if changed != self.changed:
            self.changed = changed
            self._show_header()
        self.reset_button.setVisible(changed and self.resettable)

    def set_collapsed(self, collapsed):
        changed = collapsed != self.collapsed
        self.collapsed = collapsed
        self.content.setVisible(not collapsed)
        self._show_header()
        if changed:
            self.toggled.emit(collapsed)


# Set on a style's item in the grid once its preview has come
_PREVIEW_ROLE = Qt.ItemDataRole.UserRole + 1
# On a style's item: whether it is one of the user's own (#170)
_MINE_ROLE = Qt.ItemDataRole.UserRole + 2


class _StyleGrid(QListWidget):
    """The built-in styles as small renders of the photo, three to a row, all shown (the
    panel scrolls, not this). Hovering one shows it on the photo; a click applies it."""

    hovered = Signal(object)
    # A style is chosen, by a click or Enter or Space on the one with the focus: its name
    chosen = Signal(str)
    COLUMNS = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setMovement(QListWidget.Movement.Static)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setWordWrap(True)
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.itemClicked.connect(self._choose)
        self.itemEntered.connect(
            lambda item: self.hovered.emit(item.data(Qt.ItemDataRole.UserRole))
        )
        self._width = 0

    def item_of(self, name):
        return next(
            (
                self.item(row)
                for row in range(self.count())
                if self.item(row).data(Qt.ItemDataRole.UserRole) == name
            ),
            None,
        )

    def _choose(self, item):
        if item is not None:
            self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._choose(self.currentItem())
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event):
        self.hovered.emit(None)
        super().leaveEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.width() != self._width:
            self._width = self.width()
            self.fit()

    def fit(self):
        """Cells a third of the width, and as tall as all their rows. The previews are
        fitted in 4:3, between a landscape and a portrait photo's shape."""
        cell = max(1, (self.viewport().width() - 1) // self.COLUMNS)
        width = max(1, cell - style.px(6))
        icon = QSize(width, max(1, round(width * 3 / 4)))
        self.setIconSize(icon)
        # Until its preview comes, each has an empty one, so the names stay where they are
        blank = QPixmap(icon)
        blank.fill(Qt.GlobalColor.transparent)
        for row in range(self.count()):
            item = self.item(row)
            if item.data(_PREVIEW_ROLE) is None:
                item.setIcon(QIcon(blank))
        # Room for the longest name, as it wraps
        metrics = self.fontMetrics()
        text = max(
            (
                metrics.boundingRect(
                    0, 0, cell - style.px(4), 10_000, Qt.TextFlag.TextWordWrap, item.text()
                ).height()
                for item in map(self.item, range(self.count()))
            ),
            default=metrics.height(),
        )
        height = icon.height() + text + style.px(10)
        self.setGridSize(QSize(cell, height))
        # Each the whole cell, so a short name's preview is centred as a long one's is
        for row in range(self.count()):
            self.item(row).setSizeHint(QSize(cell, height))
        rows = -(-self.count() // self.COLUMNS)
        self.setFixedHeight(rows * height + 2 * self.frameWidth())

    def set_preview(self, name, image):
        item = self.item_of(name)
        if item is not None:
            item.setData(_PREVIEW_ROLE, True)
            item.setIcon(QIcon(QPixmap.fromImage(image)))


class _Segment(QToolButton):
    """A segment of a row of choices. With a `colour` its border is drawn in it, and
    the button chosen is filled with it."""

    def __init__(self, colour=None, parent=None):
        super().__init__(parent)
        self.colour = colour
        self.setProperty("tinted", colour is not None)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.colour is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self.colour)
        pen.setWidthF(style.px(2))
        painter.setPen(pen)
        if self.isChecked():
            fill = QColor(self.colour)
            fill.setAlphaF(_TINT)
            painter.setBrush(fill)
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
        # Inside the button, the line's width within its edge
        inset = pen.widthF() / 2
        radius = style.radius("small")
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(inset, inset, -inset, -inset), radius, radius
        )


class CropImageView(ImageView):
    """The photo, and with crop mode on, the crop frame over it."""

    # The crop while it is dragged, and when let go
    crop_moved = Signal(object)
    crop_committed = Signal(object)
    # Points picked on the photo (fractions of it, x and y): how many there are now
    picked = Signal(int)
    # The chosen mask's shape while it is dragged, and when let go
    mask_moved = Signal(tuple)
    mask_committed = Signal(tuple)

    def __init__(self, parent=None):
        super().__init__(parent, zoomable=True)
        self.cropping = False
        # The zoom there was when the crop was opened, which shows the whole photo
        self._saved_zoom = None
        self.crop = Crop()
        self._drag = None
        # The frame's width over its height in pixels, and the photo's, while the crop is
        # held to a ratio; the fine grid while straightening; the label of the original
        self.ratio = self.aspect = None
        self.grid = False
        self.before = False
        # While picking: how many points are wanted, and those picked so far
        self.picking = 0
        self.points = []
        # The mask whose handles are shown, whether it is tinted, and the drag of a handle
        self.mask = None
        self.mask_overlay = True
        self._mask_drag = None
        self.setMouseTracking(True)

    def set_mask(self, mask, overlay):
        """Show the handles of `mask` (None: none) on the photo, and with `overlay` the
        tint of where it applies."""
        if mask != self.mask or overlay != self.mask_overlay:
            self.mask, self.mask_overlay = mask, overlay
            self.update()

    def start_picking(self, count):
        """Pick `count` points on the photo with clicks (`picked` follows them)."""
        self.picking, self.points = count, []
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def stop_picking(self):
        self.picking, self.points = 0, []
        self.unsetCursor()
        self.update()

    def set_constraint(self, ratio, aspect):
        """Hold the crop to `ratio` (None: free) on a photo of `aspect`."""
        self.ratio, self.aspect = ratio, aspect

    def set_grid(self, on):
        if on != self.grid:
            self.grid = on
            self.update()

    def set_before(self, on):
        if on != self.before:
            self.before = on
            self.update()

    def set_cropping(self, on, crop):
        opened = on and not self.cropping
        closed = self.cropping and not on
        self.cropping, self.crop = on, crop
        if opened:
            self._saved_zoom = self.zoom_state()
            self.reset_zoom()
            self.set_zoomable(False)
        elif closed:
            self.set_zoomable(True)
            self.restore_zoom(self._saved_zoom)
        self.update()

    def set_crop(self, crop):
        self.crop = crop
        self.update()

    def _frame(self, target):
        c = self.crop
        return QRectF(
            target.left() + c.left * target.width(),
            target.top() + c.top * target.height(),
            (c.right - c.left) * target.width(),
            (c.bottom - c.top) * target.height(),
        )

    def _paint_grid(self, painter, target):
        # A fine grid over the photo, to level a horizon by
        line = QColor(style.color("textPrimary"))
        line.setAlphaF(0.35)
        painter.setPen(QPen(line, 1))
        step = min(target.width(), target.height()) / _GRID
        x = target.left() + step
        while x < target.right():
            painter.drawLine(QPointF(x, target.top()), QPointF(x, target.bottom()))
            x += step
        y = target.top() + step
        while y < target.bottom():
            painter.drawLine(QPointF(target.left(), y), QPointF(target.right(), y))
            y += step

    def _paint_label(self, painter, target, text):
        # A pill at the photo's corner: what is being shown
        margin = style.px(10)
        pad = style.px(8)
        box = QRectF(painter.fontMetrics().boundingRect(text))
        box = QRectF(
            target.left() + margin,
            target.top() + margin,
            box.width() + 2 * pad,
            box.height() + pad,
        )
        fill = QColor(style.color("background"))
        fill.setAlphaF(0.75)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        painter.setPen(style.color("textPrimary"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def paint_over(self, painter, target):
        if self.picking:
            self._paint_points(painter, target)
        if self.grid:
            self._paint_grid(painter, target)
        if self.cropping:
            self._paint_crop(painter, target)
        elif self.mask is not None and not self.before:
            mask_frame.paint(painter, self.mask, target, self.mask_overlay)
        if self.before:
            self._paint_label(painter, target, "Original")

    def _paint_points(self, painter, target):
        """The points picked, and once there are four the 24 patches they make."""
        line = QColor(style.color("textPrimary"))
        halo = QColor(style.color("background"))
        places = [
            QPointF(target.left() + x * target.width(), target.top() + y * target.height())
            for x, y in self.points
        ]
        if len(self.points) == 4:
            pixels = [(p.x(), p.y()) for p in places]
            centres = develop.patch_centres(pixels)
            spacing = min(
                abs(centres[1][0] - centres[0][0]) + abs(centres[1][1] - centres[0][1]),
                abs(centres[6][0] - centres[0][0]) + abs(centres[6][1] - centres[0][1]),
            )
            half = max(2.0, spacing * develop.CHECKER_SAMPLE_SHARE / 2)
            for x, y in centres:
                square = QRectF(x - half, y - half, 2 * half, 2 * half)
                painter.setPen(QPen(halo, 3))
                painter.drawRect(square)
                painter.setPen(QPen(line, 1))
                painter.drawRect(square)
        radius = style.px(5)
        for index, place in enumerate(places):
            painter.setPen(QPen(halo, 3))
            painter.drawEllipse(place, radius, radius)
            painter.setPen(QPen(line, 1))
            painter.drawEllipse(place, radius, radius)
            painter.drawText(place + QPointF(radius + 2, -radius), str(index + 1))

    def _paint_crop(self, painter, target):
        frame = self._frame(target)
        # The part cut away is dimmed: the background colour, half through
        shade = QColor(style.color("background"))
        shade.setAlphaF(0.55)
        outside = QPainterPath()
        outside.addRect(target)
        inside = QPainterPath()
        inside.addRect(frame)
        painter.fillPath(outside.subtracted(inside), shade)
        line = style.color("textPrimary")
        painter.setPen(QPen(line, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(frame)
        thirds = QColor(line)
        thirds.setAlphaF(0.35)
        painter.setPen(QPen(thirds, 1))
        for share in (1 / 3, 2 / 3):
            x = frame.left() + share * frame.width()
            y = frame.top() + share * frame.height()
            painter.drawLine(QPointF(x, frame.top()), QPointF(x, frame.bottom()))
            painter.drawLine(QPointF(frame.left(), y), QPointF(frame.right(), y))
        painter.setPen(QPen(style.color("background"), 1))
        painter.setBrush(line)
        size = style.px(_HANDLE)
        for point in self._handles(frame).values():
            painter.drawRect(QRectF(point.x() - size / 2, point.y() - size / 2, size, size))

    @staticmethod
    def _handles(frame):
        c = frame.center()
        return {
            "tl": frame.topLeft(),
            "tr": frame.topRight(),
            "bl": frame.bottomLeft(),
            "br": frame.bottomRight(),
            "t": QPointF(c.x(), frame.top()),
            "b": QPointF(c.x(), frame.bottom()),
            "l": QPointF(frame.left(), c.y()),
            "r": QPointF(frame.right(), c.y()),
        }

    def _hit(self, position):
        target = self.image_rect()
        if target is None:
            return None
        frame = self._frame(target)
        grab = style.px(_GRAB)
        for name, point in self._handles(frame).items():
            if abs(point.x() - position.x()) <= grab and abs(point.y() - position.y()) <= grab:
                return name
        if frame.contains(position):
            return "move"
        return None

    def _mask_part(self, position):
        """The part of the chosen mask at `position`, when its handles are in use."""
        target = self.image_rect()
        if self.mask is None or self.cropping or self.picking or target is None:
            return None
        return mask_frame.hit(self.mask, position, target)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            part = self._mask_part(event.position())
            if part is not None:
                self._mask_drag = (part, event.position(), self.mask)
                return
        if self.picking and event.button() == Qt.MouseButton.LeftButton:
            target = self.image_rect()
            if target is not None and target.contains(event.position()):
                if len(self.points) == self.picking:
                    self.points = []
                self.points.append(
                    (
                        (event.position().x() - target.left()) / target.width(),
                        (event.position().y() - target.top()) / target.height(),
                    )
                )
                self.update()
                self.picked.emit(len(self.points))
            return
        if not self.cropping or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        part = self._hit(event.position())
        if part is not None:
            self._drag = (part, event.position(), self.crop)

    def mouseMoveEvent(self, event):
        if self._mask_drag is not None:
            part, start, before = self._mask_drag
            self.mask = mask_frame.dragged(before, part, start, event.position(), self.image_rect())
            self.mask_moved.emit(self.mask.shape)
            self.update()
            return
        if not self.cropping:
            if self._mask_part(event.position()) is not None:
                self.setCursor(Qt.CursorShape.SizeAllCursor)
                return
            return super().mouseMoveEvent(event)
        if self._drag is None:
            part = self._hit(event.position())
            cursors = {
                "move": Qt.CursorShape.SizeAllCursor,
                "tl": Qt.CursorShape.SizeFDiagCursor,
                "br": Qt.CursorShape.SizeFDiagCursor,
                "tr": Qt.CursorShape.SizeBDiagCursor,
                "bl": Qt.CursorShape.SizeBDiagCursor,
                "t": Qt.CursorShape.SizeVerCursor,
                "b": Qt.CursorShape.SizeVerCursor,
                "l": Qt.CursorShape.SizeHorCursor,
                "r": Qt.CursorShape.SizeHorCursor,
            }
            self.setCursor(cursors.get(part, Qt.CursorShape.ArrowCursor))
            return
        target = self.image_rect()
        part, start, before = self._drag
        dx = (event.position().x() - start.x()) / target.width()
        dy = (event.position().y() - start.y()) / target.height()
        if self.ratio is not None and self.aspect:
            self.crop = dragged_to_ratio(before, part, dx, dy, self.ratio, self.aspect)
        else:
            self.crop = dragged(before, part, dx, dy)
        self.crop_moved.emit(self.crop)
        self.update()

    def mouseReleaseEvent(self, event):
        if self._mask_drag is not None:
            self._mask_drag = None
            self.mask_committed.emit(self.mask.shape)
            return
        if self._drag is not None:
            self._drag = None
            self.crop_committed.emit(self.crop)
            return
        super().mouseReleaseEvent(event)


class DevelopView(QWidget):
    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        # The crop's aspect ratio: the long side over the short (a number, "original"
        # for the photo's own, None for free), and whether it is turned from the photo's
        # own orientation
        self._ratio_base = None
        self._flipped = False
        self._aspect_index = 0
        # The original is shown while the button is down or the key is held
        self._held = False
        self.image = CropImageView()
        self.image.crop_moved.connect(
            lambda crop: session.preview(session.params.with_changes(crop=crop))
        )
        self.image.crop_committed.connect(
            lambda crop: session.commit(session.params.with_changes(crop=crop))
        )
        self.image.mask_moved.connect(
            lambda shape: session.preview(self.masks_panel.with_shape(shape))
        )
        self.image.mask_committed.connect(
            lambda shape: session.commit(self.masks_panel.with_shape(shape))
        )
        frame = QFrame()
        frame.setObjectName("pane")
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.addWidget(self.image)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        style.follow_density(self, lambda: layout.setSpacing(style.gap(8)))
        layout.addWidget(frame, 1)
        layout.addWidget(self._make_panel())

        # C opens the crop or accepts it; Enter accepts it. Escape (cancel) is the
        # window's back action, which asks cancel_crop first
        self.crop_action = QAction("Crop", self)
        self.crop_action.setShortcut(QKeySequence(Qt.Key.Key_C))
        self.crop_action.triggered.connect(self.toggle_cropping)
        self.accept_action = QAction("Accept Crop", self)
        self.accept_action.setShortcuts(
            [QKeySequence(Qt.Key.Key_Return), QKeySequence(Qt.Key.Key_Enter)]
        )
        self.accept_action.triggered.connect(self.accept_crop)
        self.accept_action.setEnabled(False)
        # O tints the photo where the chosen mask applies
        self.overlay_action = QAction("Show Mask", self)
        self.overlay_action.setShortcut(QKeySequence(Qt.Key.Key_O))
        self.overlay_action.triggered.connect(
            lambda: self.masks_panel.set_overlay(not self.masks_panel.overlay)
        )
        # J paints where the photo is clipped over it
        self.clipping_action = QAction("Show Clipping", self)
        self.clipping_action.setCheckable(True)
        self.clipping_action.setShortcut(QKeySequence(Qt.Key.Key_J))
        self.clipping_action.triggered.connect(lambda: self.toggle_clipping())
        # V turns black and white on or off
        self.monochrome_action = QAction("Black and White", self)
        self.monochrome_action.setShortcut(QKeySequence(Qt.Key.Key_V))
        self.monochrome_action.triggered.connect(
            lambda: self.set_monochrome(not self.session.params.monochrome.enabled)
        )
        for action in (
            self.crop_action,
            self.accept_action,
            self.overlay_action,
            self.clipping_action,
            self.monochrome_action,
        ):
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.setProperty("group", "Develop")
            self.addAction(action)
        # For the shortcuts' overlay: a key held, not an action
        self.shortcut_hints = [("Develop", "Show Original While Held", ["\\"])]
        self._crop_before = (Crop(), 0.0)

        session.params_changed.connect(self._show_params)
        session.history_changed.connect(self._show_history)
        session.snapshots_changed.connect(self._show_snapshots)
        session.before_changed.connect(self.image.set_before)
        session.clipping_changed.connect(self._show_clipping)
        session.opened.connect(lambda *_size: self._sync_constraint())
        # A RAW file's baseline is known once it is decoded: the marks follow it
        session.opened.connect(lambda *_size: self._show_changed(session.params))
        session.lens_changed.connect(self._show_lens)
        session.opened.connect(lambda *_size: session.request_profiles())
        session.profiles_ready.connect(self._fill_profiles)
        session.profile_made.connect(self._on_profile_made)
        session.profile_busy_changed.connect(lambda _busy: self._show_profile())
        self.image.picked.connect(self._on_picked)
        session.image_ready.connect(self._on_image)
        session.region_ready.connect(self.image.set_detail)
        # The part of the photo at the zoom is asked for when the zoom or the place has
        # stopped changing
        self._region_timer = QTimer(self)
        self._region_timer.setSingleShot(True)
        self._region_timer.setInterval(_REGION_DELAY)
        self._region_timer.timeout.connect(self._request_region)
        self.image.zoom_changed.connect(self._schedule_region)
        session.failed.connect(self._on_failed)
        session.service.presets_changed.connect(self._refresh_presets)
        session.style_linked.connect(self._show_style_link)
        session.style_preview_ready.connect(self.style_grid.set_preview)
        session.styles_changed.connect(self._fill_style_grid)
        session.style_errors.connect(self._show_style_errors)
        session.style_file_failed.connect(
            lambda message: QMessageBox.warning(self, "Styles", message)
        )
        session.preset_file_failed.connect(
            lambda message: QMessageBox.warning(self, "Presets", message)
        )
        self._sections["presets"].toggled.connect(lambda _collapsed: self._want_previews())
        self._refresh_presets()
        self._show_style_link(session.style_link())
        self._want_previews()
        self._show_params(session.params)
        self._show_history()
        self._show_snapshots()

    # Building

    def _make_panel(self):
        scroll = QScrollArea()
        scroll.setObjectName("developScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(style.px(PANEL_WIDTH))
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        panel = QWidget()
        self._panel = panel
        self._sections = {}
        root = QVBoxLayout(panel)

        def space():
            # At the right, the scroll strip is the margin
            margin = style.gap(14)
            root.setContentsMargins(margin, margin, 0, margin)
            root.setSpacing(style.gap(10))

        style.follow_density(panel, space)

        # The histogram of what is shown, its corners lit where it clips; a click on one
        # paints the clipping warning over the photo
        self.histogram = Histogram(clickable=True, width=None, in_panel=True)
        self.histogram.warning_clicked.connect(self.toggle_clipping)
        root.addWidget(self.histogram)

        self.before_button = QPushButton("Show Original")
        self.before_button.setCheckable(True)
        self.before_button.setToolTip(
            "The photo as it is, without the edit: stays on while pressed in, "
            "or only while the \\ key is held"
        )
        self.before_button.toggled.connect(lambda _on: self._update_before())
        root.addWidget(self.before_button)

        layout = self._begin(root, "light", "LIGHT")
        self.auto_tone = QPushButton("Auto")
        self.auto_tone.setToolTip(
            "Set the exposure, contrast, highlights, shadows, whites and blacks from the "
            "photo: one step to undo, and yours to adjust from there"
        )
        self.auto_tone.clicked.connect(lambda: self.session.auto_tone())
        layout.addWidget(self.auto_tone)
        self.exposure = self._slider(layout, "Exposure", *EXPOSURE, unit=" EV", field="exposure")
        # Contrast, Highlights, Shadows, Whites, Blacks
        self.basic = {
            name: self._slider(layout, name.capitalize(), *BASIC, step=1, decimals=0, field=name)
            for name in BASIC_FIELDS
        }
        layout = self._begin(root, "presence", "PRESENCE")
        # Texture, Clarity, Dehaze
        self.presence = {
            name: self._slider(layout, name.capitalize(), *PRESENCE, step=1, decimals=0, field=name)
            for name in PRESENCE_FIELDS
        }
        layout = self._begin(root, "sharpening", "SHARPENING")
        self.sharpening = {
            "amount": self._slider(
                layout,
                "Amount",
                *SHARPEN_AMOUNT,
                step=1,
                decimals=0,
                field="sharpening.amount",
            ),
            "radius": self._slider(
                layout,
                "Radius",
                *SHARPEN_RADIUS,
                step=0.1,
                decimals=1,
                unit=" px",
                field="sharpening.radius",
                default=DEFAULT_SHARPEN_RADIUS,
            ),
            "detail": self._slider(
                layout,
                "Detail",
                *PERCENT,
                step=1,
                decimals=0,
                field="sharpening.detail",
                default=DEFAULT_SHARPEN_DETAIL,
            ),
            "masking": self._slider(
                layout, "Masking", *PERCENT, step=1, decimals=0, field="sharpening.masking"
            ),
        }
        layout = self._begin(root, "noise", "NOISE REDUCTION")
        self.noise = {
            "luminance": self._slider(
                layout,
                "Luminance",
                *PERCENT,
                step=1,
                decimals=0,
                field="noise.luminance",
            ),
            "detail": self._slider(
                layout,
                "Detail",
                *PERCENT,
                step=1,
                decimals=0,
                field="noise.detail",
                default=DEFAULT_NOISE_DETAIL,
            ),
            "colour": self._slider(
                layout, "Colour", *PERCENT, step=1, decimals=0, field="noise.colour"
            ),
        }
        layout = self._begin(root, "white_balance", "WHITE BALANCE")
        self.temperature = self._slider(
            layout, "Temperature", *WARMTH, step=1, decimals=0, field="temperature"
        )
        self.tint = self._slider(layout, "Tint", *WARMTH, step=1, decimals=0, field="tint")
        row = QHBoxLayout()
        self.as_shot = QPushButton("As Shot")
        self.as_shot.setToolTip("The white balance the camera chose")
        self.as_shot.clicked.connect(self._white_balance_as_shot)
        self.auto_white_balance = QPushButton("Auto")
        self.auto_white_balance.setToolTip("Make the photo grey on average")
        self.auto_white_balance.clicked.connect(lambda: self.session.auto_white_balance())
        self.pick_white_balance = QPushButton("Pick…")
        self.pick_white_balance.setCheckable(True)
        self.pick_white_balance.setToolTip("Click something that should be neutral grey or white")
        self.pick_white_balance.toggled.connect(self._on_pick_white_balance)
        for button in (self.as_shot, self.auto_white_balance, self.pick_white_balance):
            row.addWidget(button, 1)
        layout.addLayout(row)

        layout = self._begin(root, "colour", "COLOUR")
        # Vibrance, Saturation
        self.colour = {
            name: self._slider(layout, name.capitalize(), *COLOUR, step=1, decimals=0, field=name)
            for name in COLOUR_FIELDS
        }

        layout = self._begin(root, "hsl", "HSL")
        colours = {
            name: QColor.fromHsvF(hue / 360.0, *_BAND_COLOUR)
            for name, hue in develop.BAND_HUES.items()
        }
        self.band_group = self._segments(layout, _BANDS, self._show_mixers, colours)
        # Hue, Saturation, Luminance of the band chosen above
        self.hsl = {
            name: self._slider(
                layout, name.capitalize(), *HSL, step=1, decimals=0, field=f"hsl.{name}"
            )
            for name in BAND_FIELDS
        }

        layout = self._begin(root, "monochrome", "BLACK & WHITE")
        self.monochrome_on = QCheckBox("Black and white")
        self.monochrome_on.setToolTip(
            "Show the photo in greys, each colour as light as set below (V)"
        )
        self.monochrome_on.clicked.connect(self.set_monochrome)
        layout.addWidget(self.monochrome_on)
        # How light each colour turns out: Reds, Oranges, …
        self.mix = {
            name: self._slider(
                layout, f"{name.capitalize()}s", *MIX, step=1, decimals=0, field=f"mix.{name}"
            )
            for name in BANDS
        }

        layout = self._begin(root, "grading", "COLOUR GRADING")
        self.range_group = self._segments(layout, _RANGES, self._show_mixers)
        # Hue (a tint's direction), Saturation (its strength), Luminance of the range
        self.wheel = {
            name: self._slider(
                layout,
                name.capitalize(),
                *{"hue": HUE, "saturation": WHEEL}.get(name, GRADING),
                step=1,
                decimals=0,
                unit="°" if name == "hue" else "",
                field=f"grading.{name}",
            )
            for name in WHEEL_FIELDS
        }
        self.blending = self._slider(
            layout,
            "Blending",
            *BLENDING,
            step=1,
            decimals=0,
            field="grading.blending",
            default=DEFAULT_BLENDING,
        )
        self.balance = self._slider(
            layout, "Balance", *GRADING, step=1, decimals=0, field="grading.balance"
        )

        layout = self._begin(root, "curve", "TONE CURVE")
        channels = QHBoxLayout()
        channels.setSpacing(style.px(4))
        self.channel_group = QButtonGroup(self)
        for name, label in _CHANNELS:
            button = QToolButton()
            button.setObjectName("segment")
            button.setText(label)
            button.setCheckable(True)
            button.setProperty("channel", name)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.channel_group.addButton(button)
            channels.addWidget(button)
        self.channel_group.buttons()[0].setChecked(True)
        self.channel_group.buttonClicked.connect(lambda _b: self._show_curve())
        layout.addLayout(channels)
        self.curve = CurveEditor()
        self.curve.moved.connect(lambda points: self._curve_changed(points, commit=False))
        self.curve.committed.connect(lambda points: self._curve_changed(points, commit=True))
        layout.addWidget(self.curve)
        reset_curve = QPushButton("Reset Curve")
        reset_curve.setObjectName("link")
        reset_curve.clicked.connect(self.curve.reset)
        layout.addWidget(reset_curve, 0, Qt.AlignmentFlag.AlignRight)

        layout = self._begin(root, "matte", "MATTE")
        self.matte_black = self._slider(layout, "Lift blacks", *MATTE_BLACK, field="black")
        self.matte_white = self._slider(layout, "Lower whites", *MATTE_WHITE, field="white")
        self.matte_desaturation = self._slider(
            layout, "Desaturate shadows", *DESATURATION, field="shadow_desaturation"
        )

        layout = self._begin(root, "vignette", "VIGNETTE")
        self.vignette = {
            "amount": self._slider(
                layout, "Amount", *VIGNETTE, step=1, decimals=0, field="vignette.amount"
            ),
            "midpoint": self._slider(
                layout,
                "Midpoint",
                *PERCENT,
                step=1,
                decimals=0,
                field="vignette.midpoint",
                default=DEFAULT_MIDPOINT,
            ),
            "feather": self._slider(
                layout,
                "Feather",
                *PERCENT,
                step=1,
                decimals=0,
                field="vignette.feather",
                default=DEFAULT_FEATHER,
            ),
        }

        layout = self._begin(root, "grain", "GRAIN")
        self.grain = {
            "amount": self._slider(
                layout, "Amount", *PERCENT, step=1, decimals=0, field="grain.amount"
            ),
            "size": self._slider(
                layout,
                "Size",
                *PERCENT,
                step=1,
                decimals=0,
                field="grain.size",
                default=DEFAULT_GRAIN_SIZE,
            ),
        }

        layout = self._begin(root, "profile", "PROFILE")
        self.profile_choice = QComboBox()
        self.profile_choice.setToolTip(
            "How the camera's colours become the photo's: Lumina's look, LibRaw's neutral "
            "colours, or a camera profile (DCP)"
        )
        self.profile_choice.activated.connect(self._on_profile_chosen)
        layout.addWidget(self.profile_choice)
        row = QHBoxLayout()
        self.profile_add = QPushButton("Add…")
        self.profile_add.setToolTip("Use a camera profile (.dcp) from a file")
        self.profile_add.clicked.connect(self._add_profile)
        self.profile_fit = QPushButton("From Camera JPEGs")
        self.profile_fit.setToolTip(
            "Make a profile of the camera's own look from its RAW files in the library and "
            "the JPEGs inside them"
        )
        self.profile_fit.clicked.connect(lambda: self.session.fit_camera_look())
        row.addWidget(self.profile_add)
        row.addWidget(self.profile_fit, 1)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.checker_button = QPushButton("Colour Checker…")
        self.checker_button.setCheckable(True)
        self.checker_button.setToolTip(
            "Make a profile for this light from this photo of a ColorChecker: click the "
            "middle of its four corner patches"
        )
        self.checker_button.toggled.connect(self._on_checker_toggled)
        self.checker_make = QPushButton("Make Profile")
        self.checker_make.setEnabled(False)
        self.checker_make.setVisible(False)
        self.checker_make.clicked.connect(self._make_checker_profile)
        row.addWidget(self.checker_button, 1)
        row.addWidget(self.checker_make)
        layout.addLayout(row)
        self.checker_linear = QCheckBox("Linear tone (for reproduction)")
        self.checker_linear.setToolTip(
            "The profile keeps the tones as the camera recorded them, without Lumina's curve"
        )
        self.checker_linear.setVisible(False)
        layout.addWidget(self.checker_linear)
        self.profile_note = QLabel()
        self.profile_note.setWordWrap(True)
        self.profile_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.profile_note)
        self._profile_message = ""

        layout = self._begin(root, "masks", "LOCAL ADJUSTMENTS")
        self.masks_panel = MasksPanel(self.session)
        self.masks_panel.selection_changed.connect(lambda _index: self._show_mask())
        self.masks_panel.overlay_changed.connect(lambda _on: self._show_mask())
        layout.addWidget(self.masks_panel)

        layout = self._begin(root, "lens", "LENS")
        self.lens_on = QCheckBox("Correct for the lens")
        self.lens_on.clicked.connect(self._on_lens_toggled)
        layout.addWidget(self.lens_on)
        row = QHBoxLayout()
        self.lens_name = QLabel()
        self.lens_name.setWordWrap(True)
        self.lens_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lens_choose = QPushButton("Choose…")
        self.lens_choose.setToolTip("Correct as another lens that fits this camera")
        self.lens_choose.clicked.connect(self._choose_lens)
        row.addWidget(self.lens_name, 1)
        row.addWidget(self.lens_choose)
        layout.addLayout(row)
        self.lens = {
            name: self._slider(
                layout,
                title,
                *LENS,
                step=1,
                decimals=0,
                unit="%",
                field=f"lens.{name}",
                default=100.0,
            )
            for name, title in (
                ("distortion", "Distortion"),
                ("vignetting", "Vignetting"),
                ("aberration", "Colour fringes"),
            )
        }

        layout = self._begin(root, "crop", "CROP & ROTATE")
        row = QHBoxLayout()
        self.crop_button = QPushButton("Crop")
        self.crop_button.setCheckable(True)
        self.crop_button.setToolTip("Set the crop on the photo (C); Enter accepts, Escape cancels")
        self.crop_button.toggled.connect(self.set_cropping)
        self.reset_crop = QPushButton("Reset Crop")
        self.reset_crop.setToolTip("No crop")
        self.reset_crop.clicked.connect(
            lambda: self.session.commit(self.session.params.with_changes(crop=Crop()))
        )
        row.addWidget(self.crop_button)
        row.addWidget(self.reset_crop)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.aspect = QComboBox()
        for text, key in _ASPECTS:
            self.aspect.addItem(text, key)
        self.aspect.setToolTip("Hold the crop to an aspect ratio")
        self.aspect.activated.connect(self._on_aspect_chosen)
        self.swap_ratio = QPushButton("Swap")
        self.swap_ratio.setToolTip("Turn the frame between landscape and portrait")
        self.swap_ratio.clicked.connect(self._swap_ratio)
        row.addWidget(self.aspect, 1)
        row.addWidget(self.swap_ratio)
        layout.addLayout(row)
        self.lock_ratio = QCheckBox("Lock aspect ratio")
        self.lock_ratio.setToolTip("Keep the crop's shape as you drag it")
        self.lock_ratio.clicked.connect(self._on_lock)
        layout.addWidget(self.lock_ratio)
        self.straighten = self._slider(
            layout,
            "Straighten",
            *STRAIGHTEN,
            step=0.1,
            decimals=1,
            unit="°",
            field="straighten",
        )
        # The grid is there while the slider moves, and goes when it is let go
        self.straighten.moved.connect(lambda _v: self.image.set_grid(True))
        self.straighten.committed.connect(lambda _v: self.image.set_grid(False))
        self.perspective = {
            name: self._slider(
                layout,
                title,
                *PERSPECTIVE,
                step=1.0,
                decimals=0,
                field=f"perspective.{name}",
            )
            for name, title in (
                ("vertical", "Vertical perspective"),
                ("horizontal", "Horizontal perspective"),
            )
        }
        # The grid helps to see what is made straight, as with the straightening
        for slider in self.perspective.values():
            slider.moved.connect(lambda _v: self.image.set_grid(True))
            slider.committed.connect(lambda _v: self.image.set_grid(False))
        row = QHBoxLayout()
        self.rotate_left = QPushButton("Rotate Left")
        self.rotate_left.clicked.connect(lambda: self._turn(-1))
        self.rotate_right = QPushButton("Rotate Right")
        self.rotate_right.clicked.connect(lambda: self._turn(1))
        row.addWidget(self.rotate_left)
        row.addWidget(self.rotate_right)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.flip_horizontal = QPushButton("Flip Horizontal")
        self.flip_horizontal.clicked.connect(lambda: self._flip(True))
        self.flip_vertical = QPushButton("Flip Vertical")
        self.flip_vertical.clicked.connect(lambda: self._flip(False))
        row.addWidget(self.flip_horizontal)
        row.addWidget(self.flip_vertical)
        layout.addLayout(row)

        layout = self._begin(root, "presets", "PRESETS")
        # The styles on the photo (#163): the built-in ones, then the user's own (#170)
        self.style_grid = _StyleGrid()
        self._fill_style_grid()
        self.style_grid.hovered.connect(self.session.hover_style)
        self.style_grid.chosen.connect(self.session.apply_style)
        self.style_grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.style_grid.customContextMenuRequested.connect(self._style_menu)
        style.follow_density(self.style_grid, self.style_grid.fit)
        layout.addWidget(self.style_grid)
        # The user's style files that can't be read, named in the tooltip
        self.style_errors = QLabel()
        self.style_errors.setWordWrap(True)
        self.style_errors.hide()
        layout.addWidget(self.style_errors)
        row = QHBoxLayout()
        self.import_style_button = QPushButton("Import Style…")
        self.import_style_button.setToolTip("Add style files to your styles")
        self.import_style_button.clicked.connect(self.import_styles)
        self.save_style_button = QPushButton("Save as Style…")
        self.save_style_button.setToolTip("Keep the look of this edit as a style of your own")
        self.save_style_button.clicked.connect(self.save_style)
        row.addWidget(self.import_style_button)
        row.addWidget(self.save_style_button)
        layout.addLayout(row)
        # How much of the style last applied, while no other change has been made
        self.style_amount = ValueSlider("Amount", 0, 100, 100, step=1, decimals=0, unit=" %")
        self.style_amount.moved.connect(
            lambda value: self.session.preview_style_amount(value / 100)
        )
        self.style_amount.committed.connect(
            lambda value: self.session.set_style_amount(value / 100)
        )
        layout.addWidget(self.style_amount)
        # The user's presets
        self.presets = QComboBox()
        self.presets.activated.connect(self._on_preset_chosen)
        layout.addWidget(self.presets)
        # Wraps onto more rows rather than overflow the fixed panel width (#188)
        row = FlowLayout()
        self.import_preset_button = QPushButton("Import Preset…")
        self.import_preset_button.clicked.connect(self.import_presets)
        self.export_preset_button = QPushButton("Export Preset…")
        self.export_preset_button.clicked.connect(self.export_preset)
        self.export_all_presets_button = QPushButton("Export All…")
        self.export_all_presets_button.clicked.connect(self.export_all_presets)
        save = QPushButton("Save Preset…")
        save.clicked.connect(self.save_preset)
        self.delete_preset_button = QPushButton("Delete")
        self.delete_preset_button.clicked.connect(self.delete_preset)
        row.addWidget(self.import_preset_button)
        row.addWidget(self.export_preset_button)
        row.addWidget(self.export_all_presets_button)
        row.addWidget(save)
        row.addWidget(self.delete_preset_button)
        layout.addLayout(row)
        layout = self._begin(root, "history", "HISTORY")
        # The newest step at the top; a click goes back (or forward) to it
        self.history_list = QListWidget()
        self.history_list.setToolTip("Click a step to go back to it; Redo brings back the rest")
        self.history_list.itemClicked.connect(
            lambda item: self.session.go_to(item.data(Qt.ItemDataRole.UserRole))
        )
        layout.addWidget(self.history_list)
        layout = self._begin(root, "snapshots", "SNAPSHOTS")
        self.snapshot_list = QListWidget()
        self.snapshot_list.setToolTip("Double-click a snapshot to go back to it")
        self.snapshot_list.itemActivated.connect(lambda _item: self.apply_snapshot())
        self.snapshot_list.currentItemChanged.connect(lambda *_: self._enable_snapshots())
        layout.addWidget(self.snapshot_list)
        row = QHBoxLayout()
        self.new_snapshot_button = QPushButton("New…")
        self.new_snapshot_button.setToolTip("Keep the edit as it is now, by a name")
        self.new_snapshot_button.clicked.connect(self.new_snapshot)
        self.apply_snapshot_button = QPushButton("Apply")
        self.apply_snapshot_button.setToolTip("Put the edit back as the snapshot has it")
        self.apply_snapshot_button.clicked.connect(self.apply_snapshot)
        self.delete_snapshot_button = QPushButton("Delete")
        self.delete_snapshot_button.clicked.connect(self.delete_snapshot)
        for button in (
            self.new_snapshot_button,
            self.apply_snapshot_button,
            self.delete_snapshot_button,
        ):
            row.addWidget(button)
        layout.addLayout(row)

        def rows():
            for widget in (self.history_list, self.snapshot_list):
                widget.setFixedHeight(
                    widget.fontMetrics().height() * _LIST_ROWS + style.gap(4) * _LIST_ROWS
                )

        style.follow_density(panel, rows)
        layout = self._begin(root, "settings", "SETTINGS")
        row = QHBoxLayout()
        self.copy_settings_button = QPushButton("Copy…")
        self.copy_settings_button.setToolTip("Copy parts of this edit, to paste on other photos")
        self.paste_settings_button = QPushButton("Paste")
        self.paste_settings_button.setToolTip("Put the copied parts of an edit over this one")
        row.addWidget(self.copy_settings_button)
        row.addWidget(self.paste_settings_button)
        layout.addLayout(row)
        root.addStretch(1)
        self.arrange()
        # A wheel over a control scrolls the panel unless the control was clicked first
        for combo in panel.findChildren(QComboBox):
            wheel_when_focused(combo)
        # The controls and, at the side away from the photo, somewhere to scroll from
        card = QFrame()
        card.setObjectName("card")
        row = QHBoxLayout(card)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(panel, 1)
        self.scroll_strip = ScrollStrip()
        row.addWidget(self.scroll_strip)
        scroll.setWidget(card)
        self.panel_scroll = scroll
        return scroll

    def _begin(self, root, name, title):
        """A section of the panel, added to `root`; returns the layout for its controls."""
        fields = SECTION_FIELDS.get(name)
        section = _Section(title, resettable=bool(fields) and name not in _NOT_RESET)
        section.toggled.connect(self._save_collapsed)
        if fields:
            section.reset_requested.connect(lambda: self.session.reset_fields(fields))
        self._sections[name] = section
        root.addWidget(section)
        return section.body

    def _save_collapsed(self, _collapsed):
        settings.set_collapsed_sections(
            [name for name, section in self._sections.items() if section.collapsed]
        )

    def arrange(self):
        """Put the sections in the order the user chose, hide those they hid and fold
        those they folded. Hidden sections keep their values: they stay in the edit."""
        order = settings.develop_order(SECTION_NAMES)
        hidden = settings.hidden_sections()
        collapsed = settings.collapsed_sections()
        root = self._panel.layout()
        for name in order:
            root.removeWidget(self._sections[name])
        for index, name in enumerate(order):
            section = self._sections[name]
            # After the histogram and the Show Original button
            root.insertWidget(2 + index, section)
            section.setVisible(name not in hidden)
            # Not a change of the user's: it is already what is stored
            section.blockSignals(True)
            section.set_collapsed(name in collapsed)
            section.blockSignals(False)
        self._want_previews()

    def _segments(self, layout, choices, slot, colours=None):
        """A row of buttons, one chosen at a time: (name, label) each, marked with
        `colours[name]` if given. The chosen name is `_chosen(group)`; `slot` is called
        when the choice is clicked."""
        row = QHBoxLayout()
        row.setSpacing(style.px(4))
        group = QButtonGroup(self)
        for name, label in choices:
            button = _Segment((colours or {}).get(name))
            button.setObjectName("segment")
            button.setText(label)
            button.setToolTip(name.capitalize())
            button.setCheckable(True)
            button.setProperty("choice", name)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            group.addButton(button)
            row.addWidget(button)
        group.buttons()[0].setChecked(True)
        group.buttonClicked.connect(lambda _button: slot())
        layout.addLayout(row)
        return group

    @staticmethod
    def _chosen(group):
        return group.checkedButton().property("choice")

    def _slider(
        self, layout, title, low, high, step=0.01, decimals=2, unit="", field=None, default=0.0
    ):
        slider = ValueSlider(title, low, high, default, step=step, decimals=decimals, unit=unit)
        slider.moved.connect(lambda value: self.session.preview(self._with(field, value)))
        slider.committed.connect(lambda value: self.session.commit(self._with(field, value)))
        layout.addWidget(slider)
        return slider

    def _with(self, field, value):
        params = self.session.params
        if field in ("black", "white", "shadow_desaturation"):
            matte = params.matte
            values = {
                "black": matte.black,
                "white": matte.white,
                "shadow_desaturation": matte.shadow_desaturation,
            }
            values[field] = value
            return params.with_changes(matte=Matte(**values))
        if field in BASIC_FIELDS:
            return params.with_changes(basic=replace(params.basic, **{field: value}))
        if field.startswith("sharpening."):
            return params.with_changes(sharpening=replace(params.sharpening, **{field[11:]: value}))
        if field.startswith("noise."):
            return params.with_changes(noise=replace(params.noise, **{field[6:]: value}))
        if field in PRESENCE_FIELDS:
            return params.with_changes(presence=replace(params.presence, **{field: value}))
        if field in COLOUR_FIELDS:
            return params.with_changes(colour=replace(params.colour, **{field: value}))
        if field.startswith("vignette."):
            return params.with_changes(vignette=replace(params.vignette, **{field[9:]: value}))
        if field.startswith("grain."):
            return params.with_changes(grain=replace(params.grain, **{field[6:]: value}))
        if field.startswith("perspective."):
            return params.with_changes(
                perspective=replace(params.perspective, **{field[12:]: value})
            )
        if field.startswith("lens."):
            return params.with_changes(lens=replace(params.lens, **{field[5:]: value}))
        if field.startswith("mix."):
            return params.with_changes(monochrome=replace(params.monochrome, **{field[4:]: value}))
        if field.startswith("hsl."):
            band = self._chosen(self.band_group)
            changed = replace(getattr(params.hsl, band), **{field[4:]: value})
            return params.with_changes(hsl=replace(params.hsl, **{band: changed}))
        if field in ("grading.blending", "grading.balance"):
            return params.with_changes(grading=replace(params.grading, **{field[8:]: value}))
        if field.startswith("grading."):
            name = self._chosen(self.range_group)
            changed = replace(getattr(params.grading, name), **{field[8:]: value})
            return params.with_changes(grading=replace(params.grading, **{name: changed}))
        return params.with_changes(**{field: value})

    # Showing the edit

    def _show_params(self, params):
        self.exposure.set_value(params.exposure)
        for name, slider in self.basic.items():
            slider.set_value(getattr(params.basic, name))
        for name, slider in self.presence.items():
            slider.set_value(getattr(params.presence, name))
        for name, slider in self.sharpening.items():
            slider.set_value(getattr(params.sharpening, name))
        for name, slider in self.noise.items():
            slider.set_value(getattr(params.noise, name))
        self.temperature.set_value(params.temperature)
        self.tint.set_value(params.tint)
        for name, slider in self.colour.items():
            slider.set_value(getattr(params.colour, name))
        self._show_mixers(params)
        self._show_monochrome(params)
        self.matte_black.set_value(params.matte.black)
        self.matte_white.set_value(params.matte.white)
        self.matte_desaturation.set_value(params.matte.shadow_desaturation)
        for name, slider in self.vignette.items():
            slider.set_value(getattr(params.vignette, name))
        for name, slider in self.grain.items():
            slider.set_value(getattr(params.grain, name))
        self._show_lens(params)
        self._show_profile(params)
        self.straighten.set_value(params.straighten)
        for name, slider in self.perspective.items():
            slider.set_value(getattr(params.perspective, name))
        self._show_curve()
        self.masks_panel.show_params(params)
        self._show_mask()
        self.image.set_crop(params.crop)
        self._show_changed(params)
        self._sync_constraint()

    def _show_mask(self):
        """The chosen mask's handles on the photo (not while the crop is being set: the
        masks are in the cropped photo)."""
        panel = self.masks_panel
        mask = None if self.image.cropping else panel.mask()
        self.image.set_mask(mask, panel.overlay)

    def _show_profile(self, params=None):
        """The profile section: which profile, and whether there can be one."""
        session = self.session
        raw = session.is_raw()
        busy = session.is_making_profile()
        for widget in (self.profile_choice, self.profile_add, self.checker_button):
            widget.setEnabled(raw and not busy)
        self.profile_fit.setEnabled(raw and not busy)
        name = session.profile_name()
        index = self.profile_choice.findText(name)
        if index < 0 and raw:
            self.profile_choice.addItem(name, "current")
            index = self.profile_choice.count() - 1
        self.profile_choice.setCurrentIndex(index)
        if not raw:
            note = "Only RAW files have a camera profile."
        elif busy:
            note = "Making the profile…"
        elif self.checker_button.isChecked():
            note = _CHECKER_HELP[min(len(self.image.points), 4)]
        else:
            note = self._profile_message
        self.profile_note.setText(note)
        # No gap under the buttons when there is nothing to say
        self.profile_note.setVisible(bool(note))

    def _fill_profiles(self, choices):
        self.profile_choice.blockSignals(True)
        self.profile_choice.clear()
        for name, key in choices:
            self.profile_choice.addItem(name, key)
        self.profile_choice.blockSignals(False)
        self._show_profile()

    def _on_profile_chosen(self, index):
        key = self.profile_choice.itemData(index)
        if key not in (None, "current"):
            self._profile_message = ""
            self.session.choose_profile(key, self.profile_choice.itemText(index))

    def _add_profile(self):
        path, _filter = QFileDialog.getOpenFileName(
            self, "Use a Camera Profile", "", "Camera profiles (*.dcp *.DCP)"
        )
        if path:
            self.session.choose_profile(path)

    def _white_balance_as_shot(self):
        self.session.commit(self.session.params.with_changes(temperature=0.0, tint=0.0))

    def _on_pick_white_balance(self, on):
        if on:
            self.checker_button.setChecked(False)
            self.set_cropping(False)
            self.image.start_picking(1)
        else:
            self.image.stop_picking()

    def _on_checker_toggled(self, on):
        self.checker_make.setVisible(on)
        self.checker_linear.setVisible(on)
        self.checker_make.setEnabled(False)
        if on:
            self.pick_white_balance.setChecked(False)
            self.set_cropping(False)
            self.image.start_picking(4)
        else:
            self.image.stop_picking()
        self._show_profile()

    def _on_picked(self, count):
        if self.pick_white_balance.isChecked():
            point = self.image.points[0]
            self.pick_white_balance.setChecked(False)
            self.session.pick_white_balance(point)
            return
        self.checker_make.setEnabled(count == 4)
        self._show_profile()

    def _make_checker_profile(self):
        points = list(self.image.points)
        self.checker_button.setChecked(False)
        self.session.make_checker_profile(points, self.checker_linear.isChecked())

    def _on_profile_made(self, message):
        self._profile_message = message
        self.session.request_profiles()

    def is_picking(self):
        return self.checker_button.isChecked() or self.pick_white_balance.isChecked()

    def cancel_picking(self):
        self.checker_button.setChecked(False)
        self.pick_white_balance.setChecked(False)

    def _show_lens(self, params=None):
        """The lens section: on or off, which lens, and the amounts."""
        params = params if isinstance(params, Params) else self.session.params
        session = self.session
        usable = params.lens.profile is not None or session.detected_lens() is not None
        self.lens_on.setEnabled(usable)
        self.lens_on.setChecked(params.lens.enabled and params.lens.profile is not None)
        for name, slider in self.lens.items():
            slider.set_value(getattr(params.lens, name))
            slider.setEnabled(params.lens.enabled and params.lens.profile is not None)
        name = session.lens_name()
        state = session.lens_state()
        if name is not None:
            self.lens_name.setText(name)
        else:
            self.lens_name.setText(
                {
                    "waiting": "Looking for the lens…",
                    "unknown": "No profile for this lens",
                    "no data": "No lens database found: install lensfun",
                }.get(state, "")
            )
        self.lens_name.setToolTip(name or "")
        self.lens_choose.setEnabled(state != "no data" and state != "waiting")

    def _on_lens_toggled(self, on):
        params = self.session.params
        profile = params.lens.profile or self.session.detected_lens()
        self.session.commit(
            params.with_changes(lens=replace(params.lens, enabled=on, profile=profile))
        )

    def _choose_lens(self):
        self.session.lenses_ready.connect(self._pick_lens)
        self.session.request_lenses()

    def _pick_lens(self, names):
        self.session.lenses_ready.disconnect(self._pick_lens)
        if not names:
            QMessageBox.information(
                self, "Choose Lens", "No lens in the database is known to fit this camera."
            )
            return
        dialog = LensDialog(names, self.session.lens_name(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.chosen():
            self.session.choose_lens(dialog.chosen())

    def set_monochrome(self, on):
        """Black and white on or off, as one undoable change."""
        params = self.session.params
        self.session.commit(
            params.with_changes(monochrome=replace(params.monochrome, enabled=bool(on)))
        )

    def _show_monochrome(self, params):
        """The black and white section, and the colour controls it stands in for: off
        while it is on, as there is no colour for them to act on."""
        on = params.monochrome.enabled
        self.monochrome_on.setChecked(on)
        for name, slider in self.mix.items():
            slider.set_value(getattr(params.monochrome, name))
        why = "Off in black and white" if on else ""
        for slider in (*self.colour.values(), *self.hsl.values()):
            slider.setEnabled(not on)
            slider.setToolTip(why)
        for button in self.band_group.buttons():
            button.setEnabled(not on)
            button.setToolTip(why or button.property("choice").capitalize())

    def _show_mixers(self, params=None):
        """The sliders of the band and the range chosen, and blending and balance."""
        params = params if isinstance(params, Params) else self.session.params
        band = getattr(params.hsl, self._chosen(self.band_group))
        for name, slider in self.hsl.items():
            slider.set_value(getattr(band, name))
        wheel = getattr(params.grading, self._chosen(self.range_group))
        for name, slider in self.wheel.items():
            slider.set_value(getattr(wheel, name))
        self.blending.set_value(params.grading.blending)
        self.balance.set_value(params.grading.balance)

    def _show_changed(self, params):
        # Each section's heading marked while it differs from where a new edit starts
        baseline = self.session.baseline()
        for name, fields in SECTION_FIELDS.items():
            changed = any(getattr(params, f) != getattr(baseline, f) for f in fields)
            self._sections[name].set_changed(changed)

    def _channel(self):
        checked = self.channel_group.checkedButton()
        return checked.property("channel") if checked is not None else "rgb"

    def _show_curve(self):
        channel = self._channel()
        if self.curve._dragging is None:
            self.curve.set_curve(channel, getattr(self.session.params.curves, channel))
        else:
            self.curve.channel = channel

    def _curve_changed(self, points, commit):
        current = self.session.params.curves
        values = {name: getattr(current, name) for name, _ in _CHANNELS}
        values[self._channel()] = points
        params = self.session.params.with_changes(curves=Curves(**values))
        if commit:
            self.session.commit(params)
        else:
            self.session.preview(params)

    def _on_image(self, image, histogram, kind):
        self.image.set_image(image, self.session.full_size())
        self.curve.set_histogram(histogram)
        if histogram is None:
            self.histogram.set_counts()
        else:
            self.histogram.set_counts(*histogram[:3])
        if kind == develop.SCREEN:
            # Zoomed, the screen-sized image is scaled up: the photo's own pixels follow
            self._request_region()

    def _schedule_region(self):
        if self.image.region_wanted() is None or self.image.cropping:
            self._region_timer.stop()
            self.image.set_detail(None, None, None)
        else:
            self._region_timer.start()

    def _request_region(self):
        wanted = self.image.region_wanted()
        if wanted is not None and not self.image.cropping:
            self.session.request_region(*wanted)

    def _on_failed(self, message):
        self.image.set_message(message)

    def show_loading(self, name):
        self.image.set_message(f"Opening {name}…")
        self.crop_button.setChecked(False)
        self.before_button.setChecked(False)
        self._held = False

    # Geometry

    def _turn(self, quarters):
        # The crop, the mirroring and the straightening go with the photo
        self.session.commit(self.session.params.turned(quarters))

    def _flip(self, horizontal):
        self.session.commit(self.session.params.flipped(horizontal))

    # The crop's aspect ratio

    def _current_ratio(self):
        """The frame's width over its height in pixels that the crop is held to, or
        None while it is free."""
        base, aspect = self._ratio_base, self.session.photo_aspect()
        if base is None or aspect is None:
            return None
        if base == "original":
            base = max(aspect, 1 / aspect)
        portrait = (aspect < 1) != self._flipped
        return 1 / base if portrait else base

    def _sync_constraint(self):
        ratio = self._current_ratio()
        self.image.set_constraint(ratio, self.session.photo_aspect())
        self.swap_ratio.setEnabled(ratio is not None)
        self.lock_ratio.setChecked(self._ratio_base is not None)

    def _reshape(self):
        """The crop in the shape asked for, about the same size and place."""
        ratio, aspect = self._current_ratio(), self.session.photo_aspect()
        self._sync_constraint()
        if ratio is None:
            return
        params = self.session.params
        crop = reshaped(params.crop, ratio, aspect)
        if crop != params.crop:
            self.session.commit(params.with_changes(crop=crop))

    def _on_aspect_chosen(self, index):
        key = self.aspect.itemData(index)
        if key == "custom":
            dialog = RatioDialog(parent=self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self.aspect.setCurrentIndex(self._aspect_index)
                return
            width, height = dialog.ratio()
            self._ratio_base = max(width, height) / min(width, height)
            self._flipped = (height > width) != ((self.session.photo_aspect() or 1.0) < 1)
        else:
            self._ratio_base, self._flipped = key, False
        self._aspect_index = index
        if key is not None:
            # The crop is for setting over the whole photo
            self.set_cropping(True)
        self._reshape()

    def _swap_ratio(self):
        if self._ratio_base is not None:
            self._flipped = not self._flipped
            self._reshape()

    def _on_lock(self, locked):
        aspect = self.session.photo_aspect()
        if locked and aspect is not None:
            if self._ratio_base is None:
                # Keep the shape the frame has now
                crop = self.session.params.crop
                shape = (crop.right - crop.left) * aspect / (crop.bottom - crop.top)
                self._ratio_base = max(shape, 1 / shape)
                self._flipped = (shape < 1) != (aspect < 1)
        else:
            self._ratio_base = None
            self._aspect_index = 0
            self.aspect.setCurrentIndex(0)
        self._sync_constraint()

    # Showing the original

    def toggle_clipping(self):
        """Paint where the photo is clipped over it, or stop."""
        self.session.set_clipping(not self.session.is_clipping())

    def _show_clipping(self, on):
        self.histogram.set_warning(on)
        self.clipping_action.setChecked(on)

    def _update_before(self):
        self.session.set_before(self.before_button.isChecked() or self._held)

    def event(self, event):
        # Tab hides the panel (the window's action), but where a value is typed it is done
        # with that and goes on to the next control, as in any form
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.key() == Qt.Key.Key_Tab
            and isinstance(self.focusWidget(), QLineEdit | QAbstractSpinBox)
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Backslash and not event.isAutoRepeat():
            self._held = True
            self._update_before()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Backslash and not event.isAutoRepeat():
            self._held = False
            self._update_before()
            return
        super().keyReleaseEvent(event)

    def hideEvent(self, event):
        # A key let go while another page showed would never be heard of
        if self._held:
            self._held = False
            self._update_before()
        super().hideEvent(event)

    def is_cropping(self):
        return self.crop_button.isChecked()

    def toggle_cropping(self):
        """C: open the crop, or accept it."""
        self.set_cropping(not self.is_cropping())

    def accept_crop(self):
        """Enter: keep the crop as it is and close it."""
        self.set_cropping(False)

    def cancel_crop(self):
        """Escape: back to the crop and straightening it had when it was opened."""
        if not self.is_cropping():
            return
        before = self._crop_before
        current = self.session.params
        self.set_cropping(False)
        if (current.crop, current.straighten) != before:
            self.session.commit(current.with_changes(crop=before[0], straighten=before[1]))

    def set_cropping(self, on):
        if self.crop_button.isChecked() != on:
            self.crop_button.setChecked(on)
            return
        if on:
            self._crop_before = (self.session.params.crop, self.session.params.straighten)
        self.image.set_cropping(on, self.session.params.crop)
        self.session.set_crop_view(on)
        self.crop_button.setText("Done" if on else "Crop")
        self.accept_action.setEnabled(on)
        self._show_mask()

    # Presets

    def _refresh_presets(self):
        """The combo: the user's presets, by name. The built-in styles are in the grid."""
        names = self.session.presets()
        combo = self.presets
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Apply a preset…" if names else "No presets yet", None)
        for name in names:
            combo.addItem(name, name)
        combo.setCurrentIndex(0)
        combo.setEnabled(bool(names))
        combo.blockSignals(False)
        self.export_preset_button.setEnabled(bool(names))
        self.export_all_presets_button.setEnabled(bool(names))
        self.delete_preset_button.setEnabled(bool(names))

    def _show_style_link(self, link):
        """The amount slider: at the linked style's amount, or greyed out at 100 % while
        no style is linked."""
        slider = self.style_amount
        slider.setEnabled(link is not None)
        if link is None:
            slider.set_value(100)
            slider.setToolTip("Apply a style to set how much of it there is")
        else:
            name, amount = link
            slider.set_value(round(amount * 100))
            slider.setToolTip(f"How much of “{name}”, from the edit before it to all of it")

    def _want_previews(self):
        """The styles' previews are rendered while the Presets section shows them. As it
        opens, the user's styles folder is read again, for files added there by hand."""
        section = self._sections["presets"]
        hidden = "presets" in settings.hidden_sections()
        shown = not section.collapsed and not hidden
        if shown:
            self.session.reload_styles()
        self.session.set_previews_wanted(shown)

    def _fill_style_grid(self):
        """The grid: a cell per style, built-in first, then the user's own."""
        grid = self.style_grid
        grid.clear()
        for name, description, mine in self.session.styles():
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setData(_MINE_ROLE, mine)
            if mine:
                description = f"{description}\n\nYour style" if description else "Your style"
            item.setToolTip(description)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            grid.addItem(item)
        grid.fit()

    def _show_style_errors(self, errors):
        label = self.style_errors
        label.setVisible(bool(errors))
        if errors:
            count = len(errors)
            label.setText(f"{count} style file{'s' if count > 1 else ''} can't be read")
            label.setToolTip("\n".join(errors))

    def _style_menu(self, point):
        item = self.style_grid.itemAt(point)
        if item is None:
            return
        menu = self.style_menu(item)
        menu.exec(self.style_grid.viewport().mapToGlobal(point))
        menu.deleteLater()

    def style_menu(self, item):
        """A style's menu: Export for any, Remove for one of the user's own."""
        name = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        menu.addAction("Export…", lambda: self.export_style(name))
        if item.data(_MINE_ROLE):
            menu.addAction("Remove", lambda: self.remove_style(name))
        return menu

    def import_styles(self):
        paths, _filter = QFileDialog.getOpenFileNames(
            self, "Import Styles", "", "Lumina styles (*.lstyle *.json);;All files (*)"
        )
        if paths:
            self.session.import_styles(paths, ask_on_clash(self))

    def save_style(self):
        dialog = StyleDialog(self.session.user_style_names(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.session.save_style(dialog.name(), dialog.description(), ask_on_clash(self))

    def export_style(self, name):
        # The file dialog asks before a file there is replaced: then it may be
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export Style", f"{name}.lstyle", "Lumina styles (*.lstyle)"
        )
        if path:
            self.session.export_style(name, path, replace=os.path.exists(path))

    def remove_style(self, name):
        answer = QMessageBox.question(
            self, "Remove Style", f"Move the style “{name}” to the trash?"
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.session.remove_style(name)

    def _on_preset_chosen(self, index):
        name = self.presets.itemData(index)
        if name:
            self.session.apply_preset(name)
        self.presets.setCurrentIndex(0)

    # History and snapshots (#83)

    def _show_history(self):
        names, shown = self.session.history()
        self.history_list.clear()
        for index in reversed(range(len(names))):
            item = QListWidgetItem(names[index])
            item.setData(Qt.ItemDataRole.UserRole, index)
            if index > shown:
                # What Redo brings back: there, but not part of the edit now
                font = item.font()
                font.setItalic(True)
                item.setFont(font)
                item.setForeground(self.palette().color(QPalette.ColorRole.PlaceholderText))
            self.history_list.addItem(item)
            if index == shown:
                self.history_list.setCurrentItem(item)

    def _show_snapshots(self):
        chosen = self._chosen_snapshot()
        self.snapshot_list.clear()
        for snapshot in self.session.snapshots():
            item = QListWidgetItem(snapshot.name)
            item.setData(Qt.ItemDataRole.UserRole, snapshot)
            self.snapshot_list.addItem(item)
            if chosen is not None and snapshot.id == chosen.id:
                self.snapshot_list.setCurrentItem(item)
        self._enable_snapshots()

    def _chosen_snapshot(self):
        item = self.snapshot_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _enable_snapshots(self):
        chosen = self._chosen_snapshot() is not None
        self.apply_snapshot_button.setEnabled(chosen)
        self.delete_snapshot_button.setEnabled(chosen)

    def new_snapshot(self):
        default = f"Snapshot {self.snapshot_list.count() + 1}"
        name, ok = QInputDialog.getText(self, "New Snapshot", "Name:", text=default)
        if ok and name.strip():
            self.session.save_snapshot(name.strip())

    def apply_snapshot(self):
        chosen = self._chosen_snapshot()
        if chosen is not None:
            self.session.apply_snapshot(chosen)

    def delete_snapshot(self):
        chosen = self._chosen_snapshot()
        if chosen is None:
            return
        answer = QMessageBox.question(
            self, "Delete Snapshot", f"Delete the snapshot “{chosen.name}”?"
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.session.delete_snapshot(chosen)

    def import_presets(self):
        paths, _filter = QFileDialog.getOpenFileNames(
            self, "Import Presets", "", "Lumina presets (*.lpreset *.json);;All files (*)"
        )
        if paths:
            self.session.import_presets(paths, ask_on_clash(self, word="preset"))

    def export_preset(self):
        """Export the combo's current preset, or one chosen from a list."""
        name = self.presets.itemData(self.presets.currentIndex())
        if not name:
            names = self.session.presets()
            if not names:
                return
            name, ok = QInputDialog.getItem(
                self, "Export Preset", "Preset to export:", names, 0, False
            )
            if not ok or not name:
                return
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export Preset", f"{name}.lpreset", "Lumina presets (*.lpreset)"
        )
        if path:
            self.session.export_preset(name, path, replace=os.path.exists(path))

    def export_all_presets(self):
        folder = QFileDialog.getExistingDirectory(self, "Export Presets")
        if folder:
            self.session.export_presets(folder)

    def save_preset(self):
        dialog = PresetDialog(self.session.presets(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.session.save_preset(dialog.name(), dialog.sections())

    def delete_preset(self):
        names = self.session.presets()
        if not names:
            return
        name, ok = QInputDialog.getItem(self, "Delete Preset", "Preset to delete:", names, 0, False)
        if ok and name:
            answer = QMessageBox.question(self, "Delete Preset", f"Delete the preset “{name}”?")
            if answer == QMessageBox.StandardButton.Yes:
                self.session.delete_preset(name)
