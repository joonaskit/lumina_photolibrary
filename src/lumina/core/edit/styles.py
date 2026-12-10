"""Built-in styles (#159): looks that come with Lumina, applied as presets are.

A style is a preset document (`params.preset`) of the look sections only, every one of
them, so applying a style replaces whatever look the edit had, another style's too, and
leaves the exposure, white balance, detail, profile, framing and masks alone. They are
files shipped with Lumina (`style_files`, #170) rather than stored, so a later Lumina can
tune them; an edit keeps the numbers a style gave it, not the style's name, so a photo
never changes by itself.

Named for what they look like, not after the films that inspired them.

A style can be applied at less than its full amount (#163): `blend` mixes its look with
the look the edit had before it. The result is ordinary numbers; the amount is not kept.
"""

import numpy as np

from lumina.core.edit import curves, params
from lumina.core.edit.style_files import LOOK, Style, built_in

__all__ = ["LOOK", "STYLES", "Style", "blend", "style"]

# The built-in styles, read from `lumina/data/styles` (#170)
STYLES = built_in()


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
