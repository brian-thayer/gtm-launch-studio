"""``domain/readiness.py`` (S32c): the status of a cell, the counts over cells, the board's columns and the
approver coverage. Pure, on hand-made plan items and the loaded ``catalog_min`` (gates ``gate_one`` and
``gate_two``, approver roles ``role_a`` and ``role_b``)."""

from datetime import UTC, datetime

import pytest

from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.jobs import JobStatus
from gtm_studio.domain.planner import PlanItem, PlanStatus
from gtm_studio.domain.readiness import (
    DONE_STATUSES,
    NO_TIER_LABEL,
    STATUS_LABELS,
    STATUS_ORDER,
    Cell,
    CellStatus,
    Column,
    JobInfo,
    Readiness,
    VersionInfo,
    approver_coverage,
    asset_order,
    board_columns,
    can_review,
    cell_status,
    summarize,
    summarize_by_role,
    summarize_by_tier,
)
from gtm_studio.domain.review import Decision, ReviewRecord

AT = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def item(key: str = "brief", status: PlanStatus = "plannable", *, foundation: bool = False) -> PlanItem:
    return PlanItem(key, key.title(), "internal", "generic_doc", "gate_one", foundation, (), status)


def version(key: str = "brief", n: int = 1, by: str | None = "user-1") -> VersionInfo:
    return VersionInfo("sol-1", key, f"version-{n}", n, by, AT)


def job(status: JobStatus) -> JobInfo:
    return JobInfo(status)


def cell(status: CellStatus, key: str = "brief") -> Cell:
    return Cell(key, status)


def decision(what: Decision, n: int = 1, by: str = "reviewer-1") -> ReviewRecord:
    """The newest decision on ``version(n=n)``."""
    return ReviewRecord("review-1", f"version-{n}", n, 1, what, "A comment.", by, AT)


# ------------------------------------------------------------------ the status of one cell
@pytest.mark.parametrize(
    ("plan_status", "latest", "newest_job", "expected"),
    [
        # nothing yet
        ("plannable", None, None, CellStatus.TO_DRAFT),
        # a job in flight
        ("plannable", None, "queued", CellStatus.DRAFTING),
        ("plannable", None, "running", CellStatus.DRAFTING),
        # a failure with nothing to fall back on
        ("plannable", None, "failed", CellStatus.DRAFT_FAILED),
        # a job that succeeded but left no draft is not a draft
        ("plannable", None, "succeeded", CellStatus.TO_DRAFT),
        # a draft nobody has decided on
        ("plannable", version(), None, CellStatus.READY_FOR_REVIEW),
        ("plannable", version(), "succeeded", CellStatus.READY_FOR_REVIEW),
        # a redraft in flight still shows as drafting: the new draft is coming
        ("plannable", version(), "queued", CellStatus.DRAFTING),
        ("plannable", version(), "running", CellStatus.DRAFTING),
        # a failed redraft leaves the earlier draft reviewable
        ("plannable", version(), "failed", CellStatus.READY_FOR_REVIEW),
        # the planner can't draft it: nothing else matters
        ("not_defined", None, None, CellStatus.NOT_AVAILABLE),
        ("family_not_supported", None, "failed", CellStatus.NOT_AVAILABLE),
        ("not_defined", version(), "running", CellStatus.NOT_AVAILABLE),
    ],
)
def test_cell_status(
    plan_status: PlanStatus, latest: VersionInfo | None, newest_job: JobStatus | None, expected: CellStatus
) -> None:
    result = cell_status(item(status=plan_status), latest, job(newest_job) if newest_job else None)

    assert result.status is expected
    assert result.label == STATUS_LABELS[expected]
    assert result.asset_key == "brief"


def test_a_cell_carries_the_draft_and_the_job_it_was_read_from() -> None:
    result = cell_status(item(), version(n=3, by="user-9"), job("failed"))

    assert (result.version, result.version_id) == (3, "version-3")
    assert (result.drafted_by_user_id, result.drafted_at) == ("user-9", AT)
    assert result.job_status == "failed"


def test_a_cell_with_no_draft_has_no_version_fields() -> None:
    result = cell_status(item(), None, None)

    assert (result.version, result.version_id, result.drafted_by_user_id, result.drafted_at) == (
        None,
        None,
        None,
        None,
    )
    assert result.job_status is None


def test_every_status_has_a_sentence_case_label_and_a_place_in_the_order() -> None:
    """S36 and S37 add statuses: this fails until each has a label, so a new one can't reach a screen bare."""
    assert set(STATUS_LABELS) == set(CellStatus) == set(STATUS_ORDER)
    for label in STATUS_LABELS.values():
        assert label == label[0].upper() + label[1:].lower() and not label.endswith(".")


