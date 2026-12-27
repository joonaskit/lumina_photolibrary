"""The info panel (#78): what it shows of a photo, an unavailable one, and that it is
remembered open or closed."""

import os

from conftest import TIMEOUT
from PySide6.QtCore import QUrl
from PySide6.QtDBus import QDBusConnection

from lumina.integration import desktop
from lumina.ui import settings
from lumina.ui.info_panel import READING
from lumina.ui.main_window import MainWindow
from lumina.ui.window_common import _GRID


def open_window(qtbot, service):
    window = MainWindow(service)
    qtbot.addWidget(window)
    window.show()
    return window


def add_and_wait(qtbot, window, folder):
    with qtbot.waitSignal(window.service.job_ended, timeout=TIMEOUT):
        window.browser.add_folder(folder)
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)


def choose(window, name):
    row = next(r for r in range(window.model.rowCount()) if window.model.name(r) == name)
    window.grid.setCurrentIndex(window.model.index(row))
    return row


def test_i_shows_the_panel_and_it_is_remembered(qtbot, service, drive):
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")
    panel = window.info_panel
    assert not panel.isVisible() and not settings.info_panel_shown()

    window.info_action.trigger()
    assert panel.isVisible() and settings.info_panel_shown()
    window.close()

    again = open_window(qtbot, service)
    assert again.info_action.isChecked()
    qtbot.waitUntil(lambda: again.info_panel.isVisible(), timeout=TIMEOUT)
    again.info_action.trigger()
    assert not again.info_panel.isVisible() and not settings.info_panel_shown()


def test_the_panel_shows_the_photos_fields(qtbot, service, drive):
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")
    window.info_action.trigger()
    panel = window.info_panel
    choose(window, "a.jpg")
    photo_id = window.model.photo_id(window.nav.current_row())

    qtbot.waitUntil(lambda: panel.name.text() == "a.jpg", timeout=TIMEOUT)
    assert panel.value("folder") == str(drive / "Photos")
    assert panel.value("camera") == "Canon EOS 90D"
    assert panel.value("lens") == "EF-S55-250mm"
    assert panel.value("taken").startswith("2022-05-09 21:03")
    assert panel.value("file_type") == "JPG"
    assert panel.value("volume") == "Photos drive"
    assert panel.value("edit") == "Not edited"
    assert panel.value("keywords") is None and panel.value("stack") is None
    assert panel.show_button.isEnabled() and not panel.warning.isVisible()
    # Read from the file, after
    qtbot.waitUntil(lambda: panel.value("pixel_size") != READING, timeout=TIMEOUT)
    assert panel.value("pixel_size") == "300 × 200 (0.1 MP)"

    # What changes in the library shows at once
    assert panel.value("label") == "None"
    window.culling.label_photos("green")
    qtbot.waitUntil(lambda: panel.value("label") == "Green", timeout=TIMEOUT)
    window.culling.rate_photos(3)
    qtbot.waitUntil(lambda: panel.value("rating") == "★★★", timeout=TIMEOUT)
    service.ensure_keywords(
        ["Places > Finland"],
        on_done=lambda ids: service.set_photo_keywords({photo_id: (ids["Places > Finland"],)}),
    )
    qtbot.waitUntil(lambda: panel.value("keywords") == "Places > Finland", timeout=TIMEOUT)
    service.add_collection("Best", on_done=lambda box: service.add_to_collection(box, [photo_id]))
    qtbot.waitUntil(lambda: panel.value("collections") == "Best", timeout=TIMEOUT)

    # Another photo: its own fields, and its own size
    choose(window, "c.dng")
    qtbot.waitUntil(lambda: panel.name.text() == "c.dng", timeout=TIMEOUT)
    qtbot.waitUntil(lambda: panel.value("pixel_size") == "128 × 96 (0.0 MP)", timeout=TIMEOUT)
    assert panel.value("rating") == "None" and panel.value("collections") is None


def test_the_viewer_shows_the_panel_and_the_develop_view_does_not(qtbot, service, drive):
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")
    window.info_action.trigger()
    row = choose(window, "b.jpg")

    window.nav.show_photo(row, 0)
    qtbot.waitUntil(lambda: window.info_panel.name.text() == "b.jpg", timeout=TIMEOUT)
    assert window.info_panel.isVisible()
    window.nav.edit_current()
    assert window.nav.page() != _GRID and not window.info_panel.isVisible()
    window.nav.go_back()
    window.nav.go_back()
    qtbot.waitUntil(lambda: window.nav.page() == _GRID, timeout=TIMEOUT)
    qtbot.waitUntil(lambda: window.info_panel.isVisible(), timeout=TIMEOUT)


def test_a_photo_on_an_unplugged_drive_says_so(qtbot, service, drive, mounts):
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")
    window.info_action.trigger()
    choose(window, "a.jpg")
    panel = window.info_panel
    qtbot.waitUntil(lambda: panel.name.text() == "a.jpg", timeout=TIMEOUT)

    mounts.plugged = False
    qtbot.waitUntil(lambda: window.model.path(0) is None, timeout=TIMEOUT)
    choose(window, "b.jpg")
    choose(window, "a.jpg")

    qtbot.waitUntil(lambda: panel.warning.isVisible(), timeout=TIMEOUT)
    assert "Photos drive is not connected" in panel.warning.text()
    assert panel.value("volume") == "Photos drive, not connected"
    assert not panel.show_button.isEnabled()
    assert panel.value("pixel_size") is None
    # What the library keeps is all still there
    assert panel.value("camera") == "Canon EOS 90D"


def test_no_photo_chosen(qtbot, service, drive):
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")
    window.info_action.trigger()
    window.grid.clearSelection()
    window.grid.setCurrentIndex(window.model.index(-1))
    qtbot.waitUntil(lambda: window.info_panel.placeholder.isVisible(), timeout=TIMEOUT)


def test_show_in_file_manager_opens_the_folder_without_a_file_manager(qtbot, tmp_path):
    path = str(tmp_path / "a.jpg")
    opened = []
    # A bus that is not there, so no file manager can answer
    nowhere = QDBusConnection.connectToBus("unix:path=/nonexistent", "lumina-test-nowhere")

    desktop.show_in_file_manager(path, connection=nowhere, open_url=opened.append)

    qtbot.waitUntil(lambda: bool(opened), timeout=TIMEOUT)
    assert opened == [QUrl.fromLocalFile(os.path.dirname(path))]
