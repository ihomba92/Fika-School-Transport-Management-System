"""Photos people upload: children (parents) and drivers (the office).

Every photo goes through Pillow before it is stored:

1. It must really be a JPEG, PNG or WebP picture under 5 MB, whatever its
   name or the browser says (the same rules and messages as the front end's
   src/lib/validation/photo.js).
2. It is turned the right way up (phones save the rotation separately).
3. Everything except the picture is dropped: phone photos carry EXIF data,
   often with the GPS position where they were taken, which for a child's
   photo is usually their home.
4. It is shrunk to at most 640 × 640 pixels and saved as WebP, a few dozen
   KB, which matters on parents' mobile data.

Photos are not public. Their URLs are signed and expire (`photo_url`), so
only someone the API just gave the URL to can open it: the parent, the
child's driver, the office (Privacy notice, "Children's data").
"""

import io
import re
import time
import uuid

from flask import current_app
from itsdangerous import BadSignature, Signer
from marshmallow import ValidationError
from PIL import Image, ImageOps, UnidentifiedImageError

from app.storage import storage

MAX_BYTES = 5 * 1024 * 1024
MAX_SIDE = 640
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
# A 20-megapixel limit stops "decompression bombs": tiny files that expand
# to gigabytes in memory.
MAX_PIXELS = 20_000_000
# Signed URLs stay the same for a 6-hour window, so browsers can cache the
# photo while the app polls; each URL works for 6 to 12 hours.
URL_WINDOW_SECONDS = 6 * 60 * 60

KEY_PATTERN = re.compile(r"^(children|drivers)/[0-9a-f]{32}\.webp$")


def _invalid(message):
    return ValidationError({"photo": [message]})


def clean_photo(upload):
    """An uploaded file (Werkzeug FileStorage) → the WebP bytes to store.

    Raises a ValidationError on `photo` with the form's message.
    """
    if upload is None or not getattr(upload, "filename", None):
        raise _invalid("Add a recent photo")
    data = upload.read(MAX_BYTES + 1)
    if not data:
        raise _invalid("Add a recent photo")
    if len(data) > MAX_BYTES:
        raise _invalid("Use a photo under 5 MB")

    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise _invalid("Use a JPEG, PNG or WebP photo")
            if probe.width * probe.height > MAX_PIXELS:
                raise _invalid("Use a smaller photo")
            probe.verify()  # a damaged or fake file fails here
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
        raise _invalid("Use a JPEG, PNG or WebP photo") from None

    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "L"):
        # Transparent PNGs get a white background.
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.convert("RGBA").getchannel("A"))
        image = background
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)

    out = io.BytesIO()
    # No exif= or icc_profile= passed: nothing but the picture is kept.
    image.save(out, "WEBP", quality=82, method=6)
    return out.getvalue()


def save_photo(upload, folder):
    """Checks, cleans and stores a photo; returns its storage key."""
    return store_photo(clean_photo(upload), folder)


def store_photo(data, folder):
    """Stores WebP bytes that clean_photo already made; returns the storage key.

    For forms whose schema cleans the photo along with the other fields, so
    every problem is reported at once (app/fleet/schemas.py, PhotoField).
    """
    if folder not in ("children", "drivers"):
        raise ValueError(folder)
    key = f"{folder}/{uuid.uuid4().hex}.webp"
    storage().save(key, data)
    return key


def delete_photo(key):
    if key:
        storage().delete(key)


def _signer():
    return Signer(current_app.config["SECRET_KEY"], salt="photo-url")


def photo_url(key, now=None):
    """A URL for the photo that works for 6 to 12 hours; None without a photo."""
    if not key:
        return None
    now = int(now if now is not None else time.time())
    expires = (now // URL_WINDOW_SECONDS + 2) * URL_WINDOW_SECONDS
    signature = _signer().get_signature(f"{key}:{expires}").decode()
    base = current_app.config["PUBLIC_API_URL"]
    return f"{base}/photos/{key}?expires={expires}&signature={signature}"


def check_photo_url(key, expires, signature, now=None):
    """True when the URL was made by photo_url and hasn't expired."""
    if not KEY_PATTERN.match(key or ""):
        return False
    try:
        expires = int(expires)
    except (TypeError, ValueError):
        return False
    if expires < (now if now is not None else time.time()):
        return False
    try:
        return _signer().verify_signature(f"{key}:{expires}", signature or "")
    except BadSignature:
        return False
