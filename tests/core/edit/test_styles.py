"""Built-in styles (#159)."""

import json

import numpy as np
import pytest

from lumina.core.edit import curves, params, styles
from lumina.core.edit.params import Colour, Crop, Curves, Grading, Mask, Params, Wheel
from lumina.core.edit.pipeline import render

NAMES = [style.name for style in styles.STYLES]


def applied(style, edit=None):
    return params.apply_preset(edit or Params(), style.document())


def test_the_names_are_unique():
    assert len(set(NAMES)) == len(NAMES)
    assert all(styles.style(name).name == name for name in NAMES)
    assert styles.style("No such style") is None


@pytest.mark.parametrize("name", NAMES)
def test_a_style_is_every_look_section_and_nothing_else(name):
    document = styles.style(name).document()

    assert set(document) == {"version", *styles.LOOK}
    # As stored and read back, it is the same
    assert params.preset(params.from_dict(json.loads(json.dumps(document))), styles.LOOK) == (
        document
    )


@pytest.mark.parametrize("name", NAMES)
def test_a_style_leaves_the_photo_s_own_settings_alone(name):
    edit = Params(
        exposure=0.7,
        temperature=12.0,
        rotate=1,
        crop=Crop(0.1, 0.1, 0.9, 0.9),
        masks=(Mask(kind="radial"),),
    )

    result = applied(styles.style(name), edit)

    assert (result.exposure, result.temperature, result.rotate, result.crop, result.masks) == (
        edit.exposure,
        edit.temperature,
        edit.rotate,
        edit.crop,
        edit.masks,
    )


@pytest.mark.parametrize("first", NAMES)
def test_a_second_style_replaces_the_first(first):
    second = styles.style("Faded")

    assert applied(second, applied(styles.style(first))) == applied(second)


@pytest.mark.parametrize("name", [name for name in NAMES if name.startswith("B&W")])
def test_the_black_and_white_styles_render_grey(name):
    image = np.random.default_rng(1).random((16, 16, 3), dtype=np.float32)
    style = styles.style(name)
    # Grain and vignette add no colour; grading is the only toning
    out = render(image, applied(style)).astype(np.int32)

    assert style.look.monochrome.enabled
    assert np.array_equal(out[..., 0], out[..., 1]) and np.array_equal(out[..., 1], out[..., 2])


@pytest.mark.parametrize("name", ["Sepia", "Selenium"])
def test_the_toned_styles_are_black_and_white_with_a_tint(name):
    style = styles.style(name)
    out = render(np.full((8, 8, 3), 0.05, np.float32), applied(style)).astype(np.int32)

    assert style.look.monochrome.enabled
    assert np.abs(out[..., 0] - out[..., 2]).max() > 2


@pytest.mark.parametrize("name", NAMES)
def test_every_style_changes_the_photo(name):
    image = np.random.default_rng(2).random((16, 16, 3), dtype=np.float32)

    assert not np.array_equal(render(image, applied(styles.style(name))), render(image, Params()))


# The amount (#163)

BEFORE = Params(
    exposure=0.4,
    colour=Colour(saturation=20),
    grading=Grading(shadows=Wheel(hue=350, saturation=10)),
    curves=Curves(rgb=((0, 0), (0.5, 0.6), (1, 1))),
)


@pytest.mark.parametrize("name", NAMES)
def test_amount_0_is_the_edit_before_the_style_and_1_the_style(name):
    after = applied(styles.style(name), BEFORE)

    assert styles.blend(BEFORE, after, 0) == BEFORE
    assert styles.blend(BEFORE, after, 1) == after


def test_numbers_are_mixed_linearly_and_the_rest_is_the_edit_s():
    after = applied(styles.style("Faded"), BEFORE)

    half = styles.blend(BEFORE, after, 0.5)

    assert half.colour.saturation == pytest.approx(
        (BEFORE.colour.saturation + after.colour.saturation) / 2
    )
    assert half.matte.black == pytest.approx(after.matte.black / 2)
    assert half.exposure == BEFORE.exposure


def test_a_wheel_turns_the_short_way_or_takes_the_hue_of_the_one_with_colour():
    before = Params(grading=Grading(shadows=Wheel(hue=350, saturation=10)))
    after = Params(
        grading=Grading(
            shadows=Wheel(hue=30, saturation=10), highlights=Wheel(hue=40, saturation=20)
        )
    )

    half = styles.blend(before, after, 0.5).grading

    assert half.shadows.hue == pytest.approx(10) and half.shadows.saturation == 10
    # No colour before: the style's hue, at half its saturation
    assert (half.highlights.hue, half.highlights.saturation) == (40, 10)


def test_a_curve_is_mixed_at_the_points_of_both():
    before = Params(curves=Curves(rgb=((0, 0), (0.5, 0.6), (1, 1))))
    after = Params(curves=Curves(rgb=((0, 0.1), (0.25, 0.2), (1, 1))))

    points = dict(styles.blend(before, after, 0.5).curves.rgb)

    assert set(points) == {0, 0.25, 0.5, 1}
    assert points[0] == pytest.approx(0.05)
    assert points[0.5] == pytest.approx((0.6 + curves.evaluate(after.curves.rgb, [0.5])[0]) / 2)


def test_black_and_white_follows_the_style_above_0_and_only_its_mix_is_mixed():
    after = applied(styles.style("B&W high contrast"), BEFORE)

    low = styles.blend(BEFORE, after, 0.01)

    assert low.monochrome.enabled
    assert low.monochrome.red == pytest.approx(after.monochrome.red * 0.01)
    assert not styles.blend(BEFORE, after, 0).monochrome.enabled
