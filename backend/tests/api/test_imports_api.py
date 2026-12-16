"""``GET /api/launches/{id}/imports`` and ``.../imports/{import_id}/changes`` (S17c, ADR-0010), and the Aha!
fields on a solution: who may read them, what a re-import reports, and that the response carries the
values people supplied (the audit trail never does). The app runs on ``catalog_min`` with the shipped
``config/aha_columns.yaml``."""

import csv
import io
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

LoginAs = Callable[..., TestClient]
HEADERS = [
    "Solution name",
    "Product launch name",
    "Solution ID",
    "Solution reference #",
    "Solution description",
    "Solution comments",
]
R1 = "R1.2027"


def export(*rows: list[str], headers: list[str] = HEADERS) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return out.getvalue().encode()


def row(n: int, description: str = "About it", comments: str = "") -> list[str]:
    return [f"Solution {n}", R1, str(7100000000000000000 + n), f"SOL-{n}", description, comments]


def do_import(client: TestClient, data: bytes, group: dict[str, Any], rows: int) -> dict[str, Any]:
    files = {"file": ("export.csv", data, "text/csv")}
    blob_key = client.post("/api/aha/launch-preview", files=files).json()["blob_key"]
    body = {
        "blob_key": blob_key,
        "sheet": "CSV",
        "groups": [group],
        "rows": [{"index": i} for i in range(rows)],
    }
    response = client.post("/api/aha/launch-import", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def create_group() -> dict[str, Any]:
    return {"aha_value": R1, "target": {"create": {"name": R1}}}


def existing_group(launch_id: str) -> dict[str, Any]:
    return {"aha_value": R1, "target": {"launch_id": launch_id}}


def first_import(pmm: TestClient, *rows: list[str]) -> tuple[str, str]:
    done = do_import(pmm, export(*rows), create_group(), len(rows))
    return done["launches_created"][0]["launch_id"], done["import_id"]


# ------------------------------------------------------------------ who may read them
def test_both_endpoints_need_a_session(client: TestClient) -> None:
    assert client.get("/api/launches/x/imports").status_code == 401
    assert client.get("/api/launches/x/imports/y/changes").status_code == 401


def test_anyone_reads_the_launchs_imports_and_changes_and_an_unknown_launch_is_404(
    login_as: LoginAs,
) -> None:
    pmm, off_team, viewer = login_as("pmm"), login_as("enablement"), login_as("viewer")
    launch_id, import_id = first_import(pmm, row(1))

    for client in (pmm, off_team, viewer):  # open to every signed-in person (ADR-0011)
        assert client.get(f"/api/launches/{launch_id}/imports").status_code == 200
        assert client.get(f"/api/launches/{launch_id}/imports/{import_id}/changes").status_code == 200
    missing = "99999999-9999-4999-8999-999999999999"
    assert off_team.get(f"/api/launches/{missing}/imports").status_code == 404


def test_a_member_who_is_a_viewer_reads_them_and_an_admin_always_can(login_as: LoginAs) -> None:
    pmm, viewer, admin = login_as("pmm"), login_as("viewer"), login_as("admin")
    launch_id, import_id = first_import(pmm, row(1))
    viewer_id = viewer.get("/api/auth/me").json()["id"]
    pmm.post(f"/api/launches/{launch_id}/members", json={"user_id": viewer_id})

    for client in (viewer, admin):
        assert client.get(f"/api/launches/{launch_id}/imports").status_code == 200
        assert client.get(f"/api/launches/{launch_id}/imports/{import_id}/changes").status_code == 200


def test_an_unknown_import_or_one_that_never_touched_the_launch_is_404(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id, _ = first_import(pmm, row(1))
    other_launch = pmm.post("/api/launches", json={"name": "R9.2027"}).json()["launch"]["id"]

    assert pmm.get(f"/api/launches/{launch_id}/imports/no-such-import/changes").status_code == 404
    imported = pmm.get(f"/api/launches/{launch_id}/imports").json()[0]["id"]
    assert pmm.get(f"/api/launches/{other_launch}/imports/{imported}/changes").status_code == 404
    assert pmm.get(f"/api/launches/{other_launch}/imports").json() == []


# ------------------------------------------------------------------ what they say
def test_the_first_import_is_one_record_with_every_solution_created_and_every_fact_added(
    login_as: LoginAs,
) -> None:
    pmm = login_as("pmm")
    launch_id, import_id = first_import(pmm, row(1), row(2))

    listed = pmm.get(f"/api/launches/{launch_id}/imports").json()
    assert len(listed) == 1
    record = listed[0]
    assert record["id"] == import_id and record["filename"] == "export.csv" and record["sheet"] == "CSV"
    assert record["imported_by"]["display_name"] == "Priya Marketing"
    assert record["summary"]["solutions_created"] == 2
    assert (record["summary"]["facts_changed"], record["summary"]["facts_retired"]) == (0, 0)
    assert record["summary"]["facts_added"] > 0

    changes = pmm.get(f"/api/launches/{launch_id}/imports/{import_id}/changes").json()
    assert [(c["solution_name"], c["aha_reference"], c["outcome"]) for c in changes] == [
        ("Solution 1", "SOL-1", "created"),
        ("Solution 2", "SOL-2", "created"),
    ]
    assert {f["kind"] for c in changes for f in c["facts"]} == {"added"}
    description = next(f for f in changes[0]["facts"] if f["keypath"] == "aha.solution_description")
    assert (description["old"], description["new"], description["change_ratio"]) == (None, "About it", 1.0)


def test_a_re_import_reports_changed_and_retired_facts_with_their_values(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id, _ = first_import(pmm, row(1), row(2))

    second = do_import(
        pmm,
        export(row(1, "A longer, rewritten description."), row(2)),
        existing_group(launch_id),
        2,
    )

    changes = pmm.get(f"/api/launches/{launch_id}/imports/{second['import_id']}/changes").json()
    by_ref = {c["aha_reference"]: c for c in changes}
    assert by_ref["SOL-2"]["outcome"] == "unchanged" and by_ref["SOL-2"]["facts"] == []
    assert by_ref["SOL-1"]["outcome"] == "updated"
    [change] = by_ref["SOL-1"]["facts"]
    assert (change["kind"], change["old"], change["new"]) == (
        "changed",
        "About it",
        "A longer, rewritten description.",
    )
    assert 0.0 < change["change_ratio"] < 1.0
    listed = pmm.get(f"/api/launches/{launch_id}/imports").json()
    assert listed[0]["id"] == second["import_id"]  # newest first
    assert listed[0]["summary"] == {
        "solutions_created": 0,
        "solutions_updated": 1,
        "solutions_unchanged": 1,
        "facts_added": 0,
        "facts_changed": 1,
        "facts_retired": 0,
    }


def test_a_column_that_goes_is_retired_and_reported_with_what_it_held(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id, first_id = first_import(pmm, row(1))
    without_description = [*HEADERS[:4], HEADERS[5]]

    second = do_import(
        pmm,
        export([row(1)[0], row(1)[1], row(1)[2], row(1)[3], ""], headers=without_description),
        existing_group(launch_id),
        1,
    )

    changes = pmm.get(f"/api/launches/{launch_id}/imports/{second['import_id']}/changes").json()
    [retired] = changes[0]["facts"]
    assert (retired["kind"], retired["keypath"], retired["old"], retired["new"]) == (
        "retired",
        "aha.solution_description",
        "About it",
        None,
    )
    facts = pmm.get(f"/api/solutions/{changes[0]['solution_id']}/facts").json()
    assert "aha.solution_description" not in {f["keypath"] for f in facts}
    assert first_id != second["import_id"]


# ------------------------------------------------------------------ the solution's Aha! fields
def test_a_solution_carries_its_aha_ids_and_the_import_that_last_handled_it(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    launch_id, first_id = first_import(pmm, row(1), row(2))
    by_hand = pmm.post("/api/solutions", json={"name": "Made by hand"}).json()
    assert (by_hand["aha_solution_id"], by_hand["last_import_id"], by_hand["changed_in_last_import"]) == (
        None,
        None,
        False,
    )
    second = do_import(pmm, export(row(1, "Rewritten"), row(2)), existing_group(launch_id), 2)

    solutions = {s["aha_reference"]: s for s in pmm.get("/api/solutions").json() if s["aha_reference"]}

    one, two = solutions["SOL-1"], solutions["SOL-2"]
    assert one["aha_solution_id"] == "7100000000000000001"
    assert (one["last_import_id"], one["changed_in_last_import"]) == (second["import_id"], True)
    assert (two["last_import_id"], two["changed_in_last_import"]) == (second["import_id"], False)
    assert one["last_import_at"] and one["last_import_id"] != first_id
    single = pmm.get(f"/api/solutions/{one['id']}").json()
    assert (single["last_import_id"], single["aha_reference"]) == (second["import_id"], "SOL-1")
    tiered = pmm.put(f"/api/solutions/{one['id']}/tier", json={"tier_key": "tier_big"}).json()
    assert tiered["last_import_id"] == second["import_id"]  # the other solution routes carry it too
    listed_by_hand = [s for s in pmm.get("/api/solutions").json() if s["name"] == "Made by hand"]
    assert listed_by_hand[0]["last_import_id"] is None


def test_the_launch_import_response_names_the_import_and_a_no_change_import_has_none(
    login_as: LoginAs,
) -> None:
    pmm = login_as("pmm")
    launch_id, import_id = first_import(pmm, row(1))

    again = do_import(pmm, export(row(1)), existing_group(launch_id), 1)

    assert import_id and again["import_id"] is None
    assert [u["unchanged"] for u in again["solutions_updated"]] == [True]
    assert len(pmm.get(f"/api/launches/{launch_id}/imports").json()) == 1
