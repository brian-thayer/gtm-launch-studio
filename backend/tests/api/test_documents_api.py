"""``POST /api/solutions/{id}/documents``: who may upload, what is accepted and refused, what is stored on
disk and what is audited. The app runs on ``catalog_min`` with a 100 KB upload limit."""

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from gtm_studio.settings import Settings

CSRF = {"X-Requested-With": "gtm-studio"}
MISSING_ID = "99999999-9999-4999-8999-999999999999"
LIMIT = 100 * 1024  # a python-docx file with nothing in it is about 36 KB
BRIEF = b"# Launch brief\nPreface.\n\n## Pricing\nFree for a year.\n\n## Timing\nLaunch in May.\n"

LoginAs = Callable[..., TestClient]
StderrLogs = Callable[[], list[dict[str, Any]]]


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"max_upload_bytes": LIMIT})


def _create(client: TestClient) -> str:
    response = client.post("/api/solutions", json={"name": "Alpha"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _upload(
    client: TestClient,
    solution_id: str,
    data: bytes = BRIEF,
    name: str = "brief.md",
    content_type: str = "text/markdown",
) -> Any:
    return client.post(f"/api/solutions/{solution_id}/documents", files={"file": (name, data, content_type)})


def _facts(client: TestClient, solution_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/solutions/{solution_id}/facts")
    assert response.status_code == 200, response.text
    facts: list[dict[str, Any]] = response.json()
    return facts


def _blob_files(settings: Settings) -> list[Path]:
    root = settings.storage_dir / "blobs"
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


# ------------------------------------------------------------------ who may call it
def test_an_upload_needs_a_session(client: TestClient) -> None:
    response = client.post(
        f"/api/solutions/{MISSING_ID}/documents", files={"file": ("a.md", b"text")}, headers=CSRF
    )
    assert response.status_code == 401


def test_a_viewer_gets_403_and_nothing_is_stored(login_as: LoginAs, settings: Settings) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    solution_id = _create(pmm)

    assert _upload(viewer, solution_id).status_code == 403
    assert _facts(pmm, solution_id) == []
    assert _blob_files(settings) == []


def test_an_upload_without_the_csrf_header_is_refused(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)
    assert _upload(login_as("pmm", csrf=False), solution_id).status_code == 403
    assert _facts(pmm, solution_id) == []


# ------------------------------------------------------------------ a good upload
def test_a_markdown_upload_is_201_with_its_source_and_fact_count(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)

    response = _upload(pmm, solution_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["fact_count"] == 3
    assert body["already_present"] is False
    assert (body["source"]["kind"], body["source"]["label"], body["source"]["seq"]) == (
        "document",
        "brief.md",
        1,
    )
    facts = _facts(pmm, solution_id)
    assert [f["id"] for f in facts] == ["F:doc.1.launch_brief", "F:doc.1.pricing", "F:doc.1.timing"]
    assert facts[1]["value"] == "Free for a year."
    assert {f["source"]["id"] for f in facts} == {body["source"]["id"]}


def test_the_same_file_again_is_200_and_adds_nothing(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)
    first = _upload(pmm, solution_id).json()

    again = _upload(pmm, solution_id, name="copy of brief.md")

    assert again.status_code == 200
    assert again.json() == {**first, "already_present": True}
    assert len(_facts(pmm, solution_id)) == 3
    assert len(_blob_files(settings)) == 1


def test_docx_and_pdf_uploads_work(
    login_as: LoginAs, make_docx: Callable[..., bytes], make_pdf: Callable[..., bytes]
) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)
    docx = make_docx([("Heading 1", "Scope"), ("Normal", "In scope.")])

    assert _upload(pmm, solution_id, docx, "plan.docx").json()["fact_count"] == 1
    assert _upload(pmm, solution_id, make_pdf(["One.", "Two."]), "deck.pdf").json()["fact_count"] == 2
    assert [f["id"] for f in _facts(pmm, solution_id)] == [
        "F:doc.1.scope",
        "F:doc.2.page_1",
        "F:doc.2.page_2",
    ]


def test_the_clients_mime_type_is_ignored(login_as: LoginAs, make_pdf: Callable[..., bytes]) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)
    # A PDF declared as text, and a Markdown file declared as a PDF: the extension and the content decide.
    assert _upload(pmm, solution_id, make_pdf(["Real PDF."]), "a.pdf", "text/plain").status_code == 201
    assert _upload(pmm, solution_id, BRIEF, "b.md", "application/pdf").status_code == 201


def test_the_file_on_disk_is_named_by_its_hash_never_by_the_upload(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)
    _upload(pmm, solution_id, name="..\\..\\Quarterly secrets.md")

    (stored,) = _blob_files(settings)
    assert stored.stem == hashlib.sha256(BRIEF).hexdigest()
    assert stored.suffix == ".md"
    assert "secrets" not in str(stored.relative_to(settings.storage_dir))
    assert stored.read_bytes() == BRIEF
    # And the source label is just the last part of the name.
    assert _facts(pmm, solution_id)[0]["source"]["label"] == "Quarterly secrets.md"


# ------------------------------------------------------------------ refusals
def test_a_file_over_the_limit_is_413_and_stores_nothing(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)

    too_big = _upload(pmm, solution_id, b"## A\n" + b"x" * LIMIT)
    exactly = _upload(pmm, solution_id, b"## A\n" + b"x" * (LIMIT - 5), name="fits.md")

    assert (too_big.status_code, too_big.json()) == (413, {"detail": "the file is larger than 100 KB"})
    assert exactly.status_code == 201  # one byte under is fine: the limit is on the size, not the chunks
    assert len(_blob_files(settings)) == 1
    assert len(_facts(pmm, solution_id)) == exactly.json()["fact_count"]


def test_a_program_renamed_to_md_is_refused_and_stores_nothing(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)

    response = _upload(pmm, solution_id, b"MZ\x90\x00\x03\x00\x00\x00 This program cannot be run", "setup.md")

    assert (response.status_code, response.json()) == (422, {"detail": "the file is not a text file"})
    assert _facts(pmm, solution_id) == []
    assert _blob_files(settings) == []


@pytest.mark.parametrize(
    ("name", "data", "detail"),
    [
        ("slides-SECRET.pptx", b"PK\x03\x04", "this file type is not supported (use .docx, .md, .pdf, .txt)"),
        ("empty.md", b"", "the file is empty"),
        ("blank.md", b"\n\n", "the document has no text"),
        ("scan.pdf", b"%PDF-1.4 not really", "the PDF could not be read"),
    ],
)
def test_an_unreadable_file_is_422_with_a_plain_detail(
    login_as: LoginAs, settings: Settings, name: str, data: bytes, detail: str
) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)
    response = _upload(pmm, solution_id, data, name)
    assert (response.status_code, response.json()) == (422, {"detail": detail})
    assert _blob_files(settings) == []


def test_an_unknown_solution_is_404(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    response = _upload(pmm, MISSING_ID)
    assert (response.status_code, response.json()) == (404, {"detail": "no such solution"})
    assert _blob_files(settings) == []


def test_a_request_without_a_file_is_422(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution_id = _create(pmm)
    assert pmm.post(f"/api/solutions/{solution_id}/documents", data={"note": "no file"}).status_code == 422
    assert pmm.post(f"/api/solutions/{solution_id}/documents", json={"file": "text"}).status_code == 422


# ------------------------------------------------------------------ audit and logs
def test_the_upload_is_audited_with_the_real_actor_and_no_text(
    login_as: LoginAs, stderr_logs: StderrLogs
) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    me = pmm.get("/api/auth/me").json()
    solution_id = _create(pmm)
    secret = b"## CONFIDENTIAL-HEADING-7731\nCONFIDENTIAL-BODY-7731 is only in the file."

    assert _upload(pmm, solution_id, secret, "CONFIDENTIAL-NAME-7731.md").status_code == 201
    assert (
        _upload(pmm, solution_id, secret, "again.md").status_code == 200
    )  # nothing changed: no second event
    assert _upload(pmm, solution_id, b"", "empty.md").status_code == 422  # refused: no event

    everything = admin.get("/api/activity", params={"limit": 200})
    assert "CONFIDENTIAL" not in everything.text
    assert "CONFIDENTIAL" not in str(stderr_logs())
    events = admin.get("/api/activity", params={"entity_type": "solution", "entity_id": solution_id}).json()[
        "items"
    ]
    (added,) = [e for e in events if e["action"] == "context.document_added"]
    assert (added["actor_user_id"], added["actor_display"]) == (me["id"], me["display_name"])
    assert added["request_id"]
    assert added["details"]["sha256"] == hashlib.sha256(secret).hexdigest()
    assert (added["details"]["size"], added["details"]["chunks"], added["details"]["seq"]) == (
        len(secret),
        1,
        1,
    )
