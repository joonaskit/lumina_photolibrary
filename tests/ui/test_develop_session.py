import json
import os

import numpy as np
import pytest
from conftest import TIMEOUT
from PySide6.QtGui import QImage

from lumina.core.edit import session as _session
from lumina.core.edit import styles
from lumina.core.edit.export_options import ExportOptions
from lumina.core.edit.params import Basic, Matte, Params
from lumina.qt_models import develop
from lumina.qt_models.develop import DevelopSession


@pytest.fixture
def library(service, drive, qtbot):
    with qtbot.waitSignal(service.job_ended, timeout=TIMEOUT):
        service.add_folder(drive / "Photos")
    return service


@pytest.fixture
def photo(library):
    row = next(p for p in library.db.photos() if p.path.endswith("a.jpg"))
    return row.id, library.resolve(row.volume_key, row.path)


@pytest.fixture
def session(library, photo, qtbot):
    made = DevelopSession(library)
    with qtbot.waitSignal(made.image_ready, timeout=TIMEOUT):
        made.open(*photo)
    yield made
    made.close()


def mean(image):
    bits = image.constBits()
    return np.frombuffer(bits, np.uint8, image.sizeInBytes()).mean()


def test_opening_renders_the_photo_with_a_histogram(library, photo, qtbot):
    session = DevelopSession(library)
    opened, ready = [], []
    session.opened.connect(lambda *size: opened.append(size))
    session.image_ready.connect(lambda *args: ready.append(args))

    session.open(*photo)
    qtbot.waitUntil(lambda: bool(ready), timeout=TIMEOUT)

    assert opened == [(300, 200)]
    image, histogram, kind = ready[0]
    assert kind == develop.SCREEN
    assert (image.width(), image.height()) == (300, 200)
    assert histogram.shape == (4, 256) and histogram[0].sum() == 300 * 200
    session.close()


def test_a_moving_control_renders_small_and_saves_nothing(session, library, photo, qtbot):
    with qtbot.waitSignal(session.image_ready, timeout=TIMEOUT) as ready:
        session.preview(Params(exposure=1.0))

    assert ready.args[2] == develop.PROXY
    assert library.edit_json(photo[0]) is None
    assert not session.can_undo()


def test_a_commit_saves_and_can_be_undone_and_redone(session, library, photo, qtbot):
    brighter = Params(exposure=1.0)
    session.commit(brighter)

    assert json.loads(library.edit_json(photo[0]))["exposure"] == 1.0
    assert session.can_undo() and not session.can_redo()
    session.undo()
    assert library.edit_json(photo[0]) is None
    assert session.params == Params()
    session.redo()
    assert session.params == brighter
    assert json.loads(library.edit_json(photo[0]))["exposure"] == 1.0


def test_a_new_change_after_undo_drops_the_redo(session):
    session.commit(Params(exposure=1.0))
    session.undo()

    session.commit(Params(exposure=-1.0))

    assert not session.can_redo()


def test_reset_goes_back_to_the_original_as_one_step(session, library, photo):
    session.commit(Params(exposure=1.0, matte=Matte(black=0.1)))

    session.reset()

    assert library.edit_json(photo[0]) is None
    session.undo()
    assert session.params.matte.black == 0.1


def test_the_newest_look_is_rendered_and_old_ones_are_skipped(session, qtbot):
    shown = []
    session.image_ready.connect(lambda image, _h, kind: shown.append((mean(image), kind)))

    for step in range(20):
        session.preview(Params(exposure=-2 + step * 0.2))
    session.commit()
    qtbot.waitUntil(lambda: bool(shown) and shown[-1][1] == develop.SCREEN, timeout=TIMEOUT)

    # Far fewer renders than moves, and the last one is the last look
    assert len(shown) < 15
    final = Params(exposure=-2 + 19 * 0.2)
    assert session.params == final
    assert shown[-1][0] > shown[0][0]


def test_an_edit_reopened_is_where_it_was_left(session, library, photo, qtbot):
    session.commit(Params(exposure=0.5))
    session.close()

    again = DevelopSession(library)
    with qtbot.waitSignal(again.image_ready, timeout=TIMEOUT):
        again.open(*photo)

    assert again.params == Params(exposure=0.5)
    again.close()


