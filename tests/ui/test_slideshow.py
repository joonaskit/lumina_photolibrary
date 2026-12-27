"""Fullscreen (F), the panels hidden (Tab) and the slideshow (F5) (#85)."""

import pytest
from conftest import TIMEOUT
from photos import make_jpeg
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

from lumina.core.dbtypes import PICKED, REJECTED, UNFLAGGED
from lumina.ui import settings
from lumina.ui.main_window import MainWindow
from lumina.ui.settings_dialog import SettingsDialog
from lumina.ui.window_common import _DEVELOP, _GRID, _VIEWER

# Longer than any test: the show steps only when the test says so
NEVER = 10_000_000


@pytest.fixture
def window(qtbot, service, tmp_path):
    folder = tmp_path / "trip"
    folder.mkdir()
    for number in range(4):
        make_jpeg(folder / f"{number}.jpg", size=(600, 400), colour=(60 * number, 90, 90))
    made = MainWindow(service)
    qtbot.addWidget(made)
    made.resize(1200, 800)
    made.show()
    made.slideshow.delay = lambda: NEVER
    with qtbot.waitSignal(service.job_ended, timeout=TIMEOUT):
        made.browser.add_folder(folder)
    qtbot.waitUntil(lambda: made.model.rowCount() == 4, timeout=TIMEOUT)
    return made


def names(window):
    return [window.model.name(row) for row in range(window.model.rowCount())]


def shown(window):
    return window.model.name(window.nav.viewed_row())


def press(qtbot, window, key):
    window.viewer.setFocus()
    qtbot.keyClick(window.viewer, key)


def start(window, row=0):
    window.grid.setCurrentIndex(window.model.index(row))
    window.slideshow_action.trigger()


def open_editor(qtbot, window, row=0):
    window.grid.setCurrentIndex(window.model.index(row))
    with qtbot.waitSignal(window.session.image_ready, timeout=TIMEOUT):
        window.nav.edit_current()


# Fullscreen


def test_f_toggles_fullscreen_in_the_viewer(qtbot, window):
    window.nav.show_photo(0)
    press(qtbot, window, Qt.Key.Key_F)
    assert window.isFullScreen()
    # The panels are Tab's
    assert window.toolbar.isVisible()
    press(qtbot, window, Qt.Key.Key_F)
    assert not window.isFullScreen()


def test_f_toggles_fullscreen_in_develop(qtbot, window):
    open_editor(qtbot, window)
    qtbot.keyClick(window.develop, Qt.Key.Key_F)
    assert window.isFullScreen()
    qtbot.keyClick(window.develop, Qt.Key.Key_F)
    assert not window.isFullScreen()


def test_fullscreen_stays_between_photos_and_ends_in_the_grid(qtbot, window):
    window.nav.show_photo(0)
    press(qtbot, window, Qt.Key.Key_F)
    press(qtbot, window, Qt.Key.Key_Right)
    assert window.isFullScreen()
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.nav.page() == _GRID
    assert not window.isFullScreen()


def test_a_maximized_window_is_maximized_again(qtbot, window):
    window.showMaximized()
    window.nav.show_photo(0)
    press(qtbot, window, Qt.Key.Key_F)
    press(qtbot, window, Qt.Key.Key_F)
    assert window.isMaximized() and not window.isFullScreen()


def test_a_window_already_fullscreen_stays_so_in_the_grid(window):
    # Made so by the desktop, not by F
    window.showFullScreen()
    window.nav.show_photo(0)
    window.nav.show_grid()
    assert window.isFullScreen()


# The panels


def test_tab_hides_the_panels_and_toolbar_of_the_viewer(qtbot, window):
    window.info_action.setChecked(True)
    window.nav.show_photo(0)
    before = window.viewer.width()
    parts = (window.toolbar, window.sidebar, window.info_panel)
    assert all(part.isVisible() for part in parts)

    press(qtbot, window, Qt.Key.Key_Tab)
    assert not any(part.isVisible() for part in parts)
    assert not window.info_action.isEnabled()
    qtbot.waitUntil(lambda: window.viewer.width() > before, timeout=TIMEOUT)
    # Not brought back by the next photo
    press(qtbot, window, Qt.Key.Key_Right)
    qtbot.wait(20)
    assert not any(part.isVisible() for part in parts)

    press(qtbot, window, Qt.Key.Key_Tab)
    assert all(part.isVisible() for part in parts)
    assert window.info_action.isEnabled()


