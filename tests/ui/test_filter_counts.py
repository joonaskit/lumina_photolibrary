"""The counts in the filters' open lists (#80): each is the number of cells the grid shows
when that choice is made, with the other filters as they are."""

import random

from conftest import TIMEOUT
from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QStyleOptionViewItem
from test_flags import choose, open_window

from lumina.core.dbtypes import HDR, PANORAMA, PICKED, REJECTED, UNFLAGGED, PhotoRow
from lumina.qt_models import filtering
from lumina.qt_models.filtering import BLURRY, EDITED, MERGED, NOT_MERGED, NOT_RATED, UNEDITED
from lumina.qt_models.library_model import HIDE, SHOW, LibraryModel
from lumina.ui.filters import COUNT_ROLE, FilterBar

PATHS = {
    1: "Places > Finland > Helsinki",
    2: "Places > Finland",
    3: "Places > Sweden",
    4: "People",
}
CHOICES = {
    "year": [None, "2023", "2024"],
    "camera": [None, "R5", "90D"],
    "lens": [None, "RF 50", "EF 35"],
    "flag": [None, PICKED, UNFLAGGED, REJECTED],
    "rating": [None, 1, 2, 3, 4, 5, NOT_RATED],
    "label": [None, "red", "purple", ""],
    "edit": [None, EDITED, UNEDITED],
    "merge": [None, MERGED, HDR, PANORAMA, NOT_MERGED],
    "sharpness": [None, BLURRY],
    "keyword": [None, "Places", "Places > Finland", "Places > Finland > Helsinki", "People"],
}
ATTRIBUTES = {
    "year": "shot_filter",
    "camera": "shot_filter",
    "lens": "shot_filter",
    "flag": "flag_filter",
    "rating": "rating_filter",
    "label": "label_filter",
    "edit": "edit_filter",
    "merge": "merge_filter",
    "sharpness": "sharpness_filter",
    "keyword": "keyword_filter",
}


def random_rows(count=240):
    pick = random.Random(80).choice
    rows = []
    for n in range(count):
        # Runs of four: every other run a stack, open or collapsed
        run = n // 4
        stacked = run % 2 == 0
        rows.append(
            PhotoRow(
                n + 1,
                "uuid:A",
                f"p/{n:04}.jpg",
                f"c{n}",
                True,
                f"{pick(['2023', '2024'])}-05-01 10:00:00",
                edited=pick([None, 1.0]),
                flag=pick([PICKED, UNFLAGGED, REJECTED]),
                rating=pick([0, 0, 1, 3, 5]),
                label=pick(["", "", "red", "purple"]),
                keywords=pick([(), (1,), (2,), (3,), (4,), (1, 3), (2, 4)]),
                copies=pick([0, 0, 2]),
                stack=run if stacked else None,
                stack_position=n % 4,
                stack_collapsed=run % 4 == 0,
                sharpness=pick([None, 10.0, 100.0]),
                derived=pick([None, None, HDR, PANORAMA]),
                model=pick(["R5", "90D", None]),
                lens=pick(["RF 50", "EF 35", None]),
            )
        )
    return rows


def set_filters(model, chosen):
    model.shot_filter = (chosen["year"], chosen["camera"], chosen["lens"])
    for name, attribute in ATTRIBUTES.items():
        if attribute != "shot_filter":
            setattr(model, attribute, chosen[name])


def test_every_choice_counts_the_cells_the_model_shows_with_it(make_service, monkeypatch):
    service = make_service(start=False)
    service.keyword_paths = PATHS
    monkeypatch.setattr(service, "edit_times", lambda _photo: {0: 1.0, 1: 1.0, 2: 1.0})
    model = LibraryModel(service)
    rows = random_rows()
    model._take_rows(rows)
    model._copies_open = {row.id for row in rows if row.id % 3 == 0}
    nothing = dict.fromkeys(CHOICES)
    scenarios = [
        {},
        {"flag": PICKED, "rating": 1},
        {"label": "red", "edit": EDITED},
        {"label": ""},
        {"keyword": "Places > Finland", "merge": NOT_MERGED},
        {"year": "2024", "camera": "R5"},
        {"sharpness": BLURRY},
        {"edit": EDITED, "lens": "RF 50"},
    ]
    for rejected, ranked in ((SHOW, None), (HIDE, None), (SHOW, [row.id for row in rows[::2]])):
        model.rejected, model._ranked = rejected, ranked
        for scenario in scenarios:
            chosen = {**nothing, **scenario}
            set_filters(model, chosen)
            counts = filtering.count(*model._count_arguments())
            for name, values in CHOICES.items():
                for value in values:
                    set_filters(model, {**chosen, name: value})
                    key = value.casefold() if name == "keyword" and value else value
                    assert counts[name].get(key, 0) == len(model._compose()), (
                        rejected,
                        ranked is not None,
                        scenario,
                        name,
                        value,
                    )


def shown(combo, value):
    """The text of the choice `value` as the open list draws it."""
    index = combo.model().index(combo.findData(value), 0)
    option = QStyleOptionViewItem()
    combo.itemDelegate().initStyleOption(option, index)
    return option.text


def count_of(combo, value):
    return combo.itemData(combo.findData(value), COUNT_ROLE)


def test_the_open_list_shows_counts_and_the_closed_combo_does_not(qtbot):
    bar = FilterBar()
    qtbot.addWidget(bar)
    bar.set_choices(["2024"], ["R5"], ["RF 50"])
    width = bar.sizeHint().width()
    counts = {name: {} for name in CHOICES}
    counts["flag"] = {None: 1234567, PICKED: 48}
    counts["keyword"] = {"people": 3}
    bar.set_counts(counts)

    assert shown(bar.flag, PICKED) == "Thumbs up (48)"
    assert shown(bar.flag, REJECTED) == "Thumbs down (0)"
    assert bar.flag.currentText() == "All flags"
    # Grouped as the locale does it, if it does
    assert shown(bar.flag, None) == f"All flags ({QLocale().toString(1234567)})"
    assert bar.sizeHint().width() == width
    # The open list has room for them
    assert bar.flag.view().minimumWidth() >= bar.flag.view().sizeHintForColumn(0)

    # Choices made again keep their counts
    bar.set_keywords(["People"])
    assert count_of(bar.keyword, "People") == 3


def test_the_counts_follow_a_flag_and_a_scan(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    flag = window.filters.flag
    qtbot.waitUntil(lambda: count_of(flag, None) == 3, timeout=TIMEOUT)
    assert count_of(flag, PICKED) == 0

    choose(window, 0)
    window.culling.flag_photos(PICKED)
    qtbot.waitUntil(lambda: count_of(flag, PICKED) == 1, timeout=TIMEOUT)

    (drive / "Photos" / "d.jpg").write_bytes((drive / "Photos" / "a.jpg").read_bytes())
    with qtbot.waitSignal(service.job_ended, timeout=TIMEOUT):
        service.add_folder(drive / "Photos")
    qtbot.waitUntil(lambda: count_of(flag, None) == 4, timeout=TIMEOUT)


def test_a_year_is_chosen_without_reading_the_rows_again(qtbot, service, drive):
    window = open_window(qtbot, service, drive / "Photos")
    year = window.filters.year
    qtbot.waitUntil(lambda: count_of(year, None) == 3, timeout=TIMEOUT)
    generation = window.model._generation
    year.setCurrentIndex(1)

    assert window.model._generation == generation
    assert window.model.rowCount() == count_of(year, year.currentData())
    assert window.model.filter.year is None
    assert not window.browser.shows_everything()
