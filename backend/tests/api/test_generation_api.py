"""The plan, generate, jobs and drafts endpoints on ``catalog_min`` (tiers ``tier_big`` and ``tier_small``).
The worker runs inside the test on ``MockLLM`` (invariant 8). Covers who may call what, the 202 and the
polling, and that nothing generates except on the explicit request."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.db.models.job import Job
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

CSRF = {"X-Requested-With": "gtm-studio"}
MISSING_ID = "99999999-9999-4999-8999-999999999999"
LoginAs = Callable[..., TestClient]


def _solution(client: TestClient, *, tier: str | None = "tier_big", notes: int = 1) -> str:
    created = client.post("/api/solutions", json={"name": "Recording pause"})
    assert created.status_code == 201, created.text
    solution_id: str = created.json()["id"]
    for number in range(notes):
        note = client.post(
            f"/api/solutions/{solution_id}/notes", json={"text": f"Agents can pause. {number}"}
        )
        assert note.status_code == 201, note.text
    if tier:
        assert client.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": tier}).status_code == 200
    return solution_id


def _generate(client: TestClient, solution_id: str, **body: Any) -> Any:
    return client.post(f"/api/solutions/{solution_id}/generate", json=body)


def _work(settings: Settings, times: int = 1, llm: MockLLM | None = None) -> MockLLM:
    llm = llm or MockLLM()
    for _ in range(times):
        run_worker(settings, llm_client=llm, once=True)
    return llm


def _statuses(client: TestClient, solution_id: str) -> dict[str, str]:
    jobs = client.get(f"/api/solutions/{solution_id}/jobs").json()
    return {job["asset_key"]: job["status"] for job in jobs}


def _job_count(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Job)) or 0


# ------------------------------------------------------------------ who may call what
def test_every_endpoint_needs_a_session(client: TestClient) -> None:
    calls = [
        ("GET", f"/api/solutions/{MISSING_ID}/plan", None),
        ("POST", f"/api/solutions/{MISSING_ID}/generate", {}),
        ("GET", f"/api/solutions/{MISSING_ID}/jobs", None),
        ("GET", f"/api/jobs/{MISSING_ID}", None),
        ("GET", f"/api/solutions/{MISSING_ID}/assets", None),
        ("GET", f"/api/solutions/{MISSING_ID}/assets/brief", None),
    ]
    statuses = [
        client.request(method, path, json=body, headers=CSRF).status_code for method, path, body in calls
    ]
    assert statuses == [401] * len(calls)


def test_a_viewer_reads_but_cannot_generate(login_as: LoginAs, migrated_engine: Engine) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    solution_id = _solution(pmm)

    assert viewer.get(f"/api/solutions/{solution_id}/plan").status_code == 200
    assert viewer.get(f"/api/solutions/{solution_id}/jobs").status_code == 200
    assert viewer.get(f"/api/solutions/{solution_id}/assets").status_code == 200
    assert _generate(viewer, solution_id).status_code == 403
    assert _job_count(migrated_engine) == 0


def test_generate_without_the_csrf_header_is_refused(login_as: LoginAs) -> None:
    pmm = login_as("pmm", csrf=False)
    assert _generate(pmm, MISSING_ID).status_code == 403


def test_an_unknown_solution_or_job_is_a_404(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    assert pmm.get(f"/api/solutions/{MISSING_ID}/plan").status_code == 404
    assert _generate(pmm, MISSING_ID).status_code == 404
    assert pmm.get(f"/api/solutions/{MISSING_ID}/jobs").status_code == 404
    assert pmm.get(f"/api/jobs/{MISSING_ID}").status_code == 404
    assert pmm.get(f"/api/solutions/{MISSING_ID}/assets").status_code == 404


# ------------------------------------------------------------------------------ the plan
def test_the_plan_for_each_tier(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    big = pmm.get(f"/api/solutions/{_solution(pmm, tier='tier_big')}/plan").json()
    small = pmm.get(f"/api/solutions/{_solution(pmm, tier='tier_small')}/plan").json()
    none = pmm.get(f"/api/solutions/{_solution(pmm, tier=None)}/plan").json()

    assert big["tier_key"] == "tier_big"
    assert [(i["asset_key"], i["status"]) for i in big["items"]] == [
        ("brief", "plannable"),
        ("classify", "plannable"),
        ("deep_dive", "plannable"),
    ]
    assert big["items"][0]["foundation"] is True and big["items"][0]["family"] == "generic_doc"
    assert {later["asset_key"] for later in big["available_later"]} == {"extra_note", "setup_guide"}
    assert [i["asset_key"] for i in small["items"]] == ["brief", "classify"]
    assert (none["tier_key"], [i["asset_key"] for i in none["items"]]) == (None, ["classify"])
    assert none["available_later"] == []


def test_each_plan_item_names_the_file_it_produces(login_as: LoginAs) -> None:
    """S46b: the plan says what each asset is meant to be, in words (the label), not only the format's key."""
    pmm = login_as("pmm")

    plan = pmm.get(f"/api/solutions/{_solution(pmm, tier='tier_big')}/plan").json()

    assert {(i["asset_key"], i["primary_format"], i["primary_format_label"]) for i in plan["items"]} == {
        ("brief", "md", "Markdown (.md)"),
        ("classify", "md", "Markdown (.md)"),
        ("deep_dive", "md", "Markdown (.md)"),
    }


