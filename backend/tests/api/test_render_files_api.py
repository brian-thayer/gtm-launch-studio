"""Downloads read the deck template only for a format that draws slides, and only once (S40c).

``catalog_min``'s ``brief`` is copied with ``pptx`` added to its formats and a deck template (python-pptx's
default deck); a counter on ``FileCatalogSource.read_asset`` counts the template reads."""

from collections import Counter
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.domain.catalog_rules import SERVED_SUFFIXES
from gtm_studio.render import pdf
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
TEMPLATE = "brand/templates/deck.pptx"


@pytest.fixture
def deck_catalog(catalog_min_copy: Path) -> Path:
    spec = catalog_min_copy / "asset_types" / "brief" / "spec.yaml"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "formats: [md, html, docx, pdf]", "formats: [md, html, docx, pdf, pptx]"
        ),
        encoding="utf-8",
    )
    visual = catalog_min_copy / "brand" / "visual.yaml"
    visual.write_text(
        visual.read_text(encoding="utf-8") + f"office:\n  deck_template: {TEMPLATE}\n", encoding="utf-8"
    )
    template = BytesIO()
    Presentation().save(template)
    (catalog_min_copy / TEMPLATE).parent.mkdir(parents=True)
    (catalog_min_copy / TEMPLATE).write_bytes(template.getvalue())
    return catalog_min_copy


@pytest.fixture
def settings(settings: Settings, deck_catalog: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": deck_catalog})


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> Counter[str]:
    counter: Counter[str] = Counter()
    real = FileCatalogSource.read_asset

    def counting(
        self: FileCatalogSource, relative: str, suffixes: tuple[str, ...] = SERVED_SUFFIXES
    ) -> bytes | None:
        counter[relative] += 1
        return real(self, relative, suffixes)

    monkeypatch.setattr(FileCatalogSource, "read_asset", counting)
    return counter


@pytest.fixture(autouse=True)
def no_edge(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pack of every format would print each PDF through Edge: leave it out, it is not what is tested."""
    monkeypatch.setattr(pdf, "EDGE_NAMES", ())
    monkeypatch.setattr(pdf, "EDGE_PATHS", ())


def _drafted(pmm: TestClient, settings: Settings) -> tuple[str, str]:
    """A solution with drafts, and the ID of the brief's draft."""
    solution_id = pmm.post("/api/solutions", json={"name": "Recording pause"}).json()["id"]
    pmm.post(f"/api/solutions/{solution_id}/notes", json={"text": "Agents can pause."})
    pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"})
    assert pmm.post(f"/api/solutions/{solution_id}/generate", json={}).status_code == 202
    for _ in range(3):
        run_worker(settings, llm_client=MockLLM(), once=True)
    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()
    return solution_id, str(detail["asset"]["latest"]["id"])


def test_formats_that_draw_no_slides_and_a_primary_pack_read_no_template(
    login_as: LoginAs, settings: Settings, reads: Counter[str]
) -> None:
    pmm = login_as("pmm")
    solution_id, version_id = _drafted(pmm, settings)
    url = f"/api/drafts/{version_id}/render"

    for fmt in ("md", "html", "docx"):
        assert pmm.get(url, params={"format": fmt}).status_code == 200, fmt
    pack = pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "primary"})

    assert pack.status_code == 200  # every primary format of catalog_min is md
    assert reads[TEMPLATE] == 0


def test_two_deck_downloads_read_the_template_once_and_so_does_a_pack_of_every_format(
    login_as: LoginAs, settings: Settings, reads: Counter[str]
) -> None:
    pmm = login_as("pmm")
    solution_id, version_id = _drafted(pmm, settings)
    url = f"/api/drafts/{version_id}/render"
    assert reads[TEMPLATE] == 0  # drafting counts slides only for an asset that sets max_slides

    first = pmm.get(url, params={"format": "pptx"})
    second = pmm.get(url, params={"format": "pptx"})

    assert first.status_code == second.status_code == 200
    assert first.content.startswith(b"PK") and Presentation(BytesIO(first.content)).slides
    assert reads[TEMPLATE] == 1

    pack = pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"})

    assert pack.status_code == 200
    names = ZipFile(BytesIO(pack.content)).namelist()
    assert any(name.endswith("/brief.pptx") for name in names)
    assert reads[TEMPLATE] == 1
