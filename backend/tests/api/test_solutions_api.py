"""``/api/solutions``: who may call what, the shapes, and the audit event behind every change. The app runs on
``catalog_min`` (tiers ``tier_big`` and ``tier_small``)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from gtm_studio.api.app import create_app
from gtm_studio.domain.solution import NOTE_MAX_CHARS
from gtm_studio.services.identity import SeedSummary
from gtm_studio.settings import Settings

CSRF = {"X-Requested-With": "gtm-studio"}
MISSING_ID = "99999999-9999-4999-8999-999999999999"

LoginAs = Callable[..., TestClient]
StderrLogs = Callable[[], list[dict[str, Any]]]


def _create(client: TestClient, name: str = "Alpha", **extra: Any) -> dict[str, Any]:
    response = client.post("/api/solutions", json={"name": name, **extra})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _note(client: TestClient, solution_id: str, text: str = "A note.", **extra: Any) -> dict[str, Any]:
    response = client.post(f"/api/solutions/{solution_id}/notes", json={"text": text, **extra})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _history(admin: TestClient, solution_id: str) -> list[dict[str, Any]]:
    """The solution's audit events, oldest first."""
    response = admin.get("/api/activity", params={"entity_type": "solution", "entity_id": solution_id})
    assert response.status_code == 200, response.text
    return list(reversed(response.json()["items"]))


# ------------------------------------------------------------------ who may call what
def test_every_endpoint_needs_a_session(client: TestClient) -> None:
    calls = [
        ("POST", "/api/solutions", {"name": "x"}),
        ("GET", "/api/solutions", None),
        ("GET", f"/api/solutions/{MISSING_ID}", None),
        ("POST", f"/api/solutions/{MISSING_ID}/notes", {"text": "x"}),
        ("GET", f"/api/solutions/{MISSING_ID}/facts", None),
        ("DELETE", f"/api/solutions/{MISSING_ID}/sources/{MISSING_ID}", None),
        ("PUT", f"/api/solutions/{MISSING_ID}/tier", {"tier_key": "tier_big"}),
        ("PUT", f"/api/solutions/{MISSING_ID}/optional-assets/extra_note", {"opted_in": True}),
    ]
    statuses = [
        client.request(method, path, json=body, headers=CSRF).status_code for method, path, body in calls
    ]
    assert statuses == [401] * len(calls)


def test_a_viewer_reads_but_cannot_write(login_as: LoginAs) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    solution = _create(pmm)
    note = _note(pmm, solution["id"])

    assert viewer.get("/api/solutions").status_code == 200
    assert viewer.get(f"/api/solutions/{solution['id']}").status_code == 200
    assert viewer.get(f"/api/solutions/{solution['id']}/facts").json()[0]["id"] == note["id"]

    writes = [
        ("POST", "/api/solutions", {"name": "x"}),
        ("POST", f"/api/solutions/{solution['id']}/notes", {"text": "x"}),
        ("DELETE", f"/api/solutions/{solution['id']}/sources/{note['source']['id']}", None),
        ("PUT", f"/api/solutions/{solution['id']}/tier", {"tier_key": "tier_big"}),
        ("PUT", f"/api/solutions/{solution['id']}/optional-assets/extra_note", {"opted_in": True}),
    ]
    assert [viewer.request(m, p, json=b).status_code for m, p, b in writes] == [403] * len(writes)
    # Nothing changed.
    assert pmm.get(f"/api/solutions/{solution['id']}").json()["tier_key"] is None
    assert [f["id"] for f in pmm.get(f"/api/solutions/{solution['id']}/facts").json()] == [note["id"]]
    assert len(pmm.get("/api/solutions").json()) == 1


def test_a_write_without_the_csrf_header_is_refused(login_as: LoginAs) -> None:
    pmm = login_as("pmm", csrf=False)
    assert pmm.post("/api/solutions", json={"name": "x"}).status_code == 403
    assert pmm.get("/api/solutions").json() == []


