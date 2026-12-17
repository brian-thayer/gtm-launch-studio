"""``GET /api/launches`` (readiness), ``GET /api/launches/{id}/board``, ``POST /api/launches/{id}/generate``
and ``GET /api/launches/{id}/activity`` (S32c, ADR-0010): who may call them, a launch of 11 imported
solutions, the dry run and the cap, and the worker drafting what was queued. The app runs on ``catalog_min``
with approver roles the dev users hold (``pmm`` approves gate one, ``enablement`` gate two) and
``MockLLM`` (invariant 8)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.api.app import create_app
from gtm_studio.db.models.job import Job
from gtm_studio.domain.identity import Actor
from gtm_studio.services.identity import SeedSummary
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

CSRF = {"X-Requested-With": "gtm-studio"}
MISSING_ID = "99999999-9999-4999-8999-999999999999"
LoginAs = Callable[..., TestClient]
HEADERS = (
    "Solution status,Solution name,Product launch name,Solution ID,Solution reference #,"
    "Solution description,Roll-up product launch name,Solution comments"
)


@pytest.fixture
def settings(settings: Settings, dev_role_catalog_dir: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": dev_role_catalog_dir})


def _export(count: int, launch: str, first: int) -> bytes:
    """``count`` rows for ``launch`` with Aha! IDs ``first`` onward (a second launch needs IDs of its own: an
    ID the importer has seen belongs to its solution and is never matched by name)."""
    rows = []
    for n in range(first, first + count):
        rows.append(
            f"Planned,Solution {n:02d},{launch},71000000000{n:08d},SOL-{n},"
            f"Lets agents pause a recording {n}.,{launch},"
        )
    return "\n".join([HEADERS, *rows, ""]).encode()


def _import_launch(client: TestClient, count: int = 11, launch: str = "R1.2027", first: int = 0) -> str:
    """Import ``count`` rows into a new launch the importer owns; returns the launch's ID."""
    uploaded = client.post(
        "/api/aha/launch-preview", files={"file": ("export.csv", _export(count, launch, first), "text/csv")}
    )
    assert uploaded.status_code == 200, uploaded.text
    body = {
        "blob_key": uploaded.json()["blob_key"],
        "sheet": "CSV",
        "groups": [{"aha_value": launch, "target": {"create": {"name": launch}}}],
        "rows": [{"index": i} for i in range(count)],
    }
    done = client.post("/api/aha/launch-import", json=body)
    assert done.status_code == 200, done.text
    assert len(done.json()["solutions_created"]) == count
    launch_id: str = done.json()["launches_created"][0]["launch_id"]
    return launch_id


def _solution_ids(client: TestClient, launch_id: str) -> list[str]:
    board = client.get(f"/api/launches/{launch_id}/board").json()
    return [row["solution_id"] for row in board["rows"]]


def _set_tiers(client: TestClient, solution_ids: list[str]) -> None:
    """Big, small, then none, round and round: 4 big, 4 small and 3 with no tier for 11 solutions."""
    for index, solution_id in enumerate(solution_ids):
        tier = ["tier_big", "tier_small", None][index % 3]
        if tier:
            assert (
                client.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": tier}).status_code == 200
            )


def _generate(client: TestClient, launch_id: str, **body: Any) -> Any:
    return client.post(f"/api/launches/{launch_id}/generate", json=body)


def _work(settings: Settings, times: int, llm: MockLLM | None = None) -> None:
    llm = llm or MockLLM()
    for _ in range(times):
        run_worker(settings, llm_client=llm, once=True)


def _job_count(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Job)) or 0


def _counts(summary: dict[str, Any]) -> dict[str, int]:
    return {c["status"]: c["count"] for c in summary["counts_by_status"]}


# ------------------------------------------------------------------ who may call them
def test_every_endpoint_needs_a_session(client: TestClient) -> None:
    calls = [
        ("GET", f"/api/launches/{MISSING_ID}/board", None),
        ("POST", f"/api/launches/{MISSING_ID}/generate", {"dry_run": True}),
        ("GET", f"/api/launches/{MISSING_ID}/activity", None),
    ]

    statuses = [client.request(m, path, json=body, headers=CSRF).status_code for m, path, body in calls]

    assert statuses == [401] * len(calls)


