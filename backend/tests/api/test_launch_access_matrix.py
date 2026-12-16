"""Who may reach a launch and its solutions (S16b, ADR-0010; open since S16c, ADR-0011), over **every** route
that names a solution, a job, a draft or a launch: an owner, a member of the team, a viewer on the team, an
admin who is not on it, a writer who is not on it and a viewer who is not on it. **Launches are open**:
everyone reads every route and the person's global role decides who writes (a viewer never does), so being on
the team changes nothing here. Only the routes that manage a launch (rename, archive, team, Aha! names, moving
a solution out of its launch) need an owner or an admin (403 for the rest). Two rows are decided by a role and
not by the launch (S36): setting a tier and approving a draft are for a holder of the asset's approver role
(on ``catalog_min``, ``pmm`` or ``enablement``), so an administrator and a writer who holds neither (a
``role_a`` person, who the dev file doesn't have: ADR-0012) get a 403.
``test_every_solution_route_is_in_the_matrix`` fails when a route that names one of those is added without a
row here, so the check can't be forgotten."""

import csv
import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.api.introspection import RouteInfo
from gtm_studio.db.models.job import Job
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
MISSING_ID = "99999999-9999-4999-8999-999999999999"
NOTE = {"text": "Agents can pause recording."}
DOCUMENT = {"file": ("notes.md", b"# Pause\nAgents can pause a recording.\n", "text/markdown")}


@dataclass(frozen=True)
class Call:
    method: str
    template: str  # the route's own path, so the completeness check can compare it
    ok: int  # the status of a success
    # read | write | manage (a write that needs an owner or an admin) | approver (a write for a holder of the
    # asset's approver role: setting a tier, approving a draft)
    kind: str
    kwargs: dict[str, Any] = field(default_factory=dict[str, Any])
    ids: dict[str, str] = field(default_factory=dict[str, str])  # overrides of the world's IDs for this call


def _fill(value: Any, ids: dict[str, str]) -> Any:
    """A call's body may name a world ID as ``"{user_id}"``: fill it in, whatever the nesting."""
    if isinstance(value, str):
        return value.format(**ids) if "{" in value else value
    if isinstance(value, dict):
        return {key: _fill(item, ids) for key, item in cast(dict[str, Any], value).items()}
    return value


