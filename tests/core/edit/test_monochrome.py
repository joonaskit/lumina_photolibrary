"""Black and white (#158): greys, each colour band as light as its mix says."""

import json

import numpy as np
import pytest

from lumina.core.edit import colour, monochrome, params
from lumina.core.edit.params import Band, Colour, Grading, Hsl, Monochrome, Params, Wheel
from lumina.core.edit.pipeline import render, srgb_decode

RED, GREEN, BLUE, GREY, ORANGE = (
    [0.8, 0.2, 0.2],
    [0.2, 0.7, 0.2],
    [0.2, 0.2, 0.8],
    [0.45, 0.45, 0.45],
    [0.9, 0.55, 0.2],
)
ON = Monochrome(enabled=True)


def patch(encoded, size=4):
    """A patch of one colour, given by its sRGB-encoded values, as linear floats."""
    linear = srgb_decode(np.array(encoded, dtype=np.float64)).astype(np.float32)
    return np.ones((size, size, 3), dtype=np.float32) * linear


def shown(image, edit):
    """The first pixel rendered, as 16-bit codes scaled to [0, 1]."""
    return render(image, edit, bits=16)[0, 0] / 65535.0


def luma_of(rgb):
    return float(np.asarray(rgb, dtype=np.float32) @ colour.LUMA)


def bw(**mix):
    return Params(monochrome=Monochrome(enabled=True, **mix))


@pytest.mark.parametrize("encoded", [RED, GREEN, BLUE, GREY, ORANGE])
def test_with_no_mix_each_pixel_is_its_luma(encoded):
    out = shown(patch(encoded), bw())

    assert out[0] == out[1] == out[2]
    assert out[0] == pytest.approx(luma_of(encoded), abs=1 / 255)


def test_switched_off_the_mix_changes_nothing():
    image = np.random.default_rng(2).random((16, 16, 3), dtype=np.float32)
    edit = Params(monochrome=Monochrome(enabled=False, red=-100, blue=60))

    assert edit.monochrome.is_identity()
    assert np.array_equal(render(image, edit), render(image, Params()))


def test_a_band_darkens_or_lightens_its_colour_and_leaves_grey_alone():
    darker = shown(patch(RED), bw(red=-100))[0]
    lighter = shown(patch(RED), bw(red=100))[0]
    plain = shown(patch(RED), bw())[0]

    assert darker < plain - 0.2 and lighter > plain + 0.2
    assert shown(patch(GREY), bw(red=-100))[0] == pytest.approx(shown(patch(GREY), bw())[0])
    # A band leaves colours it does not reach where they were
    assert shown(patch(BLUE), bw(red=-100))[0] == pytest.approx(shown(patch(BLUE), bw())[0])


def test_the_mix_follows_the_strength_of_the_colour():
    weak = [0.5, 0.4, 0.4]
    plain, mixed = shown(patch(weak), bw())[0], shown(patch(weak), bw(red=-100))[0]
    strong_plain, strong_mixed = shown(patch(RED), bw())[0], shown(patch(RED), bw(red=-100))[0]

    assert 0 < plain - mixed < (strong_plain - strong_mixed) / 3


def test_a_mix_of_zero_is_no_table():
    assert monochrome.table(Monochrome(enabled=True)) is None
    assert monochrome.table(Monochrome(enabled=True, green=10)) is not None


def test_black_and_white_stands_in_for_vibrance_saturation_and_the_bands():
    edit = bw()
    coloured = edit.with_changes(
        colour=Colour(vibrance=50, saturation=-40), hsl=Hsl(red=Band(luminance=80))
    )
    image = np.random.default_rng(4).random((16, 16, 3), dtype=np.float32)

    assert np.array_equal(render(image, coloured), render(image, edit))


def test_grading_tones_the_greys():
    toned = bw().with_changes(grading=Grading(shadows=Wheel(hue=35, saturation=60)))

    out = shown(patch([0.2, 0.2, 0.2]), toned)

    # Warmer in the shadows: red over blue
    assert out[0] > out[2] + 0.01


def test_8_and_16_bits_and_tiles_agree():
    image = np.random.default_rng(3).random((40, 24, 3), dtype=np.float32)
    edit = bw(red=40, blue=-60, green=20)

    eight = render(image, edit, bits=8).astype(np.float64)
    sixteen = render(image, edit, bits=16).astype(np.float64) / 257.0
    assert np.abs(eight - sixteen).max() <= 1.0
    assert np.array_equal(render(image, edit, tile_rows=7), render(image, edit, tile_rows=0))


@pytest.mark.parametrize("region", [(0, 0, 20, 15), (7, 9, 40, 31)])
def test_a_region_is_the_same_pixels_as_in_the_whole_render(region):
    image = (np.random.default_rng(6).random((31, 40, 3)) * 65535).astype(np.uint16)
    edit = bw(orange=30, blue=-50)
    left, top, right, bottom = region

    whole = render(image, edit, bits=16)
    part = render(image, edit, bits=16, region=region)

    assert np.abs(part.astype(np.int32) - whole[top:bottom, left:right]).max() <= 2


def test_an_older_edit_reads_with_black_and_white_off():
    old = {"version": 12, "exposure": 0.5}

    edit = params.from_dict(old)

    assert edit.monochrome == Monochrome()
    assert edit == Params(exposure=0.5)


def test_black_and_white_survives_json_and_bad_values_fall_back():
    edit = bw(red=-30, aqua=55)
    assert params.from_json(edit.to_json()) == edit

    damaged = params.from_dict(
        {"version": params.VERSION, "monochrome": {"enabled": "yes", "red": 500, "blue": "x"}}
    )
    assert damaged.monochrome == Monochrome(enabled=False, red=100.0)


def test_a_preset_with_black_and_white_applies_it():
    saved = json.loads(json.dumps(params.preset(bw(blue=-40), ["monochrome"])))

    applied = params.apply_preset(Params(exposure=1.0), saved)

    assert applied == Params(exposure=1.0, monochrome=Monochrome(enabled=True, blue=-40))
