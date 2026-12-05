"""The clipping warning, without Qt: where an 8-bit image is clipped, shown in colour
over it. Red where a colour is at its brightest (255), blue where all three are at their
darkest (0). Used by the Develop view's renders (#81) and the live view's frames (#59).
"""

import numpy as np

# The warning's colours: red where a colour is at its top, blue where all three are at 0
HIGHLIGHT = (255, 0, 0)
SHADOW = (0, 96, 255)


def masks(pixels):
    """Where the (height, width, 3) uint8 `pixels` are clipped: (highlights, shadows),
    two (height, width) bool arrays. A highlight is any colour at 255, a shadow all three
    at 0."""
    return (pixels >= 255).any(axis=2), (pixels <= 0).all(axis=2)


def overlay(pixels):
    """The warning for `pixels` as an RGBA (height, width, 4) uint8 array, clear but where
    it is clipped: to draw over them."""
    highlights, shadows = masks(pixels)
    out = np.zeros((*pixels.shape[:2], 4), np.uint8)
    out[highlights] = (*HIGHLIGHT, 255)
    out[shadows] = (*SHADOW, 255)
    return out


def paint(pixels):
    """Paint the warning into `pixels` (uint8, (height, width, 3)), in place."""
    highlights, shadows = masks(pixels)
    pixels[highlights] = HIGHLIGHT
    pixels[shadows] = SHADOW
