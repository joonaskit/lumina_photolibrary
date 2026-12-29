"""Styles and presets as files (#170, #172): an exchange format, not a folder of presets.

A style file is JSON (extension `.lstyle`):

    {"kind": "lumina-style", "name": "…", "description": "…",
     "look": {"version": 13, "basic": {…}, "curves": {…}}}

A preset file is JSON (extension `.lpreset`):

    {"kind": "lumina-preset", "name": "…",
     "look": {"version": 13, "exposure": 0.3, "crop": {…}}}

`look` is a preset document (`params.preset`). A style leaves a section out when it is
at its defaults, so a style still sets the whole look and one style replaces another.
A preset writes the sections it has whole, even at their defaults, and reads only
`params.SECTIONS`; masks, lens and profile data are not preset sections. Any other
section is dropped when a style file is read, so a style file can never change those.

The built-in styles are files in `lumina/data/styles`, shown in the order of the two-digit
prefix of their file names. The user's own are in `$XDG_DATA_HOME/lumina/styles`. A file
that can't be read is skipped and named; the others still load. Presets stay in the
library database; these files are only for importing and exporting them.
"""

import json
import os
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from lumina.core.edit import params
from lumina.core.edit.params import Params

KIND_STYLE = "lumina-style"
KIND_PRESET = "lumina-preset"
# Kept for callers of the original style-only module.
KIND = KIND_STYLE
SUFFIX = ".lstyle"
PRESET_SUFFIX = ".lpreset"
# Import also takes these
SUFFIXES = (SUFFIX, PRESET_SUFFIX, ".json")

# The sections a style sets: the whole look, nothing of the photo's own
LOOK = (
    "basic",
    "colour",
    "hsl",
    "monochrome",
    "grading",
    "curves",
    "matte",
    "vignette",
    "grain",
)

_BUILT_IN = "lumina.data.styles"


@dataclass(frozen=True)
class Style:
    name: str
    # What it looks like, for a tooltip
    description: str
    look: Params
    # The user's file it was read from; None for a built-in style
    path: str | None = None

    def document(self):
        """The style as a preset document, for `params.apply_preset`."""
        return params.preset(self.look, LOOK)


@dataclass(frozen=True)
class Preset:
    name: str
    # The preset document: its version and the sections it has, whole
    document: dict
    # The file it was read from; None for a preset made in Lumina
    path: str | None = None


class StyleFileError(Exception):
    """A style or preset file that can't be read or written; the message names the file."""


def look_of(edit):
    """The look sections of `edit` alone, the rest at its defaults."""
    return params.apply_preset(Params(), params.preset(edit, LOOK))


def from_document(data, source, kind=None):
    """The style or preset a file's JSON `data` holds. `source` names it in errors.

    With no `kind`, the file's own kind selects the format. With a `kind`, a file of
    the other kind is refused rather than silently interpreted.
    """
    if not isinstance(data, dict):
        raise StyleFileError(f"{source}: not a Lumina style or preset")
    file_kind = data.get("kind")
    if kind is None:
        kind = file_kind
    if kind not in (KIND_STYLE, KIND_PRESET):
        raise StyleFileError(f"{source}: not a Lumina style or preset")
    word = "preset" if kind == KIND_PRESET else "style"
    if file_kind != kind:
        raise StyleFileError(f"{source}: not a Lumina {word}")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise StyleFileError(f"{source}: the {word} has no name")
    description = data.get("description", "")
    if not isinstance(description, str):
        description = ""
    look = data.get("look")
    if not isinstance(look, dict):
        raise StyleFileError(f"{source}: the {word} has no look")
    version = look.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise StyleFileError(f"{source}: the look has no schema version")
    if kind == KIND_PRESET:
        sections = {key: value for key, value in look.items() if key in params.SECTIONS}
        if not sections:
            raise StyleFileError(f"{source}: has nothing to apply")
        look = {"version": version, **sections}
    try:
        edit = params.from_dict(look)
    except params.NewerParams as error:
        raise StyleFileError(f"{source}: made by a newer Lumina ({error})") from error
    except (TypeError, ValueError) as error:
        raise StyleFileError(f"{source}: the look can't be read ({error})") from error
    if kind == KIND_PRESET:
        return Preset(name.strip(), look)
    return Style(name.strip(), description.strip(), look_of(edit))


