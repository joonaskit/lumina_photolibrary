"""What a step of an edit's history is called (#83)."""

import pytest

from lumina.core.edit import history
from lumina.core.edit.params import (
    Band,
    Basic,
    Crop,
    Curves,
    Hsl,
    Mask,
    Matte,
    Params,
    Sharpening,
)


@pytest.mark.parametrize(
    ("after", "name"),
    [
        (Params(exposure=0.7), "Exposure +0.70"),
        (Params(exposure=1.0), "Exposure +1.00"),
        (Params(basic=Basic(contrast=20)), "Contrast +20"),
        (Params(temperature=-12), "Temperature -12"),
        (Params(straighten=2.5), "Straighten +2.5"),
        (Params(sharpening=Sharpening(amount=40)), "Sharpening Amount 40"),
        (Params(hsl=Hsl(red=Band(hue=10))), "HSL Red Hue +10"),
        (Params(flip_horizontal=True), "Flip Horizontal On"),
        (Params(crop=Crop(0.1, 0.1, 0.9, 0.9)), "Crop"),
        (Params(curves=Curves(rgb=((0, 0), (0.5, 0.6), (1, 1)))), "Tone Curve"),
        (Params(masks=(Mask(kind="radial"),)), "Local Adjustments"),
        (Params(rotate=1), "Rotate"),
        # Several values of one section, or two sections, are named by the sections
        (Params(basic=Basic(contrast=5, shadows=10)), "Light"),
        (Params(exposure=1.0, basic=Basic(contrast=5)), "Light"),
        (Params(exposure=1.0, matte=Matte(black=10)), "Light, Matte"),
        (Params(exposure=1.0, temperature=3, matte=Matte(black=10)), history.SEVERAL),
    ],
)
def test_a_step_is_named_by_what_it_changed(after, name):
    assert history.describe(Params(), after) == name


def test_a_step_back_is_named_by_the_value_it_ends_at():
    assert history.describe(Params(exposure=0.7), Params()) == "Exposure 0.00"


def test_the_first_state_is_where_the_edit_opened():
    states = [Params(), Params(exposure=0.5), Params(exposure=0.5, tint=4)]

    assert history.labels(states) == [history.FIRST, "Exposure +0.50", "Tint +4"]
    assert history.labels([]) == []