def test_generate_without_the_csrf_header_is_refused(login_as: LoginAs) -> None:
    assert _generate(login_as("pmm", csrf=False), MISSING_ID, dry_run=True).status_code == 403


def test_an_unknown_launch_is_a_404_for_all_three(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    assert pmm.get(f"/api/launches/{MISSING_ID}/board").status_code == 404
    assert _generate(pmm, MISSING_ID, dry_run=True).status_code == 404
    assert pmm.get(f"/api/launches/{MISSING_ID}/activity").status_code == 404


def test_someone_off_the_team_reads_the_board_and_activity_and_drafts_with_the_permission(
    login_as: LoginAs, migrated_engine: Engine
) -> None:
    pmm, peyton = login_as("pmm"), login_as("enablement")  # Peyton is not on the launch's team
    launch_id = _import_launch(pmm, 3)

    board = peyton.get(f"/api/launches/{launch_id}/board")
    activity = peyton.get(f"/api/launches/{launch_id}/activity")
    dry = _generate(peyton, launch_id, dry_run=True)
    real = _generate(peyton, launch_id)

    assert [board.status_code, activity.status_code, dry.status_code, real.status_code] == [
        200,
        200,
        200,
        202,
    ]
    assert real.json()["total"] == dry.json()["total"]
    assert _job_count(migrated_engine) == real.json()["total"]
    assert [launch["id"] for launch in peyton.get("/api/launches").json()] == [launch_id]


def test_an_unknown_launch_is_404_for_the_board_generate_and_activity(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    assert pmm.get(f"/api/launches/{MISSING_ID}/board").status_code == 404
    assert pmm.get(f"/api/launches/{MISSING_ID}/activity").status_code == 404
    assert _generate(pmm, MISSING_ID, dry_run=True).status_code == 404


def test_a_viewer_who_is_a_member_reads_but_cannot_generate(
    login_as: LoginAs, migrated_engine: Engine
) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    launch_id = _import_launch(pmm, 2)
    viewer_id = viewer.get("/api/auth/me").json()["id"]
    assert pmm.post(f"/api/launches/{launch_id}/members", json={"user_id": viewer_id}).status_code == 201

    assert viewer.get(f"/api/launches/{launch_id}/board").status_code == 200
    assert viewer.get(f"/api/launches/{launch_id}/activity").status_code == 200
    assert _generate(viewer, launch_id, dry_run=True).status_code == 403
    assert _generate(viewer, launch_id).status_code == 403
    assert _job_count(migrated_engine) == 0


def test_an_admin_reads_a_launch_they_are_not_in(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    launch_id = _import_launch(pmm, 2)

    assert len(admin.get(f"/api/launches/{launch_id}/board").json()["rows"]) == 2
    assert admin.get(f"/api/launches/{launch_id}/activity").status_code == 200


# ------------------------------------------------------------------ a launch of eleven imported solutions
def test_the_board_of_eleven_imported_solutions_at_mixed_tiers(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm)
    ids = _solution_ids(pmm, launch_id)
    _set_tiers(pmm, ids)

    board = pmm.get(f"/api/launches/{launch_id}/board").json()

    assert [c["asset_key"] for c in board["columns"]] == ["brief", "classify", "deep_dive"]
    assert board["columns"][0] == {
        "asset_key": "brief",
        "name": "Brief",
        "audience": "internal",
        "gate": "gate_one",
        "foundation": True,
        "approver_roles": [{"key": "pmm", "label": "Product marketing"}],
        "primary_format": "md",
        "primary_format_label": "Markdown (.md)",
    }
    # S46b: each column says who approves it (an asset's own override, else its gate's roles) and the file it
    # is meant to be, so the board can answer "which of these are mine to review?" with no other call.
    roles = {c["asset_key"]: [r["key"] for r in c["approver_roles"]] for c in board["columns"]}
    assert roles == {"brief": ["pmm"], "classify": ["pmm", "enablement"], "deep_dive": ["enablement"]}
    assert [r["name"] for r in board["rows"]] == [f"Solution {n:02d}" for n in range(11)]
    first = board["rows"][0]
    assert (first["aha_solution_id"], first["aha_reference"]) == ("7100000000000000000", "SOL-0")
    assert first["changed_in_last_import"] is True and first["last_import_at"] is not None
    assert first["tier_key"] == "tier_big" and first["tier_label"] == "Big"
    assert len(board["cells"]) == 4 * 3 + 4 * 2 + 3 * 1
    assert {(c["status"], c["label"]) for c in board["cells"]} == {("to_draft", "To draft")}
    assert _counts(board["summary"]) == {
        "not_available": 0,
        "to_draft": 23,
        "drafting": 0,
        "draft_failed": 0,
        "ready_for_review": 0,
        "changes_requested": 0,
        "approved": 0,
        "needs_update": 0,
        "approved_needs_update": 0,
    }
    assert board["summary"]["plannable"] == 23 and board["summary"]["percent_done"] == 0
    cell = board["cells"][0]
    assert set(cell) == {
        "solution_id",
        "asset_key",
        "status",
        "label",
        "version",
        "version_id",
        "job_status",
        "drafted_by",
        "drafted_at",
        "reviewed_by",
        "reviewed_at",
        "can_review",
        "severity",
        "deferred",
        "stale_since",
        "last_change_by",
    }
    assert cell["severity"] is None and cell["deferred"] is False  # nothing drafted, nothing stale
    assert cell["drafted_by"] is None and cell["version"] is None
    assert cell["reviewed_by"] is None and cell["can_review"] is False  # nothing drafted, nothing to review
    # a column a solution's plan lacks has no cell: the last solution has no tier, so one cell
    last = board["rows"][10]["solution_id"]
    assert [c["asset_key"] for c in board["cells"] if c["solution_id"] == last] == ["brief", "classify"]


def test_the_board_carries_the_summary_by_tier_and_by_role(login_as: LoginAs) -> None:
    """S46d: the launch summary's counts by tier and by approver role: the screen counts nothing."""
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm)
    _set_tiers(pmm, _solution_ids(pmm, launch_id))

    board = pmm.get(f"/api/launches/{launch_id}/board").json()

    assert [(t["tier_key"], t["tier_label"], t["solutions"]) for t in board["by_tier"]] == [
        ("tier_big", "Big", 4),
        ("tier_small", "Small", 4),
        (None, "No tier set", 3),
    ]
    assert set(board["by_tier"][0]) == {"tier_key", "tier_label", "solutions", "readiness"}
    assert [t["readiness"]["plannable"] for t in board["by_tier"]] == [12, 8, 3]
    assert set(board["by_tier"][0]["readiness"]) == set(board["summary"])
    assert [(r["role"]["key"], r["role"]["label"]) for r in board["by_role"]] == [
        ("pmm", "Product marketing"),
        ("enablement", "Enablement"),
    ]
    assert [r["readiness"]["plannable"] for r in board["by_role"]] == [19, 15]  # a shared asset counts twice
    assert _counts(board["by_role"][0]["readiness"])["to_draft"] == 19
    assert [s["status"] for s in board["by_role"][0]["readiness"]["counts_by_status"]] == [
        s["status"] for s in board["summary"]["counts_by_status"]
    ]


def test_coverage_names_the_roles_and_whether_the_launch_has_one(
    login_as: LoginAs, add_person: Callable[..., Actor]
) -> None:
    pmm, peyton = login_as("pmm"), login_as("enablement")
    casey = add_person("Casey Colleague", "pmm")  # a second PMM: on the team, but gate two isn't hers
    launch_id = _import_launch(pmm, 2)
    _set_tiers(pmm, _solution_ids(pmm, launch_id))
    assert pmm.post(f"/api/launches/{launch_id}/members", json={"user_id": casey.id}).status_code == 201

    coverage = {c["asset_key"]: c for c in pmm.get(f"/api/launches/{launch_id}/board").json()["coverage"]}

    assert coverage["brief"] == {
        "asset_key": "brief",
        "approver_roles": [{"key": "pmm", "label": "Product marketing"}],
        "covered": True,
    }
    assert coverage["deep_dive"]["covered"] is False
    assert coverage["deep_dive"]["approver_roles"] == [{"key": "enablement", "label": "Enablement"}]
    peyton_id = peyton.get("/api/auth/me").json()["id"]
    assert pmm.post(f"/api/launches/{launch_id}/members", json={"user_id": peyton_id}).status_code == 201
    after = {
        c["asset_key"]: c["covered"] for c in pmm.get(f"/api/launches/{launch_id}/board").json()["coverage"]
    }
    assert after == {"brief": True, "classify": True, "deep_dive": True}


def test_the_launch_list_carries_each_launchs_readiness(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    big = _import_launch(pmm, 2, "R1.2027")
    _import_launch(pmm, 1, "R2.2027", 100)
    _set_tiers(pmm, _solution_ids(pmm, big))  # solution 0 is big (3 assets), solution 1 is small (2)

    listed = {launch["name"]: launch for launch in pmm.get("/api/launches").json()}

    assert listed["R1.2027"]["readiness"]["plannable"] == 5
    assert _counts(listed["R1.2027"]["readiness"])["to_draft"] == 5
    assert listed["R2.2027"]["readiness"]["plannable"] == 1  # no tier: only the recommendation
    assert listed["R1.2027"]["readiness"]["counts_by_status"][1] == {
        "status": "to_draft",
        "label": "To draft",
        "count": 5,
    }
    assert {"id", "name", "target_date", "archived_at"} <= set(listed["R1.2027"])  # still a launch


def test_with_no_catalog_the_list_has_empty_readiness_and_the_board_and_generate_are_404(
    no_catalog_settings: Settings, migrated_engine: Engine, seeded: SeedSummary
) -> None:
    with TestClient(create_app(no_catalog_settings)) as http:
        users = http.get("/api/auth/options").json()["dev_users"]
        pmm = next(u for u in users if "pmm" in u["roles"])
        assert http.post("/api/auth/dev/login", json={"user_id": pmm["id"]}, headers=CSRF).status_code == 200
        http.headers.update(CSRF)
        launch_id = http.post("/api/launches", json={"name": "R1.2027"}).json()["launch"]["id"]

        listed = http.get("/api/launches").json()
        board = http.get(f"/api/launches/{launch_id}/board")
        generate = _generate(http, launch_id, dry_run=True)

    assert [launch["id"] for launch in listed] == [launch_id]
    assert listed[0]["readiness"]["plannable"] == 0 and set(_counts(listed[0]["readiness"]).values()) == {0}
    assert (board.status_code, board.json()) == (404, {"detail": "no catalog loaded"})
    assert generate.status_code == 404


# ------------------------------------------------------------------ generate: dry run, cap, worker
def test_a_dry_run_is_a_200_with_the_count_and_queues_nothing(
    login_as: LoginAs, migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm)
    _set_tiers(pmm, _solution_ids(pmm, launch_id))

    response = _generate(pmm, launch_id, dry_run=True)

    assert response.status_code == 200
    body = response.json()
    assert (body["total"], body["capped"], body["skipped"]) == (23, False, [])
    assert len(body["jobs"]) == 23 and all(job["job_id"] is None for job in body["jobs"])
    assert sorted(body["counts_by_solution"].values()) == [1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3]
    assert _job_count(migrated_engine) == 0
    assert pmm.get(f"/api/launches/{launch_id}/board").json()["summary"]["plannable"] == 23


def test_a_real_request_is_a_202_the_worker_drafts_it_and_the_board_follows(
    login_as: LoginAs, settings: Settings, migrated_engine: Engine
) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm, 3)
    ids = _solution_ids(pmm, launch_id)
    _set_tiers(pmm, ids)  # big (3 assets), small (2), none (1)
    dry_total = _generate(pmm, launch_id, dry_run=True).json()["total"]

    response = _generate(pmm, launch_id)

    assert response.status_code == 202
    body = response.json()
    assert body["total"] == dry_total == 6 and body["capped"] is False
    assert all(job["job_id"] for job in body["jobs"]) and _job_count(migrated_engine) == 6
    queued = pmm.get(f"/api/launches/{launch_id}/board").json()
    assert _counts(queued["summary"])["drafting"] == 6 and {c["job_status"] for c in queued["cells"]} == {
        "queued"
    }

    _work(settings, 6)

    board = pmm.get(f"/api/launches/{launch_id}/board").json()
    assert _counts(board["summary"])["ready_for_review"] == 6
    drafted = board["cells"][0]
    assert drafted["status"] == "ready_for_review" and drafted["version"] == 1
    assert drafted["drafted_by"]["display_name"] == "Priya Marketing" and drafted["drafted_at"]
    assert drafted["job_status"] == "succeeded"
    # nothing is missing now, so asking again queues nothing
    again = _generate(pmm, launch_id)
    assert (again.status_code, again.json()["total"], again.json()["jobs"]) == (202, 0, [])
    listed = {launch["id"]: launch for launch in pmm.get("/api/launches").json()}
    assert _counts(listed[launch_id]["readiness"])["ready_for_review"] == 6


def test_a_request_over_the_cap_is_a_422_that_names_the_cap_and_the_total(
    login_as: LoginAs, migrated_engine: Engine, settings: Settings, app: Any
) -> None:
    app.state.settings = settings.model_copy(update={"launch_generate_max_jobs": 5})
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm)
    ids = _solution_ids(pmm, launch_id)
    _set_tiers(pmm, ids)

    over = _generate(pmm, launch_id)
    dry = _generate(pmm, launch_id, dry_run=True)

    assert over.status_code == 422
    body = over.json()
    assert body["cap"] == 5 and body["total"] == 23 and "5" in body["detail"] and "23" in body["detail"]
    assert dry.status_code == 200 and (dry.json()["total"], dry.json()["capped"]) == (23, True)
    assert _job_count(migrated_engine) == 0  # neither queued anything
    narrowed = _generate(pmm, launch_id, solution_ids=ids[:2])  # a big one (3) and a small one (2): the cap
    assert narrowed.status_code == 202 and narrowed.json()["total"] == 5
    assert _job_count(migrated_engine) == 5


def test_the_answer_names_the_cap_and_advises_a_review_above_the_threshold(
    login_as: LoginAs, migrated_engine: Engine, settings: Settings, app: Any
) -> None:
    app.state.settings = settings.model_copy(
        update={"launch_generate_max_jobs": 10, "launch_generate_review_above": 20}
    )
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm)
    ids = _solution_ids(pmm, launch_id)
    _set_tiers(pmm, ids)

    dry = _generate(pmm, launch_id, dry_run=True)
    narrowed = _generate(pmm, launch_id, solution_ids=ids[:2])  # 5 assets, under the cap of 10

    assert dry.status_code == 200
    assert (dry.json()["cap"], dry.json()["launch_missing"], dry.json()["review_first"]) == (10, 23, True)
    # advice only: the request is still queued, and the figure is the launch's, not the selection's
    assert narrowed.status_code == 202 and narrowed.json()["total"] == 5
    assert (narrowed.json()["launch_missing"], narrowed.json()["review_first"]) == (23, True)
    assert _job_count(migrated_engine) == 5
    later = _generate(pmm, launch_id, dry_run=True).json()
    assert (later["launch_missing"], later["review_first"]) == (18, False)  # 18 is under 20: no advice


