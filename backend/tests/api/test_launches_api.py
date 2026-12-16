"""``/api/launches``, ``PUT /api/solutions/{id}/launch`` and ``GET /api/users``: who may call what, the
shapes, the warnings and the audit event behind every change (S16b, ADR-0010). The app runs on
``catalog_min`` and the repo's ``config/launch_naming.yaml``."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from gtm_studio.domain.identity import Actor
from gtm_studio.settings import Settings

CSRF = {"X-Requested-With": "gtm-studio"}
MISSING_ID = "99999999-9999-4999-8999-999999999999"
PEYTON_ID = "00000000-0000-4000-8000-000000000009"
LoginAs = Callable[..., TestClient]


@pytest.fixture
def casey(add_person: Callable[..., Actor]) -> Actor:
    """A third writer who is on no team: the dev file has one person per working role (ADR-0012)."""
    return add_person("Casey Colleague", "enablement")


def _create(client: TestClient, name: str = "R1.2027", **extra: Any) -> dict[str, Any]:
    response = client.post("/api/launches", json={"name": name, **extra})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _history(admin: TestClient, entity_type: str, entity_id: str) -> list[dict[str, Any]]:
    """The entity's audit events, oldest first."""
    response = admin.get("/api/activity", params={"entity_type": entity_type, "entity_id": entity_id})
    assert response.status_code == 200, response.text
    return list(reversed(response.json()["items"]))


# ------------------------------------------------------------------ who may call what
def test_every_endpoint_needs_a_session(client: TestClient) -> None:
    calls = [
        ("POST", "/api/launches", {"name": "x"}),
        ("GET", "/api/launches", None),
        ("GET", f"/api/launches/{MISSING_ID}", None),
        ("PATCH", f"/api/launches/{MISSING_ID}", {"name": "x"}),
        ("POST", f"/api/launches/{MISSING_ID}/archive", None),
        ("POST", f"/api/launches/{MISSING_ID}/members", {"user_id": MISSING_ID}),
        ("DELETE", f"/api/launches/{MISSING_ID}/members/{MISSING_ID}", None),
        ("POST", f"/api/launches/{MISSING_ID}/aliases", {"aha_value": "x"}),
        ("DELETE", f"/api/launches/{MISSING_ID}/aliases/{MISSING_ID}", None),
        ("POST", f"/api/launches/{MISSING_ID}/solutions", {"name": "x"}),
        ("PUT", f"/api/solutions/{MISSING_ID}/launch", {"launch_id": None}),
        ("GET", "/api/users", None),
    ]
    statuses = [
        client.request(method, path, json=body, headers=CSRF).status_code for method, path, body in calls
    ]
    assert statuses == [401] * len(calls)


def test_a_viewer_reads_what_they_belong_to_but_cannot_change_anything(login_as: LoginAs) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    launch = _create(pmm)["launch"]
    viewer_id = viewer.get("/api/auth/me").json()["id"]
    assert pmm.post(f"/api/launches/{launch['id']}/members", json={"user_id": viewer_id}).status_code == 201

    assert [item["id"] for item in viewer.get("/api/launches").json()] == [launch["id"]]
    assert viewer.get(f"/api/launches/{launch['id']}").status_code == 200
    writes = [
        ("POST", "/api/launches", {"name": "x"}),
        ("PATCH", f"/api/launches/{launch['id']}", {"name": "x"}),
        ("POST", f"/api/launches/{launch['id']}/archive", None),
        ("POST", f"/api/launches/{launch['id']}/members", {"user_id": viewer_id}),
        ("POST", f"/api/launches/{launch['id']}/aliases", {"aha_value": "x"}),
        ("POST", f"/api/launches/{launch['id']}/solutions", {"name": "x"}),
    ]
    assert [viewer.request(m, p, json=b).status_code for m, p, b in writes] == [403] * len(writes)


def test_a_write_without_the_csrf_header_is_refused(login_as: LoginAs) -> None:
    pmm = login_as("pmm", csrf=False)
    assert pmm.post("/api/launches", json={"name": "R1.2027"}).status_code == 403