def test_the_grid_always_has_its_panels(qtbot, window):
    window.nav.show_photo(0)
    press(qtbot, window, Qt.Key.Key_Tab)
    window.nav.show_grid()
    assert window.toolbar.isVisible() and window.sidebar.isVisible()
    # Still hidden for the next photo opened
    window.nav.show_photo(1)
    assert not window.toolbar.isVisible() and not window.sidebar.isVisible()


def test_tab_hides_the_develop_panel_and_the_keys_still_work(qtbot, window):
    open_editor(qtbot, window)
    window.develop.panel_scroll.setFocus()
    qtbot.keyClick(window.develop, Qt.Key.Key_Tab)
    assert not window.develop.panel_scroll.isVisible()
    assert not window.toolbar.isVisible()
    # The toolbar's buttons are hidden, not their keys
    assert window.export_action in window.develop.actions()
    qtbot.keyClick(window.develop, Qt.Key.Key_P)
    assert window.model.flag(0) == PICKED
    qtbot.keyClick(window.develop, Qt.Key.Key_Tab)
    assert window.develop.panel_scroll.isVisible()


def test_tab_in_a_typed_value_goes_on_to_the_next_control(qtbot, window):
    open_editor(qtbot, window)
    exposure = window.develop.exposure
    exposure.start_typing()
    exposure.editor.setText("0.5")
    qtbot.keyClick(exposure.editor, Qt.Key.Key_Tab)
    assert window.develop.panel_scroll.isVisible()
    assert exposure.value() == 0.5


# The slideshow


def test_it_steps_through_the_filtered_rows_in_order(qtbot, window):
    window.model.toggle_flag([1], REJECTED)
    window.browser.set_flag_filter(UNFLAGGED)
    qtbot.waitUntil(lambda: window.model.rowCount() == 3, timeout=TIMEOUT)
    expected = names(window)
    window.slideshow.delay = lambda: 30
    seen = []
    window.nav.viewed_changed.connect(lambda: seen.append(shown(window)))
    start(window)
    qtbot.waitUntil(lambda: len(seen) >= 4, timeout=TIMEOUT)
    # And from the last to the first
    assert seen[:4] == [*expected, expected[0]]


def test_it_starts_at_the_current_photo_with_nothing_around_it(window):
    start(window, 2)
    assert window.nav.page() == _VIEWER
    assert shown(window) == names(window)[2]
    assert window.isFullScreen()
    for part in (window.toolbar, window.sidebar, window.info_panel, window.statusBar()):
        assert not part.isVisible()


def test_escape_ends_it_at_the_photo_shown(qtbot, window):
    start(window)
    window.slideshow.advance()
    # Zoomed in too: Escape is the show's
    window.viewer.toggle_zoom()
    press(qtbot, window, Qt.Key.Key_Escape)
    assert not window.slideshow.is_running()
    assert window.nav.page() == _GRID
    assert window.nav.current_row() == 1
    assert not window.isFullScreen()
    assert window.toolbar.isVisible() and window.statusBar().isVisible()


def test_from_the_viewer_escape_goes_back_to_it(qtbot, window):
    window.nav.show_photo(1)
    window.slideshow_action.trigger()
    press(qtbot, window, Qt.Key.Key_Right)
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.nav.page() == _VIEWER and shown(window) == names(window)[2]
    assert window.toolbar.isVisible() and not window.isFullScreen()
    # Escape is the viewer's again
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.nav.page() == _GRID


