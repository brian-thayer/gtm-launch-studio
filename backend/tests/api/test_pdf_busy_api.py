"""PDF printing is capped per API process (S40d): a busy server answers 503 with ``Retry-After`` instead of
piling up threads and Edge processes, and no database connection is held while a request waits or prints.
``brief`` on ``catalog_min`` offers pdf. No test needs Edge: a fake print stands in (invariant 8: the worker
runs on ``MockLLM``)."""

import json
import threading
import time
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import QueuePool

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.render import pdf
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
FAKE_PDF = b"%PDF-1.4 fake"


@pytest.fixture
def settings(settings: Settings) -> Settings:
    """One print at a time, and a short wait, so a test never sits through the real 5 seconds."""
    return settings.model_copy(update={"pdf_max_concurrent": 1, "pdf_wait_seconds": 0.3})


@pytest.fixture
def fake_edge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf, "find_edge", lambda: Path("edge"))
    monkeypatch.setattr(pdf, "_print_page", lambda _edge, _page: FAKE_PDF)


def _drafted(pmm: TestClient, settings: Settings) -> str:
    """A solution at tier_big with every draft made; returns its ID."""
    solution_id: str = pmm.post("/api/solutions", json={"name": "Recording pause"}).json()["id"]
    assert (
        pmm.post(f"/api/solutions/{solution_id}/notes", json={"text": "Agents can pause."}).status_code == 201
    )
    assert pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"}).status_code == 200
    response = pmm.post(f"/api/solutions/{solution_id}/generate", json={})
    assert response.status_code == 202
    for _ in response.json()["jobs"]:
        run_worker(settings, llm_client=MockLLM(), once=True)
    return solution_id


def _pdf_url(pmm: TestClient, solution_id: str) -> str:
    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()
    return f"/api/drafts/{detail['asset']['latest']['id']}/render"


def test_start_up_sets_the_gate_from_the_settings(login_as: LoginAs) -> None:
    login_as("viewer")  # the app's lifespan has run
    assert (pdf._gate.max_concurrent, pdf._gate.wait_seconds) == (1, 0.3)  # pyright: ignore[reportPrivateUsage]


def test_a_second_pdf_gets_a_503_with_retry_after_while_one_print_is_blocked(
    login_as: LoginAs, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    url = _pdf_url(pmm, _drafted(pmm, settings))
    started, release = threading.Event(), threading.Event()

    def blocked(_edge: Path, _page: bytes) -> bytes:
        started.set()
        release.wait(30)
        return FAKE_PDF

    monkeypatch.setattr(pdf, "find_edge", lambda: Path("edge"))
    monkeypatch.setattr(pdf, "_print_page", blocked)
    first: dict[str, Any] = {}
    thread = threading.Thread(target=lambda: first.update(response=viewer.get(url, params={"format": "pdf"})))
    thread.start()
    try:
        assert started.wait(10), "the first print never started"
        begun = time.monotonic()
        busy = pmm.get(url, params={"format": "pdf"})
        waited = time.monotonic() - begun
    finally:
        release.set()
        thread.join(30)

    assert busy.status_code == 503
    assert busy.headers["retry-after"] == "1"
    assert busy.json() == {"detail": "PDF printing is busy, try again in a moment"}
    assert waited < 5  # about the 0.3 s wait: the answer does not wait for the print that holds the place
    assert first["response"].status_code == 200 and first["response"].content == FAKE_PDF
    assert pmm.get(url, params={"format": "pdf"}).status_code == 200  # the place was given back


def test_no_database_connection_is_held_while_a_print_waits_or_runs(
    login_as: LoginAs, settings: Settings, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    pmm = login_as("pmm")
    url = _pdf_url(pmm, _drafted(pmm, settings))
    pool = app.state.engine.pool
    assert isinstance(pool, QueuePool)
    seen_while_printing: list[int] = []

    def printing(_edge: Path, _page: bytes) -> bytes:
        seen_while_printing.append(pool.checkedout())
        return FAKE_PDF

    monkeypatch.setattr(pdf, "find_edge", lambda: Path("edge"))
    monkeypatch.setattr(pdf, "_print_page", printing)
    assert pmm.get(url, params={"format": "pdf"}).status_code == 200
    assert seen_while_printing == [0]

    seen_while_waiting: list[int] = []
    waiter = threading.Thread(target=lambda: pmm.get(url, params={"format": "pdf"}))
    with pdf._gate.slot():  # pyright: ignore[reportPrivateUsage]  (the only place is taken)
        waiter.start()
        time.sleep(0.1)  # the request is now waiting for the place
        seen_while_waiting.append(pool.checkedout())
        waiter.join(10)
    assert seen_while_waiting == [0]


@pytest.mark.usefixtures("fake_edge")
def test_a_busy_pack_leaves_the_pdf_out_and_the_manifest_says_why(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _drafted(pmm, settings)

    with pdf._gate.slot():  # pyright: ignore[reportPrivateUsage]
        response = pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"})

    assert response.status_code == 200  # the rest of the pack is still made
    archive = ZipFile(BytesIO(response.content))
    manifest = json.loads(archive.read("recording-pause/manifest.json"))
    brief = next(asset for asset in manifest["assets"] if asset["asset_key"] == "brief")
    assert brief["not_rendered"] == [
        {"format": "pdf", "reason": "PDF printing is busy, try again in a moment"}
    ]
    assert not any(name.endswith(".pdf") for name in archive.namelist())
    assert any(name.endswith("/brief.docx") for name in archive.namelist())


@pytest.mark.usefixtures("fake_edge")
def test_a_pack_prints_its_pdf_when_a_place_is_free(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _drafted(pmm, settings)

    response = pmm.get(f"/api/solutions/{solution_id}/pack", params={"formats": "all"})

    archive = ZipFile(BytesIO(response.content))
    pdf_files = [name for name in archive.namelist() if name.endswith(".pdf")]
    assert pdf_files and all(archive.read(name) == FAKE_PDF for name in pdf_files)
