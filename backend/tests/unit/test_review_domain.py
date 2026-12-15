"""The review state machine (S36): every (state, decision) pair, the comment rules, who may review, and who
may set a tier. Pure. Ports the old POC's gate rules (``tests/test_workflow.py::test_gate_rules``): nothing to
approve yet is refused, feedback is required, an approved draft can't be approved again."""

from datetime import UTC, datetime
from itertools import product

import pytest

from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.errors import ConflictError, InvalidInputError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.review import (
    COMMENT_MAX_CHARS,
    COMMENT_REQUIRED,
    INITIAL_STATE,
    STATE_DECISIONS,
    STATE_LABELS,
    TRANSITIONS,
    Decision,
    ReviewRecord,
    ReviewState,
    apply,
    can_set_tier,
    clean_comment,
    format_date,
    reviewable_asset_keys,
    state_after,
    state_of,
    tier_setter_roles,
)

R = ReviewState
D = Decision


def _actor(*roles: str) -> Actor:
    return Actor(id="u1", email="u1@example.test", display_name="U One", roles=frozenset(roles))


# ---------------------------------------------------------------- the transition table
EXPECTED: dict[tuple[ReviewState, Decision], ReviewState] = {
    (R.READY_FOR_REVIEW, D.APPROVE): R.APPROVED,
    (R.READY_FOR_REVIEW, D.REQUEST_CHANGES): R.CHANGES_REQUESTED,
    (R.APPROVED, D.REOPEN): R.READY_FOR_REVIEW,
}


@pytest.mark.parametrize(("state", "decision"), list(product(ReviewState, STATE_DECISIONS)))
def test_every_pair_is_either_a_legal_move_or_a_conflict(state: ReviewState, decision: Decision) -> None:
    if (state, decision) in EXPECTED:
        assert apply(state, decision) is EXPECTED[(state, decision)]
    else:
        with pytest.raises(ConflictError):
            apply(state, decision)


def test_the_table_is_exactly_the_three_moves_of_the_card() -> None:
    assert dict(TRANSITIONS) == EXPECTED


def test_a_version_that_had_changes_requested_cannot_be_decided_again() -> None:
    for decision in STATE_DECISIONS:
        with pytest.raises(ConflictError):
            apply(R.CHANGES_REQUESTED, decision)


def test_an_approved_draft_cannot_be_approved_again_or_sent_back_for_changes() -> None:
    for decision in (D.APPROVE, D.REQUEST_CHANGES):
        with pytest.raises(ConflictError):
            apply(R.APPROVED, decision)


def test_a_draft_that_is_ready_cannot_be_reopened() -> None:
    with pytest.raises(ConflictError) as raised:
        apply(R.READY_FOR_REVIEW, D.REOPEN)
    assert "approved" in raised.value.detail and "ready for review" in raised.value.detail


def test_the_conflict_names_the_state_in_lower_case() -> None:
    with pytest.raises(ConflictError) as raised:
        apply(R.APPROVED, D.APPROVE)
    assert (
        raised.value.detail == "Only a draft that is ready for review can be approved. This one is approved."
    )


def test_a_new_version_starts_ready_for_review() -> None:
    assert INITIAL_STATE is R.READY_FOR_REVIEW
    assert state_of([]) is R.READY_FOR_REVIEW


def test_every_state_decision_has_exactly_one_result_state() -> None:
    for decision in STATE_DECISIONS:
        results = {to for (_, made), to in TRANSITIONS.items() if made is decision}
        assert results == {state_after(decision)}


def test_the_state_of_a_history_follows_each_move() -> None:
    assert state_of([D.APPROVE]) is R.APPROVED
    assert state_of([D.APPROVE, D.REOPEN]) is R.READY_FOR_REVIEW
    assert state_of([D.APPROVE, D.REOPEN, D.APPROVE]) is R.APPROVED
    assert state_of([D.REQUEST_CHANGES]) is R.CHANGES_REQUESTED


def test_a_history_that_breaks_the_table_is_a_conflict() -> None:
    with pytest.raises(ConflictError):
        state_of([D.APPROVE, D.APPROVE])


def test_every_state_has_a_sentence_case_label() -> None:
    assert set(STATE_LABELS) == set(ReviewState)
    for label in STATE_LABELS.values():
        assert label[0].isupper() and label[1:] == label[1:].lower()


def test_a_record_knows_its_state() -> None:
    record = ReviewRecord(
        "r1", "v1", 2, 1, D.REQUEST_CHANGES, "Tighten it.", "u1", datetime(2026, 12, 15, tzinfo=UTC)
    )
    assert record.state is R.CHANGES_REQUESTED


