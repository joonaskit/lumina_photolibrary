"""The grid's order (#79): chosen in the filter row, sorted off the window's thread,
stacks and copies kept with their photo, a search's own order, and remembered."""

from dataclasses import replace

from conftest import TIMEOUT, written
from test_flags import choose, open_window

from lumina.core.dbtypes import BY_NAME, BY_RATING, BY_SIZE, BY_TIME, PICKED, PhotoRow
from lumina.qt_models.library_model import BLURRY, LibraryModel
from lumina.ui import settings
from lumina.ui.main_window import MainWindow


def row(n, name, taken, rating=0, stack=None, position=0, collapsed=True, sharpness=None):
    return PhotoRow(
        n,
        "k",
        f"p/{name}",
        f"c{n}",
        True,
        taken,
        rating=rating,
        stack=stack,
        stack_position=position,
        stack_collapsed=collapsed,
        sharpness=sharpness,
    )


def model_of(qtbot, service, rows):
    model = LibraryModel(service)
    model._loaded(model._generation, rows, True)
    return model


def shown(model):
    return [model.name(r) for r in range(model.rowCount())]


def sort(qtbot, model, key, descending=False):
    before = shown(model)
    model.set_sort(key, descending)
    # Sorted on a worker: the rows are as they were until it is done
    assert shown(model) == before
    qtbot.waitUntil(lambda: model.sort == (key, descending) and not model._querying)
    return model


def wait_for(qtbot, model, expected):
    qtbot.waitUntil(lambda: shown(model) == expected, timeout=TIMEOUT)


def test_the_model_sorts_off_the_window_thread_and_back(qtbot, service):
    model = model_of(
        qtbot,
        service,
        [
            row(1, "a.jpg", "2024-01-01", rating=1),
            row(2, "b.jpg", "2024-01-02", rating=5),
            row(3, "c.jpg", "2024-01-03", rating=3),
        ],
    )

    sort(qtbot, model, BY_RATING, True)
    wait_for(qtbot, model, ["b.jpg", "c.jpg", "a.jpg"])
    sort(qtbot, model, BY_NAME, True)
    wait_for(qtbot, model, ["c.jpg", "b.jpg", "a.jpg"])
    sort(qtbot, model, BY_TIME)
    wait_for(qtbot, model, ["a.jpg", "b.jpg", "c.jpg"])


def test_a_stack_sits_where_its_top_does_and_its_members_follow_in_their_order(qtbot, service):
    rows = [
        # A stack of three: its top has no stars, its members five and one
        row(1, "top.jpg", "2024-01-01", rating=0, stack=7, position=0),
        row(2, "five.jpg", "2024-01-02", rating=5, stack=7, position=1),
        row(3, "one.jpg", "2024-01-03", rating=1, stack=7, position=2),
        row(4, "three.jpg", "2024-01-04", rating=3),
    ]
    model = model_of(qtbot, service, rows)
    assert shown(model) == ["top.jpg", "three.jpg"]

    sort(qtbot, model, BY_RATING, True)
    wait_for(qtbot, model, ["three.jpg", "top.jpg"])

    opened = [r if r.stack is None else replace(r, stack_collapsed=False) for r in rows]
    model = model_of(qtbot, service, opened)
    sort(qtbot, model, BY_RATING, True)
    wait_for(qtbot, model, ["three.jpg", "top.jpg", "five.jpg", "one.jpg"])
    sort(qtbot, model, BY_RATING)
    wait_for(qtbot, model, ["top.jpg", "five.jpg", "one.jpg", "three.jpg"])


def test_a_flag_set_while_the_rows_are_sorted_is_kept(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    model = window.model
    choose(window, 0)

    model.set_sort(BY_NAME, True)
    window.culling.flag_photos(PICKED)

    wait_for(qtbot, model, ["c.dng", "b.jpg", "a.jpg"])
    assert model.flag(2) == PICKED


def test_the_blurry_filter_lists_flat_in_the_order(qtbot, service):
    model = model_of(
        qtbot,
        service,
        [
            row(1, "sharp.jpg", "2024-01-01", rating=0, stack=7, position=0, sharpness=90.0),
            row(2, "soft.jpg", "2024-01-02", rating=2, stack=7, position=1, sharpness=10.0),
            row(3, "softer.jpg", "2024-01-03", rating=4, stack=7, position=2, sharpness=5.0),
        ],
    )
    model.set_sharpness_filter(BLURRY)
    assert shown(model) == ["soft.jpg", "softer.jpg"]

    sort(qtbot, model, BY_RATING, True)

    wait_for(qtbot, model, ["softer.jpg", "soft.jpg"])


def test_a_sort_asked_for_while_the_rows_are_read_is_kept(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    model = window.model

    model.refresh()
    model.set_sort(BY_NAME, True)

    qtbot.waitUntil(lambda: not model.is_loading(), timeout=TIMEOUT)
    wait_for(qtbot, model, ["c.dng", "b.jpg", "a.jpg"])


def test_virtual_copies_follow_their_photo_in_any_order(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    photo = window.model.photo_id(0)
    written(service.make_copy, photo)
    window.model.toggle_copies(photo)
    qtbot.waitUntil(lambda: window.model.rowCount() == 4, timeout=TIMEOUT)

    window.filters.sort.setCurrentIndex(window.filters.sort.findData(BY_NAME))
    window.filters.direction.click()

    wait_for(qtbot, window.model, ["c.dng", "b.jpg", "a.jpg", "a.jpg"])
    assert [window.model.copy(r) for r in range(4)] == [0, 0, 0, 1]


def test_choosing_an_order_in_the_filter_row_sorts_and_flips(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    filters = window.filters
    assert filters.sort_value() == (BY_TIME, False)
    assert filters.direction.toolTip() == "Oldest first"
    choose(window, 1)
    window.culling.rate_photos(5)
    choose(window, 2)
    window.culling.rate_photos(2)
    qtbot.waitUntil(lambda: window.model.rating(2) == 2, timeout=TIMEOUT)

    # Rating starts with the most stars
    filters.sort.setCurrentIndex(filters.sort.findData(BY_RATING))

    assert filters.sort_value() == (BY_RATING, True)
    assert filters.direction.toolTip() == "Most stars first"
    wait_for(qtbot, window.model, ["b.jpg", "c.dng", "a.jpg"])
    filters.direction.click()
    assert filters.direction.toolTip() == "Fewest stars first"
    wait_for(qtbot, window.model, ["a.jpg", "c.dng", "b.jpg"])
    # The viewer steps in the grid's order
    window.nav.show_photo(0)
    window.nav.step(1)
    assert window.title.text() == "c.dng"


def test_the_order_is_remembered_and_clear_leaves_it(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    filters = window.filters
    filters.sort.setCurrentIndex(filters.sort.findData(BY_SIZE))
    filters.direction.click()
    assert filters.sort_value() == (BY_SIZE, False)

    filters.clear()

    assert filters.sort_value() == (BY_SIZE, False)
    assert settings.sort() == (BY_SIZE, False)
    again = MainWindow(service)
    qtbot.addWidget(again)
    assert again.filters.sort_value() == (BY_SIZE, False)
    assert again.model.sort == (BY_SIZE, False)


def test_a_stored_order_that_is_not_one_is_by_time():
    settings._settings().setValue("grid/sort", "colour")

    assert settings.sort() == (BY_TIME, False)
