"""The info panel (#78): everything the library knows of one photo, beside the grid and
the viewer. What it shows comes in as a PhotoInfo (`set_info`); the pixel size, read
from the file, comes after (`set_pixel_size`). Every value can be selected and copied."""

import datetime
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from lumina.core.dbtypes import HDR, PICKED, REJECTED
from lumina.integration import style
from lumina.ui import stars
from lumina.ui.window_common import exposure_parts

WIDTH = 280
# The pixel size while it is being read
READING = "Reading…"

_SELECTABLE = Qt.TextInteractionFlag.TextSelectableByMouse | (
    Qt.TextInteractionFlag.TextSelectableByKeyboard
)
_FLAGS = {PICKED: "Thumbs up", REJECTED: "Thumbs down"}

# (key, label) of each row, by heading
_ROWS = (
    (
        "FILE",
        (
            ("folder", "Folder"),
            ("file_size", "File size"),
            ("pixel_size", "Pixel size"),
            ("file_type", "Type"),
            ("volume", "Drive"),
        ),
    ),
    (
        "TAKEN",
        (
            ("taken", "Date"),
            ("camera", "Camera"),
            ("lens", "Lens"),
            ("exposure", "Exposure"),
            ("gps", "Location"),
        ),
    ),
    (
        "LIBRARY",
        (
            ("rating", "Rating"),
            ("flag", "Flag"),
            ("label", "Label"),
            ("keywords", "Keywords"),
            ("collections", "Collections"),
            ("edit", "Edit"),
            ("copies", "Virtual copies"),
            ("stack", "Stack"),
            ("derived", "Made by"),
            ("sharpness", "Sharpness"),
            ("added", "Added"),
        ),
    ),
)


def file_size_text(size):
    if size >= 1e9:
        return f"{size / 1e9:.1f} GB"
    if size >= 1e6:
        return f"{size / 1e6:.1f} MB"
    return f"{max(size, 0) / 1e3:.0f} kB"


def pixel_size_text(size):
    """ "6960 × 4640 (32.3 MP)"."""
    width, height = size
    return f"{width} × {height} ({width * height / 1e6:.1f} MP)"


def position_text(latitude, longitude):
    """ "60.16992° N, 24.93838° E"."""
    north = "N" if latitude >= 0 else "S"
    east = "E" if longitude >= 0 else "W"
    return f"{abs(latitude):.5f}° {north}, {abs(longitude):.5f}° {east}"


def taken_text(photo):
    """When the photo was taken, with the camera's time zone if known; the file's time,
    said so, for one without a capture time."""
    if photo.captured:
        text = photo.captured.replace("T", " ")[:19]
        return f"{text} {photo.captured_offset}" if photo.captured_offset else text
    if photo.file_time:
        return f"{photo.file_time.replace('T', ' ')[:19]} (the file's time)"
    return None


def camera_text(photo):
    """The camera's model, its maker first when the model does not name it ("Canon EOS
    90D" has it, "ILCE-7M3" does not)."""
    if not photo.model:
        return photo.make
    if photo.make and not photo.model.casefold().startswith(photo.make.split()[0].casefold()):
        return f"{photo.make} {photo.model}"
    return photo.model


def describe(info):
    """{row key: its text, or None to leave the row out} for a PhotoInfo, the pixel
    size aside."""
    photo = info.photo
    where = info.location or info.last_seen
    volume = info.volume_label
    if info.location is None:
        volume = f"{volume or 'A drive'}, not connected"
    stack = None
    if info.stack_size:
        stack = f"{info.stack_place} of {info.stack_size}"
        if info.stack_place == 1:
            stack += " (the top)"
    derived = None
    if info.derived is not None:
        kind, sources = info.derived
        what = "HDR merge" if kind == HDR else "Panorama"
        derived = f"{what} of {sources} photo" + ("" if sources == 1 else "s")
    sharpness = None
    if info.sharpness is not None:
        sharpness = f"{info.sharpness:.0f}"
        if info.stack_size:
            sharpness += " (compared within its stack)"
    elif info.sharpness_error:
        sharpness = f"Could not be scored: {info.sharpness_error}"
    added = None
    if photo.added_at:
        added = datetime.datetime.fromtimestamp(photo.added_at).strftime("%Y-%m-%d %H:%M")
    position = None
    if photo.latitude is not None and photo.longitude is not None:
        position = position_text(photo.latitude, photo.longitude)
    return {
        "folder": os.path.dirname(where) if where else None,
        "file_size": file_size_text(photo.size) if photo.size else None,
        "file_type": photo.file_type,
        "volume": volume,
        "taken": taken_text(photo),
        "camera": camera_text(photo),
        "lens": photo.lens,
        "exposure": "  ·  ".join(exposure_parts(photo)) or None,
        "gps": position,
        "rating": stars.text(photo.rating) or "None",
        "flag": _FLAGS.get(photo.flag, "None"),
        "label": photo.label.capitalize() or "None",
        "keywords": "\n".join(info.keywords) or None,
        "collections": "\n".join(info.collections) or None,
        "edit": "Edited" if info.edited else "Not edited",
        "copies": str(info.copies) if info.copies else None,
        "stack": stack,
        "derived": derived,
        "sharpness": sharpness,
        "added": added,
    }