def test_presets_save_sections_and_apply_over_another_edit(session):
    session.commit(Params(exposure=1.0, matte=Matte(black=0.1, shadow_desaturation=0.5)))
    session.save_preset("Faded", ["matte"])
    session.commit(Params(exposure=-0.5))

    session.apply_preset("Faded")

    assert session.presets() == ["Faded"]
    assert session.params.exposure == -0.5
    assert session.params.matte == Matte(black=0.1, shadow_desaturation=0.5)
    session.undo()
    assert session.params == Params(exposure=-0.5)


def preset_file(path, name, look):
    path.write_text(
        json.dumps({"kind": "lumina-preset", "name": name, "look": look}),
        encoding="utf-8",
    )
    return path


def test_import_presets_leaves_the_source_and_saves_the_document(session, tmp_path, qtbot):
    source = preset_file(tmp_path / "theirs.lpreset", "Theirs", {"version": 13, "exposure": 0.3})
    before = source.read_bytes()

    session.import_presets([source], ask=lambda _name: pytest.fail("no clash"))
    qtbot.waitUntil(lambda: session.presets() == ["Theirs"], timeout=TIMEOUT)

    assert source.read_bytes() == before
    assert json.loads(session.service.preset("Theirs")) == {"version": 13, "exposure": 0.3}


def test_an_unreadable_preset_import_names_its_file_and_imports_the_others(
    session, tmp_path, qtbot
):
    bad = tmp_path / "bad.lpreset"
    bad.write_text("{", encoding="utf-8")
    good = preset_file(tmp_path / "good.lpreset", "Good", {"version": 13, "exposure": 0.3})

    with qtbot.waitSignal(session.preset_file_failed, timeout=TIMEOUT) as failed:
        session.import_presets([bad, good], ask=lambda _name: pytest.fail("no clash"))

    assert str(bad) in failed.args[0]
    qtbot.waitUntil(lambda: session.presets() == ["Good"], timeout=TIMEOUT)


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("replace", {"Mine": 0.8}),
        ("keep", {"Mine": 0.1, "Mine 2": 0.8}),
        ("skip", {"Mine": 0.1}),
    ],
)
def test_an_imported_preset_with_a_name_taken_asks(session, tmp_path, qtbot, answer, expected):
    session.commit(Params(exposure=0.1))
    session.save_preset("Mine", ["exposure"])
    qtbot.waitUntil(lambda: session.presets() == ["Mine"], timeout=TIMEOUT)
    source = preset_file(tmp_path / "new.lpreset", "Mine", {"version": 13, "exposure": 0.8})
    asked = []

    def ask(name):
        asked.append(name)
        return answer

    session.import_presets([source], ask=ask)
    qtbot.waitUntil(lambda: bool(asked), timeout=TIMEOUT)

    def documents():
        return {
            name: json.loads(session.service.preset(name))["exposure"] for name in session.presets()
        }

    qtbot.waitUntil(lambda: documents() == expected, timeout=TIMEOUT)
    assert asked == ["Mine"]
    if answer == "skip":
        qtbot.wait(100)
        assert documents() == expected


def test_keep_both_numbers_preset_names(session, tmp_path, qtbot):
    session.commit(Params(exposure=0.1))
    session.save_preset("Mine", ["exposure"])
    qtbot.waitUntil(lambda: session.presets() == ["Mine"], timeout=TIMEOUT)
    first = preset_file(tmp_path / "first.lpreset", "Mine", {"version": 13, "exposure": 0.8})
    second = preset_file(tmp_path / "second.lpreset", "Mine", {"version": 13, "exposure": 0.9})
    asked = []

    session.import_presets([first, second], ask=lambda name: asked.append(name) or "keep")
    qtbot.waitUntil(lambda: session.presets() == ["Mine", "Mine 2", "Mine 3"], timeout=TIMEOUT)

    assert asked == ["Mine", "Mine"]


