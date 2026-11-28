"""Where uploaded files live.

`LocalStorage` keeps them in a folder (`UPLOAD_FOLDER`, by default
`backend/instance/uploads`). Production will swap in object storage (for
example Cloudflare R2 or S3) with the same three methods, so nothing else
changes.
"""

from pathlib import Path

from flask import current_app


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root)

    def _path(self, key):
        path = (self.root / key).resolve()
        # Keys are made by the app, but never let one point outside the folder.
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError(f"Bad storage key {key!r}")
        return path

    def save(self, key, data):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def open_path(self, key):
        """The file's path, or None when there is no such file."""
        path = self._path(key)
        return path if path.is_file() else None

    def delete(self, key):
        path = self._path(key)
        path.unlink(missing_ok=True)


def storage():
    return LocalStorage(current_app.config["UPLOAD_FOLDER"])
