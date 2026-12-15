"""The asset pack end to end on the **real** catalog with ``MockLLM`` only (invariant 8) (S43): a solution at
each tier is drafted by the worker, its pack is downloaded through the API, and every file opens in the reader
for its format. This is acceptance criterion 1 outright; checkpoint 3 repeats it with a real model, by
hand."""

import json
from collections.abc import Callable
from html.parser import HTMLParser
from io import BytesIO
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation
from pypdf import PdfReader

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.asset import DRAFT_STATUS_LABEL
from gtm_studio.domain.errors import UnavailableError
from gtm_studio.domain.pack import NOT_DEFINED
from gtm_studio.render import pdf
from gtm_studio.settings import REPO_ROOT, Settings
from gtm_studio.worker.runner import run_worker

REAL = REPO_ROOT / "gtm_catalog"
LoginAs = Callable[..., TestClient]
TIERS = ["t3", "t2", "t1"]


@pytest.fixture
def settings(settings: Settings) -> Settings:
    """Shadows the shared fixture: the app and the worker in this module use the real catalog."""
    return settings.model_copy(update={"catalog_dir": REAL})


def _drafted(
    pmm: TestClient, product: TestClient, settings: Settings, tier: str
) -> tuple[str, list[dict[str, Any]]]:
    """A solution at ``tier`` with every plannable asset drafted. Returns its ID and the plan's items.

    ``product`` sets the tier: in the real catalog only that role may (S36)."""
    solution_id: str = pmm.post("/api/solutions", json={"name": f"Pause recording {tier}"}).json()["id"]
    assert (
        pmm.post(
            f"/api/solutions/{solution_id}/notes",
            json={"text": "Agents can pause and resume a call recording."},
        ).status_code
        == 201
    )
    assert product.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": tier}).status_code == 200
    jobs = pmm.post(f"/api/solutions/{solution_id}/generate", json={})
    assert jobs.status_code == 202
    for _ in jobs.json()["jobs"]:
        run_worker(settings, llm_client=MockLLM(), once=True)
    plan = pmm.get(f"/api/solutions/{solution_id}/plan").json()
    return solution_id, plan["items"]


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def _check_file(name: str, data: bytes) -> None:
    """Open ``data`` with the reader for its extension, as the person who receives it would."""
    extension = name.rsplit(".", 1)[1]
    if extension == "docx":
        document = Document(BytesIO(data))
        assert document.paragraphs and DRAFT_STATUS_LABEL in document.sections[0].footer.paragraphs[0].text, (
            name
        )
    elif extension == "pptx":
        assert len(Presentation(BytesIO(data)).slides) >= 1, name
    elif extension == "pdf":
        assert len(PdfReader(BytesIO(data)).pages) >= 1, name
    elif extension == "html":
        page = _Page()
        page.feed(data.decode("utf-8"))
        assert {"html", "h1", "main"} <= set(page.tags), name
        assert DRAFT_STATUS_LABEL in "".join(page.text), name
    elif extension == "json":
        assert json.loads(data)["status"] == "draft_not_approved", name
    elif extension == "md":
        assert data.decode("utf-8").startswith(f"> {DRAFT_STATUS_LABEL}\n\n"), name
    else:
        pytest.fail(f"a file with an unexpected extension in the pack: {name}")


