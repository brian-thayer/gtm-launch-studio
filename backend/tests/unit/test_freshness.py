"""Measured freshness (S37, ADR-0003): which draft is stale, why, and how badly. Pure. The cases run against
the config defaults (``config/freshness.yaml``), so a change to the file's numbers shows up here first."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gtm_studio.adapters.freshness import FreshnessConfigError, load_freshness_rules
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.domain.freshness import (
    DeferralRecord,
    FactOrigin,
    FactRemoval,
    Freshness,
    FreshnessRules,
    FreshnessSummary,
    MajorCause,
    ModerateRules,
    at_least,
    cited_keypaths,
    clean_defer_reason,
    freshness,
    is_deferred,
    removed_keypaths,
)
from gtm_studio.domain.review import COMMENT_MAX_CHARS
from gtm_studio.domain.solution import FactView, SourceRef, value_hash

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
LONG = "Agents can pause a recording and resume it later from the same place in the call."
LONG_EDITED = "Agents can pause a recording and resume it later from the same spot in the call."
REWRITTEN = "Supervisors decide when a call may be recorded, and agents have no say in it at all."


def fact(
    keypath: str,
    value: str,
    *,
    context_key: str | None = None,
    label: str | None = None,
    user: str | None = "u-ann",
    import_id: str | None = "imp-1",
    at: datetime = T0,
) -> FactView:
    digest = value_hash(value)
    return FactView(
        keypath=keypath,
        label=label or keypath.replace(".", " "),
        value=value,
        value_hash=digest,
        version=1,
        version_id=f"v-{keypath}-{digest[:8]}",
        context_key=context_key,
        confirmed=True,
        source=SourceRef("s1", "aha_file", "export.csv", 1, created_by_user_id=user, import_id=import_id),
        created_at=at,
    )


def by_keypath(*facts: FactView) -> dict[str, FactView]:
    return {f.keypath: f for f in facts}


def measure(
    rules: FreshnessRules,
    *,
    cited: list[str],
    baseline: dict[str, FactView],
    current: dict[str, FactView],
    required: tuple[str, ...] = (),
    removals: dict[str, FactRemoval] | None = None,
    version_tier: str | None = "tier_1",
    current_tier: str | None = "tier_1",
    tier_changed_at: datetime | None = None,
) -> Freshness:
    return freshness(
        cited=cited,
        required_context=required,
        baseline=baseline,
        current=current,
        removals=removals or {},
        version_tier=version_tier,
        current_tier=current_tier,
        tier_changed_at=tier_changed_at,
        rules=rules,
    )


# ------------------------------------------------------------------ the severity table
def test_nothing_changed_is_fresh(freshness_rules: FreshnessRules) -> None:
    a, b = fact("note.1", LONG), fact("aha.name", "Pause")
    result = measure(freshness_rules, cited=["note.1"], baseline=by_keypath(a, b), current=by_keypath(a, b))

    assert (result.stale, result.severity, result.stale_since) == (False, None, None)
    assert result.cited_total == 1 and result.changed_count == 0


def test_a_ten_percent_edit_to_one_cited_fact_is_minor(freshness_rules: FreshnessRules) -> None:
    before, after = fact("note.1", LONG), fact("note.1", LONG_EDITED)
    result = measure(
        freshness_rules, cited=["note.1"], baseline=by_keypath(before), current=by_keypath(after)
    )

    (delta,) = result.changed
    assert 0 < delta.change.change_ratio < 0.2
    assert delta.change.old == LONG and delta.change.new == LONG_EDITED
    assert (result.stale, result.severity) == (True, "minor")


def test_four_changed_cited_facts_are_moderate_and_two_are_minor(freshness_rules: FreshnessRules) -> None:
    keys = [f"note.{n}" for n in range(1, 5)]
    before = by_keypath(*(fact(key, LONG) for key in keys))
    after = by_keypath(*(fact(key, LONG_EDITED) for key in keys))

    four = measure(freshness_rules, cited=keys, baseline=before, current=after)
    two = measure(
        freshness_rules,
        cited=keys,
        baseline=before,
        current=by_keypath(*(after[k] for k in keys[:2]), *(before[k] for k in keys[2:])),
    )

    assert (four.severity, four.changed_count) == ("moderate", 4)
    assert (two.severity, two.changed_count) == ("minor", 2)


def test_one_cited_fact_rewritten_is_moderate(freshness_rules: FreshnessRules) -> None:
    """The second moderate line: how different the most-changed text is."""
    before, after = fact("note.1", LONG), fact("note.1", REWRITTEN)
    result = measure(
        freshness_rules, cited=["note.1"], baseline=by_keypath(before), current=by_keypath(after)
    )

    assert result.changed[0].change.change_ratio >= freshness_rules.moderate_if.any_change_ratio_at_least
    assert result.severity == "moderate"


def test_removing_a_cited_fact_is_major(freshness_rules: FreshnessRules) -> None:
    before = fact("aha.price", "$10")
    gone = FactRemoval("tomb-1", FactOrigin("u-bob", "imp-2", T0 + timedelta(days=1)))
    result = measure(
        freshness_rules,
        cited=["aha.price"],
        baseline=by_keypath(before),
        current={},
        removals={"aha.price": gone},
    )

    (delta,) = result.removed
    assert delta.change.kind == "retired" and delta.change.new is None and delta.change.old == "$10"
    assert (delta.origin.user_id, delta.origin.import_id) == ("u-bob", "imp-2")
    assert (result.stale, result.severity) == (True, "major")


def test_a_required_context_fact_that_is_new_is_major(freshness_rules: FreshnessRules) -> None:
    old = fact("note.1", LONG)
    new = fact("note.2", "Pricing starts at $10.", context_key="pricing", label="Pricing")
    result = measure(
        freshness_rules,
        cited=["note.1"],
        required=("pricing",),
        baseline=by_keypath(old),
        current=by_keypath(old, new),
    )

    (added,) = result.added_required
    assert (added.keypath, added.label, added.context_key) == ("note.2", "Pricing", "pricing")
    assert (result.stale, result.severity) == (True, "major")


def test_a_new_fact_the_asset_does_not_ask_for_leaves_it_fresh(freshness_rules: FreshnessRules) -> None:
    old = fact("note.1", LONG)
    other = fact("note.2", "Unrelated.", context_key="something_else")
    result = measure(
        freshness_rules,
        cited=["note.1"],
        required=("pricing",),
        baseline=by_keypath(old),
        current=by_keypath(old, other),
    )

    assert (result.stale, result.severity) == (False, None)


def test_a_changed_tier_is_major(freshness_rules: FreshnessRules) -> None:
    kept = fact("note.1", LONG)
    result = measure(
        freshness_rules,
        cited=["note.1"],
        baseline=by_keypath(kept),
        current=by_keypath(kept),
        version_tier="tier_1",
        current_tier="tier_2",
        tier_changed_at=T0,
    )

    assert (result.tier_changed, result.stale, result.severity) == (True, True, "major")
    assert result.stale_since == T0


def test_a_draft_written_for_no_tier_has_no_tier_to_change(freshness_rules: FreshnessRules) -> None:
    """The asset that recommends a tier is drafted before one is set."""
    kept = fact("note.1", LONG)
    result = measure(
        freshness_rules,
        cited=["note.1"],
        baseline=by_keypath(kept),
        current=by_keypath(kept),
        version_tier=None,
        current_tier="tier_2",
    )

    assert (result.tier_changed, result.stale) == (False, False)


# -------------------------------------------- the improvement over the whole-snapshot hint
def test_a_change_to_a_fact_nobody_cited_leaves_the_draft_fresh(freshness_rules: FreshnessRules) -> None:
    cited, other = fact("note.1", LONG), fact("aha.owner", "Ann")
    changed_other = fact("aha.owner", "Bob")
    result = measure(
        freshness_rules,
        cited=["note.1"],
        required=("pricing",),
        baseline=by_keypath(cited, other),
        current=by_keypath(cited, changed_other),
    )

    assert (result.stale, result.changed) == (False, ())


def test_a_whitespace_only_edit_is_no_change(freshness_rules: FreshnessRules) -> None:
    """Facts are compared by value hash (ADR-0003), which ignores spacing."""
    before, after = fact("note.1", LONG), fact("note.1", "  " + LONG.replace(" ", "  ") + "\n")
    result = measure(
        freshness_rules, cited=["note.1"], baseline=by_keypath(before), current=by_keypath(after)
    )

    assert result.stale is False


def test_a_cited_fact_the_baseline_never_had_is_not_measured(freshness_rules: FreshnessRules) -> None:
    """A draft kept after a fact was removed has accepted its absence."""
    result = measure(freshness_rules, cited=["note.1"], baseline={}, current={})

    assert (result.stale, result.removed) == (False, ())


# ----------------------------------------------------------------------------- attribution
def test_each_changed_fact_names_who_changed_it_through_which_import_and_when(
    freshness_rules: FreshnessRules,
) -> None:
    before = fact("note.1", LONG, user="u-ann", import_id=None, at=T0)
    after = fact("note.1", REWRITTEN, user="u-bob", import_id="imp-9", at=T0 + timedelta(hours=3))
    result = measure(
        freshness_rules, cited=["note.1"], baseline=by_keypath(before), current=by_keypath(after)
    )

    (delta,) = result.changed
    assert (delta.origin.user_id, delta.origin.import_id, delta.origin.at) == (
        "u-bob",
        "imp-9",
        T0 + timedelta(hours=3),
    )


def test_stale_since_is_the_earliest_change(freshness_rules: FreshnessRules) -> None:
    first = fact("note.1", LONG_EDITED, at=T0 + timedelta(days=2))
    second = fact("note.2", LONG_EDITED, at=T0 + timedelta(days=1))
    result = measure(
        freshness_rules,
        cited=["note.1", "note.2"],
        baseline=by_keypath(fact("note.1", LONG), fact("note.2", LONG)),
        current=by_keypath(first, second),
    )

    assert result.stale_since == T0 + timedelta(days=1)


# ----------------------------------------------------------------------------- fingerprint
def test_the_fingerprint_names_the_set_of_changes(freshness_rules: FreshnessRules) -> None:
    base = by_keypath(fact("note.1", LONG), fact("note.2", LONG))
    one = by_keypath(fact("note.1", LONG_EDITED), fact("note.2", LONG))
    again = by_keypath(fact("note.1", LONG_EDITED), fact("note.2", LONG))
    more = by_keypath(fact("note.1", LONG_EDITED), fact("note.2", LONG_EDITED))
    cited = ["note.1", "note.2"]

    first = measure(freshness_rules, cited=cited, baseline=base, current=one)
    same = measure(freshness_rules, cited=list(reversed(cited)), baseline=base, current=again)
    other = measure(freshness_rules, cited=cited, baseline=base, current=more)

    assert first.fingerprint == same.fingerprint
    assert first.fingerprint != other.fingerprint
    assert len(first.fingerprint) == 64


def test_a_second_edit_to_the_same_fact_changes_the_fingerprint(freshness_rules: FreshnessRules) -> None:
    base = by_keypath(fact("note.1", LONG))
    first = measure(
        freshness_rules, cited=["note.1"], baseline=base, current=by_keypath(fact("note.1", LONG_EDITED))
    )
    second = measure(
        freshness_rules, cited=["note.1"], baseline=base, current=by_keypath(fact("note.1", REWRITTEN))
    )

    assert first.fingerprint != second.fingerprint


# ------------------------------------------------------------------------------ deferral
def _deferral(fingerprint: str) -> DeferralRecord:
    return DeferralRecord("d1", "v1", 1, fingerprint, "waiting", "u-ann", T0)


def test_a_deferral_holds_while_the_fingerprint_is_unchanged(freshness_rules: FreshnessRules) -> None:
    base = by_keypath(fact("note.1", LONG))
    stale = measure(
        freshness_rules, cited=["note.1"], baseline=base, current=by_keypath(fact("note.1", LONG_EDITED))
    )
    later = measure(
        freshness_rules, cited=["note.1"], baseline=base, current=by_keypath(fact("note.1", REWRITTEN))
    )
    fresh = measure(freshness_rules, cited=["note.1"], baseline=base, current=base)

    deferral = _deferral(stale.fingerprint)
    assert is_deferred(stale, deferral) is True
    assert is_deferred(later, deferral) is False  # a new change lifts it
    assert is_deferred(fresh, _deferral(fresh.fingerprint)) is False  # nothing to defer
    assert is_deferred(stale, None) is False


# --------------------------------------------------------------------- rules and helpers
def test_the_rules_decide_what_is_major(freshness_rules: FreshnessRules) -> None:
    """With ``cited_fact_removed`` off the major list, a removed fact counts as a big change instead."""
    relaxed = FreshnessRules(
        major_if=frozenset({MajorCause.TIER_CHANGED}),
        moderate_if=ModerateRules(cited_facts_changed_at_least=3, any_change_ratio_at_least=0.4),
    )
    before = by_keypath(fact("aha.price", "$10"))
    kwargs = {
        "cited": ["aha.price"],
        "baseline": before,
        "current": {},
        "removals": {"aha.price": FactRemoval("tomb", FactOrigin())},
    }

    assert measure(freshness_rules, **kwargs).severity == "major"  # type: ignore[arg-type]
    assert measure(relaxed, **kwargs).severity == "moderate"  # type: ignore[arg-type]


def test_cited_keypaths_reads_the_manifest() -> None:
    assert cited_keypaths([["F:note.1", "h1"], ["F:aha.name", "h2"]]) == ["note.1", "aha.name"]
    assert cited_keypaths([]) == []


def test_removed_keypaths_are_the_cited_facts_the_baseline_had_and_the_context_lost() -> None:
    baseline = by_keypath(fact("note.1", "a"), fact("note.2", "b"))
    current = by_keypath(fact("note.1", "a"))

    assert removed_keypaths(["note.1", "note.2", "note.3", "note.2"], baseline, current) == ["note.2"]


def test_at_least_orders_the_severities() -> None:
    assert at_least("major", "moderate") and at_least("moderate", "moderate")
    assert not at_least("minor", "moderate")
    assert not at_least(None, "minor")


def test_a_summary_counts_changed_and_removed(freshness_rules: FreshnessRules) -> None:
    base = by_keypath(fact("note.1", LONG), fact("aha.price", "$10"))
    result = measure(
        freshness_rules,
        cited=["note.1", "aha.price"],
        baseline=base,
        current=by_keypath(fact("note.1", LONG_EDITED)),
        removals={"aha.price": FactRemoval("tomb", FactOrigin())},
    )

    assert FreshnessSummary.of(result, deferred=True) == FreshnessSummary(True, "major", 2, 2, True)
    assert FreshnessSummary.unmeasured() == FreshnessSummary(False, None, 0, 0, False)


def test_a_defer_reason_is_optional_trimmed_and_capped() -> None:
    assert clean_defer_reason(None) == ""
    assert clean_defer_reason("  waiting for pricing ") == "waiting for pricing"
    assert clean_defer_reason("x" * COMMENT_MAX_CHARS) == "x" * COMMENT_MAX_CHARS
    with pytest.raises(InvalidInputError):
        clean_defer_reason("x" * (COMMENT_MAX_CHARS + 1))


# --------------------------------------------------------------------------- the config file
def test_the_real_config_loads_and_means_what_the_card_says(freshness_rules: FreshnessRules) -> None:
    assert freshness_rules.major_if == {
        MajorCause.TIER_CHANGED,
        MajorCause.CITED_FACT_REMOVED,
        MajorCause.REQUIRED_CONTEXT_ADDED,
    }
    assert freshness_rules.moderate_if.cited_facts_changed_at_least == 3
    assert freshness_rules.moderate_if.any_change_ratio_at_least == 0.4


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "freshness.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _config(major: str = "[]", *, count: int = 3, ratio: float = 0.4, extra: str = "") -> str:
    return (
        f"major_if: {major}\n"
        f"moderate_if: {{cited_facts_changed_at_least: {count}, any_change_ratio_at_least: {ratio}}}\n"
        f"{extra}"
    )


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("", "major_if"),
        ("major_if: [tier_changed]\n", "moderate_if"),
        (_config("[made_up]"), "major_if"),
        (_config(count=0), "cited_facts_changed_at_least"),
        (_config(ratio=1.5), "any_change_ratio_at_least"),
        (_config(extra="extra: 1\n"), "extra"),
        ("major_if: [unclosed\n", "not valid YAML"),
    ],
)
def test_a_bad_config_names_the_file_and_the_field(tmp_path: Path, text: str, needle: str) -> None:
    with pytest.raises(FreshnessConfigError) as raised:
        load_freshness_rules(_write(tmp_path, text))

    assert "freshness.yaml" in raised.value.detail and needle in raised.value.detail


def test_a_missing_config_is_an_error_naming_the_file(tmp_path: Path) -> None:
    with pytest.raises(FreshnessConfigError, match=r"freshness\.yaml not found"):
        load_freshness_rules(tmp_path / "freshness.yaml")


def test_the_facts_an_import_made_stale_are_the_ones_it_wrote(freshness_rules: FreshnessRules) -> None:
    """An import's impact names what **it** changed: not a fact an earlier import wrote, not a tier change."""
    first = fact("note.1", LONG, import_id="imp-1")
    second = fact("note.2", LONG, import_id="imp-1")
    new_note_1 = fact("note.1", LONG_EDITED, import_id="imp-2", at=T0 + timedelta(hours=1))
    new_summary = fact("aha.summary", "A summary.", context_key="pricing", import_id="imp-3")
    result = measure(
        freshness_rules,
        cited=["note.1", "note.2"],
        required=("pricing",),
        baseline=by_keypath(first, second),
        current=by_keypath(new_note_1, second, new_summary),
        version_tier="tier_1",
        current_tier="tier_2",
    )

    assert result.keypaths_from_import("imp-2") == {"note.1"}
    assert result.keypaths_from_import("imp-3") == {"aha.summary"}
    assert result.keypaths_from_import("imp-1") == frozenset()  # it wrote the old values, not the change
    assert result.keypaths_from_import("nope") == frozenset()
