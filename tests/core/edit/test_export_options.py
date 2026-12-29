"""Export options kept as presets: written as plain data and read back, also by another
version of the app."""

import json
import re

import pytest

from lumina.core.dbtypes import Photo
from lumina.core.edit.export_options import (
    BUILT_IN_PRESETS,
    ExportOptions,
    is_built_in,
    suggested_name,
    template_error,
)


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


# File name templates

SHOT = Photo(1, captured="2026-10-05T08:09:10.500", model="Canon EOS 90D", lens="EF 50mm", rating=4)


def named(template, photo=SHOT, source="/p/IMG_1.CR3", **more):
    return suggested_name(source, ExportOptions(name_template=template), photo=photo, **more)


@pytest.mark.parametrize(
    "template, name",
    [
        ("{name}", "IMG_1"),
        ("{date}", "2026-10-05"),
        ("{time}", "080910"),
        ("{year}.{month}.{day}", "2026.10.05"),
        ("{camera}", "Canon EOS 90D"),
        ("{lens}", "EF 50mm"),
        ("{seq}", "7"),
        ("{seq:3}", "007"),
        ("{rating}", "4"),
        ("Trip {date}_{name}", "Trip 2026-10-05_IMG_1"),
    ],
)
def test_a_token_is_the_photos_value(template, name):
    assert named(template, number=7) == name + ".jpg"


def test_a_virtual_copys_number_is_in_its_name_token():
    assert named("{date}_{name}", copy=2) == "2026-10-05_IMG_1-copy2.jpg"


def test_a_number_longer_than_its_padding_is_whole():
    assert named("{seq:2}", number=1234) == "1234.jpg"


@pytest.mark.parametrize(
    "template, name",
    [
        ("{name}_{date}_{seq}", "IMG_1_1"),
        ("{name} - {camera} - {lens} - {seq}", "IMG_1 - 1"),
        ("{date}_{name}", "IMG_1"),
        ("{name}_{rating}", "IMG_1"),
        ("{date}{time}{year}{month}{day}{name}", "IMG_1"),
    ],
)
def test_a_missing_value_takes_its_separator_with_it(template, name):
    assert named(template, photo=Photo(1)) == name + ".jpg"


def test_a_time_that_is_only_the_files_is_not_a_capture_date():
    photo = Photo(1, file_time="2020-01-01T00:00:00", taken="2020-01-01T00:00:00")

    assert named("{date}_{name}", photo=photo) == "IMG_1.jpg"


def test_separators_that_are_the_photos_or_the_users_own_are_kept():
    assert named("{name}__{seq}", source="/p/a__b_.jpg") == "a__b___1.jpg"
    assert named("{name}{lens}", photo=Photo(1), source="/p/a_.jpg") == "a_.jpg"


@pytest.mark.parametrize(
    "template, name",
    [
        ("a/b\0c\nd", "a_b_c_d"),
        ("{lens}", "f_2.8"),
        (" ..{seq}", "1"),
        ("../../{seq}", "_.._1"),
        ("{seq} ", "1"),
    ],
)
def test_a_name_is_made_safe(template, name):
    assert named(template, photo=Photo(1, lens="f/2.8")) == name + ".jpg"


@pytest.mark.parametrize("template", ["", "  ", "...", "{date}", "{date}_{lens}"])
def test_an_empty_name_is_the_photos(template):
    assert named(template, photo=Photo(1)) == "IMG_1.jpg"


@pytest.mark.parametrize("source", ["/p/.hidden.jpg", "/p/ a .jpg", "/p/a\nb.jpg", "/p/a{b}.jpg"])
def test_the_default_template_is_the_photos_name_exactly(source):
    stem = source.removeprefix("/p/").removesuffix(".jpg")

    assert ExportOptions().name_template == "{name}"
    assert suggested_name(source, ExportOptions()) == stem + ".jpg"


