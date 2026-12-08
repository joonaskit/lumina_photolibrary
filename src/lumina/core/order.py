"""The grid's order (#79): photos sorted by a key of the domain model (dbtypes.SORT_KEYS),
either way. Ties are broken by when the photo was taken, then by its path, always
ascending, so the order is the same each time. A photo without the key's value (never
edited) goes last whichever way."""

import os

from lumina.core.dbtypes import BY_EDITED, BY_IMPORTED, BY_NAME, BY_RATING, BY_SIZE, BY_TIME

_VALUES = {
    BY_TIME: lambda photo: photo.taken,
    BY_NAME: lambda photo: os.path.basename(photo.path).casefold(),
    BY_RATING: lambda photo: photo.rating,
    BY_IMPORTED: lambda photo: photo.added,
    BY_EDITED: lambda photo: photo.edited,
    BY_SIZE: lambda photo: photo.size,
}


def ordered(photos, key, descending=False):
    """`photos` (PhotoRows) as a new list in the order of `key`."""
    return [photos[i] for i in positions(photos, key, descending)]


def positions(photos, key, descending=False):
    """The places in `photos` in the order of `key`: for a caller whose list may have
    photos replaced in place (a flag set) while it is sorted, which takes the photos
    from its list as they are then."""
    value = _VALUES[key]
    # Python's sort is stable, also reversed: equal values keep the tie order
    tied = sorted(range(len(photos)), key=lambda i: (photos[i].taken, photos[i].path))
    known = [i for i in tied if value(photos[i]) is not None]
    unknown = [i for i in tied if value(photos[i]) is None]
    return sorted(known, key=lambda i: value(photos[i]), reverse=descending) + unknown
