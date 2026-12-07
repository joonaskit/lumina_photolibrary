"""The About page's details, read on a thread and given through `ready`, with Qt's
versions, which core does not know."""

import PySide6
from conftest import TIMEOUT
from PySide6.QtCore import qVersion

from lumina.core import about
from lumina.qt_models.about import AboutService


def test_the_details_come_with_qts_versions(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(
        about, "components", lambda: [("Lumina", "1.0"), ("Python", "3.14"), ("numpy", "2")]
    )
    asked = []
    monkeypatch.setattr(
        about, "paths", lambda *args: asked.append(args) or [("Library", "/a/library")]
    )
    service = AboutService(tmp_path / "library.sqlite3", tmp_path / "models")

    with qtbot.waitSignal(service.ready, timeout=TIMEOUT) as got:
        service.request()

    components, paths = got.args
    assert components == [
        ("Lumina", "1.0"),
        ("Python", "3.14"),
        ("Qt", qVersion()),
        ("PySide6", PySide6.__version__),
        ("numpy", "2"),
    ]
    assert paths == [("Library", "/a/library")]
    assert asked == [(tmp_path / "library.sqlite3", tmp_path / "models")]


def test_a_failure_is_shown_not_lost(qtbot, monkeypatch):
    def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(about, "components", broken)
    service = AboutService()

    with qtbot.waitSignal(service.ready, timeout=TIMEOUT) as got:
        service.request()

    components, paths = got.args
    assert components == [("Details", "could not be read (boom)")]
    assert paths == []
