"""Built-in styles (#159)."""

import json

import numpy as np
import pytest

from lumina.core.edit import params, styles
from lumina.core.edit.params import Crop, Mask, Params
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
