"""Who may reach a launch's solutions (S16b, ADR-0010), over **every** route that names a solution: an owner,
a member, a viewer who is a member, an admin who is not, and a stranger. A stranger gets a 404 everywhere
(the same answer as for a solution that doesn't exist), a viewer member reads but never writes, and a
solution in no launch behaves as it did before launches. ``test_every_solution_route_is_in_the_matrix``
fails when a route that names a solution is added without a row here, so the check can't be forgotten."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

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
    kind: str  # read | write | manage (a write that needs an owner or an admin)
    kwargs: dict[str, Any] = field(default_factory=dict[str, Any])
    ids: dict[str, str] = field(default_factory=dict[str, str])  # overrides of the world's IDs for this call


CALLS = [
    Call("GET", "/api/solutions/{solution_id}", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/facts", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/plan", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/jobs", 200, "read"),
    Call("GET", "/api/jobs/{job_id}", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/assets", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/assets/{asset_key}", 200, "read"),
    Call("GET", "/api/drafts/{version_id}/render", 200, "read", {"params": {"format": "md"}}),
    Call("GET", "/api/solutions/{solution_id}/pack/summary", 200, "read"),
    Call("GET", "/api/solutions/{solution_id}/pack", 200, "read"),
    Call("POST", "/api/solutions/{solution_id}/notes", 201, "write", {"json": NOTE}),
    Call("POST", "/api/solutions/{solution_id}/documents", 201, "write", {"files": DOCUMENT}),
    Call("PUT", "/api/solutions/{solution_id}/tier", 200, "write", {"json": {"tier_key": "tier_big"}}),
    Call(
        "PUT",
        "/api/solutions/{solution_id}/optional-assets/{asset_key}",
        200,
        "write",
        {"json": {"opted_in": True}},
        {"asset_key": "extra_note"},  # an asset catalog_min's tier lists as optional
    ),
    Call("POST", "/api/solutions/{solution_id}/generate", 202, "write", {"json": {}}),
    Call("DELETE", "/api/solutions/{solution_id}/sources/{source_id}", 204, "write"),
    # Last: it takes the solution out of its launch, and every later call would then be open.
    Call("PUT", "/api/solutions/{solution_id}/launch", 200, "manage", {"json": {"launch_id": None}}),
]

# who -> the dev role to sign in as. The owner, the member and the viewer are in the launch, the others not.
ACTORS = {
    "owner": "pmm",
    "member": "product",
    "viewer_member": "viewer",
    "admin": "admin",
    "stranger": "cs",
}


@dataclass(frozen=True)
class World:
    launch_id: str
    solution_id: str
    ids: dict[str, str]


def _expected(who: str, call: Call) -> int:
    if who == "stranger":
        return 404
    if who == "viewer_member":
        return call.ok if call.kind == "read" else 403
    if who == "member" and call.kind == "manage":
        return 403
    return call.ok


def _work(settings: Settings, times: int) -> None:
    llm = MockLLM()
    for _ in range(times):
        run_worker(settings, llm_client=llm, once=True)


def _build_world(login_as: LoginAs, settings: Settings) -> World:
    """An owner's launch with two members (a worker and a viewer) and one solution that has a note, a tier and
    drafts (the worker ran on ``MockLLM``)."""
    pmm, product, viewer = login_as("pmm"), login_as("product"), login_as("viewer")
    launch = pmm.post("/api/launches", json={"name": "R1.2027"}).json()["launch"]
    for client in (product, viewer):
        user_id = client.get("/api/auth/me").json()["id"]
        assert pmm.post(f"/api/launches/{launch['id']}/members", json={"user_id": user_id}).status_code == 201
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
    return World(
        launch["id"],
        solution_id,
        {
            "solution_id": solution_id,
            "source_id": source["id"],
            "job_id": jobs[0]["id"],
            "asset_key": "brief",
            "version_id": brief["asset"]["latest"]["id"],
        },
    )


@pytest.mark.parametrize("who", list(ACTORS))
def test_access_to_a_launchs_solution_over_every_route(
    who: str, login_as: LoginAs, settings: Settings
) -> None:
    world = _build_world(login_as, settings)
    client = login_as(ACTORS[who])

    seen = {
        f"{call.method} {call.template}": client.request(
            call.method, call.template.format(**{**world.ids, **call.ids}), **call.kwargs
        ).status_code
        for call in CALLS
    }

    assert seen == {f"{call.method} {call.template}": _expected(who, call) for call in CALLS}
    visible = {s["id"] for s in client.get("/api/solutions").json()}
    assert (world.solution_id in visible) is (who != "stranger")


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
    assert writing.status_code == (403 if who == "viewer_member" else 201)  # a viewer never writes


def test_every_solution_route_is_in_the_matrix(api_routes: list[RouteInfo]) -> None:
    """A route that names a solution (directly, or through a job or a draft) must be checked above."""
    named = re.compile(r"\{(solution_id|job_id|version_id)\}")
    wanted = {
        f"{method} {info.path}"
        for info in api_routes
        if named.search(info.path)
        for method in info.methods
        if method != "HEAD"
    }
    covered = {f"{call.method} {call.template}" for call in CALLS}

    assert wanted - covered == set(), "a route that names a solution has no row in the access matrix"
    assert covered - wanted == set(), "a row of the access matrix is not a route any more"


# ------------------------------------------------------------------ the other doors into a solution
def test_the_aha_import_into_a_launchs_solution_needs_membership(
    login_as: LoginAs, settings: Settings
) -> None:
    world = _build_world(login_as, settings)
    export = {
        "file": (
            "export.csv",
            b"Solution name,Solution ID,Solution reference #,Colour\nAlpha,7001,SOL-1,Blue\n",
            "text/csv",
        )
    }

    results: dict[str, int] = {}
    for who in ("member", "stranger"):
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

    assert results == {"member": 200, "stranger": 404}


def test_a_job_queued_by_someone_since_removed_from_the_launch_does_not_run(
    login_as: LoginAs, settings: Settings, migrated_engine: Engine
) -> None:
    pmm, product = login_as("pmm"), login_as("product")
    launch = pmm.post("/api/launches", json={"name": "R1.2027"}).json()["launch"]
    product_id = product.get("/api/auth/me").json()["id"]
    pmm.post(f"/api/launches/{launch['id']}/members", json={"user_id": product_id})
    solution_id = pmm.post(f"/api/launches/{launch['id']}/solutions", json={"name": "S"}).json()["id"]
    pmm.post(f"/api/solutions/{solution_id}/notes", json=NOTE)
    pmm.put(f"/api/solutions/{solution_id}/tier", json={"tier_key": "tier_big"})
    assert (
        product.post(f"/api/solutions/{solution_id}/generate", json={"asset_keys": ["brief"]}).status_code
        == 202
    )

    assert pmm.delete(f"/api/launches/{launch['id']}/members/{product_id}").status_code == 204
    _work(settings, 1)

    with Session(migrated_engine) as session:
        [job] = session.scalars(select(Job)).all()
    assert (job.status, job.error) == ("failed", "the person who asked is no longer a member of this launch")
    assert pmm.get(f"/api/solutions/{solution_id}/assets").json() == []  # nothing was drafted
