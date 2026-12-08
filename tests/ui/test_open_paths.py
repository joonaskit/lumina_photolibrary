"""Opening photos and folders from outside: the command line, the file manager."""

import time

from conftest import DRIVE, TIMEOUT
from photos import make_jpeg
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox
from test_main_window import add_and_wait, open_window

from lumina.core import db as dbm
from lumina.core.dbtypes import PICKED
from lumina.qt_models import library_model


def show_viewed(qtbot, window, name):
    qtbot.waitUntil(lambda: window.pages.currentIndex() == 2, timeout=TIMEOUT)
    assert window.title.text() == name


def test_a_photo_of_the_library_opens_in_the_viewer(qtbot, service, drive):
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")
    window.nav.show_grid()

    window.opening.open_photo(str(drive / "Photos" / "b.jpg"))

    show_viewed(qtbot, window, "b.jpg")
    assert not window.opening.quick_views


def test_a_photo_of_a_folder_inside_the_library_opens_in_the_library(qtbot, service, drive):
    (drive / "Photos" / "sub").mkdir()
    make_jpeg(drive / "Photos" / "sub" / "d.jpg")
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")

    window.opening.open_photo(str(drive / "Photos" / "sub" / "d.jpg"))

    show_viewed(qtbot, window, "d.jpg")


def test_a_photo_outside_the_library_is_shown_apart_and_nothing_is_added(qtbot, service, drive):
    other = drive / "Other"
    other.mkdir()
    make_jpeg(other / "x.jpg", size=(120, 80))
    window = open_window(qtbot, service)
    add_and_wait(qtbot, window, drive / "Photos")

    window.opening.open_photo(str(other / "x.jpg"))

    assert len(window.opening.quick_views) == 1
    view = window.opening.quick_views[0]
    qtbot.waitUntil(lambda: view.view.pixmap() is not None, timeout=TIMEOUT)
    assert [f.name for f in service.folders()] == ["Photos"]
    assert window.pages.currentIndex() == 1


def test_not_now_keeps_the_photo_and_asks_no_more(qtbot, service, drive):
    other = drive / "Other"
    other.mkdir()
    make_jpeg(other / "x.jpg")
    window = open_window(qtbot, service)
    window.opening.open_photo(str(other / "x.jpg"))
    view = window.opening.quick_views[0]

    view.dismiss_button.click()

    assert view.banner.isHidden()
    assert view.isVisible()
    assert service.folders() == []


def test_saying_yes_adds_the_folder_and_opens_the_photo(qtbot, service, drive):
    other = drive / "Other"
    other.mkdir()
    make_jpeg(other / "x.jpg")
    make_jpeg(other / "y.jpg")
    window = open_window(qtbot, service)

    window.opening.open_photo(str(other / "y.jpg"))
    view = window.opening.quick_views[0]
    with qtbot.waitSignal(service.job_ended, timeout=TIMEOUT):
        view.add_button.click()

    show_viewed(qtbot, window, "y.jpg")
    assert [f.name for f in service.folders()] == ["Other"]
    qtbot.waitUntil(lambda: not window.opening.quick_views, timeout=TIMEOUT)


def test_the_photo_opens_when_the_grid_was_read_before_the_scan_wrote_it(
    qtbot, service, drive, monkeypatch
):
    # The grid's first load after Add is read before the scan writes the photo and ends
    # after it did (#152): it is no answer while the scan runs
    other = drive / "Other"
    other.mkdir()
    make_jpeg(other / "y.jpg")
    window = open_window(qtbot, service)
    window.opening.open_photo(str(other / "y.jpg"))
    view = window.opening.quick_views[0]
    real = library_model._query
    stale = []

    def query(path, shown, settle):
        if stale:
            return real(path, shown, settle)
        stale.append(True)
        deadline = time.monotonic() + TIMEOUT / 1000
        with dbm.Library(path) as library:
            while library.photo_at(DRIVE, "Other/y.jpg") is None:
                assert time.monotonic() < deadline, "the scan never wrote the photo"
                time.sleep(0.01)
        return []

    monkeypatch.setattr(library_model, "_query", query)
    loads = []
    window.model.loading_changed.connect(lambda loading: loading or loads.append(1))
    # The scan ends only after that load did, as when the race is lost
    ended = service.jobs._ended

    def end_after_the_load(job, status):
        if loads:
            ended(job, status)
        else:
            QTimer.singleShot(10, lambda: end_after_the_load(job, status))

    monkeypatch.setattr(service.jobs, "_ended", end_after_the_load)

    with qtbot.waitSignal(service.job_ended, timeout=TIMEOUT):
        view.add_button.click()

    assert stale and loads
    show_viewed(qtbot, window, "y.jpg")


def test_a_photo_a_filter_hides_is_given_up_after_the_scan(qtbot, service, drive):
    other = drive / "Other"
    other.mkdir()
    make_jpeg(other / "y.jpg")
    window = open_window(qtbot, service)
    window.browser.set_flag_filter(PICKED)
    window.opening.open_photo(str(other / "y.jpg"))
    view = window.opening.quick_views[0]

    with qtbot.waitSignal(service.job_ended, timeout=TIMEOUT):
        view.add_button.click()
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)

    assert window.opening._opening is None
    assert window.pages.currentIndex() != 2
    # Nothing opens later on its own
    window.browser.set_flag_filter(None)
    qtbot.waitUntil(lambda: window.model.rowCount() == 1, timeout=TIMEOUT)
    assert window.pages.currentIndex() != 2


def test_a_folder_is_added_and_shown(qtbot, service, drive):
    window = open_window(qtbot, service)

    with qtbot.waitSignal(service.job_ended, timeout=TIMEOUT):
        window.opening.open_paths([str(drive / "Photos")])

    assert [f.name for f in service.folders()] == ["Photos"]


def test_something_that_is_not_a_photo_is_told(qtbot, service, drive, monkeypatch):
    (drive / "Photos" / "notes.txt").write_text("hello")
    told = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: told.append(args[2]))
    window = open_window(qtbot, service)

    window.opening.open_paths(
        [str(drive / "Photos" / "notes.txt"), str(drive / "Photos" / "gone.jpg")]
    )

    assert len(told) == 2
    assert not window.opening.quick_views
    assert service.folders() == []
