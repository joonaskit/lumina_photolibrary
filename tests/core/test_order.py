"""The grid's orders (#79): each key either way, ties by time then path, missing last."""

import pytest

from lumina.core.dbtypes import (
    BY_EDITED,
    BY_IMPORTED,
    BY_NAME,
    BY_RATING,
    BY_SIZE,
    BY_TIME,
    SORT_KEYS,
    PhotoRow,
)
from lumina.core.order import ordered, positions


def row(n, path, taken, rating=0, edited=None, added=0.0, size=0):
    return PhotoRow(n, "k", path, None, True, taken, edited, rating=rating, added=added, size=size)


PHOTOS = [
    row(1, "b/IMG_2.jpg", "2024-05-01 10:00", rating=3, edited=50.0, added=3.0, size=300),
    row(2, "a/img_10.jpg", "2024-05-01 09:00", rating=5, added=1.0, size=100),
    row(3, "a/IMG_3.jpg", "2024-05-02 08:00", rating=3, edited=70.0, added=2.0, size=200),
    row(4, "c/Img_1.jpg", "2024-04-30 12:00", rating=0, added=4.0, size=400),
]


def ids(photos):
    return [photo.id for photo in photos]


def test_each_key_orders_the_photos_either_way():
    assert ids(ordered(PHOTOS, BY_TIME)) == [4, 2, 1, 3]
    assert ids(ordered(PHOTOS, BY_TIME, True)) == [3, 1, 2, 4]
    # The file's name, not the folder's, without regard to case
    assert ids(ordered(PHOTOS, BY_NAME)) == [4, 2, 1, 3]
    assert ids(ordered(PHOTOS, BY_NAME, True)) == [3, 1, 2, 4]
    assert ids(ordered(PHOTOS, BY_IMPORTED)) == [2, 3, 1, 4]
    assert ids(ordered(PHOTOS, BY_IMPORTED, True)) == [4, 1, 3, 2]
    assert ids(ordered(PHOTOS, BY_SIZE)) == [2, 3, 1, 4]
    assert ids(ordered(PHOTOS, BY_SIZE, True)) == [4, 1, 3, 2]


def test_ties_go_by_time_then_path_ascending_whichever_way():
    # 1 and 3 both have three stars: 1 was taken first, either way
    assert ids(ordered(PHOTOS, BY_RATING)) == [4, 1, 3, 2]
    assert ids(ordered(PHOTOS, BY_RATING, True)) == [2, 1, 3, 4]
    same_time = [row(1, "p/b.jpg", "2024-01-01"), row(2, "p/a.jpg", "2024-01-01")]
    assert ids(ordered(same_time, BY_TIME)) == [2, 1]
    assert ids(ordered(same_time, BY_TIME, True)) == [2, 1]


def test_a_photo_without_the_value_goes_last_whichever_way():
    assert ids(ordered(PHOTOS, BY_EDITED)) == [1, 3, 4, 2]
    assert ids(ordered(PHOTOS, BY_EDITED, True)) == [3, 1, 4, 2]


@pytest.mark.parametrize("key", SORT_KEYS)
def test_every_key_gives_a_new_list_of_the_same_photos(key):
    result = ordered(PHOTOS, key)

    assert sorted(ids(result)) == [1, 2, 3, 4]
    assert result is not PHOTOS
    assert ordered([], key) == []


def test_the_positions_are_the_order_of_the_places():
    places = positions(PHOTOS, BY_RATING, True)

    assert [PHOTOS[i] for i in places] == ordered(PHOTOS, BY_RATING, True)
    assert sorted(places) == [0, 1, 2, 3]