# ------------------------------------------------------------------ create, list and get
def test_creating_a_launch_returns_it_with_warnings_and_makes_the_caller_its_owner(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    created = _create(pmm, " R1.2027 ", description="First", target_date="2027-03-01")

    assert created["warnings"] == []
    launch = created["launch"]
    assert (launch["name"], launch["description"], launch["target_date"]) == (
        "R1.2027",
        "First",
        "2027-03-01",
    )
    assert launch["archived_at"] is None
    detail = pmm.get(f"/api/launches/{launch['id']}").json()
    me = pmm.get("/api/auth/me").json()
    assert detail["members"] == [
        {
            "id": me["id"],
            "display_name": me["display_name"],
            "role_labels": [info["label"] for info in me["role_info"]],
            "role": "owner",
        }
    ]
    assert detail["aliases"] == [] and detail["name_warnings"] == []


@pytest.mark.parametrize(
    ("name", "codes"),
    [("WF-R-5 2027 R!", ["pattern"]), ("2026.3", ["pattern"]), ("Parking lot", ["non_launch"])],
)
def test_a_name_off_the_convention_is_made_with_a_warning(
    login_as: LoginAs, name: str, codes: list[str]
) -> None:
    pmm = login_as("pmm")

    created = _create(pmm, name)

    assert [w["code"] for w in created["warnings"]] == codes
    assert all(w["message"] for w in created["warnings"])
    assert pmm.get(f"/api/launches/{created['launch']['id']}").json()["name_warnings"] == created["warnings"]


def test_a_near_duplicate_warns_and_names_the_other_launch(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    first = _create(pmm, "R1.2027")["launch"]

    warnings = _create(pmm, "R1 2027")["warnings"]

    assert {w["code"] for w in warnings} == {"pattern", "near_match"}
    assert next(w for w in warnings if w["code"] == "near_match")["launch_id"] == first["id"]


def test_the_same_name_twice_is_a_409(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    _create(pmm, "R1.2027")

    response = pmm.post("/api/launches", json={"name": "r1.2027"})

    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_a_bad_body_is_a_422(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    assert pmm.post("/api/launches", json={"name": ""}).status_code == 422
    assert pmm.post("/api/launches", json={"name": "x", "target_date": "soon"}).status_code == 422


def test_the_list_shows_every_launch_newest_first_and_hides_archived_ones_unless_asked(
    login_as: LoginAs,
) -> None:
    pmm, peyton = login_as("pmm"), login_as("enablement")
    old = _create(pmm, "R1.2027")["launch"]
    new = _create(pmm, "R2.2027")["launch"]
    gone = _create(pmm, "R3.2027")["launch"]
    assert pmm.post(f"/api/launches/{gone['id']}/archive").json()["archived_at"] is not None

    assert [item["id"] for item in pmm.get("/api/launches").json()] == [new["id"], old["id"]]
    assert {item["id"] for item in pmm.get("/api/launches?archived=true").json()} == {
        old["id"],
        new["id"],
        gone["id"],
    }
    # Open to everyone (ADR-0011): a person who isn't on any team lists the same launches.
    assert [item["id"] for item in peyton.get("/api/launches").json()] == [new["id"], old["id"]]


def test_everyone_reads_a_launch_and_only_an_unknown_one_is_a_404(login_as: LoginAs, casey: Actor) -> None:
    pmm, admin, casey_client = login_as("pmm"), login_as("admin"), login_as(user_id=casey.id)
    launch = _create(pmm)["launch"]

    for person in (pmm, admin, casey_client):  # Casey is not on the launch's team
        assert [item["id"] for item in person.get("/api/launches").json()] == [launch["id"]]
        assert person.get(f"/api/launches/{launch['id']}").status_code == 200
    assert casey_client.get(f"/api/launches/{MISSING_ID}").status_code == 404


# ------------------------------------------------------------------ rename and archive
def test_an_owner_renames_a_launch_and_gets_the_warnings_for_the_new_name(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    launch = _create(pmm)["launch"]

    response = pmm.patch(f"/api/launches/{launch['id']}", json={"name": "WF-R-5 2027 R!"})

    assert response.status_code == 200
    assert response.json()["launch"]["name"] == "WF-R-5 2027 R!"
    assert [w["code"] for w in response.json()["name_warnings"]] == ["pattern"]
    assert [e["action"] for e in _history(admin, "launch", launch["id"])] == [
        "launch.created",
        "launch.renamed",
    ]


def test_only_an_owner_or_an_admin_renames_or_archives(login_as: LoginAs, casey: Actor) -> None:
    pmm, peyton, casey_client, admin = (
        login_as("pmm"),
        login_as("enablement"),
        login_as(user_id=casey.id),
        login_as("admin"),
    )
    launch = _create(pmm)["launch"]
    peyton_id = peyton.get("/api/auth/me").json()["id"]
    pmm.post(f"/api/launches/{launch['id']}/members", json={"user_id": peyton_id})
    path = f"/api/launches/{launch['id']}"
    before = pmm.get(path).json()

    assert peyton.patch(path, json={"name": "R2.2027"}).status_code == 403  # a member, not an owner
    assert peyton.post(f"{path}/archive").status_code == 403
    assert (
        casey_client.patch(path, json={"name": "R2.2027"}).status_code == 403
    )  # off the team: open, not managed
    assert casey_client.post(f"{path}/archive").status_code == 403
    casey_id = casey_client.get("/api/auth/me").json()["id"]
    assert casey_client.post(f"{path}/members", json={"user_id": casey_id}).status_code == 403
    assert pmm.get(path).json() == before  # the refused attempts changed nothing: name, archive state, team
    assert admin.patch(path, json={"name": "R2.2027"}).status_code == 200
    assert admin.post(f"{path}/archive").status_code == 200


# ------------------------------------------------------------------ members
def test_adding_changing_and_removing_a_member(login_as: LoginAs) -> None:
    pmm, peyton, admin = login_as("pmm"), login_as("enablement"), login_as("admin")
    launch = _create(pmm)["launch"]
    me = pmm.get("/api/auth/me").json()["id"]
    path = f"/api/launches/{launch['id']}/members"

    added = pmm.post(path, json={"user_id": PEYTON_ID})  # the role defaults to member
    assert added.status_code == 201
    assert (added.json()["id"], added.json()["display_name"], added.json()["role"]) == (
        PEYTON_ID,
        "Peyton Enablement",
        "member",
    )
    assert peyton.get(f"/api/launches/{launch['id']}").status_code == 200
    assert pmm.post(path, json={"user_id": PEYTON_ID, "role": "owner"}).json()["role"] == "owner"
    assert pmm.delete(f"{path}/{me}").status_code == 204  # another owner remains, so an owner can leave
    assert pmm.get(f"/api/launches/{launch['id']}").status_code == 200  # off the team, still open
    assert pmm.patch(f"/api/launches/{launch['id']}", json={"name": "R9.2027"}).status_code == 403
    assert [e["action"] for e in _history(admin, "launch", launch["id"])] == [
        "launch.created",
        "launch.member_added",
        "launch.member_added",
        "launch.member_removed",
    ]


def test_the_last_owner_cannot_be_removed(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch = _create(pmm)["launch"]
    me = pmm.get("/api/auth/me").json()["id"]

    response = pmm.delete(f"/api/launches/{launch['id']}/members/{me}")

    assert response.status_code == 409
    assert "needs an owner" in response.json()["detail"]
    assert (
        pmm.post(f"/api/launches/{launch['id']}/members", json={"user_id": me, "role": "member"}).status_code
        == 409
    )  # nor demoted


def test_a_bad_member_request_is_a_422_or_a_404(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch = _create(pmm)["launch"]
    path = f"/api/launches/{launch['id']}/members"

    assert pmm.post(path, json={"user_id": MISSING_ID}).status_code == 422  # no such user
    assert pmm.post(path, json={"user_id": PEYTON_ID, "role": "boss"}).status_code == 422
    assert pmm.delete(f"{path}/{PEYTON_ID}").status_code == 404  # never was a member


# ------------------------------------------------------------------ aliases
def test_saving_and_forgetting_an_alias(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    launch = _create(pmm)["launch"]
    path = f"/api/launches/{launch['id']}/aliases"

    alias = pmm.post(path, json={"aha_value": "WF-R-5 2027 R!"})

    assert alias.status_code == 201
    assert alias.json()["aha_value"] == "WF-R-5 2027 R!"
    assert pmm.get(f"/api/launches/{launch['id']}").json()["aliases"] == [alias.json()]
    assert pmm.delete(f"{path}/{alias.json()['id']}").status_code == 204
    assert pmm.get(f"/api/launches/{launch['id']}").json()["aliases"] == []
    assert pmm.delete(f"{path}/{alias.json()['id']}").status_code == 404
    assert [e["action"] for e in _history(admin, "launch", launch["id"])] == [
        "launch.created",
        "launch.alias_added",
        "launch.alias_removed",
    ]


def test_an_alias_another_launch_has_is_a_409(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    first = _create(pmm, "R1.2027")["launch"]
    second = _create(pmm, "R2.2027")["launch"]
    assert pmm.post(f"/api/launches/{first['id']}/aliases", json={"aha_value": "Wave 5"}).status_code == 201

    clash = pmm.post(f"/api/launches/{second['id']}/aliases", json={"aha_value": " wave   5 "})

    assert clash.status_code == 409
    assert "another launch" in clash.json()["detail"]


# ------------------------------------------------------------------ solutions
def test_a_solution_made_in_a_launch_carries_its_id_and_is_moved_by_an_owner(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    first = _create(pmm, "R1.2027")["launch"]
    second = _create(pmm, "R2.2027")["launch"]

    made = pmm.post(f"/api/launches/{first['id']}/solutions", json={"name": "Recording pause"})
    assert made.status_code == 201
    solution = made.json()
    assert solution["launch_id"] == first["id"]
    assert pmm.get(f"/api/solutions/{solution['id']}").json()["launch_id"] == first["id"]

    moved = pmm.put(f"/api/solutions/{solution['id']}/launch", json={"launch_id": second["id"]})
    assert (moved.status_code, moved.json()["launch_id"]) == (200, second["id"])
    out = pmm.put(f"/api/solutions/{solution['id']}/launch", json={"launch_id": None})
    assert out.json()["launch_id"] is None
    assert [e["action"] for e in _history(admin, "solution", solution["id"])] == [
        "solution.created",
        "solution.moved",
        "solution.moved",
    ]


def test_a_new_solution_in_no_launch_has_a_null_launch_id(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    assert pmm.post("/api/solutions", json={"name": "Open"}).json()["launch_id"] is None


def test_a_move_needs_a_real_launch_and_manage_rights(login_as: LoginAs, casey: Actor) -> None:
    pmm, casey_client = login_as("pmm"), login_as(user_id=casey.id)
    launch = _create(pmm)["launch"]
    open_solution = pmm.post("/api/solutions", json={"name": "Open"}).json()
    path = f"/api/solutions/{open_solution['id']}/launch"

    assert pmm.put(path, json={"launch_id": MISSING_ID}).status_code == 404
    assert (
        casey_client.put(path, json={"launch_id": launch["id"]}).status_code == 403
    )  # Casey doesn't own the launch
    assert pmm.put(path, json={"launch_id": launch["id"]}).status_code == 200
    assert pmm.put(f"/api/solutions/{MISSING_ID}/launch", json={"launch_id": None}).status_code == 404


# ------------------------------------------------------------------ the user search
def test_the_user_search_gives_names_and_role_labels_but_no_email_to_a_non_admin(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    found = pmm.get("/api/users", params={"q": "peyton"}).json()

    assert [(u["id"], u["display_name"], u["email"]) for u in found] == [
        (PEYTON_ID, "Peyton Enablement", None)
    ]
    assert found[0]["role_labels"] and all(isinstance(label, str) for label in found[0]["role_labels"])


def test_an_admin_sees_the_email_and_may_search_by_it(login_as: LoginAs) -> None:
    admin, pmm = login_as("admin"), login_as("pmm")

    by_email = admin.get("/api/users", params={"q": "peyton.enablement@"}).json()

    assert [(u["display_name"], u["email"]) for u in by_email] == [
        ("Peyton Enablement", "peyton.enablement@example.test")
    ]
    assert pmm.get("/api/users", params={"q": "peyton.enablement@"}).json() == []  # no address oracle


def test_the_user_search_is_ordered_limited_and_validated(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    everyone = pmm.get("/api/users", params={"limit": 50}).json()
    two = pmm.get("/api/users", params={"limit": 2}).json()

    assert [u["display_name"] for u in everyone] == sorted(u["display_name"] for u in everyone)
    assert two == everyone[:2]
    assert pmm.get("/api/users", params={"limit": 0}).status_code == 422
    assert pmm.get("/api/users", params={"limit": 51}).status_code == 422
    assert pmm.get("/api/users", params={"q": "100%"}).json() == []  # % is a plain character


def test_an_inactive_user_is_not_found(login_as: LoginAs, settings: Settings) -> None:
    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from gtm_studio.db.engine import make_engine
    from gtm_studio.db.models.identity import User

    pmm = login_as("pmm")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            session.execute(update(User).where(User.id == PEYTON_ID).values(is_active=False))
            session.commit()
    finally:
        engine.dispose()

    assert pmm.get("/api/users", params={"q": "peyton"}).json() == []


# ------------------------------------------------------------------ the naming file
def test_the_rules_come_from_the_configured_file(login_as: LoginAs, app: FastAPI, tmp_path: Path) -> None:
    rules = tmp_path / "naming.yaml"
    rules.write_text("pattern: '^L\\d$'\nexample: L7\nnon_launch_values: [Backlog]\n", encoding="utf-8")
    app.state.settings = app.state.settings.model_copy(update={"launch_naming_path": rules})
    pmm = login_as("pmm")

    assert pmm.post("/api/launches", json={"name": "L1"}).json()["warnings"] == []
    off = pmm.post("/api/launches", json={"name": "R1.2027"}).json()["warnings"]
    assert [w["code"] for w in off] == ["pattern"] and "L7" in off[0]["message"]
    assert [w["code"] for w in pmm.post("/api/launches", json={"name": "backlog"}).json()["warnings"]] == [
        "non_launch"
    ]


def test_a_broken_rules_file_is_a_422_that_names_it(login_as: LoginAs, app: FastAPI, tmp_path: Path) -> None:
    broken = tmp_path / "naming.yaml"
    broken.write_text("pattern: '['\nexample: x\n", encoding="utf-8")
    app.state.settings = app.state.settings.model_copy(update={"launch_naming_path": broken})
    pmm = login_as("pmm")

    response = pmm.post("/api/launches", json={"name": "R1.2027"})

    assert response.status_code == 422
    assert "naming.yaml" in response.json()["detail"]