def to_document(look, kind=None):
    """The JSON of a style or preset file for `look`.

    A style writes its look sections that are not at their defaults, whole, so the
    file is short and still reads in a later schema. A preset writes its document as
    it is: the sections it has, whole even at their defaults. `kind` selects the
    format explicitly; without it, the object's type selects it.
    """
    if kind is None:
        kind = KIND_PRESET if isinstance(look, Preset) else KIND_STYLE
    if kind == KIND_PRESET:
        return {"kind": KIND_PRESET, "name": look.name, "look": look.document}
    whole = look.look.to_dict()
    default = Params().to_dict()
    document = {"version": params.VERSION}
    for name in LOOK:
        if whole[name] != default[name]:
            document[name] = whole[name]
    return {
        "kind": KIND_STYLE,
        "name": look.name,
        "description": look.description,
        "look": document,
    }


def read(path, kind=None):
    """The style or preset in the file at `path`. Raises StyleFileError naming it."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise StyleFileError(f"{path}: can't be read ({error})") from error
    look = from_document(data, path, kind=kind)
    if isinstance(look, Preset):
        return Preset(look.name, look.document, str(path))
    return Style(look.name, look.description, look.look, str(path))


def dumps(look, kind=None):
    text = json.dumps(to_document(look, kind=kind), indent=2, ensure_ascii=False)
    # A curve's point on one line, so a curve reads as one
    return _POINT.sub(r"[\1, \2]", text) + "\n"


_NUMBER = r"(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
_POINT = re.compile(rf"\[\s*{_NUMBER},\s*{_NUMBER}\s*\]")


def write(path, look, replace=False, kind=None):
    """Write `look` to `path`. Never over an existing file unless `replace`; the check
    is made by the open itself, so a file made meanwhile is not overwritten either.
    `kind` selects the file format explicitly; without it, the object's type does.
    Raises FileExistsError, or StyleFileError naming the file."""
    path = Path(path)
    text = dumps(look, kind=kind)
    try:
        if replace:
            # Written beside it, then put in its place, so a failure leaves the old one
            temporary = path.with_name(f".{path.name}.part")
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, path)
        else:
            with open(path, "x", encoding="utf-8") as file:
                file.write(text)
    except FileExistsError:
        raise
    except OSError as error:
        raise StyleFileError(f"{path}: can't be written ({error})") from error


def user_folder():
    """`$XDG_DATA_HOME/lumina/styles`, read when it is called."""
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "lumina" / "styles"


def read_folder(folder):
    """The styles in `folder`'s `.lstyle` files, sorted by file name, and the errors of
    those that can't be read, each naming its file. A missing folder has none."""
    styles, errors = [], []
    try:
        paths = sorted(p for p in Path(folder).iterdir() if p.suffix == SUFFIX and p.is_file())
    except FileNotFoundError:
        return [], []
    except OSError as error:
        return [], [f"{folder}: can't be read ({error})"]
    for path in paths:
        try:
            styles.append(read(path, kind=KIND_STYLE))
        except StyleFileError as error:
            errors.append(str(error))
    return styles, errors


def built_in():
    """The styles that come with Lumina, in order. A broken one is a bug, so it raises."""
    folder = resources.files(_BUILT_IN)
    styles = []
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(SUFFIX):
            style = from_document(
                json.loads(entry.read_text(encoding="utf-8")), entry.name, kind=KIND_STYLE
            )
            styles.append(style)
    return tuple(styles)


def file_name(name, folder, kind=KIND_STYLE):
    """A file name in `folder` for a style or preset called `name`: its name made safe,
    with a number added when one is there already."""
    suffix = PRESET_SUFFIX if kind == KIND_PRESET else SUFFIX
    fallback = "preset" if kind == KIND_PRESET else "style"
    stem = "".join(c if c.isalnum() or c in " -_" else "-" for c in name).strip(" -") or fallback
    stem = re.sub(r"-+", "-", "-".join(stem.lower().split()))
    folder = Path(folder)
    candidate, number = f"{stem}{suffix}", 2
    while (folder / candidate).exists():
        candidate, number = f"{stem}-{number}{suffix}", number + 1
    return candidate


def rewrite_built_in(folder):
    """Write each built-in style file in `folder` (the source tree's) again as Lumina
    writes it now: after a schema change, so the files carry the current version."""
    for path in sorted(Path(folder).glob(f"*{SUFFIX}")):
        style = from_document(
            json.loads(path.read_text(encoding="utf-8")), path.name, kind=KIND_STYLE
        )
        path.write_text(dumps(style), encoding="utf-8")


if __name__ == "__main__":
    rewrite_built_in(Path(__file__).resolve().parents[2] / "data" / "styles")
