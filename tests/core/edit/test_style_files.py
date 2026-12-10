"""Styles as files (#170): the built-in ones shipped as data, and the user's own."""

import json
from importlib import resources

import pytest

from lumina.core.edit import params, style_files, styles
from lumina.core.edit.params import Basic, Crop, Grain, Mask, Params

BUILT_IN = sorted(
    (e for e in resources.files("lumina.data.styles").iterdir() if e.name.endswith(".lstyle")),
    key=lambda e: e.name,
)


def document(look, name="Mine", **extra):
    return {"kind": "lumina-style", "name": name, "description": "", "look": look, **extra}


def write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_fourteen_built_in_styles_are_read_from_files_in_order():
    assert len(BUILT_IN) == len(styles.STYLES) == 14
    assert [e.name[:3] for e in BUILT_IN] == [f"{n:02d}-" for n in range(1, 15)]
    assert styles.STYLES[0].name == "Warm portrait film"
    assert styles.STYLES[-1].name == "Selenium"
    assert all(style.path is None for style in styles.STYLES)


@pytest.mark.parametrize("entry", BUILT_IN, ids=lambda e: e.name)
def test_a_built_in_file_is_as_lumina_writes_it_now(entry):
    """Fails when a schema change leaves a built-in file behind: rewrite them with
    `python -m lumina.core.edit.style_files`."""
    text = entry.read_text(encoding="utf-8")
    style = style_files.from_document(json.loads(text), entry.name)

    assert json.loads(text)["look"]["version"] == params.VERSION
    assert style_files.dumps(style) == text
    assert params.from_dict(style.document()) == style.look


def test_a_style_round_trips_through_its_file(tmp_path):
    look = Params(basic=Basic(contrast=20), grain=Grain(amount=12))
    style = style_files.Style("Mine", "Grainy", look)
    path = tmp_path / "mine.lstyle"

    style_files.write(path, style)
    read = style_files.read(path)

    assert (read.name, read.description, read.look) == ("Mine", "Grainy", look)
    assert read.path == str(path)
    # Only what is not at its defaults is written
    assert set(json.loads(path.read_text())["look"]) == {"version", "basic", "grain"}


def test_reading_drops_everything_but_the_look(tmp_path):
    edit = Params(
        exposure=2.0,
        temperature=30,
        basic=Basic(contrast=20),
        crop=Crop(0.1, 0.1, 0.9, 0.9),
        masks=(Mask(),),
    )
    path = write_json(tmp_path / "a.lstyle", document(edit.to_dict()))
    style = style_files.read(path)

    assert style.look == Params(basic=Basic(contrast=20))
    # Applied, it leaves the photo's own settings alone
    mine = Params(exposure=-1.0, crop=Crop(0.2, 0.2, 0.8, 0.8))
    applied = params.apply_preset(mine, style.document())
    assert applied.exposure == -1.0 and applied.crop == mine.crop
    assert applied.basic.contrast == 20


@pytest.mark.parametrize(
    "data, why",
    [
        ({"kind": "something-else", "name": "x", "look": {"version": 13}}, "not a Lumina style"),
        (document({"version": 13}, name="  "), "no name"),
        ({"kind": "lumina-style", "name": "x"}, "no look"),
        (document({"basic": {}}), "no schema version"),
        (document({"version": params.VERSION + 1}), "newer Lumina"),
    ],
)
def test_a_bad_file_is_refused_naming_it(tmp_path, data, why):
    path = write_json(tmp_path / "bad.lstyle", data)
    with pytest.raises(style_files.StyleFileError, match=why) as error:
        style_files.read(path)
    assert str(path) in str(error.value)


def test_a_file_that_is_not_json_is_refused_naming_it(tmp_path):
    path = tmp_path / "broken.lstyle"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(style_files.StyleFileError, match="can't be read") as error:
        style_files.read(path)
    assert str(path) in str(error.value)


def test_a_folder_skips_the_files_it_cant_read_and_names_them(tmp_path):
    write_json(tmp_path / "b.lstyle", document({"version": 13}, name="Bee"))
    write_json(tmp_path / "a.lstyle", document({"version": 13}, name="Ay"))
    (tmp_path / "c.lstyle").write_text("nope", encoding="utf-8")
    write_json(tmp_path / "d.lstyle", document({"version": params.VERSION + 1}))
    write_json(tmp_path / "e.json", document({"version": 13}, name="Not in the folder's"))

    found, errors = style_files.read_folder(tmp_path)

    assert [style.name for style in found] == ["Ay", "Bee"]
    assert len(errors) == 2
    assert "c.lstyle" in errors[0] and "d.lstyle" in errors[1]


def test_a_missing_folder_has_no_styles(tmp_path):
    assert style_files.read_folder(tmp_path / "none") == ([], [])


def test_writing_never_replaces_a_file_unless_asked(tmp_path):
    path = tmp_path / "taken.lstyle"
    path.write_text("theirs", encoding="utf-8")
    style = style_files.Style("Mine", "", Params(basic=Basic(contrast=5)))

    with pytest.raises(FileExistsError):
        style_files.write(path, style)
    assert path.read_text() == "theirs"

    style_files.write(path, style, replace=True)
    assert style_files.read(path).look == style.look
    assert sorted(p.name for p in tmp_path.iterdir()) == ["taken.lstyle"]


def test_a_file_name_is_made_safe_and_kept_apart(tmp_path):
    assert style_files.file_name("B&W / mine", tmp_path) == "b-w-mine.lstyle"
    (tmp_path / "warm.lstyle").write_text("", encoding="utf-8")
    assert style_files.file_name("Warm", tmp_path) == "warm-2.lstyle"
    assert style_files.file_name("///", tmp_path) == "style.lstyle"


def test_the_user_folder_follows_xdg_data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert style_files.user_folder() == tmp_path / "lumina" / "styles"