def test_exporting_a_preset_never_replaces_a_file_unless_chosen(session, tmp_path, qtbot):
    session.commit(Params(basic=Basic(contrast=25)))
    session.save_preset("Sepia", ["basic"])
    qtbot.waitUntil(lambda: session.presets() == ["Sepia"], timeout=TIMEOUT)
    target = tmp_path / "out.lpreset"
    target.write_text("theirs", encoding="utf-8")

    with qtbot.waitSignal(session.preset_file_failed, timeout=TIMEOUT) as failed:
        session.export_preset("Sepia", str(target))
    assert str(target) in failed.args[0]
    assert target.read_text() == "theirs"

    session.export_preset("Sepia", str(target), replace=True)
    qtbot.waitUntil(lambda: target.read_text() != "theirs", timeout=TIMEOUT)
    data = json.loads(target.read_text())
    assert data["kind"] == "lumina-preset"
    assert data["name"] == "Sepia"
    assert data["look"]["basic"]["contrast"] == 25


def test_exporting_several_presets_numbers_names_and_leaves_existing_files(
    session, tmp_path, qtbot
):
    session.commit(Params(exposure=0.3))
    session.save_preset("Mine", ["exposure"])
    session.commit(Params(exposure=0.6))
    session.save_preset("Other", ["exposure"])
    qtbot.waitUntil(lambda: session.presets() == ["Mine", "Other"], timeout=TIMEOUT)
    folder = tmp_path / "exports"
    folder.mkdir()
    existing = folder / "mine.lpreset"
    existing.write_text("theirs", encoding="utf-8")

    session.export_presets(str(folder))
    qtbot.waitUntil(
        lambda: (folder / "mine-2.lpreset").exists() and (folder / "other.lpreset").exists(),
        timeout=TIMEOUT,
    )

    assert existing.read_text() == "theirs"
    assert json.loads((folder / "mine-2.lpreset").read_text())["name"] == "Mine"
    assert json.loads((folder / "other.lpreset").read_text())["name"] == "Other"


def test_export_writes_the_edited_photo(session, tmp_path, qtbot):
    destination = tmp_path / "out.jpg"
    session.commit(Params(rotate=1))

    with qtbot.waitSignal(session.exported, timeout=TIMEOUT) as done:
        session.export(destination, ExportOptions())

    assert done.args == [str(destination), None]
    from PIL import Image

    with Image.open(destination) as image:
        assert image.size == (200, 300)


def test_export_tells_when_the_file_appeared_and_keeps_it(session, tmp_path, qtbot):
    destination = tmp_path / "out.jpg"
    destination.write_bytes(b"someone else's")

    with qtbot.waitSignal(session.export_exists, timeout=TIMEOUT):
        session.export(destination, ExportOptions())

    assert destination.read_bytes() == b"someone else's"


def test_an_edit_from_a_newer_lumina_is_not_opened_or_overwritten(library, photo, qtbot):
    newer = json.dumps({"version": 99, "exposure": 1})
    library.save_edit(photo[0], newer)
    session = DevelopSession(library)

    with qtbot.waitSignal(session.failed, timeout=TIMEOUT):
        session.open(*photo)
    session.commit(Params(exposure=2.0))

    assert not session.is_open()
    assert library.edit_json(photo[0]) == newer


def test_saving_tells_the_grid(session, library, qtbot):
    with qtbot.waitSignal(library.edits_changed, timeout=TIMEOUT):
        session.commit(Params(exposure=1.0))


def test_export_is_a_job_rendered_from_the_develop_process(
    session, library, tmp_path, qtbot, monkeypatch
):
    from lumina.core import db as dbm
    from lumina.qt_models import exporting, workers

    lanes = []
    call = workers.call

    def recording(lane, fn, *args, **kwargs):
        lanes.append(lane)
        return call(lane, fn, *args, **kwargs)

    monkeypatch.setattr(exporting.workers, "call", recording)
    ended = []
    session.exporter.ended.connect(lambda job, status: ended.append(job))
    session.commit(Params(exposure=0.5))
    destination = tmp_path / "out.jpg"

    with qtbot.waitSignal(session.exported, timeout=TIMEOUT) as done:
        session.export(destination, ExportOptions())

    assert done.args == [str(destination), None]
    # From the decode held there: not decoded again in another process
    assert lanes == [workers.DEVELOP]
    job = library.db.job(ended[0])
    assert (job.kind, job.state, job.done) == (dbm.EXPORT, dbm.DONE, 1)


