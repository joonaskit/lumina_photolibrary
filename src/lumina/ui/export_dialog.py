"""Choosing where and how to export the photo being edited, or the photos chosen."""

import os

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from lumina.core.edit.export_options import (
    BUILT_IN_PRESETS,
    FORMATS,
    ExportOptions,
    is_built_in,
    suggested_name,
)
from lumina.integration import style
from lumina.ui import settings

_FORMAT_NAMES = (("jpeg", "JPEG"), ("png", "PNG"), ("tiff", "TIFF"))


class ExportDialog(QDialog):
    def __init__(self, source_path, parent=None, copy=0, count=1):
        """The photo `source_path` (and its virtual copy `copy`), or with a `count` above
        one the photos chosen: named as they are, with a choice of replacing files."""
        super().__init__(parent)
        self.batch = count > 1
        self.setWindowTitle(f"Export {count} Photos" if self.batch else "Export Photo")
        self.source_path = source_path
        self.copy = copy
        choices = settings.export_choices()
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(style.px(10))
        layout.addLayout(form)

        # What is written, not where: the folder, the name and Replace are not in a preset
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
        self.replace = QCheckBox("Replace files that are there")
        self.replace.setToolTip(
            "Without it, a file with the name of an export is kept, and named when done"
        )
        form.addRow("", self.replace)
        form.setRowVisible(self.name, not self.batch)
        form.setRowVisible(self.replace, self.batch)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Export")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumWidth(style.px(460))

        self.format.currentIndexChanged.connect(self._on_format)
        self.size_mode.currentIndexChanged.connect(self._update_enabled)
        self.folder.textChanged.connect(lambda _t: self._suggest_name())
        self._on_format()

        self._filling = False
        self._fill_presets(choices.get("preset"))
        self.preset.currentIndexChanged.connect(self._on_preset)
        self.format.currentIndexChanged.connect(self._show_preset)
        self.bits.currentIndexChanged.connect(self._show_preset)
        self.quality.valueChanged.connect(self._show_preset)
        self.size_mode.currentIndexChanged.connect(self._show_preset)
        self.long_side.valueChanged.connect(self._show_preset)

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
        alike = [n for n, preset in self._presets.items() if preset.same_file(options)]
        name = name or self.preset.currentData()
        if name not in alike:
            name = alike[0] if alike else None
        blocked = self.preset.blockSignals(True)
        self.preset.setCurrentIndex(self.preset.findData(name) if name else 0)
        self.preset.blockSignals(blocked)
        self.delete_preset_button.setEnabled(name is not None and not is_built_in(name))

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
        settings.save_export_preset(name, self.options())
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

    def _suggest_name(self):
        if self.batch:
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

    def options(self):
        return ExportOptions(
            format=self.format.currentData(),
            bits=self.bits.currentData(),
            quality=self.quality.value(),
            max_side=self.long_side.value() if self.size_mode.currentData() else None,
        )

    def destination(self):
        return os.path.join(os.path.expanduser(self.folder.text()), self.name.text().strip())

    def destination_folder(self):
        return os.path.expanduser(self.folder.text())

    def accept(self):
        settings.set_export_choices(
            {
                "preset": self.preset.currentData() or "",
                "format": self.format.currentData(),
                "bits": self.bits.currentData(),
                "quality": self.quality.value(),
                "resize": bool(self.size_mode.currentData()),
                "long_side": self.long_side.value(),
                "folder": self.folder.text(),
            }
        )
        super().accept()


def _default_folder():
    pictures = os.path.expanduser("~/Pictures")
    return pictures if os.path.isdir(pictures) else os.path.expanduser("~")
