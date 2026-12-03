"""``summarize_checks``: the counts a list shows from a stored version's ``checks``."""

from gtm_studio.domain.asset import ChecksSummary, summarize_checks


def test_the_counts_come_from_the_stored_checks() -> None:
    checks = {
        "grounding": {"ok": False, "unknown_ids": [{"fact_id": "F:x"}], "uncited_claims": [{}, {}]},
        "brand": {"ok": True, "hard": [], "soft": [{}]},
        "tier": {"ok": False},
    }

    assert summarize_checks(checks) == ChecksSummary(
        grounding_ok=False, unknown_ids=1, uncited_claims=2, brand_hard=0, brand_soft=1, tier_ok=False
    )


def test_a_version_stored_without_checks_reads_as_not_grounded_instead_of_failing() -> None:
    assert summarize_checks({}) == ChecksSummary(
        grounding_ok=False, unknown_ids=0, uncited_claims=0, brand_hard=0, brand_soft=0, tier_ok=None
    )