def test_each_plan_item_says_where_it_came_from_and_which_later_assets_can_be_opted_into(
    login_as: LoginAs, migrated_engine: Engine, settings: Settings
) -> None:
    """Core items have no reason. An opted-in asset joins the plan with one, and the generate request still
    has to come from a person: opting in queues nothing, and the worker has nothing to do until it does."""
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    path = f"/api/solutions/{solution_id}"

    before = pmm.get(f"{path}/plan").json()
    assert {(i["origin"], i["reason"]) for i in before["items"]} == {("core", None)}
    assert {later["asset_key"]: later["optional"] for later in before["available_later"]} == {
        "extra_note": True,
        "setup_guide": False,
    }

    assert pmm.put(f"{path}/optional-assets/extra_note", json={"opted_in": True}).status_code == 200
    after = pmm.get(f"{path}/plan").json()
    assert [(i["asset_key"], i["origin"]) for i in after["items"]][-1] == ("extra_note", "opt_in")
    assert "extra_note" not in {later["asset_key"] for later in after["available_later"]}

    assert _job_count(migrated_engine) == 0
    _work(settings)  # a worker with nothing queued does nothing
    assert pmm.get(f"{path}/jobs").json() == []
    queued = _generate(pmm, solution_id)
    assert [job["asset_key"] for job in queued.json()["jobs"]] == [
        "brief",
        "classify",
        "deep_dive",
        "extra_note",
    ]


# ------------------------------------------------------------------ generate and the jobs
def test_generate_queues_jobs_and_polling_shows_queued_then_succeeded(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)

    response = _generate(pmm, solution_id)

    assert response.status_code == 202, response.text
    queued = response.json()["jobs"]
    assert [job["asset_key"] for job in queued] == ["brief", "classify", "deep_dive"]
    assert {job["status"] for job in queued} == {"queued"}
    assert queued[0]["asset_version_id"] is None and queued[0]["tier_key"] == "tier_big"
    assert _statuses(pmm, solution_id) == {"brief": "queued", "classify": "queued", "deep_dive": "queued"}
    assert pmm.get(f"/api/jobs/{queued[0]['id']}").json()["status"] == "queued"

    _work(settings, times=1)  # the worker takes the oldest job: the foundation
    assert _statuses(pmm, solution_id) == {"brief": "succeeded", "classify": "queued", "deep_dive": "queued"}
    _work(settings, times=2)

    jobs = pmm.get(f"/api/solutions/{solution_id}/jobs").json()
    assert {job["status"] for job in jobs} == {"succeeded"}
    done = pmm.get(f"/api/jobs/{queued[0]['id']}").json()
    assert (done["status"], done["version"], done["error"], done["attempts"]) == ("succeeded", 1, None, 1)
    assert done["asset_version_id"] and done["started_at"] and done["finished_at"]


def test_the_same_request_again_returns_the_same_jobs_and_regenerate_makes_new_ones(
    login_as: LoginAs, migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)

    first = _generate(pmm, solution_id, asset_keys=["brief"]).json()["jobs"]
    again = _generate(pmm, solution_id, asset_keys=["brief"]).json()["jobs"]
    regenerated = _generate(pmm, solution_id, asset_keys=["brief"], regenerate=True).json()["jobs"]

    assert [job["id"] for job in again] == [job["id"] for job in first]
    assert regenerated[0]["id"] != first[0]["id"]
    assert _job_count(migrated_engine) == 2
    assert [job["id"] for job in pmm.get(f"/api/solutions/{solution_id}/jobs").json()] == [
        regenerated[0]["id"]
    ]


