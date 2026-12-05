"""The clipping warning (#81): where an 8-bit image is clipped, and the Develop worker's
renders with it painted over them."""

import numpy as np
import pytest
from PIL import Image

from lumina.core import live
from lumina.core.edit import clipping, session
from lumina.core.edit.params import Params


def test_the_masks_find_a_colour_at_its_top_and_all_three_at_zero():
    pixels = np.array(
        [[[255, 10, 10], [255, 255, 255], [0, 0, 0], [0, 0, 5], [254, 254, 254]]], np.uint8
    )

    highlights, shadows = clipping.masks(pixels)

    assert highlights.tolist() == [[True, True, False, False, False]]
    assert shadows.tolist() == [[False, False, True, False, False]]


def test_painting_changes_only_the_clipped_pixels():
    pixels = np.array([[[255, 10, 10], [0, 0, 0], [0, 0, 5], [120, 130, 140]]], np.uint8)

    clipping.paint(pixels)

    assert pixels[0].tolist() == [
        list(clipping.HIGHLIGHT),
        list(clipping.SHADOW),
        [0, 0, 5],
        [120, 130, 140],
    ]


def test_the_overlay_is_clear_but_where_it_is_clipped():
    pixels = np.array([[[255, 10, 10], [0, 0, 0], [60, 60, 60]]], np.uint8)

    overlay = clipping.overlay(pixels)

    assert overlay.shape == (1, 3, 4)
    assert overlay[0].tolist() == [[*clipping.HIGHLIGHT, 255], [*clipping.SHADOW, 255], [0] * 4]
    # The live view's warning is the same
    assert np.array_equal(live.clipping(pixels), overlay)


@pytest.fixture
def photo(tmp_path):
    """White at the left, black at the right, grey between: clipped at both ends."""
    pixels = np.full((200, 300, 3), 128, np.uint8)
    pixels[:, :100] = 255
    pixels[:, 200:] = 0
    path = tmp_path / "ends.png"
    Image.fromarray(pixels).save(path)
    session.open_photo(str(path))
    yield str(path)
    session.close()


def rgb(rendered):
    return np.frombuffer(rendered.data, np.uint8).reshape(rendered.height, rendered.width, 3)


@pytest.mark.parametrize("kind", [session.PROXY, session.SCREEN])
def test_a_render_with_the_warning_paints_it_and_keeps_the_histogram(photo, kind):
    params = Params().to_json()
    plain = session.render(photo, params, kind, 300)
    warned = session.render(photo, params, kind, 300, True)

    # The histogram is of the photo, not of the warning
    assert np.array_equal(plain.histogram, warned.histogram)
    assert plain.histogram[0][255] > 0 and plain.histogram[0][0] > 0
    pixels = rgb(warned)
    width = warned.width
    assert (pixels[:, : width // 4] == clipping.HIGHLIGHT).all()
    assert (pixels[:, -width // 4 :] == clipping.SHADOW).all()
    # Between, as it was
    middle = slice(width * 2 // 5, width * 3 // 5)
    assert np.array_equal(pixels[:, middle], rgb(plain)[:, middle])


def test_a_part_rendered_at_the_zoom_has_the_warning_too(photo):
    params = Params().to_json()
    plain = session.render_region(photo, params, 1.0, (0.5, 0.5), (300, 200))
    warned = session.render_region(photo, params, 1.0, (0.5, 0.5), (300, 200), True)

    pixels = rgb(warned)
    assert (pixels[:, :90] == clipping.HIGHLIGHT).all()
    assert (pixels[:, 210:] == clipping.SHADOW).all()
    assert np.array_equal(pixels[:, 120:180], rgb(plain)[:, 120:180])


def test_a_render_that_clips_says_so_in_its_histogram(photo):
    # Two stops up, the grey stays and the white is still at the top
    brighter = session.render(photo, Params(exposure=2.0).to_json(), session.SCREEN, 300)
    total = brighter.width * brighter.height
    assert brighter.histogram[0][255] / total > 0.3