CALLS = [
    Call("GET", "/api/solutions/{solution_id}", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/facts", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/plan", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/jobs", 200, "read"),
    Call("GET", "/api/jobs/{job_id}", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/assets", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/assets/{asset_key}", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/assets/{asset_key}/reviews", 200, "read"),
    Call("GET", "/api/drafts/{version_id}/render", 200, "read", {"params": {"format": "md"}}),
    Call("GET", "/api/solutions/{solution_id}/pack/summary", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/pack", 200, "read"),
    Call("POST", "/api/solutions/{solution_id}/notes", 201, "write", {"json": NOTE}),
    Call("POST", "/api/solutions/{solution_id}/documents", 201, "write", {"files": DOCUMENT}),
    Call("PUT", "/api/solutions/{solution_id}/tier", 200, "approver", {"json": {"tier_key": "tier_big"}}),
    Call(
        "PUT",
        "/api/solutions/{solution_id}/optional-assets/{asset_key}",
        200,
        "write",
        {"json": {"opted_in": True}},
        {"asset_key": "extra_note"},  # an asset catalog_min's tier lists as optional
    ),
    Call("POST", "/api/solutions/{solution_id}/generate", 202, "write", {"json": {}}),
    # classify is approved by pmm and product on catalog_min; this is the one decision the matrix makes.
    Call(
        "POST",
        "/api/asset-versions/{version_id}/review",
        200,
        "approver",
        {"json": {"decision": "approve"}},
        {"version_id": "{classify_version_id}"},
    ),
    Call("DELETE", "/api/solutions/{solution_id}/sources/{source_id}", 204, "write"),
    # Freshness (S37): the delete above removes the note the classify draft cited, so it is stale from here
    # on. Anyone reads it, anyone who can generate may defer, and only the asset's approver role keeps it as
    # it is.
    Call(
        "GET",
        "/api/asset-versions/{version_id}/freshness",
        200,
        "read",
        ids={"version_id": "{classify_version_id}"},
    ),
    Call(
        "POST",
        "/api/asset-versions/{version_id}/defer",
        200,
        "write",
        {"json": {"reason": "Waiting for the next export."}},
        {"version_id": "{classify_version_id}"},
    ),
    Call(
        "POST",
        "/api/asset-versions/{version_id}/keep",
        200,
        "approver",
        {"json": {"reason": "The wording is still right."}},
        {"version_id": "{classify_version_id}"},
    ),
    # The launch itself: reads, then the work anyone with the global permission may do, then what needs an
    # owner or an admin (it adds a person, then takes them off again).
    Call("GET", "/api/launches/{launch_id}", 200, "read"),
    Call("GET", "/api/launches/{launch_id}/board", 200, "read"),
    Call("GET", "/api/launches/{launch_id}/activity", 200, "read"),
    Call("GET", "/api/launches/{launch_id}/imports", 200, "read"),
    Call("GET", "/api/launches/{launch_id}/imports/{import_id}/changes", 200, "read"),
    Call("GET", "/api/launches/{launch_id}/imports/{import_id}/impact", 200, "read"),
    Call("POST", "/api/launches/{launch_id}/solutions", 201, "write", {"json": {"name": "Another one"}}),
    Call("POST", "/api/launches/{launch_id}/generate", 200, "write", {"json": {"dry_run": True}}),
    Call("PATCH", "/api/launches/{launch_id}", 200, "manage", {"json": {"name": "R1.2027 renamed"}}),
    Call(
        "POST", "/api/launches/{launch_id}/aliases", 201, "manage", {"json": {"aha_value": "R1 2027 alias"}}
    ),
    Call("DELETE", "/api/launches/{launch_id}/aliases/{alias_id}", 204, "manage"),
    Call("POST", "/api/launches/{launch_id}/members", 201, "manage", {"json": {"user_id": "{user_id}"}}),
    Call("DELETE", "/api/launches/{launch_id}/members/{user_id}", 204, "manage"),
    # Takes the solution out of its launch, and every later call on it would then be open.
    Call("PUT", "/api/solutions/{solution_id}/launch", 200, "manage", {"json": {"launch_id": None}}),
    # Last: an archived launch is still read, but nothing after this is checked on a live one.
    Call("POST", "/api/launches/{launch_id}/archive", 200, "manage"),
]

# who -> the dev role to sign in as. The owner, the member and the first viewer are on the launch's team, the
# others are not. ``viewer_off_team`` is the same viewer, taken off the team first.
ACTORS = {
    "owner": "pmm",
    "member": "enablement",
    "viewer_member": "viewer",
    "admin": "admin",
    "off_team": "role_a",  # a writer who is no approver of classify: ``_extra_people`` makes them
    "viewer_off_team": "viewer",
}
VIEWERS = ("viewer_member", "viewer_off_team")
# pmm and enablement: they hold the roles that set a tier and approve classify
APPROVERS = ("owner", "member")


@pytest.fixture(autouse=True)
def _extra_people(add_person: Callable[..., Any]) -> None:
    """The dev file has one person per working role (ADR-0012). The matrix needs two more writers: one who is
    on no team and is no approver of ``classify`` (``role_a``), and one to add to and take off a team
    (``role_b``)."""
    add_person("Casey Colleague", "role_a")
    add_person("Dana Delegate", "role_b")


@dataclass(frozen=True)
class World:
    launch_id: str
    solution_id: str
    ids: dict[str, str]


def _expected(who: str, call: Call) -> int:
    if who in VIEWERS:
        return call.ok if call.kind == "read" else 403
    if call.kind == "manage" and who not in ("owner", "admin"):
        return 403
    if call.kind == "approver" and who not in APPROVERS:
        return 403  # an administrator is not an approver unless they hold the role (invariant 4)
    return call.ok


def _work(settings: Settings, times: int) -> None:
    llm = MockLLM()
    for _ in range(times):
        run_worker(settings, llm_client=llm, once=True)


def _import_one_row(pmm: TestClient, launch_id: str) -> str:
    """An Aha! import of one row into the launch (by its exact name): the import the history routes read."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["Solution name", "Product launch name", "Solution ID", "Solution reference #"])
    writer.writerow(["Imported one", "R1.2027", "7100000000000000001", "SOL-1"])
    files = {"file": ("export.csv", out.getvalue().encode(), "text/csv")}
    blob_key = pmm.post("/api/aha/launch-preview", files=files).json()["blob_key"]
    body = {
        "blob_key": blob_key,
        "sheet": "CSV",
        "groups": [{"aha_value": "R1.2027", "target": {"launch_id": launch_id}}],
        "rows": [{"index": 0}],
    }
    done = pmm.post("/api/aha/launch-import", json=body)
    assert done.status_code == 200, done.text
    return done.json()["import_id"]


def _build_world(login_as: LoginAs, settings: Settings, *, viewer_on_team: bool = True) -> World:
    """An owner's launch with a team of two (a worker and a viewer) and one solution that has a note, a tier
    and drafts (the worker ran on ``MockLLM``). ``viewer_on_team=False`` takes the viewer off the team."""
    pmm, member, viewer = login_as("pmm"), login_as("enablement"), login_as("viewer")
    launch = pmm.post("/api/launches", json={"name": "R1.2027"}).json()["launch"]
    for client in (member, viewer):
        user_id = client.get("/api/auth/me").json()["id"]
        assert pmm.post(f"/api/launches/{launch['id']}/members", json={"user_id": user_id}).status_code == 201
        if client is viewer and not viewer_on_team:
            removed = pmm.delete(f"/api/launches/{launch['id']}/members/{user_id}")
            assert removed.status_code == 204
    made = pmm.post(f"/api/launches/{launch['id']}/solutions", json={"name": "Recording pause"})
    assert made.status_code == 201, made.text
    solution_id = made.json()["id"]
    path = f"/api/solutions/{solution_id}"
    source = pmm.post(f"{path}/notes", json=NOTE).json()["source"]
    assert pmm.put(f"{path}/tier", json={"tier_key": "tier_big"}).status_code == 200
    assert pmm.post(f"{path}/generate", json={}).status_code == 202
    _work(settings, 3)
    jobs = pmm.get(f"{path}/jobs").json()
    assert {job["status"] for job in jobs} == {"succeeded"}, jobs
    brief = pmm.get(f"{path}/assets/brief").json()
    classify = pmm.get(f"{path}/assets/classify").json()
    alias = pmm.post(f"/api/launches/{launch['id']}/aliases", json={"aha_value": "R1 alias"})
    assert alias.status_code == 201, alias.text
    return World(
        launch["id"],
        solution_id,
        {
            "solution_id": solution_id,
            "source_id": source["id"],
            "job_id": jobs[0]["id"],
            "asset_key": "brief",
            "version_id": brief["asset"]["latest"]["id"],
            "classify_version_id": classify["asset"]["latest"]["id"],
            "launch_id": launch["id"],
            "import_id": _import_one_row(pmm, launch["id"]),
            "alias_id": alias.json()["id"],
            "user_id": login_as("role_b").get("/api/auth/me").json()["id"],  # not on the team
        },
    )


def _ids_for(world: World, call: Call) -> dict[str, str]:
    """The world's IDs with the call's overrides, which may name a world ID as ``"{classify_version_id}"``."""
    return {**world.ids, **{key: value.format(**world.ids) for key, value in call.ids.items()}}


def _fill_kwargs(kwargs: dict[str, Any], ids: dict[str, str]) -> dict[str, Any]:
    return {key: (_fill(value, ids) if key == "json" else value) for key, value in kwargs.items()}


@pytest.mark.parametrize("who", list(ACTORS))
def test_access_to_a_launch_and_its_solutions_over_every_route(
    who: str, login_as: LoginAs, settings: Settings
) -> None:
    world = _build_world(login_as, settings, viewer_on_team=who != "viewer_off_team")
    client = login_as(ACTORS[who])

    seen = {
        f"{call.method} {call.template}": client.request(
            call.method,
            call.template.format(**_ids_for(world, call)),
            **_fill_kwargs(call.kwargs, _ids_for(world, call)),
        ).status_code
        for call in CALLS
    }

    assert seen == {f"{call.method} {call.template}": _expected(who, call) for call in CALLS}
    assert world.solution_id in {s["id"] for s in client.get("/api/solutions").json()}  # everyone lists it


@pytest.mark.parametrize("who", list(ACTORS))
def test_a_solution_in_no_launch_is_open_to_everyone_as_before(
    who: str, login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")
    open_solution = pmm.post("/api/solutions", json={"name": "Open"}).json()
    client = login_as(ACTORS[who])
    path = f"/api/solutions/{open_solution['id']}"

    assert client.get(path).status_code == 200
    assert client.get(f"{path}/facts").status_code == 200
    assert client.get(f"{path}/plan").status_code == 200
    assert open_solution["id"] in {s["id"] for s in client.get("/api/solutions").json()}
    writing = client.post(f"{path}/notes", json=NOTE)
    assert writing.status_code == (403 if who in VIEWERS else 201)  # a viewer never writes


def test_every_solution_route_is_in_the_matrix(api_routes: list[RouteInfo]) -> None:
    """A route that names a launch or a solution (or a job or a draft of one) needs a row above."""
    named = re.compile(r"\{(launch_id|solution_id|job_id|version_id)\}")
    wanted = {
        f"{method} {info.path}"
        for info in api_routes
        if named.search(info.path)
        for method in info.methods
        if method != "HEAD"
    }
    covered = {f"{call.method} {call.template}" for call in CALLS}

    assert wanted - covered == set(), (
        "a route that names a launch or a solution has no row in the access matrix"
    )
    assert covered - wanted == set(), "a row of the access matrix is not a route any more"


# ------------------------------------------------------------------ the other doors into a solution
def test_the_aha_import_into_a_launchs_solution_is_open_to_anyone_who_can_import(
    login_as: LoginAs, settings: Settings
) -> None:
    world = _build_world(login_as, settings)
    export = {
        "file": (
            "export.csv",
            b"Solution name,Solution ID,Solution reference #,Colour\nAlpha,7001,SOL-DOOR,Blue\n",
            "text/csv",
        )
    }

    results: dict[str, int] = {}
    for who in ("member", "off_team"):
        client = login_as(ACTORS[who])
        uploaded = client.post("/api/aha/preview", files=export)
        assert uploaded.status_code == 200, uploaded.text
        imported = client.post(
            "/api/aha/import",
            json={
                "blob_key": uploaded.json()["blob_key"],
                "sheet": "CSV",
                "row_index": 0,
                "solution_id": world.solution_id,
            },
        )
        results[who] = imported.status_code

    assert results == {"member": 200, "off_team": 200}


def test_a_job_queued_by_someone_since_taken_off_the_team_still_runs(
    login_as: LoginAs, settings: Settings, migrated_engine: Engine
) -> None:
    pmm, peyton = login_as("pmm"), login_as("enablement")
    launch = pmm.post("/api/launches", json={"name": "R1.2027"}).json()["launch"]
    peyton_id = peyton.get("/api/auth/me").json()["id"]
    pmm.post(f"/api/launches/{launch['id']}/members", json={"user_id": peyton_id})
    solution_id = pmm.post(f"/api/launches/{launch['id']}/solutions", json={"name": "S"}).json()["id"]
    pmm.post(f"/api/solutions/{solution_id}/notes", json=NOTE)
    pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"})
    assert (
        peyton.post(f"/api/solutions/{solution_id}/generate", json={"asset_keys": ["brief"]}).status_code
        == 202
    )

    assert pmm.delete(f"/api/launches/{launch['id']}/members/{peyton_id}").status_code == 204
    _work(settings, 1)

    with Session(migrated_engine) as session:
        [job] = session.scalars(select(Job)).all()
    # The team isn't an access list (ADR-0011): the person still holds asset:generate, so the draft is made.
    assert (job.status, job.error) == ("succeeded", None)
    assert [a["asset_key"] for a in pmm.get(f"/api/solutions/{solution_id}/assets").json()] == ["brief"]