def test_a_request_that_cannot_run_is_refused_with_the_right_status(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    no_tier = _solution(pmm, tier=None)
    no_context = _solution(pmm, notes=0)
    ready = _solution(pmm)

    assert _generate(pmm, no_tier).status_code == 409  # every asset needs the tier
    assert _generate(pmm, no_tier, asset_keys=["brief"]).status_code == 409
    assert (
        _generate(pmm, no_tier, asset_keys=["classify"]).status_code == 202
    )  # the tier recommendation alone
    assert _generate(pmm, no_context).status_code == 409
    assert _generate(pmm, ready, asset_keys=["no_such_asset"]).status_code == 422
    assert _generate(pmm, ready, asset_keys=[]).status_code == 422
    assert pmm.post(f"/api/solutions/{ready}/generate", json={"asset_keys": "brief"}).status_code == 422
    assert _generate(pmm, ready, asset_keys=["x" * 101]).status_code == 422


# ------------------------------------------------------------------------------ the drafts
def test_a_draft_is_readable_with_its_claims_manifest_and_checks(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _generate(pmm, solution_id)
    _work(settings, times=3)

    listing = pmm.get(f"/api/solutions/{solution_id}/assets").json()
    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()
    fact_ids = {fact["id"] for fact in pmm.get(f"/api/solutions/{solution_id}/facts").json()}

    assert [asset["asset_key"] for asset in listing] == ["brief", "classify", "deep_dive"]
    brief = listing[0]
    assert (brief["name"], brief["audience"], brief["version_count"]) == ("Brief", "internal", 1)
    assert brief["latest"]["version"] == 1 and brief["latest"]["freshness"]["stale"] is False
    assert brief["latest"]["checks"]["grounding_ok"] is True and brief["tier_recommendation"] is None
    assert detail["asset"]["asset_key"] == "brief" and detail["older_versions"] == []
    assert detail["rendered_md"].startswith("# ")
    claims = [claim for section in detail["content"]["sections"] for claim in section["claims"]]
    assert claims and all(claim["fact_ids"] for claim in claims)
    assert {fid for claim in claims for fid in claim["fact_ids"]} <= fact_ids  # grounded in the snapshot
    assert [fid for fid, _hash in detail["manifest"]] and {
        fid for fid, _hash in detail["manifest"]
    } <= fact_ids
    assert detail["checks"]["grounding"]["ok"] is True and isinstance(detail["missing_inputs"], list)
    assert pmm.get(f"/api/solutions/{solution_id}/assets/never_drafted").status_code == 404


def test_the_tier_recommendation_is_shown_and_never_applied(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm, tier=None)
    _generate(pmm, solution_id, asset_keys=["classify"])
    _work(settings)

    [asset] = pmm.get(f"/api/solutions/{solution_id}/assets").json()

    recommendation = asset["tier_recommendation"]
    assert recommendation is not None and recommendation["confidence"] in {"high", "medium", "low"}
    assert asset["latest"]["tier_key"] is None
    assert (
        pmm.get(f"/api/solutions/{solution_id}").json()["tier_key"] is None
    )  # a person sets it (invariant 2)


def test_changed_context_is_a_hint_and_starts_nothing(
    login_as: LoginAs, settings: Settings, migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _generate(pmm, solution_id)
    _work(settings, times=3)
    jobs_before = _job_count(migrated_engine)

    assert {
        a["latest"]["freshness"]["stale"] for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()
    } == {False}
    assert (
        pmm.post(f"/api/solutions/{solution_id}/notes", json={"text": "New information."}).status_code == 201
    )
    assert pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_small"}).status_code == 200

    # Measured (S37): the note nobody cited changes nothing, the tier change makes the two drafts written for
    # the old tier stale, and the asset that recommends a tier is not written for one.
    changed = {
        a["asset_key"]: a["latest"]["freshness"]
        for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()
    }
    assert {key: (f["stale"], f["severity"]) for key, f in changed.items()} == {
        "brief": (True, "major"),
        "classify": (False, None),
        "deep_dive": (True, "major"),
    }
    assert {
        a["asset_key"]: a["latest"]["freshness"]["stale"]
        for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()
    } == {"brief": True, "classify": False, "deep_dive": True}
    assert _job_count(migrated_engine) == jobs_before  # no job appeared
    assert _work(settings, times=2).calls == []  # and the worker has nothing to draft


def test_a_tier_change_drafts_only_what_the_new_tier_adds(
    login_as: LoginAs, settings: Settings, migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm, tier="tier_small")
    assert [j["asset_key"] for j in _generate(pmm, solution_id).json()["jobs"]] == ["brief", "classify"]
    assert len(_work(settings, times=2).calls) == 2

    assert pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"}).status_code == 200
    response = _generate(pmm, solution_id)

    assert response.status_code == 202
    assert [j["asset_key"] for j in response.json()["jobs"]] == [
        "deep_dive"
    ]  # the two drafts stay as they are
    assert len(_work(settings, times=3).calls) == 1  # one model call, not three
    drafted = {
        a["asset_key"]: a["latest"]["version"] for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()
    }
    assert drafted == {"brief": 1, "classify": 1, "deep_dive": 1}

    jobs_before = _job_count(migrated_engine)
    again = _generate(pmm, solution_id)  # nothing is new now
    assert (again.status_code, again.json()) == (202, {"jobs": []})
    assert _job_count(migrated_engine) == jobs_before


def test_naming_an_asset_after_a_tier_change_drafts_it_again(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm, tier="tier_small")
    _generate(pmm, solution_id)
    _work(settings, times=2)
    assert pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"}).status_code == 200

    assert [j["asset_key"] for j in _generate(pmm, solution_id, asset_keys=["brief"]).json()["jobs"]] == [
        "brief"
    ]
    _work(settings)

    assert pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()["asset"]["version_count"] == 2


def test_regenerating_adds_a_version_and_keeps_the_old_one(login_as: LoginAs, settings: Settings) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    _generate(pmm, solution_id, asset_keys=["brief"])
    _work(settings)
    _generate(pmm, solution_id, asset_keys=["brief"], regenerate=True)
    _work(settings)

    detail = pmm.get(f"/api/solutions/{solution_id}/assets/brief").json()

    assert detail["asset"]["version_count"] == 2 and detail["asset"]["latest"]["version"] == 2
    assert [v["version"] for v in detail["older_versions"]] == [1]


def test_the_requests_are_in_the_solutions_history(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    solution_id = _solution(pmm)
    _generate(pmm, solution_id, asset_keys=["brief", "deep_dive"])
    _generate(pmm, solution_id, asset_keys=["brief", "deep_dive"])  # nothing new: nothing audited

    events = admin.get("/api/activity", params={"entity_type": "solution", "entity_id": solution_id}).json()[
        "items"
    ]
    generation = [e for e in reversed(events) if e["action"] in ("job.enqueued", "generation.requested")]

    assert [e["action"] for e in generation] == ["job.enqueued", "job.enqueued", "generation.requested"]
    assert {e["actor_display"] for e in generation} == {"Priya Marketing"}
    assert generation[2]["details"]["asset_keys"] == ["brief", "deep_dive"]


@pytest.mark.parametrize("path", ["/plan", "/jobs", "/assets"])
def test_reading_never_queues_anything(login_as: LoginAs, migrated_engine: Engine, path: str) -> None:
    pmm = login_as("pmm")
    solution_id = _solution(pmm)

    assert pmm.get(f"/api/solutions/{solution_id}{path}").status_code == 200

    assert _job_count(migrated_engine) == 0


# --------------------------------------------------- how many calls a plain Generate would make (S46e)
def test_the_plan_names_how_many_drafts_a_plain_generate_would_queue(
    login_as: LoginAs, settings: Settings
) -> None:
    """A screen asks before a real call and names the number, so the number is the API's, and it is the number
    the request then queues."""
    pmm = login_as("pmm")
    solution_id = _solution(pmm)
    plan_path = f"/api/solutions/{solution_id}/plan"
    plannable = [i for i in pmm.get(plan_path).json()["items"] if i["status"] == "plannable"]

    to_draft = pmm.get(plan_path).json()["to_draft"]

    assert to_draft == len(plannable) > 1
    queued = _generate(pmm, solution_id).json()["jobs"]
    assert len(queued) == to_draft
    _work(settings, times=len(queued))
    assert pmm.get(plan_path).json()["to_draft"] == 0  # every planned asset has a draft now
    assert _generate(pmm, solution_id).json()["jobs"] == []  # and a plain request queues nothing


def test_the_plan_counts_only_what_has_no_draft_and_nothing_without_a_tier(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    assert pmm.get(f"/api/solutions/{_solution(pmm, tier=None)}/plan").json()["to_draft"] == 0