def test_a_small_launch_gets_no_advice_at_the_default_threshold(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm, 3)
    _set_tiers(pmm, _solution_ids(pmm, launch_id))

    dry = _generate(pmm, launch_id, dry_run=True).json()

    assert (dry["cap"], dry["launch_missing"], dry["review_first"]) == (25, 6, False)


def test_naming_solutions_and_assets_narrows_the_request(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm)
    ids = _solution_ids(pmm, launch_id)
    _set_tiers(pmm, ids)

    only = _generate(pmm, launch_id, dry_run=True, solution_ids=ids[:2], asset_keys=["brief"])

    assert only.json()["total"] == 2
    assert {(j["solution_id"], j["asset_key"]) for j in only.json()["jobs"]} == {
        (i, "brief") for i in ids[:2]
    }


@pytest.mark.parametrize(
    "body",
    [
        {"solution_ids": [MISSING_ID]},
        {"asset_keys": ["no_such_asset"]},
        {"solution_ids": []},
        {"asset_keys": []},
        {"scope": "everything"},
        {"dry_run": "sometimes"},
    ],
)
def test_a_request_naming_something_outside_the_launch_or_malformed_is_422(
    login_as: LoginAs, migrated_engine: Engine, body: dict[str, Any]
) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm, 2)

    assert _generate(pmm, launch_id, **body).status_code == 422
    assert _job_count(migrated_engine) == 0


