"""``LocalBlobStore``: content-addressed files that never take their name from the user."""

import hashlib
from pathlib import Path

import pytest

from gtm_studio.adapters.storage import LocalBlobStore, build_blob_store
from gtm_studio.domain.errors import InvalidInputError, NotFoundError
from gtm_studio.settings import REPO_ROOT, Settings


@pytest.fixture
def store(tmp_path: Path) -> LocalBlobStore:
    return LocalBlobStore(tmp_path / "blobs")


def _files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def test_bytes_round_trip_under_their_hash(store: LocalBlobStore, tmp_path: Path) -> None:
    data = b"hello \x00 bytes"
    digest = hashlib.sha256(data).hexdigest()
    ref = store.put(data, suffix=".pdf")

    assert (ref.sha256, ref.size) == (digest, len(data))
    assert ref.key == f"{digest[:2]}/{digest[2:4]}/{digest}.pdf"  # a two-level fan-out
    assert store.exists(ref.key)
    assert store.get(ref.key) == data
    (path,) = _files(tmp_path / "blobs")
    assert path.relative_to(tmp_path / "blobs").as_posix() == ref.key
    assert path.stem == digest


def test_the_same_bytes_are_stored_once(store: LocalBlobStore, tmp_path: Path) -> None:
    first, second = store.put(b"same"), store.put(b"same")
    assert first == second
    assert len(_files(tmp_path / "blobs")) == 1  # and no temporary file is left behind


def test_the_suffix_is_part_of_the_key_and_may_be_empty(store: LocalBlobStore) -> None:
    assert store.put(b"x", suffix=".md").key != store.put(b"x").key
    assert not store.put(b"y").key.endswith(".")


@pytest.mark.parametrize(
    "suffix", ["md", ".", "..md", ".m/d", "../x", ".MD", ".toolongextension", ".a b", "\\x"]
)
def test_a_suffix_that_is_not_an_extension_is_refused(store: LocalBlobStore, suffix: str) -> None:
    with pytest.raises(InvalidInputError, match="suffix"):
        store.put(b"x", suffix=suffix)


@pytest.mark.parametrize(
    "key",
    [
        "../../etc/passwd",
        "..",
        "",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "ab/cd/" + "e" * 64 + "/../../../x",
        "ab/cd/" + "e" * 63,  # one character short
        "ab/cd/" + "E" * 64,  # not lower-case hex
        "ab/cd/" + "e" * 64 + ".md/../x",
        "ab\\cd\\" + "e" * 64,
        ("a" * 64),
    ],
)
def test_a_key_that_this_store_did_not_issue_is_refused(store: LocalBlobStore, key: str) -> None:
    for call in (store.get, store.exists):
        with pytest.raises(InvalidInputError, match="invalid blob key"):
            call(key)


def test_a_traversal_key_never_reaches_a_file_outside_the_root(tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    store = LocalBlobStore(tmp_path / "blobs")
    store.put(b"inside")
    with pytest.raises(InvalidInputError):
        store.get("../secret.txt")


def test_a_missing_blob_is_not_found(store: LocalBlobStore) -> None:
    key = f"ab/cd/{'f' * 64}"
    assert store.exists(key) is False
    with pytest.raises(NotFoundError):
        store.get(key)


def test_a_failed_write_leaves_no_file(
    store: LocalBlobStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("gtm_studio.adapters.storage.local.os.replace", boom)
    with pytest.raises(OSError, match="disk full"):
        store.put(b"data")
    assert _files(tmp_path / "blobs") == []


def test_the_store_is_built_under_the_storage_dir(tmp_path: Path) -> None:
    store = build_blob_store(Settings(env="test", storage_dir=tmp_path))
    ref = store.put(b"x")
    assert (tmp_path / "blobs" / ref.key).is_file()


def test_the_runtime_storage_folder_is_git_ignored_but_not_the_adapter_package() -> None:
    lines = [line.strip() for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert "/storage/" in lines  # <repo>/storage: the database and the uploaded files
    assert "storage/" not in lines  # unanchored, it would ignore adapters/storage/ too (it once did)
