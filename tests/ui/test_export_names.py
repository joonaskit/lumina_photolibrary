"""The export dialog's file name template: its tokens, its example and its errors."""

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from lumina.core.dbtypes import Photo
from lumina.core.edit.export_options import ExportOptions
from lumina.ui import settings
from lumina.ui.export_dialog import ExportDialog

SHOT = Photo(1, captured="2026-10-05T08:09:10", model="Canon EOS 90D", rating=4)
DATED = ExportOptions(name_template="{date}_{name}")


@pytest.fixture
def make(qtbot, tmp_path):
    def make(count=2, **options):
        dialog = ExportDialog(str(tmp_path / "a.cr3"), count=count, photo=SHOT, **options)
        qtbot.addWidget(dialog)
        return dialog

    return make


def choose(dialog, name):
    dialog.preset.setCurrentIndex(dialog.preset.findData(name))


def test_the_example_is_the_first_photos_name_as_it_is_typed(make):
    dialog = make(copy=2)
    assert dialog.template.text() == "{name}"
    assert dialog.example.text() == "Example: a-copy2.jpg"

    dialog.template.setText("{date}_{seq:3}")
    assert dialog.example.text() == "Example: 2026-10-05_001.jpg"
    dialog.format.setCurrentIndex(dialog.format.findData("png"))
    assert dialog.example.text() == "Example: 2026-10-05_001.png"
    assert dialog.options().name_template == "{date}_{seq:3}"


def test_the_menu_puts_a_token_at_the_cursor(make):
    dialog = make()
    dialog.template.setText("x_y")
    dialog.template.setCursorPosition(2)

    actions = {action.data(): action for action in dialog.tokens_menu.actions()}
    actions["{date}"].trigger()

    assert dialog.template.text() == "x_{date}y"
    for token in actions:
        ExportOptions(name_template=token).check()


def test_an_unknown_token_is_told_and_cannot_be_exported_or_saved(make):
    dialog = make()

    dialog.template.setText("{nope}")

    assert "{nope}" in dialog.example.text()
    assert not dialog.export_button.isEnabled() and not dialog.save_preset_button.isEnabled()
    dialog.accept()
    assert dialog.result() == ExportDialog.DialogCode.Rejected
    assert settings.export_choices() == {}

    dialog.template.setText("{name}")
    assert dialog.export_button.isEnabled() and dialog.save_preset_button.isEnabled()
    dialog.accept()
    assert dialog.result() == ExportDialog.DialogCode.Accepted


def test_the_template_is_in_presets_and_remembered(make):
    settings.save_export_preset("Dated", DATED)
    dialog = make()

    choose(dialog, "Dated")
    assert dialog.template.text() == "{date}_{name}" and dialog.options() == DATED
    dialog.template.setText("{seq}")
    assert dialog.preset.currentText() == "Custom"
    dialog.accept()

    assert make().template.text() == "{seq}"


def test_one_photo_keeps_its_own_name_field(make):
    settings.save_export_preset("Dated", DATED)
    batch = make()
    batch.template.setText("{seq}")
    batch.accept()

    dialog = make(count=1)
    assert dialog.name.text() == "a.jpg" and not dialog.template.isVisibleTo(dialog)
    choose(dialog, "Dated")

    assert dialog.preset.currentText() == "Dated"
    assert dialog.name.text() == "a.jpg" and dialog.options() == ExportOptions()
    dialog.accept()
    assert make().template.text() == "{seq}"  # for the next batch


def test_one_photos_dialog_keeps_the_template_of_a_preset_saved_over(make, monkeypatch):
    settings.save_export_preset("Dated", DATED)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: ("Dated", True))
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    dialog = make(count=1)
    dialog.quality.setValue(70)

    dialog.save_preset()

    saved = settings.export_presets()["Dated"]
    assert saved == ExportOptions(quality=70, name_template="{date}_{name}")