def test_a_solution_with_no_context_is_listed_as_skipped(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm, 1)
    empty = pmm.post(f"/api/launches/{launch_id}/solutions", json={"name": "Without context"}).json()["id"]
    assert pmm.put(f"/api/solutions/{empty}/tier", json={"tier_key": "tier_small"}).status_code == 200

    body = _generate(pmm, launch_id, dry_run=True).json()

    assert [(s["solution_id"], s["reason"].split(":")[0]) for s in body["skipped"]] == [
        (empty, "no context yet")
    ]
    assert empty not in body["counts_by_solution"] and body["total"] == 1


def test_the_launch_wide_request_audits_one_launch_event_and_the_per_job_events(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    launch_id = _import_launch(pmm, 3)
    _set_tiers(pmm, _solution_ids(pmm, launch_id))
    _generate(pmm, launch_id, dry_run=True)  # a dry run writes none

    _generate(pmm, launch_id)

    events = admin.get("/api/activity", params={"limit": 200}).json()["items"]
    launch_events = [e for e in events if e["action"] == "generation.requested_for_launch"]
    assert len(launch_events) == 1
    event = launch_events[0]
    assert (event["entity_type"], event["entity_id"], event["actor_display"]) == (
        "launch",
        launch_id,
        "Priya Marketing",
    )
    assert event["details"]["jobs"] == 6 and event["details"]["solutions"] == 3
    assert sum(e["action"] == "job.enqueued" for e in events) == 6
    assert sum(e["action"] == "generation.requested" for e in events) == 3


# ------------------------------------------------------------------ the launch's activity
def test_the_launch_activity_has_the_launch_and_its_solutions_newest_first(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id = _import_launch(pmm, 2)
    _set_tiers(pmm, _solution_ids(pmm, launch_id))
    _generate(pmm, launch_id)
    stranger = login_as("enablement")
    other = _import_launch(stranger, 1, "R2.2027", 100)

    page = pmm.get(f"/api/launches/{launch_id}/activity").json()

    actions = [e["action"] for e in page["items"]]
    assert actions[0] == "generation.requested_for_launch" and "launch.created" in actions
    assert {"solution.created", "job.enqueued", "import.aha_row_imported"} <= set(actions)
    assert all(e["entity_id"] != other for e in page["items"])
    times = [e["occurred_at"] for e in page["items"]]
    assert times == sorted(times, reverse=True)
    assert set(page) == {"items", "next_cursor"}


def test_the_launch_activity_pages_and_hides_addresses_from_a_member(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    launch_id = _import_launch(pmm, 3)

    first = pmm.get(f"/api/launches/{launch_id}/activity", params={"limit": 4}).json()
    second = pmm.get(
        f"/api/launches/{launch_id}/activity", params={"limit": 4, "cursor": first["next_cursor"]}
    ).json()
    admin_page = admin.get(f"/api/launches/{launch_id}/activity", params={"limit": 4}).json()

    assert len(first["items"]) == 4 and first["next_cursor"]
    assert not {e["id"] for e in first["items"]} & {e["id"] for e in second["items"]}
    assert all(e["ip"] is None and e["user_agent"] is None for e in first["items"] + second["items"])
    assert any(e["ip"] for e in admin_page["items"])  # the admin holds audit:read
    assert pmm.get(f"/api/launches/{launch_id}/activity", params={"limit": 0}).status_code == 422
    assert pmm.get(f"/api/launches/{launch_id}/activity", params={"cursor": "garbage"}).status_code == 422
