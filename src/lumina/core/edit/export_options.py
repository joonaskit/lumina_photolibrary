"""What an export is asked for: the format, its bits and quality, the size; the presets
that come with the app; and the file name it suggests. Plain data, which the UI builds."""

import os
from dataclasses import asdict, dataclass, fields, replace

FORMATS = {"jpeg": (8,), "png": (8, 16), "tiff": (8, 16)}
EXTENSIONS = {"jpeg": ".jpg", "png": ".png", "tiff": ".tif"}


@dataclass(frozen=True)
class ExportOptions:
    format: str = "jpeg"
    bits: int = 8
    quality: int = 92
    # Longest side in pixels, or None for full size
    max_side: int | None = None

    def check(self):
        if self.format not in FORMATS:
            raise ValueError(f"unknown format {self.format!r}")
        if self.bits not in FORMATS[self.format]:
            raise ValueError(f"{self.format} can't hold {self.bits} bits")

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
}

# The presets that come with the app, by name
BUILT_IN_PRESETS = {
    "Web 2048 px": ExportOptions("jpeg", 8, 85, 2048),
    "Full-size JPEG": ExportOptions("jpeg", 8, 92),
    "16-bit TIFF": ExportOptions("tiff", 16),
}


def is_built_in(name):
    return name.casefold() in {built_in.casefold() for built_in in BUILT_IN_PRESETS}


def suggested_name(source_path, options, copy=0):
    """The file name for an export: the photo's, with `-copy2` for virtual copy 2, so a
    copy does not land on the name of the photo's own export."""
    stem = os.path.splitext(os.path.basename(source_path))[0]
    if copy:
        stem += f"-copy{copy}"
    return stem + EXTENSIONS[options.format]