# ------------------------------------------------------------------ the counts
def test_summarize_lists_every_status_in_order_with_zero_counts() -> None:
    result = summarize([cell(CellStatus.TO_DRAFT), cell(CellStatus.TO_DRAFT), cell(CellStatus.DRAFTING)])

    assert [(c.status, c.count) for c in result.counts_by_status] == [
        (CellStatus.NOT_AVAILABLE, 0),
        (CellStatus.TO_DRAFT, 2),
        (CellStatus.DRAFTING, 1),
        (CellStatus.DRAFT_FAILED, 0),
        (CellStatus.READY_FOR_REVIEW, 0),
        (CellStatus.CHANGES_REQUESTED, 0),
        (CellStatus.APPROVED, 0),
        (CellStatus.NEEDS_UPDATE, 0),
        (CellStatus.APPROVED_NEEDS_UPDATE, 0),
    ]
    assert [c.label for c in result.counts_by_status] == [STATUS_LABELS[s] for s in STATUS_ORDER]


def test_plannable_is_every_cell_but_not_available() -> None:
    result = summarize(
        [cell(CellStatus.NOT_AVAILABLE), cell(CellStatus.TO_DRAFT), cell(CellStatus.READY_FOR_REVIEW)]
    )

    assert result.plannable == 2
    assert (result.done, result.percent_done) == (0, 0)  # a draft nobody approved is not done


def test_only_an_approved_cell_is_done() -> None:
    assert {CellStatus.APPROVED} == DONE_STATUSES
    result = summarize(cell(status) for status in CellStatus)

    assert result.done == 1
    assert result.plannable == len(CellStatus) - 1  # every status but not available


def test_percent_done_is_a_whole_percent_of_plannable() -> None:
    """Approved cells over the plannable ones, rounded to a whole percent: one of three is 33."""
    cells = [cell(CellStatus.APPROVED)] + [cell(CellStatus.TO_DRAFT)] * 2 + [cell(CellStatus.NOT_AVAILABLE)]

    result = summarize(cells)

    assert (result.plannable, result.done, result.percent_done) == (3, 1, 33)


def test_no_plannable_cells_is_zero_percent_not_a_division_by_zero() -> None:
    assert summarize([]).percent_done == 0
    assert summarize([cell(CellStatus.NOT_AVAILABLE)]).percent_done == 0
    empty = Readiness.empty()
    assert (empty.plannable, empty.done, empty.percent_done) == (0, 0, 0)
    assert [c.count for c in empty.counts_by_status] == [0] * len(STATUS_ORDER)


# ------------------------------------------------------------------ the columns
def test_catalog_order_is_the_matrix_then_the_assets_it_leaves_out(catalog_min: Catalog) -> None:
    assert asset_order(catalog_min) == ["brief", "classify", "deep_dive", "extra_note", "setup_guide"]


def test_columns_are_the_union_of_the_plans_in_catalog_order(catalog_min: Catalog) -> None:
    small = [item("classify"), item("brief")]  # a plan's own order doesn't decide the columns
    big = [item("deep_dive"), item("brief"), item("setup_guide", "plannable")]

    columns = board_columns(catalog_min, [small, big])

    assert [c.asset_key for c in columns] == ["brief", "classify", "deep_dive", "setup_guide"]


def test_the_foundation_asset_comes_first_whatever_the_catalog_order(catalog_min: Catalog) -> None:
    columns = board_columns(catalog_min, [[item("brief"), item("deep_dive", foundation=True)]])

    assert [c.asset_key for c in columns] == ["deep_dive", "brief"]
    assert columns[0].foundation is True


def test_an_asset_the_catalog_doesnt_know_is_a_column_at_the_end(catalog_min: Catalog) -> None:
    ghost = PlanItem("zzz_ghost", "zzz_ghost", None, None, None, False, (), "not_defined")
    columns = board_columns(catalog_min, [[ghost, item("brief")], [item("aaa_ghost", "not_defined")]])

    assert [c.asset_key for c in columns] == ["brief", "aaa_ghost", "zzz_ghost"]
    assert (columns[2].name, columns[2].audience, columns[2].gate) == ("zzz_ghost", None, None)


def test_no_plans_no_columns(catalog_min: Catalog) -> None:
    assert board_columns(catalog_min, []) == []
    assert board_columns(catalog_min, [[], []]) == []


