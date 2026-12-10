"""Built-in styles (#159): looks that come with Lumina, applied as presets are.

A style is a preset document (`params.preset`) of the look sections only, every one of
them, so applying a style replaces whatever look the edit had, another style's too, and
leaves the exposure, white balance, detail, profile, framing and masks alone. They are
defined here rather than stored, so a later Lumina can tune them; an edit keeps the
numbers a style gave it, not the style's name, so a photo never changes by itself.

Named for what they look like, not after the films that inspired them.

A style can be applied at less than its full amount (#163): `blend` mixes its look with
the look the edit had before it. The result is ordinary numbers; the amount is not kept.
"""

from dataclasses import dataclass

import numpy as np

from lumina.core.edit import curves, params
from lumina.core.edit.params import (
    Band,
    Basic,
    Colour,
    Curves,
    Grading,
    Grain,
    Hsl,
    Matte,
    Monochrome,
    Params,
    Vignette,
    Wheel,
)

# The sections a style sets: the whole look, nothing of the photo's own
LOOK = (
    "basic",
    "colour",
    "hsl",
    "monochrome",
    "grading",
    "curves",
    "matte",
    "vignette",
    "grain",
)


@dataclass(frozen=True)
class Style:
    name: str
    # What it looks like, for a tooltip
    description: str
    look: Params

    def document(self):
        """The style as a preset document, for `params.apply_preset`."""
        return params.preset(self.look, LOOK)


_BW_NEUTRAL = Params(
    monochrome=Monochrome(enabled=True),
    curves=Curves(rgb=((0, 0), (0.25, 0.22), (0.75, 0.78), (1, 1))),
)

STYLES = (
    Style(
        "Warm portrait film",
        "Soft contrast, lifted blacks and warm, gentle skin tones, in the manner of a "
        "portrait colour negative film",
        Params(
            curves=Curves(rgb=((0, 0.05), (0.25, 0.24), (0.75, 0.78), (1, 0.97))),
            matte=Matte(black=0.08),
            colour=Colour(vibrance=-10),
            hsl=Hsl(orange=Band(saturation=-10, luminance=10)),
            grading=Grading(
                shadows=Wheel(hue=190, saturation=8), highlights=Wheel(hue=40, saturation=10)
            ),
            grain=Grain(amount=15),
        ),
    ),
    Style(
        "Vivid slide",
        "Deep blacks and saturated blues and greens, in the manner of a colour slide film",
        Params(
            basic=Basic(contrast=25, blacks=-10),
            colour=Colour(saturation=15),
            hsl=Hsl(blue=Band(saturation=15), green=Band(saturation=15)),
            grading=Grading(shadows=Wheel(hue=220, saturation=6)),
            grain=Grain(amount=8),
        ),
    ),
    Style(
        "Consumer colour film",
        "Warm yellows, olive greens and lifted blacks, in the manner of an everyday "
        "colour negative film",
        Params(
            hsl=Hsl(yellow=Band(hue=-10), green=Band(hue=-15), orange=Band(saturation=10)),
            curves=Curves(red=((0, 0), (0.75, 0.79), (1, 1))),
            matte=Matte(black=0.10),
            grading=Grading(highlights=Wheel(hue=45, saturation=8)),
            grain=Grain(amount=25),
        ),
    ),
    Style(
        "Faded",
        "Washed-out blacks and whites, muted colours and warm highlights",
        Params(
            matte=Matte(black=0.15, white=0.08, shadow_desaturation=0.3),
            colour=Colour(saturation=-20),
            basic=Basic(contrast=-10),
            grading=Grading(highlights=Wheel(hue=40, saturation=6)),
        ),
    ),
    Style(
        "Cinematic teal and orange",
        "Teal shadows and warm highlights, as graded for film",
        Params(
            grading=Grading(
                shadows=Wheel(hue=190, saturation=25),
                highlights=Wheel(hue=35, saturation=20),
                balance=-20,
            ),
            hsl=Hsl(orange=Band(saturation=10), aqua=Band(hue=15), blue=Band(hue=-15)),
            basic=Basic(contrast=10),
        ),
    ),
    Style(
        "Cross-processed",
        "Strong, shifted colours: yellow-green highlights and blue shadows, as slide film "
        "developed as negative film",
        Params(
            curves=Curves(
                red=((0, 0), (0.25, 0.20), (0.75, 0.82), (1, 1)),
                green=((0, 0), (0.25, 0.22), (0.75, 0.80), (1, 1)),
                blue=((0, 0.12), (0.5, 0.5), (1, 0.88)),
            ),
            colour=Colour(saturation=10),
        ),
    ),
    Style(
        "Space-age slide",
        "Hard contrast, black skies, a cool cast and restrained reds with fine grain, in "
        "the manner of the slide film of 1960s and 70s spaceflight photographs",
        Params(
            basic=Basic(contrast=30, highlights=-10, blacks=-25),
            colour=Colour(saturation=-5),
            hsl=Hsl(
                red=Band(saturation=-15),
                orange=Band(saturation=-10),
                blue=Band(hue=-5, saturation=10),
            ),
            curves=Curves(rgb=((0, 0), (0.25, 0.22), (0.75, 0.79), (1, 1))),
            grading=Grading(shadows=Wheel(hue=200, saturation=10)),
            grain=Grain(amount=6, size=20),
            vignette=Vignette(amount=-8),
        ),
    ),
    Style(
        "Faded space-age slide",
        "Flat, muted and magenta, with lifted blacks, as an old spaceflight slide whose "
        "cyan and yellow dyes have faded",
        Params(
            curves=Curves(
                red=((0, 0), (0.5, 0.56), (1, 1)),
                green=((0, 0), (0.5, 0.46), (1, 1)),
                blue=((0, 0), (0.5, 0.48), (1, 1)),
            ),
            matte=Matte(black=0.10, white=0.05),
            colour=Colour(saturation=-25),
            grading=Grading(highlights=Wheel(hue=330, saturation=8)),
            grain=Grain(amount=10),
        ),
    ),
    Style(
        "B&W neutral",
        "Black and white with a gentle contrast",
        _BW_NEUTRAL,
    ),
    Style(
        "B&W high contrast",
        "Black and white with deep blacks, dark skies and coarse grain, as through a red "
        "filter on a fast film",
        Params(
            monochrome=Monochrome(enabled=True, red=20, orange=10, blue=-30, aqua=-15),
            basic=Basic(contrast=35, blacks=-20),
            grain=Grain(amount=35, size=40),
            vignette=Vignette(amount=-15),
        ),
    ),
    Style(
        "B&W soft matte",
        "Black and white with low contrast, lifted blacks and fine grain",
        Params(
            monochrome=Monochrome(enabled=True, orange=15, blue=-10),
            basic=Basic(contrast=-15),
            matte=Matte(black=0.12),
            grain=Grain(amount=15),
        ),
    ),
    Style(
        "B&W fine grain",
        "Crisp black and white with firm contrast, deep blacks, pale skies and fine "
        "grain, in the manner of a slow panchromatic film",
        Params(
            monochrome=Monochrome(enabled=True, red=-10, orange=-5, aqua=20, blue=30),
            basic=Basic(contrast=25, blacks=-25),
            grain=Grain(amount=8, size=20),
        ),
    ),
    Style(
        "Sepia",
        "Black and white toned warm brown",
        _BW_NEUTRAL.with_changes(
            grading=Grading(
                shadows=Wheel(hue=35, saturation=25), highlights=Wheel(hue=45, saturation=15)
            )
        ),
    ),
    Style(
        "Selenium",
        "Black and white with cool, purple-toned shadows",
        _BW_NEUTRAL.with_changes(
            grading=Grading(
                shadows=Wheel(hue=260, saturation=15), highlights=Wheel(hue=40, saturation=5)
            )
        ),
    ),
)


