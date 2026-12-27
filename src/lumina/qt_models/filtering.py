"""The values of the grid's filters, and how many cells each choice would show.

A cell is what the grid shows, as LibraryModel composes it: a collapsed stack is its top
alone, a member of an open stack is there only when its top is, each open virtual copy is
a cell, and with the Blurry filter on the grid is flat. A choice is counted with the other
filters as they are and its own filter replaced.

Counted from the model's rows on a worker thread, not in SQL: most filters are applied in
the model. Plain Python. Photos alike in all the filters look at are counted together, so
that a big library costs one short pass and the rest is done once for each kind.
"""

from collections import Counter

from lumina.core import keywords as keywordm
from lumina.core import sharpness
from lumina.core.dbtypes import REJECTED

# The rating filter's "no stars": any other value is that many stars or more
NOT_RATED = 0
# The edit filter: only photos with an edit (of their own, not a virtual copy's), or
# only those without
EDITED, UNEDITED = "edited", "unedited"
# The merge filter: any merge (HDR or panorama), or no merge; HDR or PANORAMA for that
# kind only. A virtual copy of a merge is that merge.
MERGED, NOT_MERGED = "merged", "not_merged"
BLURRY = "blurry"
# What becomes of thumbs-down photos with no flag filter, when they are not shown
HIDE = "hide"


def count(photos, stacks, copies_open, keyword_paths, chosen, rejected):
    """{filter: {choice: cells}} for the PhotoRows `photos` (all of the folder or
    collection, or a search's matches). `stacks` is {stack id: members, the top first},
    `chosen` {filter: the value now chosen, None for all} with the filters "year",
    "camera", "lens", "flag", "rating", "label", "edit", "merge", "sharpness" and "keyword". The
    choice None is the filter off; a choice that would show nothing is not there. Keyword
    paths are casefolded."""
    if chosen["keyword"] is not None:
        chosen = {**chosen, "keyword": chosen["keyword"].casefold()}
    best = {
        stack: max((m.sharpness for m in members if m.sharpness is not None), default=None)
        for stack, members in stacks.items()
    }

    def kind(photo):
        """All of `photo` that the filters look at."""
        return (
            photo.taken[:4],
            photo.model,
            photo.lens,
            photo.flag,
            photo.rating,
            photo.label,
            photo.edited is not None,
            photo.derived,
            photo.stack in stacks and sharpness.is_blurry(photo.sharpness, best[photo.stack]),
            photo.keywords,
        )

    def choices(of):
        """The (filter, choice) pairs a cell of this kind counts for."""
        year, model, lens, flag, rating, label, edited, derived, blurry, keywords = of
        matching = {
            "year": {None, year},
            "camera": {None, model},
            "lens": {None, lens},
            "flag": {flag} if rejected == HIDE and flag == REJECTED else {None, flag},
            "rating": {None, *range(1, rating + 1)} if rating else {None, NOT_RATED},
            "label": {None, label},
            "edit": {None, EDITED if edited else UNEDITED},
            "merge": {None, NOT_MERGED} if derived is None else {None, MERGED, derived},
            "sharpness": {None, BLURRY} if blurry else {None},
            "keyword": {None, *_with_those_above(keywords, keyword_paths)},
        }
        failing = [name for name, values in matching.items() if chosen[name] not in values]
        if len(failing) > 1:
            return frozenset()
        # Failing one filter, it counts only for that filter's other choices
        names = failing or matching
        return frozenset((name, value) for name in names for value in matching[name])

    top_of = {m.id: members[0] for members in stacks.values() for m in members[1:]}
    tops = {members[0].id for members in stacks.values()}
    kinds = Counter()
    members_shown = []
    # The tops that are among `photos`, by id
    present = {}
    for photo in photos:
        cells = 1 + (photo.copies if photo.id in copies_open else 0)
        if photo.id in top_of:
            members_shown.append((photo, cells))
            continue
        if photo.id in tops:
            present[photo.id] = photo
        kinds[kind(photo)] += cells

    known = {}

    def pairs(of):
        if of not in known:
            known[of] = choices(of)
        return known[of]

    counted = Counter()
    for of, cells in kinds.items():
        for pair in pairs(of):
            counted[pair] += cells
    for photo, cells in members_shown:
        top = present.get(top_of[photo.id].id)
        under = frozenset() if top is None or top.stack_collapsed else pairs(kind(top))
        for name, value in pairs(kind(photo)):
            # With Blurry on there are no stacks to fold: each photo counts on its own
            flat = value == BLURRY if name == "sharpness" else chosen["sharpness"] == BLURRY
            if flat or (name, value) in under:
                counted[name, value] += cells

    counts = {name: {} for name in chosen}
    for (name, value), cells in counted.items():
        counts[name][value] = cells
    return counts


def _with_those_above(keywords, paths):
    """The casefolded paths of the keywords with these ids, and of every level above them."""
    found = set()
    for keyword in keywords:
        if keyword in paths:
            levels = paths[keyword].casefold().split(keywordm.SEPARATOR.casefold())
            found.update(
                keywordm.SEPARATOR.casefold().join(levels[:depth])
                for depth in range(1, len(levels) + 1)
            )
    return found
