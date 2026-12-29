"""Styles as files (#170): the built-in ones shipped as data, and the user's own."""

import json
from importlib import resources

import pytest

from lumina.core.edit import look_files, params, styles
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
    `python -m lumina.core.edit.look_files`."""
    text = entry.read_text(encoding="utf-8")
    style = look_files.from_document(json.loads(text), entry.name)

    assert json.loads(text)["look"]["version"] == params.VERSION
    assert look_files.dumps(style) == text
    assert params.from_dict(style.document()) == style.look


def test_a_style_round_trips_through_its_file(tmp_path):
    look = Params(basic=Basic(contrast=20), grain=Grain(amount=12))
    style = look_files.Style("Mine", "Grainy", look)
    path = tmp_path / "mine.lstyle"

    look_files.write(path, style)
    read = look_files.read(path)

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
    style = look_files.read(path)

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
    with pytest.raises(look_files.StyleFileError, match=why) as error:
        look_files.read(path)
    assert str(path) in str(error.value)


def test_a_file_that_is_not_json_is_refused_naming_it(tmp_path):
    path = tmp_path / "broken.lstyle"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(look_files.StyleFileError, match="can't be read") as error:
        look_files.read(path)
    assert str(path) in str(error.value)


def test_a_folder_skips_the_files_it_cant_read_and_names_them(tmp_path):
    write_json(tmp_path / "b.lstyle", document({"version": 13}, name="Bee"))
    write_json(tmp_path / "a.lstyle", document({"version": 13}, name="Ay"))
    (tmp_path / "c.lstyle").write_text("nope", encoding="utf-8")
    write_json(tmp_path / "d.lstyle", document({"version": params.VERSION + 1}))
    write_json(tmp_path / "e.json", document({"version": 13}, name="Not in the folder's"))

    found, errors = look_files.read_folder(tmp_path)

    assert [style.name for style in found] == ["Ay", "Bee"]
    assert len(errors) == 2
    assert "c.lstyle" in errors[0] and "d.lstyle" in errors[1]


def test_a_missing_folder_has_no_styles(tmp_path):
    assert look_files.read_folder(tmp_path / "none") == ([], [])


def test_writing_never_replaces_a_file_unless_asked(tmp_path):
    path = tmp_path / "taken.lstyle"
    path.write_text("theirs", encoding="utf-8")
    style = look_files.Style("Mine", "", Params(basic=Basic(contrast=5)))

    with pytest.raises(FileExistsError):
        look_files.write(path, style)
    assert path.read_text() == "theirs"

    look_files.write(path, style, replace=True)
    assert look_files.read(path).look == style.look
    assert sorted(p.name for p in tmp_path.iterdir()) == ["taken.lstyle"]


def test_a_file_name_is_made_safe_and_kept_apart(tmp_path):
    assert look_files.file_name("B&W / mine", tmp_path) == "b-w-mine.lstyle"
    (tmp_path / "warm.lstyle").write_text("", encoding="utf-8")
    assert look_files.file_name("Warm", tmp_path) == "warm-2.lstyle"
    assert look_files.file_name("///", tmp_path) == "style.lstyle"


def test_the_user_folder_follows_xdg_data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert look_files.user_folder() == tmp_path / "lumina" / "styles"


def preset_file(path, name, look):
    path.write_text(
        json.dumps({"kind": "lumina-preset", "name": name, "look": look}),
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize("section", params.SECTIONS)
def test_each_preset_section_round_trips_even_at_its_defaults(tmp_path, section):
    document = params.preset(Params(), [section])
    path = tmp_path / "preset.lpreset"

    look_files.write(path, look_files.Preset("Mine", document), kind=look_files.KIND_PRESET)
    read = look_files.read(path, kind=look_files.KIND_PRESET)

    assert read.document == document
    assert params.apply_preset(Params(exposure=1), read.document) == params.apply_preset(
        Params(exposure=1), document
    )


def test_a_preset_with_all_sections_round_trips(tmp_path):
    edit = Params(exposure=0.3, basic=Basic(contrast=20), crop=Crop(0.1, 0.1, 0.9, 0.9))
    document = params.preset(edit, params.SECTIONS)
    path = tmp_path / "all.lpreset"

    look_files.write(path, look_files.Preset("All", document))
    read = look_files.read(path)

    assert read.document == document
    assert params.apply_preset(Params(), read.document) == params.apply_preset(Params(), document)


def test_reading_a_preset_drops_keys_that_are_not_sections(tmp_path):
    path = preset_file(
        tmp_path / "filtered.lpreset",
        "Filtered",
        {
            "version": params.VERSION,
            "exposure": 0.3,
            "masks": {"not": "a section"},
            "lens": {"not": "a section"},
            "profile": {"not": "a section"},
        },
    )

    read = look_files.read(path, kind=look_files.KIND_PRESET)

    assert read.document == {"version": params.VERSION, "exposure": 0.3}


@pytest.mark.parametrize(
    "data, why",
    [
        ({"kind": "lumina-style", "name": "x", "look": {"version": 13}}, "not a Lumina preset"),
        ({"kind": "lumina-preset", "name": " ", "look": {"version": 13, "exposure": 0}}, "no name"),
        ({"kind": "lumina-preset", "name": "x", "look": {"exposure": 0}}, "no schema version"),
        (
            {
                "kind": "lumina-preset",
                "name": "x",
                "look": {"version": params.VERSION + 1, "exposure": 0},
            },
            "newer Lumina",
        ),
        ({"kind": "lumina-preset", "name": "x", "look": {"version": 13}}, "nothing to apply"),
        (
            {"kind": "lumina-preset", "name": "x", "look": {"version": 13, "masks": {}}},
            "nothing to apply",
        ),
    ],
)
def test_a_bad_preset_is_refused_naming_it(tmp_path, data, why):
    path = write_json(tmp_path / "bad.lpreset", data)
    with pytest.raises(look_files.StyleFileError, match=why) as error:
        look_files.read(path, kind=look_files.KIND_PRESET)
    assert str(path) in str(error.value)


def test_a_preset_file_that_is_not_json_is_refused_naming_it(tmp_path):
    path = tmp_path / "broken.lpreset"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(look_files.StyleFileError, match="can't be read") as error:
        look_files.read(path, kind=look_files.KIND_PRESET)
    assert str(path) in str(error.value)


def test_preset_writing_never_replaces_a_file_unless_asked(tmp_path):
    path = tmp_path / "taken.lpreset"
    path.write_text("theirs", encoding="utf-8")
    preset = look_files.Preset("Mine", {"version": params.VERSION, "exposure": 0.3})

    with pytest.raises(FileExistsError):
        look_files.write(path, preset)
    assert path.read_text() == "theirs"

    look_files.write(path, preset, replace=True)
    assert look_files.read(path).document == preset.document


def test_a_preset_file_name_is_kept_apart(tmp_path):
    assert (
        look_files.file_name("Studio portrait", tmp_path, kind=look_files.KIND_PRESET)
        == "studio-portrait.lpreset"
    )
    (tmp_path / "studio-portrait.lpreset").write_text("", encoding="utf-8")
    assert (
        look_files.file_name("Studio portrait", tmp_path, kind=look_files.KIND_PRESET)
        == "studio-portrait-2.lpreset"
    )