def _value_label():
    label = QLabel()
    label.setWordWrap(True)
    label.setTextInteractionFlags(_SELECTABLE)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class InfoPanel(QFrame):
    # Show in File Manager was clicked: the file's path
    show_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("infoPanel")
        self.setFixedWidth(style.px(WIDTH))
        scroll = QScrollArea()
        scroll.setObjectName("infoScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        content = QWidget()
        column = QVBoxLayout(content)

        self.placeholder = QLabel("No photo chosen")
        self.placeholder.setObjectName("placeholder")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(self.placeholder)

        self.details = QWidget()
        details = QVBoxLayout(self.details)
        details.setContentsMargins(0, 0, 0, 0)
        self.name = _value_label()
        self.name.setObjectName("title")
        details.addWidget(self.name)
        # Why the file can't be shown or opened, when it can't
        self.warning = _value_label()
        self.warning.setObjectName("secondary")
        details.addWidget(self.warning)
        self.show_button = QPushButton("Show in File Manager")
        self.show_button.clicked.connect(self._on_show)
        details.addWidget(self.show_button)

        # {key: (its name's label, its value's label)}, and each heading with its keys;
        # one grid for them all, so the values line up under each other
        self.rows = {}
        self.headings = {}
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        number = 0
        for heading, rows in _ROWS:
            title = QLabel(heading)
            title.setObjectName("heading")
            self.headings[heading] = (title, [key for key, _text in rows])
            grid.addWidget(title, number, 0, 1, 2)
            number += 1
            for key, text in rows:
                name = QLabel(text)
                name.setObjectName("secondary")
                value = _value_label()
                grid.addWidget(name, number, 0, Qt.AlignmentFlag.AlignTop)
                grid.addWidget(value, number, 1, Qt.AlignmentFlag.AlignTop)
                self.rows[key] = (name, value)
                number += 1
        details.addLayout(grid)
        column.addWidget(self.details)
        column.addStretch(1)
        scroll.setWidget(content)

        def space():
            margin = style.gap(12)
            column.setContentsMargins(margin, margin, margin, margin)
            details.setSpacing(style.gap(6))
            grid.setHorizontalSpacing(style.gap(10))
            grid.setVerticalSpacing(style.gap(4))

        style.follow_density(content, space)
        self._path = None
        self.set_info(None)

    def set_info(self, info):
        """Show a PhotoInfo, or that no photo is chosen (None). The pixel size reads as
        being read until `set_pixel_size`."""
        self.placeholder.setVisible(info is None)
        self.details.setVisible(info is not None)
        if info is None:
            self._path = None
            return
        photo = info.photo
        self._path = info.location
        self.name.setText(os.path.basename(photo.path))
        if info.location is None:
            label = info.volume_label or "its drive"
            text = f"Not available: {label} is not connected."
            if info.last_seen:
                text += f" Last seen at {info.last_seen}"
        elif not photo.available:
            text = "Not available: the file is not in its folder any more."
        else:
            text = ""
        self.warning.setText(text)
        self.warning.setVisible(bool(text))
        self.show_button.setEnabled(info.location is not None and photo.available)
        for key, text in describe(info).items():
            self._set_row(key, text)
        self.set_pixel_size(READING if self.show_button.isEnabled() else None)

    def _set_headings(self):
        # A heading with nothing under it is left out
        for title, keys in self.headings.values():
            title.setVisible(any(not self.rows[key][0].isHidden() for key in keys))

    def set_pixel_size(self, size):
        """(width, height), READING, a message of why it could not be read, or None to
        leave the row out."""
        self._set_row("pixel_size", pixel_size_text(size) if isinstance(size, tuple) else size)

    def value(self, key):
        """The text of a row, or None when it is left out."""
        name, value = self.rows[key]
        return value.text() if not name.isHidden() else None

    def _set_row(self, key, text):
        name, value = self.rows[key]
        value.setText(text or "")
        name.setVisible(bool(text))
        value.setVisible(bool(text))
        self._set_headings()

    def _on_show(self):
        if self._path:
            self.show_requested.emit(self._path)
