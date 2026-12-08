"""What a step of an edit's history did, in words (#83): "Exposure +0.70", "Crop",
"Light", worked out from the parameters before and after the step, so every way an edit
changes (a slider, a preset, a paste, Auto, a snapshot) is named without each saying
what it did.
"""

# The top-level fields of the edit (as `Params.to_dict` has them), in words: a step that
# changes several values of one of them is named by it
_TITLES = {
    "exposure": "Exposure",
    "white_balance": "White Balance",
    "basic": "Light",
    "presence": "Presence",
    "sharpening": "Sharpening",
    "noise": "Noise Reduction",
    "colour": "Colour",
    "hsl": "HSL",
    "monochrome": "Black & White",
    "grading": "Colour Grading",
    "curves": "Tone Curve",
    "matte": "Matte",
    "vignette": "Vignette",
    "grain": "Grain",
    "lens": "Lens Corrections",
    "profile": "Profile",
    "rotate": "Rotate",
    "flip_horizontal": "Flip Horizontal",
    "flip_vertical": "Flip Vertical",
    "perspective": "Perspective",
    "straighten": "Straighten",
    "crop": "Crop",
    "masks": "Local Adjustments",
}
# Fields whose values are named without their group's title: "Contrast", not "Light
# Contrast"
_PLAIN = {"basic", "presence", "colour", "white_balance"}
# Values that go both ways from 0, shown with their sign
_SIGNED = {
    "exposure",
    "white_balance",
    "basic",
    "presence",
    "colour",
    "hsl",
    "monochrome",
    "grading",
}
_SIGNED_LEAVES = {"straighten", "balance"}
# Values shown with as many decimals as their slider shows, even when whole
_DECIMALS = {"exposure": 2, "straighten": 1}
# Named as a whole, whatever changed in them: their values say nothing on their own
_WHOLE = {"curves", "crop", "masks", "profile", "rotate", "perspective"}
# Fields the Develop panel shows together, named together: exposure is in Light
_GROUPED = {"exposure": "basic"}
# A step changing more groups than this is "Several changes"
_MOST_NAMED = 2
FIRST = "Opened"
SEVERAL = "Several changes"


def describe(before, after):
    """What changed from the edit `before` to `after` (both `Params`), in a few words."""
    old, new = _leaves(before), _leaves(after)
    changed = sorted(
        (key for key in old.keys() | new.keys() if old.get(key) != new.get(key)),
        key=_order,
    )
    if not changed:
        return "No change"
    groups = list(dict.fromkeys(_GROUPED.get(key[0], key[0]) for key in changed))
    if len(changed) == 1 and groups[0] not in _WHOLE:
        key = changed[0]
        return f"{_name(key)} {_value(key, new.get(key))}"
    if len(groups) > _MOST_NAMED:
        return SEVERAL
    return ", ".join(_TITLES.get(group, _words(group)) for group in groups)


def _leaves(params):
    # {(group, …, name): value} of every value of the edit; lists (curve points, masks)
    # are values as a whole
    found = {}

    def walk(path, value):
        if isinstance(value, dict):
            for name, inner in value.items():
                walk((*path, name), inner)
        else:
            found[path] = value

    whole = params.to_dict()
    whole.pop("version", None)
    walk((), whole)
    return found


_ORDER = {name: index for index, name in enumerate(_TITLES)}


def _order(key):
    return (_ORDER.get(key[0], len(_ORDER)), key)


def _words(name):
    return name.replace("_", " ").title()


def _name(key):
    group, *rest = key
    if not rest:
        return _TITLES.get(group, _words(group))
    words = " ".join(_words(part) for part in rest)
    if group in _PLAIN:
        return words
    return f"{_TITLES.get(group, _words(group))} {words}"


def _value(key, value):
    if isinstance(value, bool):
        return "On" if value else "Off"
    if not isinstance(value, (int, float)):
        return ""
    signed = key[0] in _SIGNED or key[-1] in _SIGNED_LEAVES
    sign = "+" if signed and value > 0 else ""
    if key[-1] in _DECIMALS:
        return f"{sign}{value:.{_DECIMALS[key[-1]]}f}"
    if float(value).is_integer():
        return f"{sign}{value:.0f}"
    return f"{sign}{value:.2f}"


def labels(states):
    """A name for each of the edit's states in order, the first being where it opened:
    each named by what changed from the one before."""
    if not states:
        return []
    return [FIRST] + [describe(a, b) for a, b in zip(states, states[1:], strict=False)]
