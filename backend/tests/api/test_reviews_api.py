"""Reviewing a draft over HTTP (S36, ADR-0010): ``POST /api/asset-versions/{id}/review``,
``GET /api/solutions/{id}/assets/{key}/reviews`` and what a decision does to the asset, the board and the
pack.

The app runs on ``catalog_min`` with approver roles the dev users hold (``pmm`` approves gate one, so the
``brief``; ``enablement`` gate two, so ``deep_dive``; ``pmm`` and ``enablement`` the tier decider) and
``MockLLM`` (invariant 8). The service's own rules (the order of the checks, the transition table, the audit
event) are in ``tests/service/test_reviews.py``: this file is what a client sees."""

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

LoginAs = Callable[..., TestClient]
MISSING_ID = "99999999-9999-4999-8999-999999999999"
NOTE = {"text": "Agents can pause and resume a call recording."}


@pytest.fixture
def settings(settings: Settings, dev_role_catalog_dir: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": dev_role_catalog_dir})


def _work(settings: Settings, times: int) -> None:
    llm = MockLLM()
    for _ in range(times):
        run_worker(settings, llm_client=llm, once=True)


@pytest.fixture
def drafted(login_as: LoginAs, settings: Settings) -> dict[str, str]:
    """A solution in a launch at ``tier_big`` with all three drafts made. Returns the IDs the tests use."""
    pmm = login_as("pmm")
    launch = pmm.post("/api/launches", json={"name": "R1.2027"}).json()["launch"]
    made = pmm.post(f"/api/launches/{launch['id']}/solutions", json={"name": "Recording pause"})
    assert made.status_code == 201, made.text
    solution_id = made.json()["id"]
    path = f"/api/solutions/{solution_id}"
    assert pmm.post(f"{path}/notes", json=NOTE).status_code == 201
    assert pmm.put(f"{path}/tier", json={"tier_key": "tier_big"}).status_code == 200
    assert pmm.post(f"{path}/generate", json={}).status_code == 202
    _work(settings, 3)
    return {
        "launch_id": launch["id"],
        "solution_id": solution_id,
        "brief": pmm.get(f"{path}/assets/brief").json()["asset"]["latest"]["id"],
        "deep_dive": pmm.get(f"{path}/assets/deep_dive").json()["asset"]["latest"]["id"],
    }


def _review(client: TestClient, version_id: str, decision: str, comment: str | None = None) -> Any:
    body: dict[str, Any] = {"decision": decision}
    if comment is not None:
        body["comment"] = comment
    return client.post(f"/api/asset-versions/{version_id}/review", json=body)


def _cell(client: TestClient, ids: dict[str, str], asset_key: str) -> dict[str, Any]:
    board = client.get(f"/api/launches/{ids['launch_id']}/board").json()
    [cell] = [c for c in board["cells"] if c["asset_key"] == asset_key]
    return cell


# ---------------------------------------------------------------------------------------- who may decide
def test_the_approver_role_approves_and_the_response_names_who_and_when(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")

    done = _review(priya, drafted["brief"], "approve")

    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["state"], body["label"]) == ("approved", "Approved")
    assert body["decided_by"]["display_name"] == "Priya Marketing"
    assert body["decided_by"]["id"] == priya.get("/api/auth/me").json()["id"]
    assert body["decided_at"]


def test_a_person_without_the_assets_approver_role_gets_403_naming_the_role(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    peyton = login_as("enablement")  # approves classify on this catalog, not the brief

    refused = _review(peyton, drafted["brief"], "approve")

    assert refused.status_code == 403
    assert "Product marketing" in refused.json()["detail"]
    after = login_as("pmm").get(f"/api/solutions/{drafted['solution_id']}/assets/brief").json()
    assert after["asset"]["review_state"] == "ready_for_review"  # nothing was stored


@pytest.mark.parametrize("role", ["admin", "viewer", "enablement"])
def test_an_administrator_a_viewer_and_the_wrong_role_cannot_approve(
    role: str, login_as: LoginAs, drafted: dict[str, str]
) -> None:
    """Invariant 4: an administrator is not an approver unless they also hold the role."""
    assert _review(login_as(role), drafted["brief"], "approve").status_code == 403


def test_the_other_gates_role_approves_the_other_gates_asset(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    assert _review(login_as("pmm"), drafted["deep_dive"], "approve").status_code == 403
    assert _review(login_as("enablement"), drafted["deep_dive"], "approve").status_code == 200


def test_signing_in_is_required_and_so_is_the_csrf_header(
    client: TestClient, login_as: LoginAs, drafted: dict[str, str]
) -> None:
    body = {"decision": "approve"}
    assert client.post(f"/api/asset-versions/{drafted['brief']}/review", json=body).status_code in (401, 403)
    no_csrf = login_as("pmm", csrf=False)
    assert no_csrf.post(f"/api/asset-versions/{drafted['brief']}/review", json=body).status_code == 403


# --------------------------------------------------------------------------------- what is refused and why
def test_an_unknown_version_is_a_404(login_as: LoginAs, drafted: dict[str, str]) -> None:
    assert _review(login_as("pmm"), MISSING_ID, "approve").status_code == 404


def test_asking_for_changes_needs_a_comment(login_as: LoginAs, drafted: dict[str, str]) -> None:
    priya = login_as("pmm")
    for decision in ("request_changes", "reopen"):
        assert _review(priya, drafted["brief"], decision).status_code == 422
        assert _review(priya, drafted["brief"], decision, "   ").status_code == 422
    # the refusals stored nothing
    assert priya.get(f"/api/solutions/{drafted['solution_id']}/assets/brief/reviews").json() == []


def test_an_unknown_decision_is_a_422(login_as: LoginAs, drafted: dict[str, str]) -> None:
    assert _review(login_as("pmm"), drafted["brief"], "publish").status_code == 422


def test_a_decision_the_state_does_not_allow_is_a_409(login_as: LoginAs, drafted: dict[str, str]) -> None:
    priya = login_as("pmm")
    assert (
        _review(priya, drafted["brief"], "reopen", "Not yet approved").status_code == 409
    )  # nothing to reopen
    assert _review(priya, drafted["brief"], "approve").status_code == 200
    assert _review(priya, drafted["brief"], "approve").status_code == 409  # already approved
    assert _review(priya, drafted["brief"], "request_changes", "Too late").status_code == 409


def test_only_the_latest_draft_can_be_decided_on(
    login_as: LoginAs, settings: Settings, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")
    path = f"/api/solutions/{drafted['solution_id']}"
    assert (
        priya.post(f"{path}/generate", json={"asset_keys": ["brief"], "regenerate": True}).status_code == 202
    )
    _work(settings, 1)

    stale = _review(priya, drafted["brief"], "approve")

    assert stale.status_code == 409
    newest = priya.get(f"{path}/assets/brief").json()["asset"]["latest"]["id"]
    assert newest != drafted["brief"]
    assert _review(priya, newest, "approve").status_code == 200


def test_a_draft_being_made_cannot_be_decided_on(login_as: LoginAs, drafted: dict[str, str]) -> None:
    priya = login_as("pmm")
    path = f"/api/solutions/{drafted['solution_id']}"
    assert (
        priya.post(f"{path}/generate", json={"asset_keys": ["brief"], "regenerate": True}).status_code == 202
    )  # queued, not run

    assert _review(priya, drafted["brief"], "approve").status_code == 409


# ------------------------------------------------------------------------------ the history and the asset
def test_the_history_lists_every_decision_oldest_first_with_who_and_comment(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")
    assert (
        _review(
            priya, drafted["brief"], "request_changes", "Name the contact center in the opening."
        ).status_code
        == 200
    )

    history = priya.get(f"/api/solutions/{drafted['solution_id']}/assets/brief/reviews")

    assert history.status_code == 200
    [entry] = history.json()
    assert (entry["version"], entry["decision"]) == (1, "request_changes")
    assert entry["comment"] == "Name the contact center in the opening."
    assert entry["reviewer"]["display_name"] == "Priya Marketing"
    assert entry["reviewer"]["role_labels"] == ["Product marketing"]


def test_anyone_who_can_read_the_solution_reads_its_history_and_a_missing_one_is_a_404(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    assert _review(login_as("pmm"), drafted["brief"], "approve").status_code == 200
    for role in ("viewer", "enablement", "admin"):
        seen = login_as(role).get(f"/api/solutions/{drafted['solution_id']}/assets/brief/reviews")
        assert [e["decision"] for e in seen.json()] == ["approve"]
    missing = login_as("pmm").get(f"/api/solutions/{MISSING_ID}/assets/brief/reviews")
    assert missing.status_code == 404


def test_an_asset_with_no_decisions_has_an_empty_history(login_as: LoginAs, drafted: dict[str, str]) -> None:
    empty = login_as("viewer").get(f"/api/solutions/{drafted['solution_id']}/assets/brief/reviews")
    assert empty.status_code == 200 and empty.json() == []


def test_the_asset_and_its_versions_carry_the_review_state(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")
    path = f"/api/solutions/{drafted['solution_id']}"
    before = priya.get(f"{path}/assets/brief").json()["asset"]
    assert (before["review_state"], before["reviewed_by"], before["reviewed_at"]) == (
        "ready_for_review",
        None,
        None,
    )

    assert _review(priya, drafted["brief"], "approve").status_code == 200

    asset = priya.get(f"{path}/assets/brief").json()["asset"]
    assert asset["review_state"] == "approved"
    assert asset["reviewed_by"]["display_name"] == "Priya Marketing"
    assert asset["latest"]["review_state"] == "approved"
    listed = {item["asset_key"]: item for item in priya.get(f"{path}/assets").json()}
    assert listed["brief"]["review_state"] == "approved"
    assert listed["deep_dive"]["review_state"] == "ready_for_review"  # another asset, another state


def test_the_asset_says_who_may_review_it_and_whether_the_asker_may_now(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    """S38b: the viewer never compares roles. The asset names the approver roles (with labels) and answers
    `can_review` for the signed-in person: the role, and a decision open on the latest draft."""
    path = f"/api/solutions/{drafted['solution_id']}"

    def asset(client: TestClient, key: str = "brief") -> dict[str, Any]:
        return client.get(f"{path}/assets/{key}").json()["asset"]

    priya, peyton = login_as("pmm"), login_as("enablement")
    seen = asset(priya)
    assert [role["key"] for role in seen["approver_roles"]] == ["pmm"]
    assert seen["approver_roles"][0]["label"] == "Product marketing"
    assert seen["can_review"] is True
    # the same asset for people who may not: the roles are named, `can_review` is false
    for role in ("enablement", "admin", "viewer"):
        other = asset(login_as(role))
        assert other["approver_roles"] == seen["approver_roles"]
        assert other["can_review"] is False
    assert asset(peyton, "classify")["can_review"] is True  # Peyton does hold classify's role

    # a decision still open on an approved draft (reopen), none once changes were requested
    assert _review(priya, drafted["brief"], "approve").status_code == 200
    assert asset(priya)["can_review"] is True
    assert _review(priya, drafted["brief"], "reopen", "Wrong audience.").status_code == 200
    assert _review(priya, drafted["brief"], "request_changes", "Shorter.").status_code == 200
    assert asset(priya)["can_review"] is False  # nothing to decide until there is a new draft


def test_the_asset_list_carries_the_same_review_fields(login_as: LoginAs, drafted: dict[str, str]) -> None:
    listed = {
        item["asset_key"]: item
        for item in login_as("pmm").get(f"/api/solutions/{drafted['solution_id']}/assets").json()
    }
    assert listed["brief"]["can_review"] is True and listed["classify"]["can_review"] is True
    assert listed["deep_dive"]["can_review"] is False  # another gate's role
    assert [role["key"] for role in listed["deep_dive"]["approver_roles"]] == ["enablement"]


def test_a_new_draft_starts_ready_for_review_even_after_an_approval(
    login_as: LoginAs, settings: Settings, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")
    path = f"/api/solutions/{drafted['solution_id']}"
    assert _review(priya, drafted["brief"], "approve").status_code == 200
    assert (
        priya.post(f"{path}/generate", json={"asset_keys": ["brief"], "regenerate": True}).status_code == 202
    )
    _work(settings, 1)

    asset = priya.get(f"{path}/assets/brief").json()
    assert asset["asset"]["review_state"] == "ready_for_review"
    assert [v["review_state"] for v in asset["older_versions"]] == ["approved"]  # the old one keeps its own


def test_reviewing_queues_no_job_and_calls_no_model(login_as: LoginAs, drafted: dict[str, str]) -> None:
    """Invariant 2: a decision never starts drafting."""
    priya = login_as("pmm")
    path = f"/api/solutions/{drafted['solution_id']}"
    jobs_before = priya.get(f"{path}/jobs").json()

    assert _review(priya, drafted["brief"], "request_changes", "Shorter, please.").status_code == 200

    assert priya.get(f"{path}/jobs").json() == jobs_before


# ---------------------------------------------------------------------------------- the board and the pack
def test_the_board_shows_the_status_who_decided_and_whether_the_viewer_may_review(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    priya, peyton = login_as("pmm"), login_as("enablement")
    first = _cell(priya, drafted, "brief")
    assert (first["status"], first["can_review"], first["reviewed_by"]) == ("ready_for_review", True, None)
    assert _cell(peyton, drafted, "brief")["can_review"] is False  # Peyton does not hold the brief's role
    assert _cell(login_as("viewer"), drafted, "brief")["can_review"] is False

    assert _review(priya, drafted["brief"], "approve").status_code == 200

    approved = _cell(priya, drafted, "brief")
    assert (approved["status"], approved["label"]) == ("approved", "Approved")
    assert approved["reviewed_by"]["display_name"] == "Priya Marketing"
    assert approved["reviewed_at"]
    assert approved["can_review"] is True  # an approval can be reopened by the same role


def test_a_request_for_changes_shows_on_the_board_and_a_new_draft_takes_it_off(
    login_as: LoginAs, settings: Settings, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")
    assert _review(priya, drafted["brief"], "request_changes", "Add the audience.").status_code == 200
    changes = _cell(priya, drafted, "brief")
    assert (changes["status"], changes["label"]) == ("changes_requested", "Changes requested")
    assert changes["can_review"] is False  # nothing to decide until there is a new draft

    path = f"/api/solutions/{drafted['solution_id']}"
    assert (
        priya.post(f"{path}/generate", json={"asset_keys": ["brief"], "regenerate": True}).status_code == 202
    )
    _work(settings, 1)

    assert _cell(priya, drafted, "brief")["status"] == "ready_for_review"


def test_readiness_counts_approved_cells_as_done_and_ready_for_my_review_per_person(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    priya, peyton = login_as("pmm"), login_as("enablement")

    def summary(client: TestClient) -> dict[str, Any]:
        board = client.get(f"/api/launches/{drafted['launch_id']}/board").json()
        return board["summary"]

    before = summary(priya)
    assert (before["done"], before["percent_done"]) == (0, 0)
    assert before["ready_for_my_review"] == 2  # the brief and classify: the two assets Priya's role approves
    assert summary(peyton)["ready_for_my_review"] == 2  # classify and the deep dive
    assert summary(login_as("viewer"))["ready_for_my_review"] == 0

    assert _review(priya, drafted["brief"], "approve").status_code == 200

    after = summary(priya)
    assert after["done"] == 1 and after["percent_done"] == 33
    assert after["ready_for_my_review"] == 1
    counts = {item["status"]: item["count"] for item in after["counts_by_status"]}
    assert counts["approved"] == 1 and counts["ready_for_review"] == 2

    listed = priya.get("/api/launches").json()
    [item] = [launch for launch in listed if launch["id"] == drafted["launch_id"]]
    assert item["readiness"]["done"] == 1


def test_the_pack_says_approved_only_for_an_approved_asset_and_names_who_approved(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")
    path = f"/api/solutions/{drafted['solution_id']}"
    assert _review(priya, drafted["brief"], "approve").status_code == 200

    summary = priya.get(f"{path}/pack/summary").json()
    by_status = {item["status"]: item["count"] for item in summary["by_status"]}
    assert by_status == {"approved": 1, "draft_not_approved": 2}
    assert {item["status"]: item["label"] for item in summary["by_status"]} == {
        "approved": "Approved",
        "draft_not_approved": "Draft, not approved",
    }

    pack = priya.get(f"{path}/pack")
    assert pack.status_code == 200
    with zipfile.ZipFile(io.BytesIO(pack.content)) as archive:
        names = archive.namelist()
        [manifest_name] = [n for n in names if n.endswith("manifest.json")]
        manifest = json.loads(archive.read(manifest_name))
        files = {
            name: archive.read(name).decode("utf-8", "replace") for name in names if name.endswith(".md")
        }
    statuses = {asset["asset_key"]: asset["status"] for asset in manifest["assets"]}
    assert statuses == {
        "brief": "approved",
        "classify": "draft_not_approved",
        "deep_dive": "draft_not_approved",
    }
    assert manifest["status"] == "draft_not_approved"  # the pack is approved only when every asset is
    [brief_md] = [text for name, text in files.items() if name.endswith("brief.md")]
    assert brief_md.startswith("> Approved by Priya Marketing,")
    [deep_md] = [text for name, text in files.items() if name.endswith("deep-dive.md")]
    assert deep_md.startswith("> Draft, not approved")


def test_a_pack_is_approved_when_every_asset_is_and_nothing_is_missing(
    login_as: LoginAs, drafted: dict[str, str]
) -> None:
    priya = login_as("pmm")
    path = f"/api/solutions/{drafted['solution_id']}"
    classify = priya.get(f"{path}/assets/classify").json()["asset"]["latest"]["id"]
    assert _review(priya, drafted["brief"], "approve").status_code == 200
    assert _review(login_as("enablement"), classify, "approve").status_code == 200
    assert _review(login_as("enablement"), drafted["deep_dive"], "approve").status_code == 200

    summary = priya.get(f"{path}/pack/summary").json()

    assert [(item["status"], item["count"]) for item in summary["by_status"] if item["count"]] == [
        ("approved", 3)
    ]