def test_a_photo_closed_before_its_export_runs_is_decoded_for_it(library, photo, tmp_path, qtbot):
    session = DevelopSession(library)
    with qtbot.waitSignal(session.image_ready, timeout=TIMEOUT):
        session.open(*photo)
    session.commit(Params(rotate=1))
    destination = tmp_path / "closed.jpg"

    with qtbot.waitSignal(session.exported, timeout=TIMEOUT) as done:
        session.export(destination, ExportOptions())
        session.close()

    assert done.args == [str(destination), None]
    from PIL import Image

    with Image.open(destination) as image:
        assert image.size == (200, 300)


def rgb(image):
    """A copy of a QImage's pixels: rows of (red, green, blue)."""
    image = image.convertToFormat(image.Format.Format_RGB888)
    rows = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
    rows = rows.reshape(image.height(), image.bytesPerLine())[:, : image.width() * 3]
    return rows.reshape(image.height(), image.width(), 3).copy()


def settled(session, qtbot, change):
    """The last render after `change`, once no render runs or waits: (image, histogram,
    kind)."""
    shown = []

    def keep(*args):
        shown.append(args)

    session.image_ready.connect(keep)
    change()
    qtbot.waitUntil(lambda: bool(shown) and not session._busy, timeout=TIMEOUT)
    session.image_ready.disconnect(keep)
    return shown[-1]


def test_the_clipping_warning_is_painted_on_the_renders_and_not_in_the_histogram(session, qtbot):
    image, plain_histogram, _kind = settled(
        session, qtbot, lambda: session.commit(Params(exposure=5.0))
    )
    plain = rgb(image)
    changes = []
    session.clipping_changed.connect(changes.append)

    image, histogram, kind = settled(session, qtbot, lambda: session.set_clipping(True))

    assert changes == [True] and session.is_clipping()
    assert kind == develop.SCREEN
    # The histogram is of the photo, not of the warning
    assert np.array_equal(histogram, plain_histogram)
    # Five stops up, much of it is at the top: painted red there, as it was elsewhere
    clipped = (plain == 255).any(axis=2)
    assert clipped.mean() > 0.1
    warned = rgb(image)
    assert (warned[clipped] == (255, 0, 0)).all()
    kept = ~clipped & (plain > 0).any(axis=2)
    assert np.array_equal(warned[kept], plain[kept])
    # A moving control keeps it
    with qtbot.waitSignal(session.image_ready, timeout=TIMEOUT) as moved:
        session.preview(Params(exposure=6.0))
    assert moved.args[2] == develop.PROXY
    assert (rgb(moved.args[0]) == (255, 0, 0)).all(axis=2).mean() > 0.1

    settled(session, qtbot, lambda: session.commit(Params(exposure=5.0)))
    image, _histogram, _kind = settled(session, qtbot, lambda: session.set_clipping(False))
    assert changes == [True, False]
    assert np.array_equal(rgb(image), plain)
    # Asked for as it already is: no change, nothing rendered
    session.set_clipping(False)
    assert changes == [True, False] and not session._busy


# The history list and snapshots (#83)


def test_going_back_in_the_history_list_is_that_many_undos(session, qtbot):
    steps = [Params(exposure=0.5), Params(exposure=0.5, tint=4), Params(exposure=1.0, tint=4)]
    for params in steps:
        session.commit(params)
    names, shown = session.history()
    assert names == ["Opened", "Exposure +0.50", "Tint +4", "Exposure +1.00"]
    assert shown == 3

    session.go_to(1)

    assert session.params == steps[0]
    assert session.history() == (names, 1)
    assert session.can_redo()
    # Redo still brings back what came after, one at a time
    session.redo()
    assert session.params == steps[1]
    session.go_to(3)
    assert session.params == steps[2] and not session.can_redo()
    session.go_to(0)
    assert session.params == Params()
    # A new change after going back drops what came after, as after an undo
    session.commit(Params(temperature=7))
    assert session.history() == (["Opened", "Temperature +7"], 1)


