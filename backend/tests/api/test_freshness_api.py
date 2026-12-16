"""Freshness over HTTP (S37, ADR-0010): ``GET /api/asset-versions/{id}/freshness``, ``POST .../keep``,
``POST .../defer``, ``GET /api/launches/{id}/imports/{import_id}/impact``, the ``freshness`` summary on a
draft, the board's stale cells and the launch-wide ``needs_update`` generate.

The app runs on ``catalog_min`` with approver roles the dev users hold (``pmm`` approves gate one, so
``brief``; ``enablement`` and ``pmm`` the tier decider) and ``MockLLM`` (invariant 8). The service's own rules
are in ``tests/service/test_freshness_service.py``: this file is what a client sees, and that **a changed
Aha! export queues nothing** (invariant 2)."""

import csv
import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.db.models.job import Job
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
MISSING_ID = "99999999-9999-4999-8999-999999999999"
HEADERS = ["Solution name", "Product launch name", "Solution ID", "Solution reference #", "Description"]
FIRST = "Agents can pause a recording and resume it later in the same call."
SECOND = "Agents can pause a recording and resume it afterwards in the same call."
REWRITTEN = "Supervisors export every call to the archive each night, and agents never see the export."


@pytest.fixture
def settings(settings: Settings, dev_role_catalog_dir: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": dev_role_catalog_dir})


def _work(settings: Settings, times: int) -> None:
    llm = MockLLM()
    for _ in range(times):
        run_worker(settings, llm_client=llm, once=True)


def _export(description: str) -> dict[str, Any]:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADERS)
    writer.writerow(["Recording pause", "R1.2027", "7100000000000000001", "SOL-1", description])
    return {"file": ("export.csv", out.getvalue().encode(), "text/csv")}


def _import(client: TestClient, launch_id: str, description: str) -> dict[str, Any]:
    blob_key = client.post("/api/aha/launch-preview", files=_export(description)).json()["blob_key"]
    body = {
        "blob_key": blob_key,
        "sheet": "CSV",
        "groups": [{"aha_value": "R1.2027", "target": {"launch_id": launch_id}}],
        "rows": [{"index": 0}],
    }
    done = client.post("/api/aha/launch-import", json=body)
    assert done.status_code == 200, done.text
    return done.json()


@pytest.fixture
def drafted(login_as: LoginAs, settings: Settings) -> dict[str, str]:
    """A launch with one imported solution at ``tier_big`` whose ``brief`` draft is written and fresh."""
    pmm = login_as("pmm")
    launch = pmm.post("/api/launches", json={"name": "R1.2027"}).json()["launch"]
    first = _import(pmm, launch["id"], FIRST)
    solution_id = first["solutions_created"][0]["solution_id"]
    path = f"/api/solutions/{solution_id}"
    assert pmm.put(f"{path}/tier", json={"tier_key": "tier_big"}).status_code == 200
    assert pmm.post(f"{path}/generate", json={"asset_keys": ["brief"]}).status_code == 202
    _work(settings, 1)
    return {
        "launch_id": launch["id"],
        "solution_id": solution_id,
        "import_id": first["import_id"],
        "brief": pmm.get(f"{path}/assets/brief").json()["asset"]["latest"]["id"],
    }


def _freshness(client: TestClient, version_id: str) -> dict[str, Any]:
    response = client.get(f"/api/asset-versions/{version_id}/freshness")
    assert response.status_code == 200, response.text
    return response.json()


def _count_jobs(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Job)) or 0


def _go_stale(login_as: LoginAs, ids: dict[str, str], description: str = REWRITTEN) -> dict[str, Any]:
    return _import(login_as("enablement"), ids["launch_id"], description)


