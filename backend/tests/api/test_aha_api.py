"""``POST /api/aha/preview`` and ``POST /api/aha/import``: who may call them, what is refused and what
happens to the data. The app runs on ``catalog_min`` with a small Aha! upload limit and an alias file of its
own (``facts.summary`` is the one catalog key it tags)."""

import csv
import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from gtm_studio.settings import Settings

CSRF = {"X-Requested-With": "gtm-studio"}
LIMIT = 4_000
HEADERS = ["Solution name", "Solution description", "Colour", "Solution comments"]
ROW = ["Alpha", "A guided setup.", "Blue", "Ask legal first"]
ALIASES = """\
row_name: [Solution name]
concepts:
  - {context_key: facts.summary, aliases: [Solution description]}
ignore_columns: ['(?:.* )?comments?']
"""

LoginAs = Callable[..., TestClient]


@pytest.fixture
def settings(settings: Settings, tmp_path: Path) -> Settings:
    aliases = tmp_path / "aha_columns.yaml"
    aliases.write_text(ALIASES, encoding="utf-8")
    return settings.model_copy(update={"aha_max_file_bytes": LIMIT, "aha_columns_path": aliases})


def csv_bytes(headers: list[str] = HEADERS, *rows: list[str]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows or [ROW])
    return out.getvalue().encode()


def preview(client: TestClient, data: bytes | None = None, name: str = "export.csv", **query: Any) -> Any:
    files = {"file": (name, data if data is not None else csv_bytes(), "text/csv")}
    return client.post("/api/aha/preview", files=files, params=query)


def do_import(client: TestClient, blob_key: str, **body: Any) -> Any:
    return client.post("/api/aha/import", json={"blob_key": blob_key, "sheet": "CSV", "row_index": 0, **body})


def blob_files(settings: Settings) -> list[Path]:
    root = settings.storage_dir / "blobs"
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


# ------------------------------------------------------------------ who may call it
def test_both_endpoints_need_a_session(client: TestClient) -> None:
    files = {"file": ("export.csv", csv_bytes())}

    assert client.post("/api/aha/preview", files=files, headers=CSRF).status_code == 401
    assert (
        client.post(
            "/api/aha/import", json={"blob_key": "x", "sheet": "CSV", "row_index": 0}, headers=CSRF
        ).status_code
        == 401
    )


def test_a_viewer_gets_403_on_both_and_nothing_is_stored(login_as: LoginAs, settings: Settings) -> None:
    pmm, viewer = login_as("pmm"), login_as("viewer")
    blob_key = preview(pmm).json()["blob_key"]

    assert preview(viewer).status_code == 403
    assert do_import(viewer, blob_key).status_code == 403
    assert len(blob_files(settings)) == 1  # only the pmm's upload
    assert pmm.get("/api/solutions").json() == []


def test_a_request_without_the_csrf_header_is_refused(login_as: LoginAs) -> None:
    assert preview(login_as("pmm", csrf=False)).status_code == 403


# ------------------------------------------------------------------ preview
def test_a_preview_describes_the_sheets_and_how_the_columns_are_read(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    response = preview(pmm, csv_bytes(HEADERS, ROW, ["Beta", "", "Red", ""]))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sheets"] == [
        {
            "name": "CSV",
            "row_count": 2,
            "columns": HEADERS,
            "rows": [{"index": 0, "label": "Alpha"}, {"index": 1, "label": "Beta"}],
            "missing_required": [],
        }
    ]
    selected = body["selected"]
    assert (selected["sheet"], selected["row"], selected["label"], selected["tier_hint"]) == (
        "CSV",
        0,
        "Alpha",
        None,
    )
    assert [(c["header"], c["role"], c["context_key"]) for c in selected["columns"]] == [
        ("Solution name", "passed_through", None),
        ("Solution description", "recognised", "facts.summary"),
        ("Colour", "passed_through", None),
        ("Solution comments", "ignored", None),
    ]


def test_a_preview_can_be_asked_for_another_sheet_and_row(login_as: LoginAs) -> None:
    pmm = login_as("pmm")

    body = preview(pmm, csv_bytes(HEADERS, ROW, ["Beta", "", "Red", ""]), sheet="CSV", row=1).json()

    assert body["selected"]["row"] == 1
    assert body["selected"]["label"] == "Beta"
    assert [c["has_value"] for c in body["selected"]["columns"]] == [True, False, True, False]


def test_a_preview_names_a_missing_sheet_or_row_and_stores_nothing(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")

    assert preview(pmm, sheet="Nope").status_code == 422
    assert preview(pmm, row=9).status_code == 422
    assert blob_files(settings) == []


# ------------------------------------------------------------------ files that are refused
def test_a_file_over_the_aha_upload_limit_is_413_and_not_stored(
    login_as: LoginAs, settings: Settings
) -> None:
    pmm = login_as("pmm")

    response = preview(pmm, csv_bytes(HEADERS, ["Alpha", "x" * (LIMIT + 10), "", ""]))

    assert response.status_code == 413
    assert "larger than" in response.json()["detail"]
    assert blob_files(settings) == []


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("report.pdf", b"%PDF-1.4 not an export"),
        ("notes.txt", b"Solution name\nAlpha\n"),
        ("export.xlsx", b"Solution name,Colour\nAlpha,Blue\n"),
        ("program.csv", b"MZ\x90\x00\x03\x00\x00\x00"),
        ("empty.csv", b""),
        ("blank.csv", b"\n , \n"),
    ],
)
def test_a_file_that_is_not_an_export_is_422_with_a_clear_message(
    login_as: LoginAs, settings: Settings, name: str, data: bytes
) -> None:
    response = preview(login_as("pmm"), data, name)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert blob_files(settings) == []


