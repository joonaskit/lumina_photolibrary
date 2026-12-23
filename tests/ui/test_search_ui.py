import threading

import pytest
from conftest import TIMEOUT
from fakes import FakeEncoder, encode_colour_text, install_model
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from lumina.qt_models.search import SearchService
from lumina.ui import search as search_ui
from lumina.ui.main_window import MainWindow


@pytest.fixture
def model_root(tmp_path):
    return tmp_path / "models"


@pytest.fixture
def open_window(qtbot, make_service, wait_idle, model_root, drive):
    made = []

    def open_(installed=True, encode_text=encode_colour_text):
        if installed:
            install_model(model_root)
        service = make_service(start=False)
        encoder = FakeEncoder()
        search = SearchService(
            service,
            model_root,
            encode=lambda _folder, paths: encoder(paths),
            encode_text=encode_text,
        )
        made.append(search)
        window = MainWindow(service, search)
        qtbot.addWidget(window)
        window.show()
        service.start()
        search.start()
        # The start's own run, of a library still empty, is over before there are photos: on
        # a busy machine it would index them, and the scan's run, with nothing left to do,
        # hide the status
        qtbot.waitUntil(lambda: not search.is_indexing(), timeout=TIMEOUT)
        window.browser.add_folder(str(drive / "Photos"))
        wait_idle(service)
        if installed:
            qtbot.waitUntil(lambda: search.jobs.future is not None, timeout=TIMEOUT)
            qtbot.waitUntil(lambda: not search.is_indexing(), timeout=TIMEOUT)
        qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)
        return window

    yield open_
    for search in made:
        search.close()
        if search.jobs.future is not None:
            search.jobs.future.result(timeout=TIMEOUT / 1000)


def names(window):
    return [window.model.name(row) for row in range(window.model.rowCount())]


def type_search(qtbot, window, text):
    window.search_field.edit.setText(text)
    window.search_field.edit.returnPressed.emit()
    qtbot.waitUntil(lambda: window.model.search is not None, timeout=TIMEOUT)
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)


def test_a_text_search_ranks_the_grid_and_says_so(qtbot, open_window):
    window = open_window()

    type_search(qtbot, window, "green")

    assert names(window)[0] == "b.jpg"
    assert window.status.text() == "3 photos match “green”"


def test_the_first_search_says_it_loads_the_model_and_later_ones_do_not(qtbot, open_window):
    release = threading.Event()

    def slow_first(text):
        # The first search waits as one loading the model does
        release.wait(TIMEOUT / 1000)
        return encode_colour_text(text)

    window = open_window(encode_text=slow_first)
    window.search_field.edit.setText("green")
    window.search_field.edit.returnPressed.emit()
    qtbot.waitUntil(lambda: window.model.is_loading(), timeout=TIMEOUT)
    assert window.status.text() == "Loading the search model…"
    release.set()
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)
    assert names(window)[0] == "b.jpg"

    release.clear()
    window.search_field.edit.setText("red")
    window.search_field.edit.returnPressed.emit()
    qtbot.waitUntil(lambda: window.model.is_loading(), timeout=TIMEOUT)
    assert window.status.text() == "Searching…"
    release.set()
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)


def test_typing_searches_after_a_pause(qtbot, open_window):
    window = open_window()

    qtbot.keyClicks(window.search_field.edit, "red")
    qtbot.waitUntil(lambda: window.model.search is not None, timeout=TIMEOUT)
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)

    assert names(window)[0] == "a.jpg"


def test_the_filters_still_apply_to_a_search(qtbot, open_window):
    window = open_window()
    type_search(qtbot, window, "red")

    # Choosing the year again reads the rows again, and the search runs on them
    window.filters.year.setCurrentIndex(1)
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)

    assert window.model.search is not None and names(window)[0] == "a.jpg"


def test_escape_and_the_clear_button_show_every_photo_again(qtbot, open_window):
    window = open_window()
    before = names(window)
    type_search(qtbot, window, "green")

    qtbot.keyClick(window.search_field.edit, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)

    assert window.model.search is None and names(window) == before
    assert window.search_field.text() == ""

    type_search(qtbot, window, "green")
    window.search_field.edit.clear()
    qtbot.waitUntil(lambda: window.model.search is None, timeout=TIMEOUT)


def test_find_similar_shows_a_chip_that_ends_it(qtbot, open_window):
    window = open_window()
    row = names(window).index("a.jpg")
    window.grid.setCurrentIndex(window.model.index(row))

    window.similar_action.trigger()
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)

    assert names(window)[0] == "a.jpg"
    assert window.search_field.chip.isVisible()
    assert "Like a.jpg" in window.search_field.chip.text()
    assert window.status.text() == "3 photos like a.jpg"

    window.search_field.chip.click()
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)
    assert window.model.search is None and not window.search_field.chip.isVisible()


