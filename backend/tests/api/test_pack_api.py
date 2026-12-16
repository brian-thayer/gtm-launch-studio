"""``GET /api/solutions/{id}/pack`` and ``.../pack/summary`` on ``catalog_min`` (S43). ``brief`` offers md,
html, docx and pdf (primary md); ``classify`` and ``deep_dive`` only md. The worker runs on ``MockLLM``
(invariant 8)."""

import json
from collections.abc import Callable
from io import BytesIO
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from fastapi.testclient import TestClient

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.render import pdf
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
MISSING_ID = "99999999-9999-4999-8999-999999999999"
FOLDER = "recording-pause"
NOT_APPROVED = "Draft, not approved"


def _solution(pmm: TestClient, *, tier: str | None = "tier_big") -> str:
    solution_id: str = pmm.post("/api/solutions", json={"name": "Recording pause"}).json()["id"]
    assert (
        pmm.post(f"/api/solutions/{solution_id}/notes", json={"text": "Agents can pause."}).status_code == 201
    )
    if tier:
        assert pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": tier}).status_code == 200
    return solution_id


def _draft(
    pmm: TestClient, settings: Settings, solution_id: str, asset_keys: list[str] | None = None
) -> None:
    body: dict[str, Any] = {} if asset_keys is None else {"asset_keys": asset_keys}
    response = pmm.post(f"/api/solutions/{solution_id}/generate", json=body)
    assert response.status_code == 202
    for _ in response.json()["jobs"]:
        run_worker(settings, llm_client=MockLLM(), once=True)


def _zip(response: Any) -> ZipFile:
    assert response.status_code == 200, response.text
    return ZipFile(BytesIO(response.content))


def _manifest(archive: ZipFile) -> dict[str, Any]:
    manifest: dict[str, Any] = json.loads(archive.read(f"{FOLDER}/manifest.json"))
    return manifest


def test_a_pack_needs_a_session(client: TestClient) -> None:
    assert client.get(f"/api/solutions/{MISSING_ID}/pack").status_code == 401
    assert client.get(f"/api/solutions/{MISSING_ID}/pack/summary").status_code == 401


def test_an_unknown_solution_is_a_404(login_as: LoginAs) -> None:
    viewer = login_as("viewer")

    assert viewer.get(f"/api/solutions/{MISSING_ID}/pack").status_code == 404
    assert viewer.get(f"/api/solutions/{MISSING_ID}/pack/summary").status_code == 404


def test_the_formats_option_takes_primary_or_all_only(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)

    assert pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "everything"}).status_code == 422
    assert pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"}).status_code == 200


def test_the_pack_is_a_zip_download_that_a_viewer_may_read(login_as: LoginAs, settings: Settings) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id)

    response = viewer.get(f"/api/solutions/{solution_id}/pack")

    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == f'attachment; filename="{FOLDER}-pack.zip"'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert _zip(response).namelist() == [
        f"{FOLDER}/manifest.json",
        f"{FOLDER}/internal/brief.md",
        f"{FOLDER}/internal/classify.md",
        f"{FOLDER}/internal/deep-dive.md",
    ]


def test_the_default_is_each_assets_primary_format_and_every_file_says_draft_not_approved(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id)
    archive = _zip(pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "primary"}))

    for name in archive.namelist():
        if name.endswith(".md"):
            assert archive.read(name).decode().startswith(f"> {NOT_APPROVED}\n\n# ")
    manifest = _manifest(archive)
    assert manifest["status_label"] == NOT_APPROVED and manifest["formats"] == "primary"
    assert {entry["status_label"] for entry in manifest["assets"]} == {NOT_APPROVED}


def test_the_manifest_ties_each_file_to_its_draft_snapshot_catalog_and_call(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id)
    archive = _zip(pmm.get(f"/api/solutions/{solution_id}/pack"))
    manifest = _manifest(archive)
    listing = {a["asset_key"]: a for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()}

    assert [a["asset_key"] for a in manifest["assets"]] == ["brief", "classify", "deep_dive"]
    assert manifest["solution"] == {
        "id": solution_id,
        "name": "Recording pause",
        "tier": "tier_big",
        "tier_label": "Big",
    }
    assert manifest["counts"] == {
        "drafts": 3,
        "files": 3,
        "missing": 0,
        "by_status": {"draft_not_approved": 3},
    }
    brief = manifest["assets"][0]
    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()
    assert brief["draft_id"] == listing["brief"]["latest"]["id"] and brief["version"] == 1
    assert brief["snapshot_hash"] == detail["snapshot_hash"]
    assert brief["catalog_version_hash"] == detail["catalog_version_hash"] == manifest["catalog_version_hash"]
    assert brief["files"] == ["internal/brief.md"] and brief["primary_format"] == "md"
    assert (brief["name"], brief["audience"], brief["gate"]) == ("Brief", "internal", "gate_one")
    assert (brief["tier"], brief["tier_label"], brief["freshness"]["stale"]) == ("tier_big", "Big", False)
    assert brief["model"] == "mock" and len(brief["prompt_hash"]) == 64 and brief["snapshot_id"]
    assert brief["checks"]["grounding_ok"] is True
    assert manifest["generated_at"] and brief["generated_at"]