# ------------------------------------------------------------------ solutions
def test_creating_a_solution(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    me = pmm.get("/api/auth/me").json()["id"]
    body = _create(pmm, "  Alpha  ", description="What it is.")

    assert body["name"] == "Alpha"
    assert (body["description"], body["tier_key"], body["tier_set_at"]) == ("What it is.", None, None)
    assert (body["created_by_user_id"], body["tier_set_by_user_id"]) == (me, None)
    assert body["created_at"] == body["updated_at"]
    assert pmm.get(f"/api/solutions/{body['id']}").json() == body


def test_solutions_are_listed_newest_first_and_an_unknown_one_is_404(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    first, second = _create(pmm, "First"), _create(pmm, "Second")
    assert [s["id"] for s in pmm.get("/api/solutions").json()] == [second["id"], first["id"]]
    for path in ("", "/facts"):
        assert pmm.get(f"/api/solutions/{MISSING_ID}{path}").status_code == 404


@pytest.mark.parametrize(
    "body",
    [{}, {"name": ""}, {"name": "x" * 201}, {"name": "ok", "description": "d" * 5001}, {"name": "   "}],
)
def test_a_bad_solution_is_422(login_as: LoginAs, body: dict[str, Any]) -> None:
    pmm = login_as("pmm")
    assert pmm.post("/api/solutions", json=body).status_code == 422
    assert pmm.get("/api/solutions").json() == []


# ------------------------------------------------------------------ notes and facts
def test_a_note_becomes_one_fact_with_its_source(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution = _create(pmm)
    first = _note(pmm, solution["id"], "The launch is in May.", title="Timing")
    second = _note(pmm, solution["id"], "Pricing is unchanged.")

    assert first == {
        "id": "F:note.1",
        "keypath": "note.1",
        "label": "Timing",
        "value": "The launch is in May.",
        "source": {"id": first["source"]["id"], "kind": "note", "label": "Timing", "seq": 1},
        "version": 1,
        "context_key": None,
    }
    assert (second["id"], second["label"], second["source"]["seq"]) == ("F:note.2", "Note", 2)
    assert pmm.get(f"/api/solutions/{solution['id']}/facts").json() == [first, second]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"text": ""},
        {"text": "   \n"},
        {"text": "x" * (NOTE_MAX_CHARS + 1)},
        {"text": "ok", "title": "t" * 201},
    ],
)
def test_a_bad_note_is_422_and_stores_nothing(login_as: LoginAs, body: dict[str, Any]) -> None:
    pmm = login_as("pmm")
    solution = _create(pmm)
    assert pmm.post(f"/api/solutions/{solution['id']}/notes", json=body).status_code == 422
    assert pmm.get(f"/api/solutions/{solution['id']}/facts").json() == []