# --------------------------------------------------------------------------- comments
def test_keep_current_is_allowed_from_every_state_and_changes_none() -> None:
    """S37: a keep moves the draft's baseline, not its review state, so an approval survives it."""
    for state in ReviewState:
        assert apply(state, D.KEEP_CURRENT) is state
    assert (R.APPROVED, D.KEEP_CURRENT) not in TRANSITIONS
    assert D.KEEP_CURRENT not in STATE_DECISIONS
    assert state_of([D.APPROVE, D.KEEP_CURRENT]) is R.APPROVED
    assert state_of([D.REQUEST_CHANGES, D.KEEP_CURRENT]) is R.CHANGES_REQUESTED


def test_a_keep_has_no_result_state_of_its_own() -> None:
    with pytest.raises(ValueError, match="does not set a state"):
        state_after(D.KEEP_CURRENT)


def test_request_changes_reopen_and_keep_need_a_comment() -> None:
    assert {D.REQUEST_CHANGES, D.REOPEN, D.KEEP_CURRENT} == COMMENT_REQUIRED
    for decision in COMMENT_REQUIRED:
        for blank in (None, "", "   ", "\n\t"):
            with pytest.raises(InvalidInputError):
                clean_comment(decision, blank)


def test_approve_needs_no_comment_and_a_comment_is_trimmed() -> None:
    assert clean_comment(D.APPROVE, None) == ""
    assert clean_comment(D.APPROVE, "  Looks good.  ") == "Looks good."
    assert clean_comment(D.REQUEST_CHANGES, " Add a landmine. ") == "Add a landmine."


def test_a_comment_over_the_limit_is_refused() -> None:
    assert clean_comment(D.APPROVE, "x" * COMMENT_MAX_CHARS) == "x" * COMMENT_MAX_CHARS
    with pytest.raises(InvalidInputError):
        clean_comment(D.APPROVE, "x" * (COMMENT_MAX_CHARS + 1))


def test_dates_are_day_month_year_in_english_whatever_the_locale() -> None:
    assert format_date(datetime(2026, 2, 12, 14, 30, tzinfo=UTC)) == "12 Feb 2026"
    assert format_date(datetime(2026, 12, 1, tzinfo=UTC)) == "1 Dec 2026"


# ---------------------------------------------------------------- who may review and set tiers
def test_only_a_holder_of_the_approver_role_may_review_an_asset(catalog_min: Catalog) -> None:
    roles = catalog_min.approver_roles_for("brief")
    assert reviewable_asset_keys(_actor(roles[0]), catalog_min) >= {"brief"}
    assert "brief" not in reviewable_asset_keys(_actor("someone_else"), catalog_min)


def test_an_admin_with_no_approver_role_may_review_nothing(catalog_min: Catalog) -> None:
    """Invariant 4: administering is not approving."""
    assert reviewable_asset_keys(_actor("admin"), catalog_min) == frozenset()


def test_an_admin_who_also_holds_the_approver_role_may_review(catalog_min: Catalog) -> None:
    role = catalog_min.approver_roles_for("brief")[0]
    assert "brief" in reviewable_asset_keys(_actor("admin", role), catalog_min)


def test_a_viewer_may_review_nothing_even_when_a_catalog_lists_the_role(catalog_min: Catalog) -> None:
    assert reviewable_asset_keys(_actor("viewer"), catalog_min) == frozenset()


def test_the_tier_setters_are_the_approvers_of_the_tier_decider(catalog_min: Catalog) -> None:
    decider = catalog_min.tier_decider()
    assert decider is not None
    assert tier_setter_roles(catalog_min) == catalog_min.approver_roles_for(decider.spec.key)


def test_only_a_tier_deciders_approver_may_set_a_tier(catalog_min: Catalog) -> None:
    roles = tier_setter_roles(catalog_min)
    assert roles
    assert can_set_tier(_actor(roles[0]), catalog_min)
    assert not can_set_tier(_actor("someone_else"), catalog_min)
    assert not can_set_tier(_actor("admin"), catalog_min)  # administering is not deciding
    assert not can_set_tier(_actor("viewer"), catalog_min)


def test_a_catalog_with_no_tier_decider_leaves_the_rule_to_context_write(catalog_min: Catalog) -> None:
    without = catalog_min.model_copy(
        update={"asset_types": {k: v for k, v in catalog_min.asset_types.items() if v.spec.decides != "tier"}}
    )
    assert tier_setter_roles(without) is None
    assert can_set_tier(_actor("anyone"), without)