@pytest.mark.parametrize(
    "template, told",
    [
        ("{nmae}", "{nmae}"),
        ("{Date}", "{Date}"),
        ("{}", "{}"),
        ("{name:3}", "{name:3}"),
        ("{seq:0}", "{seq:0}"),
        ("{seq:x}", "{seq:x}"),
        ("{name", "brace"),
        ("name}", "brace"),
        ("{{name}}", "brace"),
    ],
)
def test_a_template_that_cannot_be_is_refused_saying_why(template, told):
    assert told in template_error(template)
    with pytest.raises(ValueError, match=re.escape(told)):
        ExportOptions(name_template=template).check()


def test_a_template_round_trips_and_an_unusable_one_is_the_default():
    options = ExportOptions(name_template="{date}_{seq:3}")
    options.check()

    assert ExportOptions.from_dict(json.loads(json.dumps(options.to_dict()))) == options
    assert ExportOptions.from_dict({"name_template": "{new}"}) == ExportOptions()
    assert ExportOptions.from_dict({"name_template": 3}) == ExportOptions()


# Watermark option tests

def test_watermark_defaults():
    """Test that watermark fields have correct defaults."""
    options = ExportOptions()
    assert options.watermark_text == ""
    assert options.watermark_image is None
    assert options.watermark_corner == "bottom_right"
    assert options.watermark_size == 0.1
    assert options.watermark_opacity == 0.5
    assert options.watermark_margin == 20
    assert options.watermark_colour == "white"


def test_watermark_round_trip_through_json():
    """Test that watermark options round-trip through JSON."""
    options = ExportOptions(
        watermark_text="My Watermark",
        watermark_corner="top_left",
        watermark_size=0.15,
        watermark_opacity=0.7,
        watermark_margin=30,
        watermark_colour="black"
    )
    options.check()

    restored = ExportOptions.from_dict(json.loads(json.dumps(options.to_dict())))
    assert restored == options


def test_watermark_image_round_trip():
    """Test that watermark image path round-trips through JSON."""
    options = ExportOptions(
        watermark_image="/path/to/watermark.png",
        watermark_corner="centre"
    )
    options.check()

    restored = ExportOptions.from_dict(json.loads(json.dumps(options.to_dict())))
    assert restored.watermark_image == "/path/to/watermark.png"
    assert restored.watermark_corner == "centre"


@pytest.mark.parametrize(
    "field, value",
    [
        ("watermark_corner", "invalid_corner"),
        ("watermark_size", -0.1),
        ("watermark_size", 1.5),
        ("watermark_opacity", -0.1),
        ("watermark_opacity", 1.5),
        ("watermark_margin", -1),
        ("watermark_colour", "red"),
    ],
)
def test_invalid_watermark_values_are_default(field, value):
    """Test that invalid watermark values fall back to defaults."""
    result = ExportOptions.from_dict({field: value})
    default = ExportOptions()
    assert getattr(result, field) == getattr(default, field)


def test_watermark_check_validation():
    """Test that check() validates watermark fields."""
    # Valid options should pass
    ExportOptions(
        watermark_corner="top_left",
        watermark_size=0.5,
        watermark_opacity=0.8,
        watermark_margin=10,
        watermark_colour="black",
    ).check()

    # Invalid corner
    with pytest.raises(ValueError, match="unknown watermark corner"):
        ExportOptions(watermark_corner="invalid").check()

    # Invalid size
    with pytest.raises(ValueError, match="watermark_size"):
        ExportOptions(watermark_size=2.0).check()

    # Invalid opacity
    with pytest.raises(ValueError, match="watermark_opacity"):
        ExportOptions(watermark_opacity=1.5).check()

    # Invalid margin
    with pytest.raises(ValueError, match="watermark_margin"):
        ExportOptions(watermark_margin=-5).check()

    # Invalid colour
    with pytest.raises(ValueError, match="watermark_colour"):
        ExportOptions(watermark_colour="red").check()