def test_a_note_for_an_unknown_solution_is_404(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    assert pmm.post(f"/api/solutions/{MISSING_ID}/notes", json={"text": "x"}).status_code == 404


# ------------------------------------------------------------------ removing a source
def test_removing_a_source_hides_its_facts_and_is_idempotent(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution = _create(pmm)
    keep, drop = _note(pmm, solution["id"], "keep"), _note(pmm, solution["id"], "drop")
    path = f"/api/solutions/{solution['id']}/sources/{drop['source']['id']}"

    assert pmm.delete(path).status_code == 204
    assert pmm.delete(path).status_code == 204  # already removed: nothing more happens
    assert [f["id"] for f in pmm.get(f"/api/solutions/{solution['id']}/facts").json()] == [keep["id"]]
    # Its number is not handed out again.
    assert _note(pmm, solution["id"], "next")["id"] == "F:note.3"


def test_removing_a_source_that_is_not_there_is_404(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution, other = _create(pmm, "A"), _create(pmm, "B")
    foreign = _note(pmm, other["id"])
    for solution_id, source_id in [
        (solution["id"], MISSING_ID),
        (solution["id"], foreign["source"]["id"]),
        (MISSING_ID, foreign["source"]["id"]),
    ]:
        assert pmm.delete(f"/api/solutions/{solution_id}/sources/{source_id}").status_code == 404
    assert [f["id"] for f in pmm.get(f"/api/solutions/{other['id']}/facts").json()] == [foreign["id"]]


# ------------------------------------------------------------------ the tier
def test_setting_the_tier(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    me = pmm.get("/api/auth/me").json()["id"]
    solution = _create(pmm)

    response = pmm.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": "tier_big"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["tier_key"], body["tier_set_by_user_id"]) == ("tier_big", me)
    assert body["tier_set_at"] is not None
    assert pmm.get(f"/api/solutions/{solution['id']}").json() == body


@pytest.mark.parametrize("tier_key", ["tier_huge", "gate_one", "Tier_Big"])
def test_a_tier_the_catalog_does_not_have_is_422(login_as: LoginAs, tier_key: str) -> None:
    pmm = login_as("pmm")
    solution = _create(pmm)
    response = pmm.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": tier_key})
    assert (response.status_code, response.json()) == (422, {"detail": "unknown tier"})
    assert pmm.get(f"/api/solutions/{solution['id']}").json()["tier_key"] is None


def test_a_tier_for_an_unknown_solution_is_404(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    assert pmm.put(f"/api/solutions/{MISSING_ID}/tier", json={"tier_key": "tier_big"}).status_code == 404


def test_the_tier_cannot_be_set_with_no_catalog_loaded(
    no_catalog_settings: Settings, migrated_engine: Engine, seeded: SeedSummary
) -> None:
    with TestClient(create_app(no_catalog_settings)) as http:
        users = http.get("/api/auth/options").json()["dev_users"]
        pmm = next(u for u in users if "pmm" in u["roles"])
        assert http.post("/api/auth/dev/login", json={"user_id": pmm["id"]}, headers=CSRF).status_code == 200
        http.headers.update(CSRF)

        solution = _create(http)  # a solution needs no catalog
        response = http.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": "tier_big"})
        assert (response.status_code, response.json()) == (404, {"detail": "no catalog loaded"})


# ------------------------------------------------------------------ optional assets (S32b)
def _opt(client: TestClient, solution_id: str, asset_key: str, opted_in: bool) -> Any:
    return client.put(
        f"/api/solutions/{solution_id}/optional-assets/{asset_key}", json={"opted_in": opted_in}
    )


def test_opting_into_an_optional_asset_changes_the_plan_and_is_audited(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    me = pmm.get("/api/auth/me").json()
    solution = _create(pmm)
    pmm.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": "tier_big"})
    _note(pmm, solution["id"])

    on = _opt(pmm, solution["id"], "extra_note", True)
    assert (on.status_code, on.json()) == (200, {"asset_key": "extra_note", "opted_in": True})
    items = pmm.get(f"/api/solutions/{solution['id']}/plan").json()["items"]
    assert [(i["asset_key"], i["origin"]) for i in items][-1] == ("extra_note", "opt_in")
    assert items[-1]["reason"] == "Planned because: included for this solution"
    assert _opt(pmm, solution["id"], "extra_note", True).status_code == 200  # the same choice again

    off = _opt(pmm, solution["id"], "extra_note", False)
    assert off.json() == {"asset_key": "extra_note", "opted_in": False}
    assert "extra_note" not in {
        i["asset_key"] for i in pmm.get(f"/api/solutions/{solution['id']}/plan").json()["items"]
    }

    events = [e for e in _history(admin, solution["id"]) if e["action"] == "solution.optional_asset_set"]
    assert [(e["actor_user_id"], e["details"]["opted_in"]) for e in events] == [
        (me["id"], True),
        (me["id"], False),
    ]
    assert {e["details"]["asset_key"] for e in events} == {"extra_note"}


def test_choosing_an_optional_asset_that_is_not_optional_is_422_and_with_no_tier_409(
    login_as: LoginAs,
) -> None:
    pmm = login_as("pmm")
    solution = _create(pmm)

    no_tier = _opt(pmm, solution["id"], "extra_note", True)
    assert no_tier.status_code == 409
    assert no_tier.json()["detail"].startswith("set the solution's tier first")
    pmm.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": "tier_big"})
    for asset_key in ("brief", "setup_guide", "no_such_asset"):
        refused = _opt(pmm, solution["id"], asset_key, True)
        assert (refused.status_code, refused.json()) == (
            422,
            {"detail": "that asset is not optional for this solution's tier"},
        )


def test_choosing_for_an_unknown_solution_is_404(login_as: LoginAs) -> None:
    assert _opt(login_as("pmm"), MISSING_ID, "extra_note", True).status_code == 404


def test_a_malformed_choice_is_422(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    solution = _create(pmm)
    path = f"/api/solutions/{solution['id']}/optional-assets/extra_note"

    assert pmm.put(path, json={}).status_code == 422
    assert pmm.put(path, json={"opted_in": "maybe"}).status_code == 422


# ------------------------------------------------------------------ audit
def test_every_change_writes_its_event_with_the_real_actor(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    me = pmm.get("/api/auth/me").json()
    solution = _create(pmm, "Alpha")
    note = _note(pmm, solution["id"], "A note.")
    pmm.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": "tier_big"})
    pmm.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": "tier_small"})
    pmm.delete(f"/api/solutions/{solution['id']}/sources/{note['source']['id']}")

    events = _history(admin, solution["id"])
    assert [e["action"] for e in events] == [
        "solution.created",
        "context.note_added",
        "solution.tier_set",
        "solution.tier_set",
        "context.source_removed",
    ]
    assert {(e["actor_user_id"], e["actor_display"]) for e in events} == {(me["id"], me["display_name"])}
    assert {(e["entity_type"], e["entity_id"]) for e in events} == {("solution", solution["id"])}
    assert [e["details"] for e in events if e["action"] == "solution.tier_set"] == [
        {"old_tier_key": None, "new_tier_key": "tier_big"},
        {"old_tier_key": "tier_big", "new_tier_key": "tier_small"},
    ]
    assert all(e["request_id"] for e in events)


def test_a_refused_change_writes_no_event(login_as: LoginAs) -> None:
    pmm, viewer, admin = login_as("pmm"), login_as("viewer"), login_as("admin")
    solution = _create(pmm)
    viewer.post(f"/api/solutions/{solution['id']}/notes", json={"text": "x"})  # 403
    pmm.post(f"/api/solutions/{solution['id']}/notes", json={"text": ""})  # 422
    pmm.put(f"/api/solutions/{solution['id']}/tier", json={"tier_key": "tier_huge"})  # 422
    pmm.delete(f"/api/solutions/{solution['id']}/sources/{MISSING_ID}")  # 404
    assert [e["action"] for e in _history(admin, solution["id"])] == ["solution.created"]


def test_note_text_and_title_are_in_no_audit_event_and_no_log(
    login_as: LoginAs, stderr_logs: StderrLogs
) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    solution = _create(pmm)
    note = _note(pmm, solution["id"], "CONFIDENTIAL-TEXT-7731", title="CONFIDENTIAL-TITLE-7731")
    pmm.delete(f"/api/solutions/{solution['id']}/sources/{note['source']['id']}")

    everything = admin.get("/api/activity", params={"limit": 200})
    assert everything.status_code == 200
    assert "CONFIDENTIAL" not in everything.text
    assert "CONFIDENTIAL" not in str(stderr_logs())
