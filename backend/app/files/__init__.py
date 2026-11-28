"""Serving stored files: photos behind signed URLs (api/openapi.yaml, Photos)."""

from flask import Blueprint, request, send_file

from app.errors import ApiError
from app.photos import check_photo_url
from app.storage import storage

bp = Blueprint("files", __name__, url_prefix="/api/v1")


@bp.get("/photos/<path:key>")
def photo(key):
    # Any problem gets the same 404, so nobody can find out which photos exist.
    ok = check_photo_url(key, request.args.get("expires"), request.args.get("signature"))
    path = storage().open_path(key) if ok else None
    if path is None:
        raise ApiError(404, "NOT_FOUND", "We could not find that photo.")
    response = send_file(path, mimetype="image/webp", max_age=3600)
    # Only the person's own browser may keep it, never a shared cache.
    response.cache_control.public = False
    response.cache_control.private = True
    return response
