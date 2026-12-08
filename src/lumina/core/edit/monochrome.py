"""Black and white: the photo as greys, each colour band lighter or darker by its mix.

Each pixel becomes its luma (on sRGB-encoded values, as the colour steps measure it),
then moves up or down by its band's mix: the eight bands of the HSL panel, blended
between their centres by the same table over the hue (hsl.py). How far the mix moves a
pixel follows its chroma (brightest channel less darkest), so a grey pixel stays where it
was and a strong colour moves the most: a mix of +100 lightens a pure colour by
MAX_MIX, -100 darkens it as much, as a coloured filter on black-and-white film would.
With every mix at zero the result is the plain luma.

It runs in the colour step in place of vibrance, saturation and the HSL bands, which
have no colour left to act on; colour grading comes after it, so the greys can be toned.
"""

from functools import lru_cache

import numpy as np

from lumina.core.edit import colour, hsl, params

# How far a mix of 100 moves a pure colour (chroma 1), in encoded values
MAX_MIX = 0.5


@lru_cache(maxsize=8)
def table(monochrome):
    """What the mix of `monochrome` (params.Monochrome) makes of each hue, as a float32
    table over `hsl.hue_index`'s entries, or None when every mix is zero."""
    values = [getattr(monochrome, band) for band in params.BANDS]
    if not any(values):
        return None
    return (hsl.blend(values) * (MAX_MIX / 100.0)).astype(np.float32)


def adjust_rows(encoded, mix):
    """`encoded` (rows x W x 3 float32, sRGB-encoded) in black and white, in place. `mix`
    is `table(monochrome)`."""
    grey = encoded @ colour.LUMA
    if mix is not None:
        r, g, b = np.ascontiguousarray(np.moveaxis(encoded, -1, 0))
        high = np.maximum(np.maximum(r, g), b)
        low = np.minimum(np.minimum(r, g), b)
        grey += mix[hsl.hue_index(r, g, b, high, low)] * (high - low)
        np.clip(grey, 0.0, 1.0, out=grey)
    encoded[:] = grey[..., None]