def test_going_back_is_the_same_as_undoing(session):
    for params in (Params(exposure=0.5), Params(tint=4), Params(exposure=1.0, tint=4)):
        session.commit(params)
    session.go_to(1)
    by_list = (session.params, session.history(), session.can_redo())
    session.go_to(3)

    session.undo()
    session.undo()

    assert (session.params, session.history(), session.can_redo()) == by_list


def test_a_snapshot_round_trips_through_the_library_and_a_restart(
    session, library, photo, qtbot, tmp_path
):
    from lumina.core.db import Library

    warm = Params(temperature=25, exposure=0.3)
    session.commit(warm)
    with qtbot.waitSignal(session.snapshots_changed, timeout=TIMEOUT):
        session.save_snapshot("Warm")
    session.commit(Params(exposure=-1.0))

    (snapshot,) = session.snapshots()
    assert snapshot.name == "Warm"
    session.apply_snapshot(snapshot)
    assert session.params == warm
    # One step to undo
    session.undo()
    assert session.params == Params(exposure=-1.0)

    library.settle()
    with Library(tmp_path / "library.sqlite3") as reopened:
        (kept,) = reopened.snapshots(photo[0])
    assert kept.name == "Warm" and kept.params == warm.to_json()

    with qtbot.waitSignal(session.snapshots_changed, timeout=TIMEOUT):
        session.delete_snapshot(snapshot)
    assert session.snapshots() == []


# A style's amount, hover and previews (#163)


def test_a_drag_of_a_style_s_amount_is_one_step_to_undo(session, library, photo):
    before = Params(exposure=0.5)
    session.commit(before)
    session.apply_style("Faded")
    full = session.params

    for amount in (0.9, 0.5, 0.2):
        session.preview_style_amount(amount)
    session.set_style_amount(0.2)
    session.preview_style_amount(0.6)
    session.set_style_amount(0.6)

    assert session.params == styles.blend(before, full, 0.6)
    assert json.loads(library.edit_json(photo[0]))["matte"]["black"] == pytest.approx(
        full.matte.black * 0.6
    )
    assert len(session.history()[0]) == 3
    session.undo()
    assert session.params == before
    assert session.style_link() is None


def test_amount_0_is_the_edit_before_the_style_and_no_step(session, library, photo):
    session.apply_style("Sepia")

    session.set_style_amount(0)

    assert session.params == Params()
    assert not session.can_undo()
    assert library.edit_json(photo[0]) is None
    # Up again: one step once more
    session.set_style_amount(1)
    assert session.params.monochrome.enabled and len(session.history()[0]) == 2


def test_any_other_change_ends_the_link_to_the_style(session):
    links = []
    session.style_linked.connect(links.append)
    session.apply_style("Faded")
    assert session.style_link() == ("Faded", 1.0)

    session.preview(session.params.with_changes(exposure=1.0))

    assert session.style_link() is None and links == [("Faded", 1.0), None]
    # The slider can no longer change anything
    params = session.params
    session.set_style_amount(0.3)
    assert session.params == params


