"""What the info panel (#78) reads of one photo: its collections, its drive, its sharpness
and its pixel size."""

import pytest
from photos import make_jpeg, make_png
from rawfiles import RAW_SIZE, make_dng

from lumina.core import images, raw
from lumina.core.db import Library
from lumina.core.errors import PhotoError


@pytest.fixture
def library(tmp_path):
    with Library(tmp_path / "library.sqlite3") as opened:
        yield opened


@pytest.fixture
def photos(library):
    volume = library.volume_id("uuid:A", label="Card", mount="/run/media/card")
    folder = library.add_folder("uuid:A", "p")
    names = ["p/a.jpg", "p/b.jpg"]
    library.write_scan(folder, volume, new=[(n, 1, 1, "2020-01-01 00:00:00.000000") for n in names])
    return [library.photo_at("uuid:A", name) for name in names]


def test_a_photo_lists_the_manual_collections_that_hold_it(library, photos):
    a, b = photos
    zebra = library.add_collection("zebra")
    best = library.add_collection("Best")
    library.add_collection("Smart", query="{}")
    library.add_to_collection(zebra, [a])
    library.add_to_collection(best, [a, b])

    assert library.photo_collections(a) == ["Best", "zebra"]
    assert library.photo_collections(b) == ["Best"]
    assert library.photo_collections(999) == []


def test_a_photo_names_its_drive(library, photos):
    assert library.photo_volume(photos[0]) == ("uuid:A", "Card", "/run/media/card")
    assert library.photo_volume(999) is None


def test_a_photo_has_a_sharpness_once_scored(library):
    library.write_sharpness(scores=[("sharp", 812.5)], failed=[("broken", "cannot read")])

    assert library.sharpness_of("sharp") == (812.5, None)
    assert library.sharpness_of("broken") == (None, "cannot read")
    assert library.sharpness_of("unscored") is None


def test_the_pixel_size_of_an_image_is_upright(tmp_path):
    assert images.pixel_size(make_jpeg(tmp_path / "a.jpg", size=(300, 200))) == (300, 200)
    turned = make_jpeg(tmp_path / "t.jpg", size=(300, 200), orientation=6)
    assert images.pixel_size(turned) == (200, 300)
    assert images.pixel_size(make_png(tmp_path / "p.png", size=(40, 30))) == (40, 30)


def test_the_pixel_size_of_a_raw_file_is_its_own_not_its_previews(tmp_path):
    path = make_dng(tmp_path / "c.dng", preview="jpeg", preview_size=(240, 160))
    assert images.pixel_size(path) == RAW_SIZE
    turned = make_dng(tmp_path / "t.dng", orientation=6)
    assert raw.pixel_size(turned) == RAW_SIZE[::-1]


def test_a_file_whose_size_cannot_be_read_is_named(tmp_path):
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not a photo")
    with pytest.raises(PhotoError) as caught:
        images.pixel_size(broken)
    assert caught.value.path == str(broken)
    with pytest.raises(PhotoError):
        images.pixel_size(tmp_path / "gone.cr3")
