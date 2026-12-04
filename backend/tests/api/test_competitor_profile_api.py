"""The shared competitor profile through the API (S13c): ``GET /facts`` lists it, because the draft viewer
resolves every citation against that list, and a person can't remove it. The app runs on
``profile_catalog_dir`` (``tier_big`` plans the profile, ``tier_small`` does not)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from gtm_studio.settings import Settings

LoginAs = Callable[..., TestClient]
PROFILE_IDS = ["F:competitor.acme.strengths", "F:competitor.acme.summary", "F:competitor.beta.summary"]


@pytest.fixture
def settings(settings: Settings, profile_catalog_dir: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": profile_catalog_dir})


def _solution(client: TestClient, tier_key: str) -> str:
    created = client.post("/api/solutions", json={"name": "Alpha"})
    assert created.status_code == 201, created.text
    solution_id: str = created.json()["id"]
    note = client.post(f"/api/solutions/{solution_id}/notes", json={"text": "A note."})
    assert note.status_code == 201, note.text
    tier = client.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": tier_key})
    assert tier.status_code == 200, tier.text
    return solution_id


def _facts(client: TestClient, solution_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/solutions/{solution_id}/facts")
    assert response.status_code == 200, response.text
    body: list[dict[str, Any]] = response.json()
    return body


def test_the_facts_list_has_the_profile_when_the_tier_plans_it_and_not_otherwise(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    big = _facts(pmm, _solution(pmm, "tier_big"))
    small = _facts(pmm, _solution(pmm, "tier_small"))

    assert [fact["id"] for fact in big] == ["F:note.1", *PROFILE_IDS]
    assert [fact["id"] for fact in small] == ["F:note.1"]
    profile = big[1]
    assert profile["source"] == {"id": "profile", "kind": "profile", "label": "Competitor profile", "seq": 0}
    assert profile["label"] == "Acme: Strengths"
    assert profile["value"].endswith("Source: Analyst report (2026-11-02)")
    assert profile["context_key"] == "facts.audience"


def test_the_profile_cannot_be_removed(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm, "tier_big")

    response = pmm.delete(f"/api/solutions/{solution_id}/sources/profile")

    assert response.status_code == 422
    assert "competitors.yaml" in response.json()["detail"]
    assert len(_facts(pmm, solution_id)) == 4
