"""The merge filter: only merges, only HDR merges, only panoramas, only the photos that are
not merges, or all (#137). A virtual copy of a merge is that merge."""

from conftest import TIMEOUT, written
from PySide6.QtWidgets import QInputDialog
from test_flags import choose, open_window
from test_stacks import stack_all, wait_for_rows

from lumina.core import db as dbm
from lumina.core.dbtypes import HDR, PANORAMA, PICKED
from lumina.qt_models.library_model import DERIVED_ROLE, MERGED, NOT_MERGED


def cells(window):
    """(name, copy number) of every cell shown."""
    model = window.model
    return [(model.name(row), model.copy(row)) for row in range(model.rowCount())]


def merged_window(qtbot, service, drive, copy=False):
    """A window of three photos: a.jpg an HDR merge, b.jpg a panorama, c.dng neither;
    with `copy`, a.jpg's virtual copy is open beside it."""
    window = open_window(qtbot, service, drive / "Photos")
    service.settle()
    with dbm.Library(service.path) as library:
        photos = {p.path.rsplit("/", 1)[-1]: p for p in library.photos()}
        folder = library.folders()[0].id
        for name, kind in (("a.jpg", HDR), ("b.jpg", PANORAMA)):
            photo = photos[name]
            source = dbm.Source(photo.volume_key, f"source-of-{name}")
            job = library.add_derived_job(kind, "{}", [source], folder)
            library.set_derived_result(library.job(job).derived_id, photo.volume_key, photo.path)
    if copy:
        written(service.make_copy, photos["a.jpg"].id)
    window.model.refresh()
    qtbot.waitUntil(
        lambda: not window.model.is_loading() and kinds(window) == [HDR, PANORAMA, None],
        timeout=TIMEOUT,
    )
    if copy:
        window.model.toggle_copies(photos["a.jpg"].id)
        assert cells(window) == [("a.jpg", 0), ("a.jpg", 1), ("b.jpg", 0), ("c.dng", 0)]
    return window


def kinds(window):
    model = window.model
    return [model.data(model.index(row), DERIVED_ROLE) for row in range(model.rowCount())]


def choose_merge(window, which):
    combo = window.filters.merge
    combo.setCurrentIndex(combo.findData(which))


def test_each_merge_choice_shows_exactly_its_photos_and_a_copy_counts_as_its_merge(
    qtbot, service, drive
):
    window = merged_window(qtbot, service, drive, copy=True)
    hdr, hdr_copy, pano, plain = cells(window)

    choose_merge(window, MERGED)
    assert window.model.merge_filter == MERGED
    assert cells(window) == [hdr, hdr_copy, pano]
    choose_merge(window, HDR)
    assert cells(window) == [hdr, hdr_copy]
    choose_merge(window, PANORAMA)
    assert cells(window) == [pano]
    assert window.status.text() == "1 photo"
    choose_merge(window, NOT_MERGED)
    assert cells(window) == [plain]
    choose_merge(window, None)
    assert cells(window) == [hdr, hdr_copy, pano, plain]


def test_the_merge_filter_works_with_the_flag_and_rating_filters(qtbot, service, drive):
    window = merged_window(qtbot, service, drive)
    choose(window, 0, 2)
    window.culling.flag_photos(PICKED)
    choose(window, 1)
    window.culling.rate_photos(4)
    qtbot.waitUntil(
        lambda: window.model.flag(0) == PICKED and window.model.rating(1) == 4,
        timeout=TIMEOUT,
    )
    window.grid.clearSelection()
    window.model.settle(None)

    choose_merge(window, MERGED)
    window.browser.set_flag_filter(PICKED)
    assert cells(window) == [("a.jpg", 0)]
    choose_merge(window, NOT_MERGED)
    assert cells(window) == [("c.dng", 0)]
    # The panorama is not picked: the flags hide it, the merge filter the photo that is
    # not a merge
    choose_merge(window, MERGED)
    assert window.model.hidden_count() == 1
    window.browser.set_flag_filter(None)
    window.browser.set_rating_filter(3)
    assert cells(window) == [("b.jpg", 0)]
    choose_merge(window, HDR)
    assert cells(window) == []


def test_a_stack_follows_its_top_collapsed_or_open(qtbot, service, drive):
    window = merged_window(qtbot, service, drive)
    # The HDR merge on top, then the panorama and the photo that is not a merge
    stack_all(qtbot, window)
    wait_for_rows(qtbot, window, 1)
    assert cells(window) == [("a.jpg", 0)]

    choose_merge(window, MERGED)
    assert cells(window) == [("a.jpg", 0)]
    choose_merge(window, NOT_MERGED)
    assert cells(window) == []
    choose_merge(window, PANORAMA)
    assert cells(window) == []

    choose_merge(window, None)
    choose(window, 0)
    window.stacking.toggle_stacks()
    wait_for_rows(qtbot, window, 3)
    choose_merge(window, MERGED)
    assert cells(window) == [("a.jpg", 0), ("b.jpg", 0)]
    choose_merge(window, HDR)
    assert cells(window) == [("a.jpg", 0)]
    choose_merge(window, NOT_MERGED)
    assert cells(window) == []


def test_the_merge_filter_holds_when_the_rows_are_read_again(qtbot, service, drive):
    window = merged_window(qtbot, service, drive)
    choose_merge(window, PANORAMA)
    assert cells(window) == [("b.jpg", 0)]

    window.model.refresh()
    qtbot.waitUntil(lambda: not window.model.is_loading(), timeout=TIMEOUT)

    assert cells(window) == [("b.jpg", 0)]
    assert window.filters.merge_value() == PANORAMA


def test_clear_and_apply_set_the_merge_choice(qtbot, service, drive):
    window = merged_window(qtbot, service, drive)
    filters = window.filters

    filters.apply({"merge": HDR})
    assert filters.merge_value() == HDR and window.model.merge_filter == HDR
    assert filters.clear_button.isEnabled()
    filters.clear()
    assert filters.merge_value() is None and window.model.merge_filter is None
    assert not filters.clear_button.isEnabled()
    assert len(cells(window)) == 3
    # A value it does not know is all
    filters.apply({"merge": "something new"})
    assert filters.merge_value() is None


def test_a_smart_collection_saves_the_merge_choice(qtbot, service, drive, monkeypatch):
    window = merged_window(qtbot, service, drive)
    choose_merge(window, NOT_MERGED)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: ("Sources", True))

    window.collecting.new_smart_collection()
    window.service.flush()

    window.filters.clear()
    qtbot.waitUntil(lambda: window.model.rowCount() == 3, timeout=TIMEOUT)
    window.sidebar.select(None)
    smart = next(c.id for c in service.collections())
    window.sidebar.select_collection(smart)
    qtbot.waitUntil(lambda: window.model.rowCount() == 1, timeout=TIMEOUT)
    assert window.filters.merge_value() == NOT_MERGED
    assert cells(window) == [("c.dng", 0)]
