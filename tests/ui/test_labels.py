"""Colour labels in the grid, the viewer and the Develop view: keys, the menu, the filter,
undo with the flags and stars, the dot."""

import os

import pytest
from conftest import TIMEOUT
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QMenu
from test_flags import choose, names, open_window, press

from lumina.core import db as dbm
from lumina.core.dbtypes import LABELS, NO_LABEL, REJECTED, UNFLAGGED
from lumina.core.smart import SmartQuery
from lumina.integration import style
from lumina.ui import flags, labels, settings, stars
from lumina.ui.window_common import GRID_ICONS

KEYS = {
    "red": Qt.Key.Key_6,
    "yellow": Qt.Key.Key_7,
    "green": Qt.Key.Key_8,
    "blue": Qt.Key.Key_9,
}


def stored(service):
    """{name: label} as the library has them."""
    service.settle()
    with dbm.Library(service.path) as library:
        return {os.path.basename(photo.path): photo.label for photo in library.photos()}


def pick(window, value):
    combo = window.filters.label
    index = next(n for n in range(combo.count()) if combo.itemData(n) == value)
    combo.setCurrentIndex(index)


def test_the_keys_label_the_chosen_photo_and_the_same_key_clears_it(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    first = window.model.name(0)
    choose(window, 0)

    for label, key in KEYS.items():
        press(qtbot, window.grid, key)
        assert window.model.label(0) == label and stored(service)[first] == label
        assert [n for n, a in window.label_actions.items() if a.isChecked()] == [label]

    press(qtbot, window.grid, KEYS["blue"])
    assert window.model.label(0) == NO_LABEL and stored(service)[first] == NO_LABEL
    assert window.model.rating(0) == 0


def test_purple_and_none_are_given_without_a_key(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    choose(window, 0, 2)

    window.label_actions["purple"].trigger()
    assert [window.model.label(row) for row in range(3)] == ["purple", "", "purple"]

    window.label_actions[NO_LABEL].trigger()
    assert [window.model.label(row) for row in range(3)] == ["", "", ""]


def test_the_photo_menu_has_the_labels(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    choose(window, 0)

    menu = window._photo_menu(in_grid=True)

    label = next(m for m in menu.findChildren(QMenu) if m.title() == "Label")
    assert [a.text() for a in label.actions() if a.text()] == [
        "Red Label",
        "Yellow Label",
        "Green Label",
        "Blue Label",
        "Purple Label",
        "No Label",
    ]


def test_the_label_filter_shows_one_colour_or_none(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    first, second, third = names(window)
    for row, label in enumerate(("red", "purple")):
        choose(window, row)
        window.label_actions[label].trigger()
    window.model.settle(None)

    pick(window, "red")
    assert names(window) == [first]
    pick(window, "purple")
    assert names(window) == [second]
    pick(window, NO_LABEL)
    assert names(window) == [third]
    assert window.filters.clear_button.isEnabled()
    window.filters.clear()
    assert names(window) == [first, second, third]


def test_a_photo_labelled_out_of_the_view_stays_until_the_user_moves_on(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    pick(window, NO_LABEL)
    middle = window.model.name(1)
    choose(window, 1)

    press(qtbot, window.grid, KEYS["green"])

    assert middle in names(window)
    press(qtbot, window.grid, Qt.Key.Key_Right)
    qtbot.waitUntil(lambda: middle not in names(window), timeout=TIMEOUT)


def test_a_smart_collection_keeps_the_label_none_too(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")

    for value in ("blue", NO_LABEL, None):
        pick(window, value)
        query = window.collecting._current_query()
        assert query == SmartQuery(label=value)
        window.filters.clear()
        window.filters.apply({"label": query.label})
        assert window.filters.label_value() == value
        assert window.model.label_filter == value


def test_labels_flags_and_stars_are_undone_in_one_order(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    first = window.model.name(0)
    choose(window, 0)
    press(qtbot, window.grid, Qt.Key.Key_X)
    press(qtbot, window.grid, KEYS["red"])
    press(qtbot, window.grid, KEYS["green"])

    press(qtbot, window.grid, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert window.model.label(0) == "red"
    assert "Label" in window.statusBar().currentMessage()
    press(qtbot, window.grid, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert window.model.label(0) == NO_LABEL and window.model.flag(0) == REJECTED
    press(qtbot, window.grid, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert window.model.flag(0) == UNFLAGGED

    for _ in range(3):
        window.redo_flag_action.trigger()
    assert window.model.label(0) == "green" and stored(service)[first] == "green"


def test_the_viewer_labels_the_photo_shown_says_so_and_steps_on_when_asked(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    first, second, _third = names(window)
    window.nav.show_photo(0)

    press(qtbot, window.viewer, KEYS["yellow"])
    assert window.title.text() == first and "Yellow label" in window.status.text()

    settings.set_advance_after_flag(True)
    press(qtbot, window.viewer, KEYS["yellow"])
    assert window.title.text() == first and "Yellow label" not in window.status.text()
    press(qtbot, window.viewer, KEYS["red"])
    assert window.title.text() == second


def test_the_develop_view_labels_the_photo_being_edited(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    with qtbot.waitSignal(window.session.image_ready, timeout=TIMEOUT):
        window.nav.show_develop(0)

    press(qtbot, window.develop, KEYS["blue"])

    assert window.model.label(0) == "blue"


# The dot


def painted(paint, side):
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    paint(painter, QRectF(0, 0, side, side))
    painter.end()
    return image


def covered(image):
    return {
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha()
    }


@pytest.mark.parametrize("label", LABELS)
def test_a_label_is_a_dot_of_its_colour(qapp, label):
    image = painted(lambda p, r: labels.paint_dot(p, r, label), 168)

    assert any(image.pixelColor(x, y) == labels.COLOURS[label] for x, y in covered(image))


def test_no_label_paints_nothing(qapp):
    assert not covered(painted(lambda p, r: labels.paint_dot(p, r, NO_LABEL), 168))


def test_the_dot_is_clear_of_the_flag_and_five_stars_on_the_smallest_thumbnail(qapp):
    side = style.px(GRID_ICONS["small"])
    dot = covered(painted(lambda p, r: labels.paint_dot(p, r, "red"), side))

    assert dot
    assert not dot & covered(painted(lambda p, r: flags.paint_badge(p, r, REJECTED), side))
    assert not dot & covered(painted(lambda p, r: stars.paint_stars(p, r, 5), side))


def test_a_labelled_cell_in_the_grid_has_the_dot(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    # Without an icon theme (CI has none) a cell has no picture, so no place for badges,
    # until its thumbnail is there
    for row in range(2):
        window.model.data(window.model.index(row), Qt.ItemDataRole.DecorationRole)
    qtbot.waitUntil(
        lambda: all(window.model.thumbnail_pixmap(row) is not None for row in range(2)),
        timeout=TIMEOUT,
    )
    choose(window, 0)
    window.label_actions["purple"].trigger()
    window.grid.clearSelection()

    def has_dot(row):
        shot = window.grid.viewport().grab(window.grid.visualRect(window.model.index(row)))
        image = shot.toImage()
        return any(
            image.pixelColor(x, y) == labels.COLOURS["purple"]
            for x in range(image.width())
            for y in range(image.height())
        )

    assert has_dot(0) and not has_dot(1)
