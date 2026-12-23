"""The export dialog's presets: the ones that come with the app and the user's own."""

import json

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from lumina.core.edit.export_options import BUILT_IN_PRESETS, ExportOptions
from lumina.ui import settings
from lumina.ui.export_dialog import ExportDialog

PRINT = ExportOptions("tiff", 16, 92, 4096)


@pytest.fixture
def make(qtbot, tmp_path):
    def make(**options):
        dialog = ExportDialog(str(tmp_path / "a.cr3"), **options)
        qtbot.addWidget(dialog)
        return dialog

    return make


@pytest.fixture
def answers(monkeypatch):
    """What the user answers: the name typed, and the button of a question; and what they
    were asked or told."""

    class Answers:
        name = ""
        ok = True
        button = QMessageBox.StandardButton.Yes
        asked = []
        told = []

    given = Answers()
    given.asked, given.told = [], []
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: (given.name, given.ok))
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **_k: given.asked.append(a[2]) or given.button
    )
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **_k: given.told.append(a[2]))
    return given


def choose(dialog, name):
    dialog.preset.setCurrentIndex(dialog.preset.findData(name))


def by_hand(dialog, options):
    dialog.format.setCurrentIndex(dialog.format.findData(options.format))
    dialog.bits.setCurrentIndex(dialog.bits.findData(options.bits))
    dialog.quality.setValue(options.quality)
    dialog.size_mode.setCurrentIndex(0 if options.max_side is None else 1)
    if options.max_side is not None:
        dialog.long_side.setValue(options.max_side)


def names(dialog):
    texts = [dialog.preset.itemText(i) for i in range(dialog.preset.count())]
    return [text for text in texts if text]  # a separator has none


def test_the_built_in_presets_come_first_and_the_users_after_by_name(make):
    settings.save_export_preset("print", PRINT)
    settings.save_export_preset("Album", ExportOptions("png"))

    assert names(make()) == ["Custom", *BUILT_IN_PRESETS, "Album", "print"]


def test_a_saved_preset_fills_the_controls_of_a_new_dialog(make, answers):
    first = make()
    by_hand(first, PRINT)
    assert first.preset.currentText() == "Custom"
    answers.name = "  For print "
    first.save_preset_button.click()
    assert first.preset.currentText() == "For print"

    dialog = make()
    assert dialog.preset.currentText() == "Full-size JPEG"  # as the dialog is at first
    choose(dialog, "For print")

    assert dialog.format.currentData() == "tiff" and dialog.bits.currentData() == 16
    assert dialog.size_mode.currentData() is True and dialog.long_side.value() == 4096
    assert dialog.name.text() == "a.tif"
    assert dialog.options() == PRINT


@pytest.mark.parametrize("name", BUILT_IN_PRESETS)
def test_a_preset_exports_as_the_same_values_chosen_by_hand(make, name):
    chosen, typed = make(count=2), make(count=2)

    choose(typed, "16-bit TIFF")  # from other values than the first ones
    by_hand(typed, BUILT_IN_PRESETS[name])
    choose(chosen, "16-bit TIFF")
    choose(chosen, name)

    assert chosen.options() == typed.options() == BUILT_IN_PRESETS[name]
    assert typed.preset.currentText() == name


def test_a_control_changed_afterwards_shows_custom(make):
    dialog = make()
    choose(dialog, "Web 2048 px")

    dialog.quality.setValue(70)
    assert dialog.preset.currentText() == "Custom"
    dialog.quality.setValue(85)
    assert dialog.preset.currentText() == "Web 2048 px"
    dialog.long_side.setValue(1024)
    assert dialog.preset.currentText() == "Custom"


def test_the_folder_and_replace_are_left_as_they_are(make, tmp_path, answers):
    dialog = make(count=2)
    dialog.folder.setText(str(tmp_path))
    dialog.replace.setChecked(True)

    choose(dialog, "Web 2048 px")
    answers.name = "Mine"
    dialog.save_preset()

    assert dialog.folder.text() == str(tmp_path) and dialog.replace.isChecked()
    assert dialog.preset.currentText() == "Mine"  # though the built-in one says the same
    assert settings.export_presets()["Mine"] == BUILT_IN_PRESETS["Web 2048 px"]


def test_the_preset_exported_with_is_shown_next_time(make):
    settings.save_export_preset("Mine", BUILT_IN_PRESETS["Web 2048 px"])
    dialog = make()
    choose(dialog, "Mine")
    dialog.accept()

    assert make().preset.currentText() == "Mine"


def test_saving_over_a_name_asks_first(make, answers):
    settings.save_export_preset("Mine", PRINT)
    dialog = make()
    answers.name = "mine"
    answers.button = QMessageBox.StandardButton.No

    dialog.save_preset()
    assert answers.asked == ["Replace the preset “Mine”?"]
    assert settings.export_presets() == {"Mine": PRINT}

    answers.button = QMessageBox.StandardButton.Yes
    dialog.save_preset()
    assert settings.export_presets() == {"mine": ExportOptions()}


@pytest.mark.parametrize("name, ok", [("  ", True), ("Mine", False)])
def test_no_name_or_a_cancel_saves_nothing(make, answers, name, ok):
    answers.name, answers.ok = name, ok

    make().save_preset()

    assert settings.export_presets() == {}


def test_a_built_in_preset_cannot_be_replaced_or_deleted(make, answers):
    dialog = make()
    answers.name = "web 2048 PX"
    dialog.save_preset()
    assert "can't be changed" in answers.told[0] and settings.export_presets() == {}

    choose(dialog, "Web 2048 px")
    assert not dialog.delete_preset_button.isEnabled()
    dialog.delete_preset()
    assert not answers.asked and "Web 2048 px" in names(dialog)
    with pytest.raises(ValueError):
        settings.save_export_preset("Web 2048 px", PRINT)
    with pytest.raises(ValueError):
        settings.delete_export_preset("Web 2048 px")


def test_deleting_a_preset_asks_and_leaves_the_controls(make, answers):
    settings.save_export_preset("Mine", PRINT)
    settings.save_export_preset("Other", ExportOptions("png"))
    dialog = make()
    choose(dialog, "Mine")
    answers.button = QMessageBox.StandardButton.No
    dialog.delete_preset_button.click()
    assert "Mine" in settings.export_presets()

    answers.button = QMessageBox.StandardButton.Yes
    dialog.delete_preset_button.click()

    assert list(settings.export_presets()) == ["Other"]
    assert "Mine" not in names(dialog) and dialog.preset.currentText() == "Custom"
    assert dialog.options() == PRINT and not dialog.delete_preset_button.isEnabled()


def test_presets_of_another_version_load_and_are_kept_as_they_were(make):
    newer = {"format": "png", "bits": 16, "watermark": "me"}
    settings._settings().setValue("export/presets", json.dumps({"Newer": newer, "Broken": 3}))

    dialog = make()
    choose(dialog, "Newer")
    assert dialog.options() == ExportOptions("png", 16)

    settings.save_export_preset("Mine", PRINT)
    assert json.loads(settings._settings().value("export/presets"))["Newer"] == newer


@pytest.mark.parametrize("stored", ["not json", "[1]", ""])
def test_settings_that_cannot_be_read_are_no_presets(make, stored):
    settings._settings().setValue("export/presets", stored)

    assert names(make()) == ["Custom", *BUILT_IN_PRESETS]
