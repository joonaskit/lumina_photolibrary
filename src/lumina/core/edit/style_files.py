"""Styles as files (#170): the built-in ones shipped with Lumina, and the user's own.

A style file is JSON (extension `.lstyle`):

    {"kind": "lumina-style", "name": "…", "description": "…",
     "look": {"version": 13, "basic": {…}, "curves": {…}}}

`look` is a preset document (`params.preset`) of the look sections only. A section it
leaves out is at its defaults, so a style still sets the whole look and one style replaces
another. Any other section (exposure, white balance, detail, profile, framing, masks) is
dropped when the file is read, so a style file can never change those.

The built-in styles are files in `lumina/data/styles`, shown in the order of the two-digit
prefix of their file names. The user's own are in `$XDG_DATA_HOME/lumina/styles`. A file
that can't be read is skipped and named; the others still load.
"""

import json
import os
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from lumina.core.edit import params
from lumina.core.edit.params import Params

KIND = "lumina-style"
SUFFIX = ".lstyle"
# Import also takes these
SUFFIXES = (SUFFIX, ".json")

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


class StyleFileError(Exception):
    """A style file that can't be read or written; the message names the file."""


def look_of(edit):
    """The look sections of `edit` alone, the rest at its defaults."""
    return params.apply_preset(Params(), params.preset(edit, LOOK))


def from_document(data, source):
    """The style a style file's JSON `data` holds. `source` names it in errors."""
    if not isinstance(data, dict) or data.get("kind") != KIND:
        raise StyleFileError(f"{source}: not a Lumina style")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise StyleFileError(f"{source}: the style has no name")
    description = data.get("description", "")
    if not isinstance(description, str):
        description = ""
    look = data.get("look")
    if not isinstance(look, dict):
        raise StyleFileError(f"{source}: the style has no look")
    version = look.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise StyleFileError(f"{source}: the look has no schema version")
    try:
        edit = params.from_dict(look)
    except params.NewerParams as error:
        raise StyleFileError(f"{source}: made by a newer Lumina ({error})") from error
    except (TypeError, ValueError) as error:
        raise StyleFileError(f"{source}: the look can't be read ({error})") from error
    return Style(name.strip(), description.strip(), look_of(edit))


def to_document(style):
    """The JSON of a style file for `style`: the look sections that are not at their
    defaults, whole, so the file is short and still reads in a later schema."""
    whole = style.look.to_dict()
    default = Params().to_dict()
    look = {"version": params.VERSION}
    for name in LOOK:
        if whole[name] != default[name]:
            look[name] = whole[name]
    return {"kind": KIND, "name": style.name, "description": style.description, "look": look}


def read(path):
    """The style in the file at `path`. Raises StyleFileError naming it."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise StyleFileError(f"{path}: can't be read ({error})") from error
    style = from_document(data, path)
    return Style(style.name, style.description, style.look, str(path))


def dumps(style):
    text = json.dumps(to_document(style), indent=2, ensure_ascii=False)
    # A curve's point on one line, so a curve reads as one
    return _POINT.sub(r"[\1, \2]", text) + "\n"


_NUMBER = r"(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
_POINT = re.compile(rf"\[\s*{_NUMBER},\s*{_NUMBER}\s*\]")


def write(path, style, replace=False):
    """Write `style` to `path`. Never over an existing file unless `replace`; the check
    is made by the open itself, so a file made meanwhile is not overwritten either.
    Raises FileExistsError, or StyleFileError naming the file."""
    path = Path(path)
    text = dumps(style)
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
            styles.append(read(path))
        except StyleFileError as error:
            errors.append(str(error))
    return styles, errors


def built_in():
    """The styles that come with Lumina, in order. A broken one is a bug, so it raises."""
    folder = resources.files(_BUILT_IN)
    styles = []
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(SUFFIX):
            style = from_document(json.loads(entry.read_text(encoding="utf-8")), entry.name)
            styles.append(style)
    return tuple(styles)


def file_name(name, folder):
    """A file name in `folder` for a style called `name`: its name made safe, with a
    number added when one is there already."""
    stem = "".join(c if c.isalnum() or c in " -_" else "-" for c in name).strip(" -") or "style"
    stem = re.sub(r"-+", "-", "-".join(stem.lower().split()))
    folder = Path(folder)
    candidate, number = f"{stem}{SUFFIX}", 2
    while (folder / candidate).exists():
        candidate, number = f"{stem}-{number}{SUFFIX}", number + 1
    return candidate


def rewrite_built_in(folder):
    """Write each built-in style file in `folder` (the source tree's) again as Lumina
    writes it now: after a schema change, so the files carry the current version."""
    for path in sorted(Path(folder).glob(f"*{SUFFIX}")):
        style = from_document(json.loads(path.read_text(encoding="utf-8")), path.name)
        path.write_text(dumps(style), encoding="utf-8")


if __name__ == "__main__":
    rewrite_built_in(Path(__file__).resolve().parents[2] / "data" / "styles")