def test_a_column_lists_who_approves_it_with_their_labels(catalog_min: Catalog) -> None:
    """S46b: an asset's own approver roles, else its gate's, each with the label a person reads."""
    brief, deep_dive = item("brief"), item("deep_dive")
    labels = {"role_a": "Role A label", "role_b": "Role B label"}

    columns = {c.asset_key: c for c in board_columns(catalog_min, [[brief, deep_dive]], labels)}

    assert [(r.key, r.label) for r in columns["brief"].approver_roles] == [("role_a", "Role A label")]
    assert [r.key for r in columns["deep_dive"].approver_roles] == ["role_a", "role_b"]  # gate two: either


def test_a_role_with_no_label_shows_its_key(catalog_min: Catalog) -> None:
    (column,) = board_columns(catalog_min, [[item("brief")]], {"other": "Other"})

    assert [(r.key, r.label) for r in column.approver_roles] == [("role_a", "role_a")]
    assert [r.label for r in board_columns(catalog_min, [[item("brief")]])[0].approver_roles] == ["role_a"]


def test_an_asset_with_its_own_approver_roles_is_a_column_with_those_roles(catalog_min: Catalog) -> None:
    spec = catalog_min.asset_types["brief"].spec.model_copy(update={"approver_roles": ["role_b"]})
    changed = catalog_min.model_copy(
        update={
            "asset_types": {
                **catalog_min.asset_types,
                "brief": catalog_min.asset_types["brief"].model_copy(update={"spec": spec}),
            }
        }
    )

    (column,) = board_columns(changed, [[item("brief")]])

    assert [r.key for r in column.approver_roles] == ["role_b"]


def test_an_asset_the_catalog_doesnt_define_has_no_approver_roles_and_no_format(
    catalog_min: Catalog,
) -> None:
    ghost = PlanItem("zzz_ghost", "zzz_ghost", None, None, None, False, (), "not_defined")

    (column,) = board_columns(catalog_min, [[ghost]], {"role_a": "Role A"})

    assert column.approver_roles == () and column.primary_format is None


def test_a_column_carries_the_planned_files_format(catalog_min: Catalog) -> None:
    planned = PlanItem(
        "brief", "Brief", "internal", "generic_doc", "gate_one", False, (), "plannable", primary_format="pptx"
    )

    (column,) = board_columns(catalog_min, [[planned]])

    assert column.primary_format == "pptx"


# ------------------------------------------------------------------ approver coverage
def test_an_asset_is_covered_when_a_member_holds_one_of_its_approver_roles(catalog_min: Catalog) -> None:
    # brief is in gate_one (role_a); deep_dive is in gate_two (role_a or role_b)
    result = {c.asset_key: c for c in approver_coverage(["brief", "deep_dive"], catalog_min, {"role_b"})}

    assert result["brief"].covered is False and result["brief"].roles == ("role_a",)
    assert result["deep_dive"].covered is True and result["deep_dive"].roles == ("role_a", "role_b")


def test_no_members_with_roles_leaves_every_asset_uncovered(catalog_min: Catalog) -> None:
    result = approver_coverage(["brief", "deep_dive"], catalog_min, set())

    assert [c.covered for c in result] == [False, False]


def test_an_admin_covers_nothing(catalog_min: Catalog) -> None:
    """``admin`` is not an approver role (invariant 4): holding it approves no gate."""
    result = approver_coverage(["brief", "deep_dive"], catalog_min, {"admin", "viewer"})

    assert [c.covered for c in result] == [False, False]


def test_coverage_follows_the_order_asked_for_and_skips_an_undefined_asset(catalog_min: Catalog) -> None:
    result = approver_coverage(["deep_dive", "no_such_asset", "brief"], catalog_min, {"role_a"})

    assert [(c.asset_key, c.covered) for c in result] == [("deep_dive", True), ("brief", True)]


def test_an_asset_with_its_own_approver_roles_uses_them(catalog_min: Catalog) -> None:
    spec = catalog_min.asset_types["brief"].spec.model_copy(update={"approver_roles": ["role_b"]})
    changed = catalog_min.model_copy(
        update={
            "asset_types": {
                **catalog_min.asset_types,
                "brief": catalog_min.asset_types["brief"].model_copy(update={"spec": spec}),
            }
        }
    )

    result = approver_coverage(["brief"], changed, {"role_b"})

    assert (result[0].roles, result[0].covered) == (("role_b",), True)


