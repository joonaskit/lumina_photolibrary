"""Choosing where and how to export the photo being edited, or the photos chosen."""

import os
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from lumina.core.edit.export_options import (
    BUILT_IN_PRESETS,
    DEFAULT_TEMPLATE,
    FORMATS,
    NAME_TOKENS,
    ExportOptions,
    is_built_in,
    suggested_name,
    template_error,
)
from lumina.integration import style
from lumina.ui import settings

_FORMAT_NAMES = (("jpeg", "JPEG"), ("png", "PNG"), ("tiff", "TIFF"))
_TOKEN_NAMES = {
    "{name}": "Original name",
    "{date}": "Date taken",
    "{time}": "Time taken",
    "{year}": "Year",
    "{month}": "Month",
    "{day}": "Day",
    "{camera}": "Camera",
    "{lens}": "Lens",
    "{seq}": "Number: 1, 2, 3",
    "{seq:3}": "Number: 001, 002, 003",
    "{rating}": "Rating",
}


class ExportDialog(QDialog):
    def __init__(self, source_path, parent=None, copy=0, count=1, photo=None):
        """The photo `source_path` (and its virtual copy `copy`), or with a `count` above
        one the photos chosen, of which it is the first and `photo` its record: named by a
        template, with a choice of replacing files."""
        super().__init__(parent)
        self.batch = count > 1
        self.setWindowTitle(f"Export {count} Photos" if self.batch else "Export Photo")
        self.source_path = source_path
        self.copy = copy
        self.photo = photo
        choices = settings.export_choices()
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(style.px(10))
        layout.addLayout(form)

        # What is written and how it is named, not where: the folder, one photo's name and
        # Replace are not in a preset
        preset = QWidget()
        preset_row = QHBoxLayout(preset)
        preset_row.setContentsMargins(0, 0, 0, 0)
        self.preset = QComboBox()
        self.save_preset_button = QPushButton("Save Preset…")
        self.save_preset_button.setAutoDefault(False)
        self.save_preset_button.clicked.connect(self.save_preset)
        self.delete_preset_button = QPushButton("Delete")
        self.delete_preset_button.setAutoDefault(False)
        self.delete_preset_button.clicked.connect(self.delete_preset)
        preset_row.addWidget(self.preset, 1)
        preset_row.addWidget(self.save_preset_button)
        preset_row.addWidget(self.delete_preset_button)
        form.addRow("Preset", preset)

        self.format = QComboBox()
        for key, name in _FORMAT_NAMES:
            self.format.addItem(name, key)
        self.format.setCurrentIndex(max(0, self.format.findData(choices.get("format", "jpeg"))))
        form.addRow("Format", self.format)

        self.bits = QComboBox()
        self.bits.addItem("8 bits", 8)
        self.bits.addItem("16 bits", 16)
        self.bits.setCurrentIndex(max(0, self.bits.findData(int(choices.get("bits", 8)))))
        form.addRow("Depth", self.bits)

        self.quality = QSpinBox()
        self.quality.setRange(50, 100)
        self.quality.setValue(int(choices.get("quality", 92)))
        form.addRow("Quality", self.quality)

        size = QWidget()
        size_row = QHBoxLayout(size)
        size_row.setContentsMargins(0, 0, 0, 0)
        self.size_mode = QComboBox()
        self.size_mode.addItem("Full size", False)
        self.size_mode.addItem("Long side", True)
        self.long_side = QSpinBox()
        self.long_side.setRange(256, 20000)
        self.long_side.setSingleStep(256)
        self.long_side.setSuffix(" px")
        self.long_side.setValue(int(choices.get("long_side", 2048)))
        self.size_mode.setCurrentIndex(1 if choices.get("resize") in (True, "true") else 0)
        size_row.addWidget(self.size_mode)
        size_row.addWidget(self.long_side)
        form.addRow("Size", size)

        # Watermark group
        self.watermark_group = QGroupBox("Watermark")
        self.watermark_group.setCheckable(True)
        self.watermark_group.setChecked(False)
        watermark_layout = QFormLayout(self.watermark_group)
        watermark_layout.setSpacing(style.px(10))

        # Text or Image radio buttons
        watermark_type = QWidget()
        watermark_type_layout = QHBoxLayout(watermark_type)
        watermark_type_layout.setContentsMargins(0, 0, 0, 0)
        self.watermark_text_radio = QRadioButton("Text")
        self.watermark_image_radio = QRadioButton("Image")
        self.watermark_text_radio.setChecked(True)
        watermark_type_layout.addWidget(self.watermark_text_radio)
        watermark_type_layout.addWidget(self.watermark_image_radio)
        watermark_layout.addRow("Type", watermark_type)

        # Text input
        self.watermark_text = QLineEdit()
        self.watermark_text.setPlaceholderText("Enter watermark text")
        watermark_layout.addRow("Text", self.watermark_text)

        # Image file chooser
        watermark_image_widget = QWidget()
        watermark_image_layout = QHBoxLayout(watermark_image_widget)
        watermark_image_layout.setContentsMargins(0, 0, 0, 0)
        self.watermark_image_path = QLineEdit()
        self.watermark_image_path.setPlaceholderText("Select a PNG image")
        self.watermark_image_browse = QPushButton("Browse…")
        self.watermark_image_browse.clicked.connect(self._choose_watermark_image)
        watermark_image_layout.addWidget(self.watermark_image_path, 1)
        watermark_image_layout.addWidget(self.watermark_image_browse)
        watermark_layout.addRow("Image", watermark_image_widget)

        # Corner selection
        self.watermark_corner = QComboBox()
        self.watermark_corner.addItem("Top Left", "top_left")
        self.watermark_corner.addItem("Top Right", "top_right")
        self.watermark_corner.addItem("Bottom Left", "bottom_left")
        self.watermark_corner.addItem("Bottom Right", "bottom_right")
        self.watermark_corner.addItem("Centre", "centre")
        self.watermark_corner.setCurrentIndex(3)  # Default to bottom right
        watermark_layout.addRow("Corner", self.watermark_corner)

        # Size slider
        self.watermark_size = QSlider(Qt.Orientation.Horizontal)
        self.watermark_size.setRange(1, 100)
        self.watermark_size.setValue(10)  # Default 10%
        self.watermark_size.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.watermark_size.setTickInterval(10)
        watermark_layout.addRow("Size (%)", self.watermark_size)

        # Opacity slider
        self.watermark_opacity = QSlider(Qt.Orientation.Horizontal)
        self.watermark_opacity.setRange(0, 100)
        self.watermark_opacity.setValue(50)  # Default 50%
        self.watermark_opacity.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.watermark_opacity.setTickInterval(10)
        watermark_layout.addRow("Opacity (%)", self.watermark_opacity)

        # Colour selection for text
        self.watermark_colour = QComboBox()
        self.watermark_colour.addItem("White", "white")
        self.watermark_colour.addItem("Black", "black")
        watermark_layout.addRow("Colour", self.watermark_colour)

        # Margin
        self.watermark_margin = QSpinBox()
        self.watermark_margin.setRange(0, 200)
        self.watermark_margin.setValue(20)
        self.watermark_margin.setSuffix(" px")
        watermark_layout.addRow("Margin", self.watermark_margin)

        form.addRow(self.watermark_group)

        # Connect signals
        self.watermark_text_radio.toggled.connect(self._on_watermark_type_changed)
        self.watermark_image_radio.toggled.connect(self._on_watermark_type_changed)
        self._on_watermark_type_changed()

        folder = QWidget()
        folder_row = QHBoxLayout(folder)
        folder_row.setContentsMargins(0, 0, 0, 0)
        self.folder = QLineEdit(choices.get("folder") or _default_folder())
        choose = QPushButton("Choose…")
        choose.clicked.connect(self._choose_folder)
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(choose)
        form.addRow("Folder", folder)

        self.name = QLineEdit()
        form.addRow("Name", self.name)
        # One photo is named by hand, many by a template
        names = QWidget()
        names_row = QHBoxLayout(names)
        names_row.setContentsMargins(0, 0, 0, 0)
        self.template = QLineEdit(choices.get("name_template", DEFAULT_TEMPLATE))
        self.tokens_menu = QMenu(self)
        for token in NAME_TOKENS:
            action = self.tokens_menu.addAction(f"{_TOKEN_NAMES[token]}\t{token}")
            action.setData(token)
            action.triggered.connect(lambda _on, token=token: self._insert_token(token))
        style.round_popup(self.tokens_menu)
        insert = QPushButton("Insert")
        insert.setAutoDefault(False)
        insert.setMenu(self.tokens_menu)
        names_row.addWidget(self.template, 1)
        names_row.addWidget(insert)
        form.addRow("Name", names)
        # The first photo's name, or what is wrong with the template
        self.example = QLabel()
        self.example.setTextFormat(Qt.TextFormat.PlainText)
        self.example.setWordWrap(True)
        form.addRow("", self.example)
        self.replace = QCheckBox("Replace files that are there")
        self.replace.setToolTip(
            "Without it, a file with the name of an export is kept, and named when done"
        )
        form.addRow("", self.replace)
        form.setRowVisible(self.name, not self.batch)
        form.setRowVisible(names, self.batch)
        form.setRowVisible(self.example, self.batch)
        form.setRowVisible(self.replace, self.batch)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok
        )
        self.export_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.export_button.setText("Export")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumWidth(style.px(460))

        self.format.currentIndexChanged.connect(self._on_format)
        self.size_mode.currentIndexChanged.connect(self._update_enabled)
        self.folder.textChanged.connect(lambda _t: self._suggest_name())
        self.template.textChanged.connect(lambda _t: self._show_example())
        self._on_format()

        self._filling = False
        self._fill_presets(choices.get("preset"))
        self.preset.currentIndexChanged.connect(self._on_preset)
        self.format.currentIndexChanged.connect(self._show_preset)
        self.bits.currentIndexChanged.connect(self._show_preset)
        self.quality.valueChanged.connect(self._show_preset)
        self.size_mode.currentIndexChanged.connect(self._show_preset)
        self.long_side.valueChanged.connect(self._show_preset)
        self.template.textChanged.connect(self._show_preset)

        # Load saved watermark choices
        self.watermark_group.setChecked(choices.get("watermark_enabled", False))
        if choices.get("watermark_type") == "image":
            self.watermark_image_radio.setChecked(True)
        else:
            self.watermark_text_radio.setChecked(True)
        self.watermark_text.setText(choices.get("watermark_text", ""))
        self.watermark_image_path.setText(choices.get("watermark_image", ""))
        corner = choices.get("watermark_corner", "bottom_right")
        index = self.watermark_corner.findData(corner)
        if index >= 0:
            self.watermark_corner.setCurrentIndex(index)
        self.watermark_size.setValue(choices.get("watermark_size", 10))
        self.watermark_opacity.setValue(choices.get("watermark_opacity", 50))
        self.watermark_margin.setValue(choices.get("watermark_margin", 20))
        colour = choices.get("watermark_colour", "white")
        index = self.watermark_colour.findData(colour)
        if index >= 0:
            self.watermark_colour.setCurrentIndex(index)

    def _fill_presets(self, name=None):
        """The presets there are, showing `name` if the controls are still as it says."""
        self._presets = BUILT_IN_PRESETS | settings.export_presets()
        blocked = self.preset.blockSignals(True)
        self.preset.clear()
        # Shown when the controls are as no preset says; there is nothing to choose in it
        self.preset.addItem("Custom", None)
        self.preset.model().item(0).setEnabled(False)
        for preset in self._presets:
            if self.preset.count() == len(BUILT_IN_PRESETS) + 1:
                self.preset.insertSeparator(self.preset.count())
            self.preset.addItem(preset, preset)
        self.preset.blockSignals(blocked)
        self._show_preset(name=name)

    def _show_preset(self, _value=None, name=None):
        """Show the preset the controls are as, or Custom: `name`, else the one shown, if
        more than one says the same."""
        if self._filling:
            return
        options = self.options()
        alike = [
            n for n, preset in self._presets.items() if self._as_here(preset).same_file(options)
        ]
        name = name or self.preset.currentData()
        if name not in alike:
            name = alike[0] if alike else None
        blocked = self.preset.blockSignals(True)
        self.preset.setCurrentIndex(self.preset.findData(name) if name else 0)
        self.preset.blockSignals(blocked)
        self.delete_preset_button.setEnabled(name is not None and not is_built_in(name))

    def _as_here(self, preset):
        """The preset as this dialog can show it: one photo has no template."""
        return preset if self.batch else replace(preset, name_template=DEFAULT_TEMPLATE)

    def _on_preset(self):
        """Set the controls as the preset chosen says."""
        name = self.preset.currentData()
        if name is None:
            return
        options = self._presets[name]
        self._filling = True
        self.format.setCurrentIndex(self.format.findData(options.format))
        # After the format, which says what depths there are
        self.bits.setCurrentIndex(self.bits.findData(options.bits))
        self.quality.setValue(options.quality)
        self.size_mode.setCurrentIndex(self.size_mode.findData(options.max_side is not None))
        if options.max_side is not None:
            self.long_side.setValue(options.max_side)
        if self.batch:
            self.template.setText(options.name_template)
        self._filling = False
        self._show_preset(name=name)

    def save_preset(self):
        shown = self.preset.currentData()
        text = shown if shown and not is_built_in(shown) else ""
        name, ok = QInputDialog.getText(self, "Save Preset", "Name:", text=text)
        name = name.strip()
        if not ok or not name:
            return
        if is_built_in(name):
            QMessageBox.warning(
                self,
                "Save Preset",
                f"“{name}” comes with Lumina and can't be changed. Choose another name.",
            )
            return
        there = next((n for n in self._presets if n.casefold() == name.casefold()), None)
        if there is not None:
            answer = QMessageBox.question(self, "Save Preset", f"Replace the preset “{there}”?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        options = self.options()
        if there is not None and not self.batch:
            # Not shown for one photo, so not changed by it either
            options = replace(options, name_template=self._presets[there].name_template)
        settings.save_export_preset(name, options)
        self._fill_presets(name)

    def delete_preset(self):
        name = self.preset.currentData()
        if name is None or is_built_in(name):
            return
        answer = QMessageBox.question(self, "Delete Preset", f"Delete the preset “{name}”?")
        if answer == QMessageBox.StandardButton.Yes:
            settings.delete_export_preset(name)
            self._fill_presets()

    def _on_format(self):
        allowed = FORMATS[self.format.currentData()]
        for index in range(self.bits.count()):
            item = self.bits.model().item(index)
            item.setEnabled(self.bits.itemData(index) in allowed)
        if self.bits.currentData() not in allowed:
            self.bits.setCurrentIndex(self.bits.findData(allowed[0]))
        self._update_enabled()
        self._suggest_name()

    def _update_enabled(self):
        self.bits.setEnabled(len(FORMATS[self.format.currentData()]) > 1)
        self.quality.setEnabled(self.format.currentData() == "jpeg")
        self.long_side.setEnabled(bool(self.size_mode.currentData()))

    def _insert_token(self, token):
        self.template.insert(token)
        self.template.setFocus()

    def _show_example(self):
        error = template_error(self.template.text())
        if error:
            self.example.setText(error)
        else:
            name = suggested_name(self.source_path, self.options(), self.copy, self.photo)
            self.example.setText(f"Example: {name}")
        self.example.setStyleSheet(f"color: {style.color('danger').name()};" if error else "")
        self.export_button.setEnabled(not error)
        self.save_preset_button.setEnabled(not error)

    def _suggest_name(self):
        if self.batch:
            self._show_example()
            return
        name = suggested_name(self.source_path, self.options(), self.copy)
        # Never the original's own name in its own folder: export does not write there
        if os.path.realpath(os.path.join(self.folder.text(), name)) == os.path.realpath(
            self.source_path
        ):
            stem, extension = os.path.splitext(name)
            name = f"{stem}-edit{extension}"
        self.name.setText(name)

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Export to Folder", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def _choose_watermark_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Watermark Image", "", "PNG Images (*.png)"
        )
        if path:
            self.watermark_image_path.setText(path)

    def _on_watermark_type_changed(self):
        is_text = self.watermark_text_radio.isChecked()
        self.watermark_text.setEnabled(is_text)
        self.watermark_image_path.setEnabled(not is_text)
        self.watermark_image_browse.setEnabled(not is_text)
        self.watermark_colour.setEnabled(is_text)

    def options(self):
        watermark_enabled = self.watermark_group.isChecked()
        return ExportOptions(
            format=self.format.currentData(),
            bits=self.bits.currentData(),
            quality=self.quality.value(),
            max_side=self.long_side.value() if self.size_mode.currentData() else None,
            name_template=self.template.text() if self.batch else DEFAULT_TEMPLATE,
            watermark_text=(
                self.watermark_text.text()
                if watermark_enabled and self.watermark_text_radio.isChecked()
                else ""
            ),
            watermark_image=(
                self.watermark_image_path.text()
                if watermark_enabled
                and self.watermark_image_radio.isChecked()
                and self.watermark_image_path.text()
                else None
            ),
            watermark_corner=self.watermark_corner.currentData(),
            watermark_size=self.watermark_size.value() / 100.0,
            watermark_opacity=self.watermark_opacity.value() / 100.0,
            watermark_margin=self.watermark_margin.value(),
            watermark_colour=self.watermark_colour.currentData(),
        )

    def destination(self):
        return os.path.join(os.path.expanduser(self.folder.text()), self.name.text().strip())

    def destination_folder(self):
        return os.path.expanduser(self.folder.text())

    def accept(self):
        if self.batch and template_error(self.template.text()):
            return
        settings.set_export_choices(
            {
                "preset": self.preset.currentData() or "",
                "format": self.format.currentData(),
                "bits": self.bits.currentData(),
                "quality": self.quality.value(),
                "resize": bool(self.size_mode.currentData()),
                "long_side": self.long_side.value(),
                "folder": self.folder.text(),
                # For one photo, as it was: the next batch's
                "name_template": self.template.text(),
                # Watermark choices
                "watermark_enabled": self.watermark_group.isChecked(),
                "watermark_type": "text" if self.watermark_text_radio.isChecked() else "image",
                "watermark_text": self.watermark_text.text(),
                "watermark_image": self.watermark_image_path.text(),
                "watermark_corner": self.watermark_corner.currentData(),
                "watermark_size": self.watermark_size.value(),
                "watermark_opacity": self.watermark_opacity.value(),
                "watermark_margin": self.watermark_margin.value(),
                "watermark_colour": self.watermark_colour.currentData(),
            }
        )
        super().accept()


def _default_folder():
    pictures = os.path.expanduser("~/Pictures")
    return pictures if os.path.isdir(pictures) else os.path.expanduser("~")
