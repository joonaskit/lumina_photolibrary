"""Export options kept as presets: written as plain data and read back, also by another
version of the app."""

import json

import pytest

from lumina.core.edit.export_options import BUILT_IN_PRESETS, ExportOptions, is_built_in


@pytest.mark.parametrize(
    "options", [ExportOptions(), ExportOptions("tiff", 16, 70, 4096), *BUILT_IN_PRESETS.values()]
)
def test_options_round_trip_through_json(options):
    options.check()

    assert ExportOptions.from_dict(json.loads(json.dumps(options.to_dict()))) == options


def test_an_unknown_field_is_dropped_and_a_missing_one_is_its_default():
    read = ExportOptions.from_dict({"format": "png", "max_side": 900, "watermark": "me"})

    assert read == ExportOptions("png", 8, 92, 900)


@pytest.mark.parametrize(
    "field, value",
    [
        ("format", "webp"),
        ("format", ["jpeg"]),
        ("bits", 16),  # not in a JPEG
        ("bits", None),
        ("quality", 0),
        ("quality", "high"),
        ("max_side", -1),
        ("max_side", True),
    ],
)
def test_a_value_that_cannot_be_is_the_default(field, value):
    assert ExportOptions.from_dict({field: value}) == ExportOptions()


def test_the_quality_only_tells_jpegs_apart():
    assert ExportOptions("tiff", 16, 50).same_file(ExportOptions("tiff", 16, 90))
    assert not ExportOptions("jpeg", 8, 50).same_file(ExportOptions("jpeg", 8, 90))
    assert not ExportOptions("tiff", 16).same_file(ExportOptions("tiff", 8))


def test_a_built_in_name_is_known_in_any_case():
    assert is_built_in("web 2048 PX") and not is_built_in("Web")
