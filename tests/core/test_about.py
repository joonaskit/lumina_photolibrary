"""The About page's details: every entry is there, and a part that is missing or
cannot be read is said so rather than raising."""

import os
import stat

from fakes import install_model

from lumina import __version__
from lumina.core import about, models

NAMES = ["Lumina", "Python", "rawpy", "exiftool", "lensfun data", "onnxruntime", "numpy", "OpenCV"]


def fake_exiftool(tmp_path, output="13.55"):
    path = tmp_path / "exiftool"
    path.write_text(f"#!/bin/sh\necho {output}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return os.fspath(path)


def test_every_component_is_listed(tmp_path):
    found = about.components(fake_exiftool(tmp_path))

    assert [name for name, _ in found] == NAMES
    values = dict(found)
    assert values["Lumina"] == __version__
    assert values["exiftool"] == "13.55"
    assert all(value for value in values.values())


def test_without_exiftool_or_lensfun_it_says_so(monkeypatch):
    monkeypatch.setattr(about.shutil, "which", lambda _name: None)
    monkeypatch.setattr(about.lensdb, "data_dirs", lambda: [])

    values = dict(about.components())

    assert values["exiftool"] == about.NOT_FOUND
    assert values["lensfun data"] == about.NOT_FOUND


def test_lensfun_is_the_folder_read_first(monkeypatch, tmp_path):
    monkeypatch.setattr(about.lensdb, "data_dirs", lambda: [tmp_path / "a", tmp_path / "b"])

    assert dict(about.components())["lensfun data"] == os.fspath(tmp_path / "a")


def test_a_part_that_fails_is_unknown_not_raised(monkeypatch, tmp_path):
    def broken():
        raise RuntimeError("no LibRaw")

    monkeypatch.setattr(about, "_rawpy", broken)
    # An exiftool that fails
    path = tmp_path / "exiftool"
    path.write_text("#!/bin/sh\nexit 3\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)

    values = dict(about.components(os.fspath(path)))

    assert values["rawpy"] == "unknown (no LibRaw)"
    assert values["exiftool"].startswith("unknown")


def test_a_library_without_metadata_gives_its_modules_version():
    # numpy is installed, a distribution by this name is not
    assert about._version(("no-such-distribution",), "numpy") not in ("", about.NOT_FOUND)
    assert about._version(("no-such-distribution",), "no_such_module") == about.NOT_FOUND


def test_paths_are_the_apps_and_say_whether_the_model_is_there(tmp_path):
    database = tmp_path / "library.sqlite3"
    root = tmp_path / "models"

    values = dict(about.paths(database, root))
    assert values["Library"] == os.fspath(database)
    assert values["Models"] == os.fspath(root)
    assert models.SIGLIP2.name in values["Search model"]
    assert about.MODEL_LICENCE in values["Search model"]
    assert values["Search model"].endswith(", not downloaded")

    install_model(root)
    assert dict(about.paths(database, root))["Search model"].endswith(", downloaded")


def test_paths_default_to_the_apps_own(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", os.fspath(tmp_path))

    values = dict(about.paths())

    assert values["Library"] == os.path.join(tmp_path, "lumina", "library.sqlite3")
    assert values["Models"] == os.path.join(tmp_path, "lumina", "models")