def test_find_similar_from_the_viewer_goes_back_to_the_grid(qtbot, open_window):
    window = open_window()
    window.nav.show_photo(names(window).index("b.jpg"))

    window.similar_action.trigger()
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)

    assert window.pages.currentWidget().isAncestorOf(window.grid)
    assert names(window)[0] == "b.jpg"


def test_without_the_model_searching_offers_it_and_not_now_fetches_nothing(qtbot, open_window):
    window = open_window(installed=False)
    offered = []

    def answer():
        box = QApplication.activeModalWidget()
        offered.append(box.text())
        box.reject()

    QTimer.singleShot(100, answer)
    window.search_field.edit.setText("red")
    window.search_field.edit.returnPressed.emit()

    assert offered and "downloaded once" in offered[0]
    assert window.model.search is None
    assert not window.search.is_downloading() and window.search.download_future is None


def test_indexing_shows_in_the_status_bar(qtbot, open_window, monkeypatch):
    # Shown for a while after indexing ends: longer than the window takes to open on a
    # busy machine (#152), so the test does not hang on its speed
    monkeypatch.setattr(search_ui, "_KEEP_MS", 10 * TIMEOUT)
    window = open_window()

    assert window.search_status.isVisible()
    assert window.search_status.label.text() == "3 photos indexed for search"


def test_the_indexing_status_goes_away_once_it_has_been_read(qtbot, open_window, monkeypatch):
    monkeypatch.setattr(search_ui, "_KEEP_MS", 10 * TIMEOUT)
    window = open_window()
    status = window.search_status
    # Indexing ended: the status hides itself when its time is up, not before
    assert status._hide.isActive()
    status._hide.stop()
    assert status.isVisible()

    status._hide.timeout.emit()

    assert not status.isVisible()


def test_flags_narrow_a_search_and_keep_its_order(qtbot, open_window):
    from lumina.qt_models.library_model import HIDE

    window = open_window()
    type_search(qtbot, window, "green")
    ranked = names(window)
    window.grid.setCurrentIndex(window.model.index(0))

    window.reject_action.trigger()
    window.model.set_rejected(HIDE)

    assert names(window) == ranked[1:]
    assert window.status.text() == "2 photos match “green”  ·  1 hidden by flags"
    window.culling.undo_flags()
    assert names(window) == ranked


def test_a_search_typed_above_a_photo_shows_the_results_in_the_grid(qtbot, open_window):
    window = open_window()
    window.nav.show_photo(0)
    assert window.search_field.isVisible()

    type_search(qtbot, window, "green")

    assert window.pages.currentIndex() == 1
    assert names(window)[0] == "b.jpg"
    # Still typing: the field keeps the focus and its text
    assert window.search_field.edit.hasFocus() or not window.isActiveWindow()
    assert window.search_field.text() == "green"


def test_indexing_that_has_not_counted_yet_is_told_without_a_count():
    from lumina.core.dbtypes import RUNNING
    from lumina.qt_models.jobs import JobStatus
    from lumina.ui.search import describe_indexing

    status = JobStatus("", RUNNING, None, 0, None, None, (), 0)

    assert describe_indexing(status) == "Indexing for search"


def test_a_search_offers_its_own_order_and_gives_the_remembered_one_back(qtbot, open_window):
    from lumina.core.dbtypes import BY_NAME, RELEVANCE
    from lumina.ui import settings

    window = open_window()
    filters = window.filters
    filters.sort.setCurrentIndex(filters.sort.findData(BY_NAME))
    qtbot.waitUntil(lambda: names(window) == sorted(names(window)), timeout=TIMEOUT)

    type_search(qtbot, window, "green")
    ranked = names(window)
    assert ranked[0] == "b.jpg" and ranked != sorted(ranked)
    assert filters.sort_value() == (RELEVANCE, False)
    assert not filters.direction.isEnabled()

    # Another order for the matches, not remembered
    filters.sort.setCurrentIndex(filters.sort.findData(BY_NAME))
    filters.direction.click()
    qtbot.waitUntil(lambda: names(window) == sorted(ranked, reverse=True), timeout=TIMEOUT)
    assert settings.sort() == (BY_NAME, False)
    # And the best first again
    filters.sort.setCurrentIndex(filters.sort.findData(RELEVANCE))
    assert names(window) == ranked

    window.searching.end_search()
    qtbot.waitUntil(lambda: window.model.search is None, timeout=TIMEOUT)

    assert filters.sort.findData(RELEVANCE) < 0
    assert filters.sort_value() == (BY_NAME, False)
    qtbot.waitUntil(lambda: names(window) == sorted(ranked), timeout=TIMEOUT)
