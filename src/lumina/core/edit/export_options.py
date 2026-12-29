"""What an export is asked for: the format, its bits and quality, the size; the presets
that come with the app; and the file name it gives. Plain data, which the UI builds."""

import os
import re
from dataclasses import asdict, dataclass, fields, replace

FORMATS = {"jpeg": (8,), "png": (8, 16), "tiff": (8, 16)}
EXTENSIONS = {"jpeg": ".jpg", "png": ".png", "tiff": ".tif"}

# What a file name template can hold, besides text: {seq:3} is {seq} padded to 3 digits
NAME_TOKENS = (
    "{name}",
    "{date}",
    "{time}",
    "{year}",
    "{month}",
    "{day}",
    "{camera}",
    "{lens}",
    "{seq}",
    "{seq:3}",
    "{rating}",
)
# The original's name
DEFAULT_TEMPLATE = "{name}"
_TOKEN = re.compile(r"(\{[^{}]*\})")
_PADDED = re.compile(r"\{seq:([1-9])\}")
# What goes with a token that has no value
_SEPARATORS = " _-.,"
_UNSAFE = re.compile(r"[/\x00-\x1f\x7f-\x9f]")
_LEADING = re.compile(r"^[.\s]+")


def template_error(template):
    """Why `template` can't name files, or None when it can."""
    for token in _TOKEN.findall(template):
        if token not in NAME_TOKENS and not _PADDED.fullmatch(token):
            return f"Unknown token {token}"
    if re.search(r"[{}]", _TOKEN.sub("", template)):
        return "A brace without its pair: a token is written as {name}"
    return None


@dataclass(frozen=True)
class ExportOptions:
    format: str = "jpeg"
    bits: int = 8
    quality: int = 92
    # Longest side in pixels, or None for full size
    max_side: int | None = None
    # The file's name without its extension: text and NAME_TOKENS
    name_template: str = DEFAULT_TEMPLATE
    # Watermark: empty text and no image mean no watermark (the default)
    watermark_text: str = ""
    watermark_image: str | None = None  # a path to a PNG with alpha
    watermark_corner: str = "bottom_right"  # one of four corners, or "centre"
    watermark_size: float = 0.1  # share of the photo's short side
    watermark_opacity: float = 0.5  # 0.0 to 1.0
    watermark_margin: int = 20  # pixels from the edge
    watermark_colour: str = "white"  # "black" or "white" for text

    def check(self):
        if self.format not in FORMATS:
            raise ValueError(f"unknown format {self.format!r}")
        if self.bits not in FORMATS[self.format]:
            raise ValueError(f"{self.format} can't hold {self.bits} bits")
        error = template_error(self.name_template)
        if error:
            raise ValueError(error)
        valid_corners = ("top_left", "top_right", "bottom_left", "bottom_right", "centre")
        if self.watermark_corner not in valid_corners:
            raise ValueError(f"unknown watermark corner {self.watermark_corner!r}")
        if not (0.0 <= self.watermark_size <= 1.0):
            raise ValueError(
                f"watermark_size must be between 0 and 1, got {self.watermark_size}"
            )
        if not (0.0 <= self.watermark_opacity <= 1.0):
            raise ValueError(
                f"watermark_opacity must be between 0 and 1, got {self.watermark_opacity}"
            )
        if self.watermark_margin < 0:
            raise ValueError(
                f"watermark_margin must be non-negative, got {self.watermark_margin}"
            )
        if self.watermark_colour not in ("black", "white"):
            raise ValueError(
                f"watermark_colour must be 'black' or 'white', got {self.watermark_colour!r}"
            )

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        """Options kept earlier, maybe by another version: a field not known here is
        dropped, and one that is missing or has a value that can't be gets its default."""
        known = {f.name: data[f.name] for f in fields(cls) if f.name in data}
        for name, usable in _USABLE.items():
            if name in known and not usable(known[name]):
                del known[name]
        options = cls(**known)
        if options.bits not in FORMATS[options.format]:
            options = replace(options, bits=FORMATS[options.format][0])
        return options

    def same_file(self, other):
        """Whether both ask for the same file: only a JPEG has a quality."""
        if self.format != "jpeg":
            other = replace(other, quality=self.quality)
        return self == other


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