def test_all_formats_adds_the_others_and_a_missing_edge_is_listed_not_fatal(
    login_as: LoginAs, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id)
    monkeypatch.setattr(pdf, "EDGE_NAMES", ())
    monkeypatch.setattr(pdf, "EDGE_PATHS", ())

    archive = _zip(pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"}))

    assert sorted(archive.namelist()) == sorted(
        [
            f"{FOLDER}/manifest.json",
            f"{FOLDER}/internal/brief.md",
            f"{FOLDER}/internal/brief.html",
            f"{FOLDER}/internal/brief.docx",
            f"{FOLDER}/internal/classify.md",
            f"{FOLDER}/internal/deep-dive.md",
        ]
    )
    assert NOT_APPROVED in archive.read(f"{FOLDER}/internal/brief.html").decode()
    assert len(Document(BytesIO(archive.read(f"{FOLDER}/internal/brief.docx"))).paragraphs) > 0
    brief = _manifest(archive)["assets"][0]
    assert brief["files"] == ["internal/brief.md", "internal/brief.html", "internal/brief.docx"]
    assert [item["format"] for item in brief["not_rendered"]] == ["pdf"]
    assert "Microsoft Edge" in brief["not_rendered"][0]["reason"]


def test_a_planned_asset_with_no_draft_is_in_the_manifest_not_the_zip(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id, ["brief"])
    archive = _zip(pmm.get(f"/api/solutions/{solution_id}/pack"))
    manifest = _manifest(archive)

    assert archive.namelist() == [f"{FOLDER}/manifest.json", f"{FOLDER}/internal/brief.md"]
    assert [(m["asset_key"], m["reason"]) for m in manifest["missing"]] == [
        ("classify", "not drafted yet"),
        ("deep_dive", "not drafted yet"),
    ]
    assert manifest["counts"]["missing"] == 2 and manifest["counts"]["drafts"] == 1


def test_a_solution_with_no_drafts_gives_a_pack_with_only_a_manifest(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    archive = _zip(pmm.get(f"/api/solutions/{solution_id}/pack"))

    assert archive.namelist() == [f"{FOLDER}/manifest.json"]
    assert [m["asset_key"] for m in _manifest(archive)["missing"]] == ["brief", "classify", "deep_dive"]


def test_file_names_survive_a_redraft_and_the_newest_draft_is_packed(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id, ["brief"])
    first = _zip(pmm.get(f"/api/solutions/{solution_id}/pack"))
    first_id = _manifest(first)["assets"][0]["draft_id"]

    assert (
        pmm.post(
            f"/api/solutions/{solution_id}/generate", json={"asset_keys": ["brief"], "regenerate": True}
        ).status_code
        == 202
    )
    run_worker(settings, llm_client=MockLLM(), once=True)
    second = _zip(pmm.get(f"/api/solutions/{solution_id}/pack"))

    assert first.namelist() == second.namelist()
    brief = _manifest(second)["assets"][0]
    assert brief["version"] == 2 and brief["draft_id"] != first_id


def test_the_summary_counts_the_drafts_by_status_and_lists_what_is_missing(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id, ["brief", "classify"])

    summary = viewer.get(f"/api/solutions/{solution_id}/pack/summary")

    assert summary.status_code == 200
    assert summary.json() == {
        "solution_id": solution_id,
        "drafts": 2,
        "by_status": [{"status": "draft_not_approved", "label": NOT_APPROVED, "count": 2}],
        "missing": [
            {
                "asset_key": "deep_dive",
                "name": "Deep dive",
                "audience": "internal",
                "gate": "gate_two",
                "reason": "not drafted yet",
            }
        ],
    }


def test_the_summary_of_a_solution_with_no_drafts_is_all_missing(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    summary = pmm.get(f"/api/solutions/{_solution(pmm)}/pack/summary").json()

    assert summary["drafts"] == 0 and summary["by_status"] == []
    assert [m["asset_key"] for m in summary["missing"]] == ["brief", "classify", "deep_dive"]


def test_reading_a_pack_starts_nothing_and_writes_no_audit_row(login_as: LoginAs, settings: Settings) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    solution_id = _solution(pmm)
    _draft(pmm, settings, solution_id, ["brief"])
    before = admin.get("/api/activity", params={"entity_type": "solution", "entity_id": solution_id}).json()
    jobs_before = pmm.get(f"/api/solutions/{solution_id}/jobs").json()

    pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"})
    pmm.get(f"/api/solutions/{solution_id}/pack/summary")

    after = admin.get("/api/activity", params={"entity_type": "solution", "entity_id": solution_id}).json()
    assert after == before
    assert pmm.get(f"/api/solutions/{solution_id}/jobs").json() == jobs_before
