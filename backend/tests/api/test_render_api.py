"""``GET /api/drafts/{id}/render`` on ``catalog_min`` (S39, S40). ``brief`` offers md, html, docx and pdf;
``classify`` offers only md. The worker runs on ``MockLLM`` (invariant 8)."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.render import pdf
from gtm_studio.render.word import DOCX_TYPE
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
MISSING_ID = "99999999-9999-4999-8999-999999999999"


def _drafted(pmm: TestClient, settings: Settings) -> str:
    solution_id = pmm.post("/api/solutions", json={"name": "Recording pause"}).json()["id"]
    assert (
        pmm.post(f"/api/solutions/{solution_id}/notes", json={"text": "Agents can pause."}).status_code == 201
    )
    assert pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"}).status_code == 200
    assert pmm.post(f"/api/solutions/{solution_id}/generate", json={}).status_code == 202
    for _ in range(3):
        run_worker(settings, llm_client=MockLLM(), once=True)
    return solution_id


def _version_id(pmm: TestClient, solution_id: str, asset_key: str) -> str:
    detail = pmm.get(f"/api/solutions/{solution_id}/assets/{asset_key}").json()
    version_id: str = detail["asset"]["latest"]["id"]
    return version_id


def test_rendering_needs_a_session(client: TestClient) -> None:
    assert client.get(f"/api/drafts/{MISSING_ID}/render", params={"format": "md"}).status_code == 401


def test_an_unknown_draft_is_a_404(login_as: LoginAs) -> None:
    assert (
        login_as("viewer").get(f"/api/drafts/{MISSING_ID}/render", params={"format": "md"}).status_code == 404
    )


def test_the_three_formats_download_and_a_viewer_may_read_them(login_as: LoginAs, settings: Settings) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    solution_id = _drafted(pmm, settings)
    version_id = _version_id(pmm, solution_id, "brief")
    url = f"/api/drafts/{version_id}/render"

    html = viewer.get(url, params={"format": "html"})
    assert html.status_code == 200 and html.headers["content-type"].startswith("text/html")
    assert "script-src" not in html.headers["content-security-policy"]
    assert "sandbox" in html.headers["content-security-policy"]
    assert html.headers["x-content-type-options"] == "nosniff"
    assert "Draft, not approved" in html.text and "<h1>" in html.text and "Sources" in html.text

    assert html.headers["content-disposition"] == 'attachment; filename="brief-v1.html"'
    assert "#112233" in html.text and "Sans" in html.text and "Serif" in html.text  # catalog_min's brand
    md = viewer.get(url, params={"format": "md"})
    assert md.status_code == 200 and md.text.startswith("# ")
    assert md.headers["content-disposition"] == 'attachment; filename="brief-v1.md"'


def test_a_format_outside_the_spec_or_not_yet_rendered_is_refused(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _drafted(pmm, settings)
    brief = f"/api/drafts/{_version_id(pmm, solution_id, 'brief')}/render"
    classify = f"/api/drafts/{_version_id(pmm, solution_id, 'classify')}/render"

    assert pmm.get(brief, params={"format": "json"}).status_code == 422  # not in the spec's formats
    assert pmm.get(classify, params={"format": "html"}).status_code == 422  # in no spec of classify
    assert pmm.get(brief, params={"format": "bad format!"}).status_code == 422
    assert pmm.get(brief).status_code == 422  # the format is required


def test_the_asset_listing_says_which_formats_can_be_downloaded(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _drafted(pmm, settings)
    listing = {a["asset_key"]: a for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()}

    assert listing["brief"]["formats"] == ["md", "html", "docx", "pdf"]  # primary first
    assert listing["brief"]["primary_format"] == "md"
    assert listing["brief"]["renderable_formats"] == ["md", "html", "docx", "pdf"]
    assert listing["classify"]["formats"] == ["md"]


def test_the_asset_listing_names_every_format_in_words(login_as: LoginAs, settings: Settings) -> None:
    """S46b: the screens keep no list of file types. The main format has its own label, and each offered
    format has one, so the download menu reads them from here."""
    pmm = login_as("pmm")
    solution_id = _drafted(pmm, settings)
    listing = {a["asset_key"]: a for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()}
    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()["asset"]

    assert listing["brief"]["primary_format_label"] == "Markdown (.md)"
    assert listing["brief"]["format_labels"] == {
        "md": "Markdown (.md)",
        "html": "Web page (.html)",
        "docx": "Word (.docx)",
        "pdf": "PDF (.pdf)",
    }
    assert listing["classify"]["format_labels"] == {"md": "Markdown (.md)"}
    assert (
        detail["primary_format_label"] == "Markdown (.md)"
        and detail["format_labels"] == (listing["brief"]["format_labels"])
    )


def test_a_brief_downloads_as_docx_and_pdf_needs_edge(
    login_as: LoginAs, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    viewer = login_as("viewer")
    url = f"/api/drafts/{_version_id(login_as('pmm'), _drafted(login_as('pmm'), settings), 'brief')}/render"

    docx = viewer.get(url, params={"format": "docx"})
    assert docx.status_code == 200 and docx.content.startswith(b"PK")
    assert docx.headers["content-type"] == DOCX_TYPE
    assert docx.headers["content-disposition"] == 'attachment; filename="brief-v1.docx"'

    monkeypatch.setattr(pdf, "EDGE_NAMES", ())
    monkeypatch.setattr(pdf, "EDGE_PATHS", ())
    refused = viewer.get(url, params={"format": "pdf"})
    assert refused.status_code == 503 and "Microsoft Edge" in refused.json()["detail"]