def test_a_broken_alias_file_is_a_422_that_names_it(login_as: LoginAs, settings: Settings) -> None:
    settings.aha_columns_file.write_text("surprise: 1\n", encoding="utf-8")

    response = preview(login_as("pmm"))

    assert response.status_code == 422
    assert "aha_columns.yaml is invalid" in response.json()["detail"]


# ------------------------------------------------------------------ import
def test_an_import_creates_a_solution_with_the_rows_facts_and_leaves_the_tier_alone(
    login_as: LoginAs,
) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]

    response = do_import(pmm, blob_key)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created_solution"] is True
    assert body["added"] == ["F:aha.solution_name", "F:aha.solution_description", "F:aha.colour"]
    assert (body["changed"], body["unchanged"], body["tier_hint"]) == ([], [], None)
    assert body["source"]["kind"] == "aha_file"
    solution = pmm.get(f"/api/solutions/{body['solution_id']}").json()
    assert (solution["name"], solution["tier_key"]) == ("Alpha", None)
    listed = pmm.get(f"/api/solutions/{body['solution_id']}/facts").json()
    assert {f["keypath"]: (f["label"], f["value"], f["context_key"]) for f in listed} == {
        "aha.solution_name": ("Solution name", "Alpha", None),
        "aha.solution_description": ("Solution description", "A guided setup.", "facts.summary"),
        "aha.colour": ("Colour", "Blue", None),
    }


def test_importing_again_into_the_solution_reports_everything_unchanged(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]
    first = do_import(pmm, blob_key).json()

    again = do_import(pmm, blob_key, solution_id=first["solution_id"]).json()

    assert (again["added"], again["changed"], again["source"], again["created_solution"]) == (
        [],
        [],
        None,
        False,
    )
    assert again["unchanged"] == first["added"]


def test_include_and_exclude_choose_the_columns(login_as: LoginAs) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]

    body = do_import(pmm, blob_key, include_ignored=["Solution comments"], exclude=["Colour"]).json()

    assert body["added"] == ["F:aha.solution_name", "F:aha.solution_description", "F:aha.solution_comments"]


def test_another_persons_blob_key_is_404_and_creates_nothing(login_as: LoginAs) -> None:
    pmm, product = login_as("pmm"), login_as("product")
    blob_key = preview(pmm).json()["blob_key"]

    response = do_import(product, blob_key)

    assert response.status_code == 404
    assert response.json() == {"detail": "no such upload"}
    assert product.get("/api/solutions").json() == []


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        ({"sheet": "Nope"}, 422, "no such sheet"),
        ({"row_index": 7}, 422, "no such row"),
        ({"exclude": ["Nope"]}, 422, "column named"),
        ({"solution_id": "99999999-9999-4999-8999-999999999999"}, 404, "no such solution"),
        ({"row_index": -1}, 422, None),  # the schema refuses it before any service runs
        (
            {"exclude": ["H" * 151]},
            422,
            None,
        ),  # the reader clips headers to 150, so no column has a longer name
        ({"blob_key": ""}, 422, None),
    ],
)
def test_an_import_that_names_something_missing_is_refused(
    login_as: LoginAs, body: dict[str, Any], status: int, message: str | None
) -> None:
    pmm = login_as("pmm")
    blob_key = preview(pmm).json()["blob_key"]
    request = {"blob_key": blob_key, "sheet": "CSV", "row_index": 0, **body}

    response = pmm.post("/api/aha/import", json=request)

    assert response.status_code == status, response.text
    if message is not None:
        assert message in response.json()["detail"]
    assert pmm.get("/api/solutions").json() == []


def test_the_activity_log_shows_the_upload_once_however_often_it_is_previewed(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    blob_key = preview(pmm).json()["blob_key"]
    preview(pmm, row=0)

    events = admin.get("/api/activity", params={"action_prefix": "import.aha_uploaded"}).json()["items"]

    assert len(events) == 1
    assert events[0]["entity_type"] == "aha_upload"
    assert events[0]["details"]["blob_key"] == blob_key


def test_the_activity_log_shows_the_import_with_counts_and_no_cell_text(login_as: LoginAs) -> None:
    pmm, admin = login_as("pmm"), login_as("admin")
    blob_key = preview(pmm).json()["blob_key"]
    solution_id = do_import(pmm, blob_key).json()["solution_id"]

    events = admin.get("/api/activity", params={"entity_type": "solution", "entity_id": solution_id}).json()

    imported = next(e for e in events["items"] if e["action"] == "import.aha_row_imported")
    assert imported["details"]["added"] == 3
    assert imported["actor_user_id"] is not None
    assert not any(cell in str(imported["details"]) for cell in ROW)