def style(name):
    """The style called `name`, or None."""
    return next((each for each in STYLES if each.name == name), None)


def blend(before, after, amount):
    """`after` (an edit with a style applied) with its look taken `amount` (0 to 1) of
    the way from `before`'s look: 0 gives `before`'s look, 1 `after` itself. Only the
    look sections are mixed; the rest is `after`'s, which a style leaves as it was.

    Numbers are mixed linearly. A grading wheel's hue turns the short way round, or is the
    other wheel's when one has no saturation. A curve is mixed at the points of both curves.
    Black and white is on or off: it is `after`'s at any amount above 0, and only its mix
    is mixed."""
    amount = min(max(float(amount), 0.0), 1.0)
    if amount >= 1.0:
        return after
    if amount <= 0.0:
        return params.apply_preset(after, params.preset(before, LOOK))
    old, new = before.to_dict(), after.to_dict()
    whole = dict(new)
    for name in LOOK:
        if name == "curves":
            whole[name] = {
                channel: _curve(old[name][channel], new[name][channel], amount)
                for channel in params.CHANNELS
            }
        else:
            whole[name] = _mixed(old[name], new[name], amount)
    for name in params.RANGES:
        whole["grading"][name] = _wheel(old["grading"][name], new["grading"][name], amount)
    return params.from_dict(whole)


def _mixed(old, new, amount):
    if isinstance(new, dict):
        return {key: _mixed(old.get(key, value), value, amount) for key, value in new.items()}
    if isinstance(new, bool):
        return new
    if isinstance(new, (int, float)) and isinstance(old, (int, float)):
        return old + (new - old) * amount
    return new


def _wheel(old, new, amount):
    hue_old, hue_new = old["hue"], new["hue"]
    if not old["saturation"]:
        hue_old = hue_new
    elif not new["saturation"]:
        hue_new = hue_old
    turn = (hue_new - hue_old + 180.0) % 360.0 - 180.0
    return {
        "hue": (hue_old + turn * amount) % 360.0,
        "saturation": old["saturation"] + (new["saturation"] - old["saturation"]) * amount,
        "luminance": old["luminance"] + (new["luminance"] - old["luminance"]) * amount,
    }


def _curve(old, new, amount):
    xs = np.unique(np.array([p[0] for p in (*old, *new)], dtype=np.float64))
    ys = (1 - amount) * curves.evaluate(old, xs) + amount * curves.evaluate(new, xs)
    return [list(point) for point in params.normalize_curve(zip(xs, ys, strict=True))]