def test_hovering_a_style_shows_it_without_changing_the_edit(session, library, photo, qtbot):
    with qtbot.waitSignal(session.image_ready, timeout=TIMEOUT) as shown:
        session.hover_style("B&W neutral")
    image = shown.args[0].convertToFormat(QImage.Format.Format_RGB888)
    pixel = image.pixelColor(image.width() // 2, image.height() // 2)
    assert pixel.red() == pixel.green() == pixel.blue()

    with qtbot.waitSignal(session.image_ready, timeout=TIMEOUT):
        session.hover_style(None)

    assert session.params == Params()
    assert not session.can_undo() and len(session.history()[0]) == 1
    assert library.edit_json(photo[0]) is None


def test_the_previews_are_one_per_style_rendered_at_low_priority_off_the_window_s_thread(
    session, qtbot, monkeypatch
):
    asked = []
    submit = develop.workers.submit

    def recording(fn, *args, **kwargs):
        if fn is _session.render_small:
            asked.append((kwargs["lane"], kwargs["priority"]))
        return submit(fn, *args, **kwargs)

    monkeypatch.setattr(develop.workers, "submit", recording)
    ready = {}
    session.style_preview_ready.connect(lambda name, image: ready.setdefault(name, image))

    session.set_previews_wanted(True)
    qtbot.waitUntil(lambda: len(ready) == len(styles.STYLES), timeout=TIMEOUT)

    assert set(ready) == {style.name for style in styles.STYLES}
    assert set(asked) == {(develop.workers.DEVELOP, develop.workers.LATER)}
    assert len(asked) == len(styles.STYLES)
    assert max(ready["Faded"].width(), ready["Faded"].height()) <= develop.PREVIEW_SIDE
    # A change of the look alone changes no preview: a style replaces the look
    session.commit(Params(basic=Basic(contrast=40)))
    qtbot.wait(develop._PREVIEW_DELAY_MS * 2)
    assert len(asked) == len(styles.STYLES)
    # Any other change renders them again
    session.commit(Params(exposure=1.0))
    qtbot.waitUntil(lambda: len(asked) == 2 * len(styles.STYLES), timeout=TIMEOUT)
    session.set_previews_wanted(False)


# The user's own styles, as files (#170)


@pytest.fixture
def folder(session, tmp_path):
    """The session's styles folder, under tmp_path."""
    session.styles_folder = tmp_path / "styles"
    return session.styles_folder


def style_file(path, name, contrast, **look):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "kind": "lumina-style",
        "name": name,
        "description": f"{name}'s look",
        "look": {"version": 13, "basic": {"contrast": contrast}, **look},
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def reload(session, qtbot):
    with qtbot.waitSignal(session.style_errors, timeout=TIMEOUT) as errors:
        session.reload_styles()
    return errors.args[0]


def wait_written(session, qtbot, folder, count):
    qtbot.waitUntil(
        lambda: folder.is_dir() and len(list(folder.glob("*.lstyle"))) == count,
        timeout=TIMEOUT,
    )
    reload(session, qtbot)


def test_a_style_added_to_the_folder_by_hand_shows_after_a_reload(session, folder, qtbot):
    assert reload(session, qtbot) == []
    style_file(folder / "mine.lstyle", "Punchy", 40)
    (folder / "broken.lstyle").write_text("nope", encoding="utf-8")

    with qtbot.waitSignal(session.styles_changed, timeout=TIMEOUT):
        session.reload_styles()

    names = [name for name, _description, mine in session.styles() if mine]
    assert names == ["Punchy"]
    assert reload(session, qtbot) == [
        f"{folder / 'broken.lstyle'}: can't be read (Expecting value: line 1 column 1 (char 0))"
    ]
    session.apply_style("Punchy")
    assert session.params.basic.contrast == 40
    assert session.style_link() == ("Punchy", 1.0)


def test_a_style_named_as_a_built_in_one_is_kept_and_marked(session, folder, qtbot):
    style_file(folder / "faded.lstyle", "Faded", 10)
    style_file(folder / "faded-2.lstyle", "Faded", 20)
    reload(session, qtbot)

    names = [name for name, _description, _mine in session.styles()]
    assert names.count("Faded") == 1
    assert "Faded (mine)" in names
    assert "Faded (mine, faded.lstyle)" in names
    session.apply_style("Faded (mine)")
    assert session.params.basic.contrast == 20


def test_import_copies_a_file_leaving_it_as_it_was(session, folder, qtbot, tmp_path):
    source = style_file(tmp_path / "elsewhere" / "theirs.json", "Theirs", 15)
    before = source.read_bytes()

    session.import_styles([source], ask=lambda _name: pytest.fail("no clash"))
    wait_written(session, qtbot, folder, 1)

    assert source.read_bytes() == before
    assert [name for name, _d, mine in session.styles() if mine] == ["Theirs"]
    (copied,) = folder.glob("*.lstyle")
    assert copied.name == "theirs.lstyle"


def test_an_unreadable_import_fails_naming_its_file(session, folder, qtbot, tmp_path):
    bad = tmp_path / "bad.lstyle"
    bad.write_text("{", encoding="utf-8")

    with qtbot.waitSignal(session.style_file_failed, timeout=TIMEOUT) as failed:
        session.import_styles([bad], ask=lambda _name: "keep")

    assert str(bad) in failed.args[0]
    assert not folder.exists()


@pytest.mark.parametrize(
    "answer, contrasts",
    [
        ("replace", [30]),
        ("keep", [10, 30]),
        ("skip", [10]),
    ],
)
def test_an_import_with_a_name_taken_asks(session, folder, qtbot, tmp_path, answer, contrasts):
    style_file(folder / "mine.lstyle", "Mine", 10)
    reload(session, qtbot)
    source = style_file(tmp_path / "new.lstyle", "Mine", 30)
    asked = []

    def ask(name):
        asked.append(name)
        return answer

    def found():
        return sorted(
            json.loads(p.read_text())["look"]["basic"]["contrast"] for p in folder.glob("*.lstyle")
        )

    session.import_styles([source], ask=ask)
    qtbot.waitUntil(lambda: bool(asked), timeout=TIMEOUT)
    qtbot.waitUntil(lambda: found() == contrasts, timeout=TIMEOUT)
    qtbot.wait(100)

    assert asked == ["Mine"]
    assert found() == contrasts


def test_the_look_is_saved_as_a_style_without_the_photo_s_own_settings(session, folder, qtbot):
    session.commit(Params(exposure=1.5, basic=Basic(contrast=25), matte=Matte(black=0.1)))

    session.save_style("Saved", "Soft", ask=lambda _name: pytest.fail("no clash"))
    wait_written(session, qtbot, folder, 1)

    (path,) = folder.glob("*.lstyle")
    data = json.loads(path.read_text())
    assert data["name"] == "Saved" and data["description"] == "Soft"
    assert set(data["look"]) == {"version", "basic", "matte"}
    session.commit(Params())
    session.apply_style("Saved")
    assert session.params == Params(basic=Basic(contrast=25), matte=Matte(black=0.1))


def test_export_never_replaces_a_file_unless_chosen(session, qtbot, tmp_path):
    target = tmp_path / "out.lstyle"
    target.write_text("theirs", encoding="utf-8")

    with qtbot.waitSignal(session.style_file_failed, timeout=TIMEOUT) as failed:
        session.export_style("Sepia", str(target))
    assert str(target) in failed.args[0]
    assert target.read_text() == "theirs"

    session.export_style("Sepia", str(target), replace=True)
    qtbot.waitUntil(lambda: target.read_text() != "theirs", timeout=TIMEOUT)
    assert json.loads(target.read_text())["name"] == "Sepia"


def test_removing_a_style_moves_its_file_to_the_trash(session, folder, qtbot, monkeypatch):
    path = style_file(folder / "mine.lstyle", "Mine", 10)
    reload(session, qtbot)
    trashed = []

    def to_trash(name):
        trashed.append(name)
        os.rename(name, name + ".trashed")
        return True, name + ".trashed"

    monkeypatch.setattr(develop.QFile, "moveToTrash", to_trash)
    with qtbot.waitSignal(session.styles_changed, timeout=TIMEOUT):
        session.remove_style("Mine")

    assert trashed == [str(path)]
    assert not any(mine for _n, _d, mine in session.styles())
    # A built-in style is never removed
    session.remove_style("Sepia")
    assert len(trashed) == 1


def test_the_previews_include_the_user_s_styles(session, folder, qtbot):
    style_file(folder / "mine.lstyle", "Mine", 10)
    reload(session, qtbot)
    ready = {}
    session.style_preview_ready.connect(lambda name, image: ready.setdefault(name, image))

    session.set_previews_wanted(True)
    qtbot.waitUntil(lambda: "Mine" in ready, timeout=TIMEOUT)
    session.set_previews_wanted(False)
