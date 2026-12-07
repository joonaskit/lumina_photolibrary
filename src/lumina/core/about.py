"""What the About page lists: the versions of what Lumina runs on, and where it keeps
its files. Every entry is read here, on this machine, and nothing is written. A part
that is missing or cannot be read is said so in its value; nothing raises."""

import importlib
import importlib.metadata
import os
import platform
import shutil
import subprocess

from lumina import __version__
from lumina.core import db, lensdb, models

NOT_FOUND = "not found"
# The search model's licence (SigLIP 2, as published by Google)
MODEL_LICENCE = "Apache-2.0"
_EXIFTOOL_TIMEOUT = 10


def components(exiftool=None):
    """[(name, version)]: Lumina, Python and the libraries a bug report needs.
    `exiftool` is its executable, found on PATH when None."""
    return [
        ("Lumina", __version__),
        ("Python", platform.python_version()),
        ("rawpy", _guarded(_rawpy)),
        ("exiftool", _guarded(lambda: _exiftool(exiftool))),
        ("lensfun data", _guarded(_lensfun)),
        ("onnxruntime", _guarded(lambda: _version(("onnxruntime",), "onnxruntime"))),
        ("numpy", _guarded(lambda: _version(("numpy",), "numpy"))),
        (
            "OpenCV",
            _guarded(
                lambda: _version(
                    ("opencv-python-headless", "opencv-python", "opencv-contrib-python"), "cv2"
                )
            ),
        ),
    ]


def paths(database=None, model_root=None):
    """[(name, value)]: where the library and the search model are, and whether the
    model is downloaded. `database` and `model_root` are the app's, the defaults when
    None."""
    model = models.SIGLIP2
    installed = _guarded(
        lambda: "downloaded" if models.is_installed(model, model_root) else "not downloaded"
    )
    return [
        ("Library", os.fspath(database or db.default_path())),
        ("Models", os.fspath(model_root or models.default_root())),
        ("Search model", f"{model.name} ({MODEL_LICENCE}), {installed}"),
    ]


def _guarded(read):
    try:
        return read()
    except Exception as error:  # whatever it was, the page says so
        return f"unknown ({error})" if str(error) else "unknown"


def _version(distributions, module):
    """The installed version: from the package's metadata, else from the module itself
    (a distribution's package may have no metadata)."""
    for name in distributions:
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    try:
        loaded = importlib.import_module(module)
    except ImportError:
        return NOT_FOUND
    return getattr(loaded, "__version__", "unknown")


def _rawpy():
    try:
        import rawpy
    except ImportError:
        return NOT_FOUND
    libraw = ".".join(str(part) for part in rawpy.libraw_version)
    return f"{rawpy.__version__} (LibRaw {libraw})"


def _exiftool(executable=None):
    executable = executable or shutil.which("exiftool")
    if not executable:
        return NOT_FOUND
    done = subprocess.run(
        [executable, "-ver"],
        capture_output=True,
        text=True,
        timeout=_EXIFTOOL_TIMEOUT,
        check=True,
    )
    return done.stdout.strip() or "unknown"


def _lensfun():
    found = lensdb.data_dirs()
    return os.fspath(found[0]) if found else NOT_FOUND