def _check_pack(
    archive: ZipFile, plan_items: list[dict[str, Any]], *, pdf_may_be_missing: bool
) -> dict[str, Any]:
    folder = archive.namelist()[0].split("/")[0]
    manifest: dict[str, Any] = json.loads(archive.read(f"{folder}/manifest.json"))
    plannable = [item for item in plan_items if item["status"] == "plannable"]

    # Every plannable asset is in the pack with at least its primary file; every other planned one is listed.
    assert [a["asset_key"] for a in manifest["assets"]] == [item["asset_key"] for item in plannable]
    assert [m["asset_key"] for m in manifest["missing"]] == [
        item["asset_key"] for item in plan_items if item["status"] != "plannable"
    ]
    assert {m["reason"] for m in manifest["missing"]} <= {
        NOT_DEFINED,
        "its output family is not supported yet",
    }
    listed = {f"{folder}/{path}" for a in manifest["assets"] for path in a["files"]}
    assert set(archive.namelist()) == {f"{folder}/manifest.json", *listed}  # nothing unlisted, nothing absent
    for entry in manifest["assets"]:
        assert entry["status_label"] == DRAFT_STATUS_LABEL and entry["model"] == "mock"
        assert entry["files"], f"{entry['asset_key']} has no file at all"
        for gone in entry["not_rendered"]:  # only a PDF may be missing, and only when Edge is
            assert pdf_may_be_missing and gone["format"] == "pdf" and "Microsoft Edge" in gone["reason"]
    for name in listed:
        _check_file(name, archive.read(name))
    return manifest


@pytest.mark.parametrize("tier", TIERS)
def test_a_pack_of_every_tier_opens_file_by_file_in_its_primary_formats(
    tier: str, login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id, items = _drafted(pmm, login_as("product"), settings, tier)

    response = pmm.get(f"/api/solutions/{solution_id}/pack")
    assert response.status_code == 200
    manifest = _check_pack(ZipFile(BytesIO(response.content)), items, pdf_may_be_missing=False)

    primaries = {a["asset_key"]: a["primary_format"] for a in manifest["assets"]}
    assert len(primaries) >= 1
    for entry in manifest["assets"]:  # exactly one file each: the primary format, under its audience
        assert entry["files"] == [
            f"{entry['audience']}/{entry['asset_key'].replace('_', '-')}.{primaries[entry['asset_key']]}"
        ]
    assert manifest["counts"]["drafts"] == len([i for i in items if i["status"] == "plannable"])
    summary = pmm.get(f"/api/solutions/{solution_id}/pack/summary").json()
    assert summary["drafts"] == manifest["counts"]["drafts"]
    assert [m["asset_key"] for m in summary["missing"]] == [m["asset_key"] for m in manifest["missing"]]


def test_the_biggest_tier_in_every_format_without_edge_opens_too(
    login_as: LoginAs, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``formats=all`` makes every DOCX, PPTX, HTML, MD and JSON the catalog offers for a T1 solution. The
    PDFs need Edge: without it they are listed, and the rest of the pack stays."""
    pmm = login_as("pmm")
    solution_id, items = _drafted(pmm, login_as("product"), settings, "t1")
    monkeypatch.setattr(pdf, "EDGE_NAMES", ())
    monkeypatch.setattr(pdf, "EDGE_PATHS", ())

    response = pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"})
    assert response.status_code == 200
    manifest = _check_pack(ZipFile(BytesIO(response.content)), items, pdf_may_be_missing=True)

    real = load_catalog(REAL)
    for entry in manifest["assets"]:
        offered = {f for f in real.asset_types[entry["asset_key"]].spec.formats}
        made = {path.rsplit(".", 1)[1] for path in entry["files"]}
        skipped = {item["format"] for item in entry["not_rendered"]}
        assert made | skipped == offered, entry["asset_key"]
    assert manifest["counts"]["files"] > manifest["counts"]["drafts"]  # several formats per asset


def test_a_pack_with_pdfs_made_by_edge_opens_when_edge_is_installed(
    login_as: LoginAs, settings: Settings
) -> None:
    try:
        pdf.find_edge()
    except UnavailableError:
        pytest.skip("Microsoft Edge is not installed here")
    pmm = login_as("pmm")
    solution_id, items = _drafted(pmm, login_as("product"), settings, "t2")

    response = pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"})
    archive = ZipFile(BytesIO(response.content))
    manifest = _check_pack(archive, items, pdf_may_be_missing=False)

    pdfs = [name for name in archive.namelist() if name.endswith(".pdf")]
    assert pdfs, "no asset of this tier offers a PDF"
    assert all(entry["not_rendered"] == [] for entry in manifest["assets"])
