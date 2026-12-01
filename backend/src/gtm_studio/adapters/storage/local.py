"""``LocalBlobStore``: uploaded files on the local disk, named by their content.

The file name on disk is the sha256 of the bytes (plus a validated extension), in a two-level folder
fan-out: ``ab/cd/abcd...ef.pdf``. The name the user gave the file never reaches the file system, and a key
is checked twice before it becomes a path (its shape, then that the result is still under the root).
"""

import hashlib
import os
import re
import tempfile
from pathlib import Path

from gtm_studio.domain.documents import BlobRef
from gtm_studio.domain.errors import InvalidInputError, NotFoundError

_SUFFIX = re.compile(r"(?:\.[a-z0-9]{1,10})?")
_KEY = re.compile(r"[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{64}(?:\.[a-z0-9]{1,10})?")


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def put(self, data: bytes, *, suffix: str = "") -> BlobRef:
        if not _SUFFIX.fullmatch(suffix):
            raise InvalidInputError("invalid blob suffix")
        digest = hashlib.sha256(data).hexdigest()
        key = f"{digest[:2]}/{digest[2:4]}/{digest}{suffix}"
        path = self._path(key)
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            # Write next to the target and rename, so a crash never leaves a half-written file under a
            # key that exists() would then report.
            handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".part-")
            try:
                with os.fdopen(handle, "wb") as out:
                    out.write(data)
                os.replace(temporary, path)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise
        return BlobRef(key=key, sha256=digest, size=len(data))

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError:
            raise NotFoundError("no such blob") from None

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def _path(self, key: str) -> Path:
        if not _KEY.fullmatch(key):
            raise InvalidInputError("invalid blob key")
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):  # the shape check makes this unreachable; keep it anyway
            raise InvalidInputError("invalid blob key")
        return path
