"""Built-in styles (#159): looks that come with Lumina, applied as presets are.

A style is a preset document (`params.preset`) of the look sections only, every one of
them, so applying a style replaces whatever look the edit had, another style's too, and
leaves the exposure, white balance, detail, profile, framing and masks alone. They are
defined here rather than stored, so a later Lumina can tune them; an edit keeps the
numbers a style gave it, not the style's name, so a photo never changes by itself.

Named for what they look like, not after the films that inspired them.
"""

from dataclasses import dataclass

from lumina.core.edit import params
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