_USABLE = {
    "format": lambda value: isinstance(value, str) and value in FORMATS,
    "bits": _whole,
    "quality": lambda value: _whole(value) and 1 <= value <= 100,
    "max_side": lambda value: value is None or (_whole(value) and value > 0),
    "name_template": lambda value: isinstance(value, str) and template_error(value) is None,
    "watermark_text": lambda value: isinstance(value, str),
    "watermark_image": lambda value: value is None or isinstance(value, str),
    "watermark_corner": lambda value: value in (
        "top_left", "top_right", "bottom_left", "bottom_right", "centre"
    ),
    "watermark_size": lambda value: isinstance(value, (int, float)) and 0.0 <= value <= 1.0,
    "watermark_opacity": lambda value: isinstance(value, (int, float)) and 0.0 <= value <= 1.0,
    "watermark_margin": lambda value: _whole(value) and value >= 0,
    "watermark_colour": lambda value: value in ("black", "white"),
}

# The presets that come with the app, by name
BUILT_IN_PRESETS = {
    "Web 2048 px": ExportOptions("jpeg", 8, 85, 2048),
    "Full-size JPEG": ExportOptions("jpeg", 8, 92),
    "16-bit TIFF": ExportOptions("tiff", 16),
}


def is_built_in(name):
    return name.casefold() in {built_in.casefold() for built_in in BUILT_IN_PRESETS}


def suggested_name(source_path, options, copy=0, photo=None, number=1):
    """The file name for an export, as the options' template says: by default the photo's,
    with `-copy2` for virtual copy 2, so a copy does not land on the name of the photo's
    own export. `photo` (dbtypes.Photo) has the values of the other tokens, and `number`
    is the photo's place in the export, from 1."""
    stem = os.path.splitext(os.path.basename(source_path))[0]
    if copy:
        stem += f"-copy{copy}"
    if options.name_template != DEFAULT_TEMPLATE:
        stem = _expanded(options.name_template, _values(stem, photo, number)) or stem
    return stem + EXTENSIONS[options.format]


def _values(stem, photo, number):
    """{token: its text}, empty for what the photo does not have."""
    # As the camera had it, ISO: "2026-10-05T08:09:10"
    captured = (photo and photo.captured) or ""
    return {
        "{name}": stem,
        "{date}": captured[:10],
        "{time}": captured[11:19].replace(":", ""),
        "{year}": captured[:4],
        "{month}": captured[5:7],
        "{day}": captured[8:10],
        "{camera}": (photo and photo.model) or "",
        "{lens}": (photo and photo.lens) or "",
        "{seq}": str(number),
        # 0 is no rating
        "{rating}": str((photo and photo.rating) or ""),
    }


def _expanded(template, values):
    """`template` with its tokens' values, safe as a file's name; maybe empty. A token
    without a value takes the separator after it along, or the one before it at the end;
    separators inside a value, or typed doubled, are left."""
    text = ""
    # Whether a token without a value was just left out, and whether `text` ends with
    # the template's own text
    gap = typed = False
    # Split by a group: text and tokens in turn
    for index, part in enumerate(_TOKEN.split(template)):
        if index % 2:
            padded = _PADDED.fullmatch(part)
            part = values["{seq}"].zfill(int(padded[1])) if padded else values[part]
            if not part:
                gap = True
                continue
        elif gap and (not text or (typed and text[-1] in _SEPARATORS)):
            part = part.lstrip(_SEPARATORS)
        if part:
            text += part
            gap, typed = False, index % 2 == 0
    if gap and typed:
        text = text.rstrip(_SEPARATORS)
    return _LEADING.sub("", _UNSAFE.sub("_", text)).rstrip()
