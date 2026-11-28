import io
from datetime import datetime

import pytest
from marshmallow import ValidationError
from PIL import Image
from werkzeug.datastructures import FileStorage

from app import photos
from contract import assert_matches_contract


def upload(image=None, fmt="JPEG", data=None, name="photo.jpg", **save_args):
    if data is None:
        buffer = io.BytesIO()
        (image or Image.new("RGB", (1200, 900), "orange")).save(buffer, fmt, **save_args)
        data = buffer.getvalue()
    return FileStorage(stream=io.BytesIO(data), filename=name)


def message(error):
    return error.value.messages["photo"][0]


@pytest.fixture
def uploads(app, tmp_path):
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    return tmp_path


def test_a_photo_becomes_a_small_webp(app):
    cleaned = photos.clean_photo(upload())
    image = Image.open(io.BytesIO(cleaned))
    assert image.format == "WEBP"
    assert max(image.size) == 640
    assert image.size == (640, 480)  # shape kept
    assert len(cleaned) < 60_000


def test_location_and_other_photo_details_are_removed(app):
    exif = Image.Exif()
    exif[0x0110] = "Phone X"  # camera model
    exif[0x8825] = {2: (1.0, 17.0, 0.0), 4: (36.0, 47.0, 0.0)}  # GPS (Nairobi)
    cleaned = photos.clean_photo(upload(exif=exif))
    image = Image.open(io.BytesIO(cleaned))
    assert not image.getexif()
    assert "exif" not in image.info


def test_a_sideways_phone_photo_is_turned_upright(app):
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90°": how phones save portrait photos
    cleaned = photos.clean_photo(upload(Image.new("RGB", (800, 600)), exif=exif))
    assert Image.open(io.BytesIO(cleaned)).size == (480, 640)


def test_a_transparent_png_gets_a_white_background(app):
    clear = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    cleaned = photos.clean_photo(upload(clear, "PNG", name="a.png"))
    assert Image.open(io.BytesIO(cleaned)).convert("RGB").getpixel((50, 50)) == (255, 255, 255)


@pytest.mark.parametrize(
    "file, expected",
    [
        (None, "Add a recent photo"),
        (FileStorage(stream=io.BytesIO(b""), filename="x.jpg"), "Add a recent photo"),
        (upload(data=b"%PDF-1.7 not a picture", name="cv.jpg"), "Use a JPEG, PNG or WebP photo"),
        (upload(fmt="GIF", name="a.gif"), "Use a JPEG, PNG or WebP photo"),
        (upload(data=b"\xff" * (5 * 1024 * 1024 + 1)), "Use a photo under 5 MB"),
    ],
)
def test_files_that_arent_usable_photos_get_the_forms_message(app, file, expected):
    with pytest.raises(ValidationError) as error:
        photos.clean_photo(file)
    assert message(error) == expected


def test_a_huge_picture_is_refused_before_it_is_opened(app):
    big = upload(Image.new("1", (6000, 4000)), "PNG", name="big.png")
    with pytest.raises(ValidationError) as error:
        photos.clean_photo(big)
    assert message(error) == "Use a smaller photo"


def test_a_saved_photo_opens_only_through_a_signed_url(app, client, uploads):
    with app.test_request_context():
        key = photos.save_photo(upload(), "children")
        url = photos.photo_url(key)
    assert key.startswith("children/") and (uploads / key).is_file()

    path = url.replace("http://localhost:5173", "")
    response = client.get(path)
    assert response.status_code == 200
    assert response.mimetype == "image/webp"
    assert "private" in response.headers["Cache-Control"]

    unsigned = client.get(f"/api/v1/photos/{key}")
    assert unsigned.status_code == 404
    assert_matches_contract(unsigned, "/photos/{key}")
    forged = client.get(path.replace("signature=", "signature=x"))
    assert forged.status_code == 404


def test_photo_urls_stay_the_same_for_hours_then_expire(app):
    with app.test_request_context():
        key = "children/" + "a" * 32 + ".webp"
        morning = datetime(2026, 11, 28, 7, 0).timestamp()
        assert photos.photo_url(key, now=morning) == photos.photo_url(key, now=morning + 3600)

        url = photos.photo_url(key, now=morning)
        expires = int(url.split("expires=")[1].split("&")[0])
        signature = url.split("signature=")[1]
        assert photos.check_photo_url(key, expires, signature, now=morning + 6 * 3600)
        assert not photos.check_photo_url(key, expires, signature, now=expires + 1)


def test_keys_cant_reach_outside_the_upload_folder(app, client):
    with app.test_request_context():
        assert not photos.check_photo_url("../.env", "9999999999", "x")
    assert client.get("/api/v1/photos/../../.env").status_code == 404


def test_a_request_over_6_mb_is_refused_before_it_is_read(client):
    response = client.post(
        "/api/v1/auth/login", data=b"x" * (6 * 1024 * 1024 + 1), content_type="image/jpeg"
    )
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "TOO_LARGE"