def test_a_viewer_already_fullscreen_stays_so(qtbot, window):
    window.nav.show_photo(0)
    press(qtbot, window, Qt.Key.Key_F)
    window.slideshow_action.trigger()
    press(qtbot, window, Qt.Key.Key_Escape)
    assert window.nav.page() == _VIEWER and window.isFullScreen()


def test_space_pauses_and_arrows_step(qtbot, window):
    start(window)
    show = window.slideshow
    qtbot.waitUntil(show.is_waiting, timeout=TIMEOUT)
    press(qtbot, window, Qt.Key.Key_Space)
    assert show.is_paused() and not show.is_waiting()
    assert window.viewer_note.isVisible() and window.viewer_note.text() == "Paused"

    press(qtbot, window, Qt.Key.Key_Right)
    assert shown(window) == names(window)[1]
    qtbot.wait(200)
    assert not show.is_waiting()
    press(qtbot, window, Qt.Key.Key_Left)
    assert shown(window) == names(window)[0]

    press(qtbot, window, Qt.Key.Key_Space)
    assert not show.is_paused() and show.is_waiting()


def test_space_is_the_shows_while_a_camera_is_connected(qtbot, window):
    before = window.capture_action.shortcuts()
    window.capture_action.setEnabled(True)
    start(window)
    press(qtbot, window, Qt.Key.Key_Space)
    assert window.slideshow.is_paused()
    assert window.capture_action.shortcuts() == [QKeySequence("F12")]
    window.slideshow.stop()
    assert window.capture_action.shortcuts() == before


def test_the_flag_and_rating_keys_are_for_the_photo_shown(qtbot, window):
    start(window)
    window.slideshow.advance()
    press(qtbot, window, Qt.Key.Key_P)
    press(qtbot, window, Qt.Key.Key_4)
    assert [window.model.flag(row) for row in range(4)] == [UNFLAGGED, PICKED, UNFLAGGED, UNFLAGGED]
    assert [window.model.rating(row) or 0 for row in range(4)] == [0, 4, 0, 0]
    # Told on the photo, as there is no toolbar or status bar
    assert "★★★★" in window.viewer_note.text()


def test_a_photo_flagged_out_of_the_filter_does_not_lose_the_place(qtbot, window):
    window.browser.set_flag_filter(UNFLAGGED)
    expected = names(window)
    start(window, 1)
    press(qtbot, window, Qt.Key.Key_X)
    window.slideshow.advance()
    assert shown(window) == expected[2]


def test_the_delay_counts_from_when_the_photo_is_there(qtbot, window):
    start(window)
    show = window.slideshow
    qtbot.waitUntil(show.is_waiting, timeout=TIMEOUT)
    show.advance()
    # Being read
    assert not show.is_waiting()
    qtbot.waitUntil(show.is_waiting, timeout=TIMEOUT)


def test_it_waits_under_the_shortcuts_overlay(qtbot, window):
    start(window)
    window.show_shortcuts()
    window.slideshow.advance()
    assert shown(window) == names(window)[0]
    window._shortcut_overlay.close_layer()
    window.slideshow.advance()
    assert shown(window) == names(window)[1]


def test_editing_the_photo_ends_it(qtbot, window):
    start(window)
    with qtbot.waitSignal(window.session.image_ready, timeout=TIMEOUT):
        press(qtbot, window, Qt.Key.Key_E)
    assert window.nav.page() == _DEVELOP
    assert not window.slideshow.is_running()
    assert window.toolbar.isVisible() and not window.isFullScreen()


def test_nothing_to_show_starts_nothing(qtbot, window):
    window.browser.set_flag_filter(PICKED)
    qtbot.waitUntil(lambda: window.model.rowCount() == 0, timeout=TIMEOUT)
    window.slideshow_action.trigger()
    assert not window.slideshow.is_running()
    assert window.nav.page() == _GRID and not window.isFullScreen()


def test_the_delay_is_chosen_in_the_settings(qtbot):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    assert dialog.slideshow_delay.value() == settings.slideshow_delay() == 5
    dialog.slideshow_delay.setValue(12)
    assert settings.slideshow_delay() == 12
    QApplication.processEvents()