# ------------------------------------------------------------------ review (S36)
@pytest.mark.parametrize(
    ("newest_decision", "expected"),
    [
        (None, CellStatus.READY_FOR_REVIEW),
        (Decision.APPROVE, CellStatus.APPROVED),
        (Decision.REQUEST_CHANGES, CellStatus.CHANGES_REQUESTED),
        (Decision.REOPEN, CellStatus.READY_FOR_REVIEW),  # a reopened approval is ready for review again
    ],
)
def test_a_drafts_status_is_its_review_state(newest_decision: Decision | None, expected: CellStatus) -> None:
    review = decision(newest_decision) if newest_decision else None

    result = cell_status(item(), version(), None, review)

    assert result.status is expected


def test_a_cell_names_who_decided_and_when() -> None:
    result = cell_status(item(), version(), None, decision(Decision.APPROVE, by="priya"))

    assert (result.reviewed_by_user_id, result.reviewed_at) == ("priya", AT)
    assert cell_status(item(), version(), None).reviewed_by_user_id is None


def test_a_redraft_in_flight_shows_as_drafting_over_an_approval() -> None:
    result = cell_status(item(), version(), job("running"), decision(Decision.APPROVE))

    assert result.status is CellStatus.DRAFTING
    assert result.reviewed_by_user_id == "reviewer-1"  # the earlier decision is still what the draft has


def test_a_failed_redraft_leaves_the_approval_standing() -> None:
    result = cell_status(item(), version(), job("failed"), decision(Decision.APPROVE))

    assert result.status is CellStatus.APPROVED
    assert result.job_status == "failed"


def test_a_decision_with_no_draft_is_ignored() -> None:
    """A review belongs to a version: with none, the cell is to draft, whatever a stale record says."""
    assert cell_status(item(), None, None, decision(Decision.APPROVE)).status is CellStatus.TO_DRAFT


@pytest.mark.parametrize(
    ("status", "open_to_a_reviewer"),
    [
        (CellStatus.NOT_AVAILABLE, False),
        (CellStatus.TO_DRAFT, False),
        (CellStatus.DRAFTING, False),
        (CellStatus.DRAFT_FAILED, False),
        (CellStatus.READY_FOR_REVIEW, True),  # approve or ask for changes
        (CellStatus.APPROVED, True),  # reopen
        (CellStatus.CHANGES_REQUESTED, False),  # waits for the next draft
    ],
)
def test_a_decision_is_open_only_on_a_draft_in_a_reviewable_state(
    status: CellStatus, open_to_a_reviewer: bool
) -> None:
    assert can_review(cell(status), {"brief"}) is open_to_a_reviewer


def test_a_decision_is_open_only_for_an_asset_the_person_can_review() -> None:
    assert can_review(cell(CellStatus.READY_FOR_REVIEW), {"brief"})
    assert not can_review(cell(CellStatus.READY_FOR_REVIEW), {"deep_dive"})
    assert not can_review(cell(CellStatus.READY_FOR_REVIEW), frozenset())


def test_ready_for_my_review_counts_ready_cells_of_assets_the_reader_can_review() -> None:
    cells = [
        cell(CellStatus.READY_FOR_REVIEW, "brief"),
        cell(CellStatus.READY_FOR_REVIEW, "brief"),
        cell(CellStatus.READY_FOR_REVIEW, "deep_dive"),  # not theirs
        cell(CellStatus.APPROVED, "brief"),  # already decided
        cell(CellStatus.CHANGES_REQUESTED, "brief"),
    ]

    assert summarize(cells, {"brief"}).ready_for_my_review == 2
    assert summarize(cells).ready_for_my_review == 0  # no reviewable assets given: nobody's queue
    assert summarize(cells, {"brief", "deep_dive"}).ready_for_my_review == 3
    assert Readiness.empty().ready_for_my_review == 0


# ------------------------------------------------------------------ the summary by tier and by role (S46d)
TIERS = [("tier_big", "Big"), ("tier_small", "Small")]  # the catalog's order: the highest tier first


def _counts(readiness: Readiness) -> dict[CellStatus, int]:
    return {part.status: part.count for part in readiness.counts_by_status if part.count}


def test_by_tier_lists_the_catalogs_tiers_in_its_order_with_no_tier_last() -> None:
    solutions = [("s1", None), ("s2", "tier_small"), ("s3", "tier_big"), ("s4", "tier_small")]

    groups = summarize_by_tier(solutions, TIERS, [])

    assert [(g.tier_key, g.tier_label, g.solutions) for g in groups] == [
        ("tier_big", "Big", 1),
        ("tier_small", "Small", 2),
        (None, NO_TIER_LABEL, 1),
    ]


def test_by_tier_leaves_out_a_tier_with_no_solution_and_the_no_tier_row_when_all_have_one() -> None:
    groups = summarize_by_tier([("s1", "tier_small")], TIERS, [])

    assert [g.tier_key for g in groups] == ["tier_small"]
    assert summarize_by_tier([], TIERS, []) == ()


