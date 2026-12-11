"""``POST /api/aha/launch-preview`` and ``POST /api/aha/launch-import`` (S17b, ADR-0010): who may call them,
the error body that names the missing columns, and one import from a real-shaped file end to end. The app
runs on ``catalog_min`` with the shipped ``config/aha_columns.yaml`` (Solution ID and Solution reference #
required) and ``config/launch_naming.yaml``."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

FIXTURES = Path(__file__).parent.parent / "fixtures" / "aha"
CSRF = {"X-Requested-With": "gtm-studio"}
LoginAs = Callable[..., TestClient]


def preview(client: TestClient, name: str = "launch_groups.csv", **query: Any) -> Any:
    files = {"file": (name, (FIXTURES / name).read_bytes(), "text/csv")}
    return client.post("/api/aha/launch-preview", files=files, params=query)


def do_import(client: TestClient, blob_key: str, groups: list[Any], rows: list[Any], **body: Any) -> Any:
    payload = {"blob_key": blob_key, "sheet": "CSV", "groups": groups, "rows": rows, **body}
    return client.post("/api/aha/launch-import", json=payload)


def create_group(value: str, name: str | None = None) -> dict[str, Any]:
    return {"aha_value": value, "target": {"create": {"name": name or value}}}


# ------------------------------------------------------------------ who may call them
def test_both_endpoints_need_a_session(client: TestClient) -> None:
    files = {"file": ("export.csv", (FIXTURES / "launch_groups.csv").read_bytes())}

    assert client.post("/api/aha/launch-preview", files=files, headers=CSRF).status_code == 401
    body = {"blob_key": "x", "sheet": "CSV", "groups": [], "rows": []}
    assert client.post("/api/aha/launch-import", json=body, headers=CSRF).status_code == 401


def test_a_viewer_gets_403_on_both(login_as: LoginAs) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    blob_key = preview(pmm).json()["blob_key"]

    assert preview(viewer).status_code == 403
    assert do_import(viewer, blob_key, [], []).status_code == 403
    assert pmm.get("/api/solutions").json() == []


def test_a_request_without_the_csrf_header_is_refused(login_as: LoginAs) -> None:
    client = login_as("pmm", csrf=False)
    files = {"file": ("export.csv", (FIXTURES / "launch_groups.csv").read_bytes())}

    assert client.post("/api/aha/launch-preview", files=files).status_code == 403


def test_the_page_size_is_capped(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    assert preview(pmm, page_size=201).status_code == 422
    assert preview(pmm, page=0).status_code == 422


# ------------------------------------------------------------------ a file without the identifier columns
@pytest.mark.parametrize("path", ["/api/aha/preview", "/api/aha/launch-preview"])
def test_a_file_without_the_identifier_columns_is_422_naming_what_to_add(
    login_as: LoginAs, path: str
) -> None:
    pmm = login_as("pmm")
    files = {"file": ("missing_ids.csv", (FIXTURES / "missing_ids.csv").read_bytes(), "text/csv")}

    response = pmm.post(path, files=files)

    assert response.status_code == 422
    body = response.json()
    assert "Solution ID" in body["detail"] and "Solution reference #" in body["detail"]
    assert body["missing_required"] == ["Solution ID", "Solution reference #"]
    assert body["expected_headers"] == {
        "solution_id": ["Solution ID"],
        "solution_reference": ["Solution reference #"],
    }


# ------------------------------------------------------------------ preview, then import
def test_a_preview_groups_the_rows_by_launch_and_offers_a_target_for_each(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    response = preview(pmm)

    assert response.status_code == 200
    body = response.json()
    assert body["sheet"] == "CSV" and body["total_rows"] == 8 and body["page"] == 1
    groups = {g["normalized"]: g for g in body["groups"]}
    assert groups["r1.2027"]["row_count"] == 3 and groups["r1.2027"]["conforms"] is True
    assert groups["r1.2027"]["default_target"] == {"create": {"name": "R1.2027", "target_date": None}}
    assert groups["parking lot"]["default_target"] == "skip"
    assert groups["parking lot"]["match"]["kind"] == "non_launch"
    assert [r["match"] for r in body["rows"]] == ["new"] * 8
    assert body["rows"][0]["aha_solution_id"] == "7100000000000000001"
    assert body["blob_key"]


def test_an_import_creates_the_launches_and_solutions_and_the_user_owns_the_launch(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]
    groups = [
        create_group("R1.2027"),
        create_group("R2.2027"),
        {"aha_value": "Parking lot", "target": "skip"},
    ]
    rows = [{"index": i} for i in range(8)]

    response = do_import(pmm, blob_key, groups, rows)

    assert response.status_code == 200
    done = response.json()
    assert [x["name"] for x in done["launches_created"]] == ["R1.2027", "R2.2027"]
    assert len(done["solutions_created"]) == 4  # R1 x3 + R2 x1
    # "R1 2027" and the blank value have no group choice, the pattern-breaking name has none either, and
    # "Parking lot" is skipped by choice: each is listed with its reason, none is an error.
    assert {s["index"] for s in done["skipped"]} == {2, 3, 4, 5}
    assert done["solutions_updated"] == [] and done["solutions_moved"] == [] and done["tiers_set"] == []
    launches = pmm.get("/api/launches").json()
    assert sorted(x["name"] for x in launches) == ["R1.2027", "R2.2027"]
    assert len(pmm.get("/api/solutions").json()) == 4


def test_importing_the_same_file_again_changes_nothing_and_says_so(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]
    rows = [{"index": i} for i in (0, 1, 6)]  # the three rows that name R1.2027
    first = do_import(pmm, blob_key, [create_group("R1.2027")], rows).json()
    launch_id = first["launches_created"][0]["launch_id"]

    shown = preview(pmm).json()
    again = do_import(pmm, blob_key, [{"aha_value": "R1.2027", "target": {"launch_id": launch_id}}], rows)

    assert [shown["rows"][i]["match"] for i in (0, 1, 6)] == ["unchanged"] * 3
    done = again.json()
    assert done["launches_created"] == [] and done["solutions_created"] == []
    assert [u["unchanged"] for u in done["solutions_updated"]] == [True, True, True]
    assert len(pmm.get("/api/solutions").json()) == 3


def test_a_stranger_to_the_launch_gets_404_and_the_launch_is_not_revealed(login_as: LoginAs) -> None:
    pmm, product = login_as("pmm"), login_as("product")
    blob_key = preview(pmm).json()["blob_key"]
    launch_id = do_import(pmm, blob_key, [create_group("R1.2027")], [{"index": 0}]).json()[
        "launches_created"
    ][0]["launch_id"]
    theirs = preview(product).json()["blob_key"]

    response = do_import(
        product, theirs, [{"aha_value": "R1.2027", "target": {"launch_id": launch_id}}], [{"index": 0}]
    )

    assert response.status_code == 404
    assert launch_id not in response.text
    assert preview(product, launch_id=launch_id).status_code == 404


def test_another_persons_blob_key_is_404(login_as: LoginAs) -> None:
    pmm, product = login_as("pmm"), login_as("product")
    blob_key = preview(pmm).json()["blob_key"]

    assert do_import(product, blob_key, [], []).status_code == 404


def test_a_request_that_names_a_missing_sheet_or_row_is_422(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]

    assert do_import(pmm, blob_key, [], [], sheet="Nope").status_code == 422
    assert do_import(pmm, blob_key, [create_group("R1.2027")], [{"index": 99}]).status_code == 422
    assert pmm.get("/api/launches").json() == []


def test_a_malformed_target_is_422(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]

    bad = {"aha_value": "R1.2027", "target": {"launch_id": "x", "create": {"name": "y"}}}
    assert do_import(pmm, blob_key, [bad], [{"index": 0}]).status_code == 422
    assert do_import(pmm, blob_key, [{"aha_value": "R1.2027", "target": "merge"}], []).status_code == 422


def test_the_import_starts_no_generation_and_the_activity_log_has_counts_only(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    blob_key = preview(pmm).json()["blob_key"]

    do_import(pmm, blob_key, [create_group("R1.2027")], [{"index": 0}, {"index": 1}])

    solution_id = pmm.get("/api/solutions").json()[0]["id"]
    assert pmm.get(f"/api/solutions/{solution_id}/jobs").json() == []
    events = admin.get("/api/activity", params={"limit": 200}).json()["items"]
    mine = next(e for e in events if e["action"] == "import.launch_rows")
    assert mine["actor_display"] == "Priya Marketing"
    assert mine["details"]["solutions_created"] == 2 and "Guided setup" not in str(mine["details"])