# ----------------------------------------------------------------------------------------- the read
def test_a_fresh_draft_says_so_and_a_changed_export_makes_it_stale_without_queuing_anything(
    login_as: LoginAs, drafted: dict[str, str], migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    fresh = _freshness(pmm, drafted["brief"])
    assert (fresh["stale"], fresh["severity"], fresh["changed_count"], fresh["can_keep"]) == (
        False,
        None,
        0,
        False,
    )
    assert fresh["is_latest"] is True and fresh["history"] == [] and fresh["fingerprint"]
    jobs = _count_jobs(migrated_engine)

    again = _go_stale(login_as, drafted)

    stale = _freshness(pmm, drafted["brief"])
    assert (stale["stale"], stale["severity"], stale["deferred"]) == (True, "moderate", False)
    assert stale["can_keep"] is True and stale["stale_since"]
    [change] = [c for c in stale["changed"] if c["keypath"] == "aha.description"]
    assert (change["kind"], change["old"], change["new"]) == ("changed", FIRST, REWRITTEN)
    assert (
        change["changed_by"]["display_name"]
        == login_as("enablement").get("/api/auth/me").json()["display_name"]
    )
    assert change["import_id"] == again["import_id"] and change["at"]
    assert 0.4 <= change["change_ratio"] <= 1.0
    # Invariant 2: nothing was queued, and the draft is still the only one.
    assert _count_jobs(migrated_engine) == jobs
    listing = pmm.get(f"/api/solutions/{drafted['solution_id']}/assets").json()
    brief = next(a for a in listing if a["asset_key"] == "brief")
    assert brief["version_count"] == 1
    assert brief["latest"]["freshness"]["stale"] is True and "context_changed" not in brief["latest"]
    assert brief["latest"]["freshness"]["changed_count"] == 1


def test_only_the_approver_role_is_told_it_can_keep(login_as: LoginAs, drafted: dict[str, str]) -> None:
    _go_stale(login_as, drafted)

    flags = {
        role: _freshness(login_as(role), drafted["brief"])["can_keep"]
        for role in ("pmm", "enablement", "admin")
    }

    assert flags == {"pmm": True, "enablement": False, "admin": False}


def test_an_unknown_version_is_a_404_and_a_signed_out_caller_is_refused(
    client: TestClient, login_as: LoginAs, drafted: dict[str, str]
) -> None:
    assert login_as("pmm").get(f"/api/asset-versions/{MISSING_ID}/freshness").status_code == 404
    assert client.get(f"/api/asset-versions/{drafted['brief']}/freshness").status_code == 401


# ----------------------------------------------------------------------------------------- the keep
def test_the_approver_keeps_a_stale_draft_and_an_approval_stands(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    pmm = login_as("pmm")
    assert (
        pmm.post(f"/api/asset-versions/{drafted['brief']}/review", json={"decision": "approve"}).status_code
        == 200
    )
    _go_stale(login_as, drafted)

    kept = pmm.post(f"/api/asset-versions/{drafted['brief']}/keep", json={"reason": "Wording only."})

    assert kept.status_code == 200, kept.text
    assert (kept.json()["kind"], kept.json()["reason"], kept.json()["by"]["display_name"]) == (
        "keep",
        "Wording only.",
        pmm.get("/api/auth/me").json()["display_name"],
    )
    after = _freshness(pmm, drafted["brief"])
    assert (after["stale"], after["can_keep"]) == (False, False)
    assert [h["kind"] for h in after["history"]] == ["keep"]
    detail = pmm.get(f"/api/solutions/{drafted['solution_id']}/assets/brief").json()
    assert detail["asset"]["review_state"] == "approved"  # the approval survived


@pytest.mark.parametrize("role", ["enablement", "admin", "viewer"])
def test_anyone_without_the_approver_role_gets_403_and_nothing_is_stored(
    role: str, login_as: LoginAs, drafted: dict[str, str]
) -> None:
    _go_stale(login_as, drafted)

    refused = login_as(role).post(f"/api/asset-versions/{drafted['brief']}/keep", json={"reason": "Fine."})

    assert refused.status_code == 403
    assert _freshness(login_as("pmm"), drafted["brief"])["stale"] is True


def test_a_keep_needs_a_reason_a_stale_draft_and_a_known_version(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    pmm = login_as("pmm")
    keep = f"/api/asset-versions/{drafted['brief']}/keep"

    assert pmm.post(keep, json={"reason": "Nothing to keep."}).status_code == 409  # still up to date
    _go_stale(login_as, drafted)
    for body in ({}, {"reason": None}, {"reason": ""}, {"reason": "   "}):
        assert pmm.post(keep, json=body).status_code == 422
    assert pmm.post(f"/api/asset-versions/{MISSING_ID}/keep", json={"reason": "x"}).status_code == 404
    assert _freshness(pmm, drafted["brief"])["stale"] is True


def test_the_csrf_header_and_a_session_are_required(
    client: TestClient, login_as: LoginAs, drafted: dict[str, str]
) -> None:
    _go_stale(login_as, drafted)
    body = {"reason": "Fine."}
    for action in ("keep", "defer"):
        url = f"/api/asset-versions/{drafted['brief']}/{action}"
        assert client.post(url, json=body).status_code in (401, 403)
        assert login_as("pmm", csrf=False).post(url, json=body).status_code == 403


# ----------------------------------------------------------------------------------- approving a stale draft
def test_a_stale_draft_cannot_be_approved_until_it_is_kept(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    pmm = login_as("pmm")
    _go_stale(login_as, drafted)
    review = f"/api/asset-versions/{drafted['brief']}/review"

    refused = pmm.post(review, json={"decision": "approve"})

    assert refused.status_code == 409
    assert "keep" in refused.json()["detail"].lower()
    assert (
        pmm.post(f"/api/asset-versions/{drafted['brief']}/keep", json={"reason": "Fine."}).status_code == 200
    )
    assert pmm.post(review, json={"decision": "approve"}).status_code == 200


def test_keep_current_is_not_a_review_decision_over_http(login_as: LoginAs, drafted: dict[str, str]) -> None:
    refused = login_as("pmm").post(
        f"/api/asset-versions/{drafted['brief']}/review", json={"decision": "keep_current", "comment": "x"}
    )

    assert refused.status_code == 422  # the request model does not offer it


# --------------------------------------------------------------------------------------------- defer
def test_anyone_who_can_generate_defers_a_viewer_does_not_and_a_new_change_lifts_it(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    _go_stale(login_as, drafted, SECOND)
    defer = f"/api/asset-versions/{drafted['brief']}/defer"

    assert login_as("viewer").post(defer, json={}).status_code == 403
    done = login_as("enablement").post(defer, json={})  # no reason is needed

    assert done.status_code == 200, done.text
    assert (done.json()["kind"], done.json()["reason"]) == ("defer", "")
    assert _freshness(login_as("pmm"), drafted["brief"])["deferred"] is True

    _go_stale(login_as, drafted, REWRITTEN)  # another change

    after = _freshness(login_as("pmm"), drafted["brief"])
    assert (after["stale"], after["deferred"]) == (True, False)
    assert [h["kind"] for h in after["history"]] == ["defer"]


def test_a_draft_that_is_up_to_date_has_nothing_to_defer(login_as: LoginAs, drafted: dict[str, str]) -> None:
    assert login_as("pmm").post(f"/api/asset-versions/{drafted['brief']}/defer", json={}).status_code == 409


# --------------------------------------------------------------------------------------------- impact
def test_the_impact_of_an_import_lists_the_assets_it_made_stale_and_their_severity(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    pmm = login_as("pmm")
    again = _go_stale(login_as, drafted)

    response = pmm.get(f"/api/launches/{drafted['launch_id']}/imports/{again['import_id']}/impact")

    assert response.status_code == 200, response.text
    [impact] = response.json()
    assert (impact["solution_id"], impact["solution_name"]) == (drafted["solution_id"], "Recording pause")
    [asset] = impact["assets"]
    assert asset == {
        "asset_key": "brief",
        "severity": "moderate",
        "changed_facts": ["aha.description"],
        "review_state": "ready_for_review",
        "deferred": False,
    }
    # The first import wrote the facts before any draft existed, so it made nothing stale.
    first = pmm.get(f"/api/launches/{drafted['launch_id']}/imports/{drafted['import_id']}/impact")
    assert first.status_code == 200 and first.json() == []


def test_the_impact_route_404s_for_an_unknown_launch_or_import(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    pmm = login_as("pmm")

    assert pmm.get(f"/api/launches/{drafted['launch_id']}/imports/{MISSING_ID}/impact").status_code == 404
    assert pmm.get(f"/api/launches/{MISSING_ID}/imports/{drafted['import_id']}/impact").status_code == 404


# --------------------------------------------------------------------------------------------- the board
def _cell(client: TestClient, ids: dict[str, str], asset_key: str = "brief") -> dict[str, Any]:
    board = client.get(f"/api/launches/{ids['launch_id']}/board").json()
    [cell] = [
        c for c in board["cells"] if c["asset_key"] == asset_key and c["solution_id"] == ids["solution_id"]
    ]
    return cell


def test_the_board_cell_is_needs_update_with_severity_who_and_when_and_deferred_after_a_defer(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    pmm = login_as("pmm")
    assert _cell(pmm, drafted)["status"] == "ready_for_review" and _cell(pmm, drafted)["severity"] is None
    _go_stale(login_as, drafted)

    stale = _cell(pmm, drafted)
    assert (stale["status"], stale["label"], stale["severity"], stale["deferred"]) == (
        "needs_update",
        "Needs update",
        "moderate",
        False,
    )
    assert stale["stale_since"] and stale["last_change_by"]["display_name"]

    assert (
        pmm.post(f"/api/asset-versions/{drafted['brief']}/defer", json={"reason": "Later."}).status_code
        == 200
    )
    assert _cell(pmm, drafted)["deferred"] is True


def test_an_approved_stale_cell_is_not_done_and_a_keep_makes_it_done_again(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    pmm = login_as("pmm")
    pmm.post(f"/api/asset-versions/{drafted['brief']}/review", json={"decision": "approve"})
    _go_stale(login_as, drafted)

    board = pmm.get(f"/api/launches/{drafted['launch_id']}/board").json()
    assert _cell(pmm, drafted)["status"] == "approved_needs_update"
    counts = {c["status"]: c["count"] for c in board["summary"]["counts_by_status"]}
    assert (counts["approved_needs_update"], counts["needs_update"], board["summary"]["done"]) == (1, 0, 0)

    assert (
        pmm.post(f"/api/asset-versions/{drafted['brief']}/keep", json={"reason": "Fine."}).status_code == 200
    )

    assert _cell(pmm, drafted)["status"] == "approved"
    assert pmm.get(f"/api/launches/{drafted['launch_id']}/board").json()["summary"]["done"] == 1


# ------------------------------------------------------------------------------------ launch-wide generate
def test_generate_needs_update_counts_by_severity_then_redrafts_from_what_changed(
    login_as: LoginAs, drafted: dict[str, str], settings: Settings, migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    _go_stale(login_as, drafted)  # moderate
    url = f"/api/launches/{drafted['launch_id']}/generate"
    jobs = _count_jobs(migrated_engine)

    def dry(**options: Any) -> dict[str, Any]:
        response = pmm.post(
            url, json={"scope": "needs_update", "dry_run": True, "asset_keys": ["brief"], **options}
        )
        assert response.status_code == 200, response.text
        return response.json()

    assert dry()["total"] == 1
    assert dry(min_severity="moderate")["total"] == 1
    assert dry(min_severity="major")["total"] == 0
    assert _count_jobs(migrated_engine) == jobs  # a dry run queues nothing
    assert pmm.post(f"/api/asset-versions/{drafted['brief']}/defer", json={}).status_code == 200
    assert dry()["total"] == 0  # a deferred draft is left out ...
    assert dry(include_deferred=True)["total"] == 1  # ... unless asked for

    real = pmm.post(url, json={"scope": "needs_update", "asset_keys": ["brief"], "include_deferred": True})

    assert real.status_code == 202, real.text
    assert real.json()["total"] == 1
    _work(settings, 1)
    newest = pmm.get(f"/api/solutions/{drafted['solution_id']}/assets/brief").json()
    assert newest["asset"]["version_count"] == 2
    assert newest["asset"]["latest"]["freshness"]["stale"] is False  # written from today's facts


def test_an_unknown_severity_or_scope_is_a_422(login_as: LoginAs, drafted: dict[str, str]) -> None:
    pmm = login_as("pmm")
    url = f"/api/launches/{drafted['launch_id']}/generate"

    assert pmm.post(url, json={"scope": "needs_update", "min_severity": "catastrophic"}).status_code == 422
    assert pmm.post(url, json={"scope": "everything"}).status_code == 422
    assert login_as("viewer").post(url, json={"scope": "needs_update", "dry_run": True}).status_code == 403


# ------------------------------------------------------------------------------------------ the pack
def test_the_pack_manifest_carries_the_freshness_of_each_draft(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    import json
    import zipfile

    pmm = login_as("pmm")
    _go_stale(login_as, drafted)

    archive = pmm.get(f"/api/solutions/{drafted['solution_id']}/pack")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as zipped:
        name = next(n for n in zipped.namelist() if n.endswith("manifest.json"))
        manifest = json.loads(zipped.read(name))

    [asset] = manifest["assets"]
    assert "context_changed" not in asset
    assert asset["freshness"] == {
        "stale": True,
        "severity": "moderate",
        "changed_count": 1,
        "cited_total": asset["freshness"]["cited_total"],
        "deferred": False,
    }