def test_by_tier_counts_each_tiers_own_cells_and_the_groups_add_up_to_the_launch() -> None:
    solutions = [("s1", "tier_big"), ("s2", "tier_small"), ("s3", None)]
    cells = [
        ("s1", cell(CellStatus.APPROVED, "brief")),
        ("s1", cell(CellStatus.READY_FOR_REVIEW, "deep_dive")),
        ("s2", cell(CellStatus.READY_FOR_REVIEW, "brief")),
        ("s2", cell(CellStatus.NOT_AVAILABLE, "classify")),
        ("s3", cell(CellStatus.TO_DRAFT, "classify")),
    ]

    groups = {g.tier_key: g for g in summarize_by_tier(solutions, TIERS, cells, {"brief"})}

    assert _counts(groups["tier_big"].readiness) == {CellStatus.APPROVED: 1, CellStatus.READY_FOR_REVIEW: 1}
    assert (groups["tier_big"].readiness.done, groups["tier_big"].readiness.plannable) == (1, 2)
    assert groups["tier_big"].readiness.ready_for_my_review == 0  # deep_dive is not theirs
    assert groups["tier_small"].readiness.plannable == 1  # not available is not plannable
    assert groups["tier_small"].readiness.ready_for_my_review == 1
    assert _counts(groups[None].readiness) == {CellStatus.TO_DRAFT: 1}
    total = summarize([c for _, c in cells], {"brief"})
    for status in STATUS_ORDER:
        by_status = [
            next(p.count for p in g.readiness.counts_by_status if p.status is status) for g in groups.values()
        ]
        assert sum(by_status) == next(p.count for p in total.counts_by_status if p.status is status)


def test_by_tier_reads_a_tier_the_catalog_lacks_as_no_tier() -> None:
    groups = summarize_by_tier([("s1", "tier_gone"), ("s2", None)], TIERS, [])

    assert [(g.tier_key, g.solutions) for g in groups] == [(None, 2)]


def test_by_tier_ignores_a_cell_of_a_solution_it_was_not_told_about() -> None:
    groups = summarize_by_tier([("s1", "tier_big")], TIERS, [("other", cell(CellStatus.APPROVED))])

    assert groups[0].readiness.plannable == 0


def _columns(catalog_min: Catalog) -> list[Column]:
    labels = {"role_a": "Role A", "role_b": "Role B"}
    # brief: gate one (role_a); deep_dive: gate two (role_a or role_b); a ghost: nobody
    ghost = PlanItem("zzz_ghost", "zzz_ghost", None, None, None, False, (), "not_defined")
    return board_columns(catalog_min, [[item("brief"), item("deep_dive"), ghost]], labels)


def test_by_role_lists_roles_in_the_order_the_columns_first_name_them(catalog_min: Catalog) -> None:
    groups = summarize_by_role(_columns(catalog_min), [])

    assert [(g.role.key, g.role.label) for g in groups] == [("role_a", "Role A"), ("role_b", "Role B")]


def test_by_role_counts_a_cell_two_roles_may_approve_under_each(catalog_min: Catalog) -> None:
    cells = [
        cell(CellStatus.APPROVED, "brief"),  # role_a only
        cell(CellStatus.READY_FOR_REVIEW, "deep_dive"),  # role_a or role_b
        cell(CellStatus.TO_DRAFT, "zzz_ghost"),  # nobody
    ]

    groups = {g.role.key: g for g in summarize_by_role(_columns(catalog_min), cells, {"deep_dive"})}

    assert _counts(groups["role_a"].readiness) == {CellStatus.APPROVED: 1, CellStatus.READY_FOR_REVIEW: 1}
    assert _counts(groups["role_b"].readiness) == {CellStatus.READY_FOR_REVIEW: 1}
    assert groups["role_a"].readiness.ready_for_my_review == 1
    # Two cells a role can approve make three over the rows: the shared one is in both, the ghost in none.
    assert sum(g.readiness.plannable for g in groups.values()) == 3


def test_by_role_has_no_row_for_a_board_nobody_can_approve(catalog_min: Catalog) -> None:
    ghost = PlanItem("zzz_ghost", "zzz_ghost", None, None, None, False, (), "not_defined")

    assert (
        summarize_by_role(board_columns(catalog_min, [[ghost]]), [cell(CellStatus.TO_DRAFT, "zzz_ghost")])
        == ()
    )
    assert summarize_by_role([], []) == ()
