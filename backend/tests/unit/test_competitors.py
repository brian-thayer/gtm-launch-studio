"""The shared competitor profile (S13c) as pure values: the facts it makes, when a plan needs it, and the
validator's rules. No database and no files: ``catalog_min`` is changed in memory."""

import datetime

import pytest

from gtm_studio.catalog.families import KNOWN_FAMILIES, KNOWN_FORMATS
from gtm_studio.domain.catalog import Catalog, Issue
from gtm_studio.domain.catalog_rules import validate
from gtm_studio.domain.competitors import Competitor, CompetitorProfile, ProfileField
from gtm_studio.domain.planner import profile_applies
from gtm_studio.domain.solution import value_hash

FIELDS = [
    ProfileField(key="summary", label="Summary", context_key="facts.audience"),
    ProfileField(key="strengths", label="Strengths", context_key="facts.audience"),
]
ACME = Competitor(
    key="acme",
    name="Acme",
    source="Analyst report",
    date=datetime.date(2026, 11, 2),
    values={"summary": "Acme sells widgets.", "strengths": ["Fast", "Cheap"]},
)
PROFILE = CompetitorProfile(fields=FIELDS, competitors=[ACME])


def with_profile(catalog: Catalog, profile: CompetitorProfile = PROFILE) -> Catalog:
    """``catalog_min`` where ``deep_dive`` (a tier_big asset) also needs ``facts.audience``, which accepts
    the profile as a source, and with ``profile`` as its competitor profile."""
    deep = catalog.asset_types["deep_dive"]
    spec = deep.spec.model_copy(update={"required_context": [*deep.spec.required_context, "facts.audience"]})
    key = catalog.context_keys["facts.audience"]
    return catalog.model_copy(
        update={
            "asset_types": {**catalog.asset_types, "deep_dive": deep.model_copy(update={"spec": spec})},
            "context_keys": {
                **catalog.context_keys,
                key.key: key.model_copy(update={"sources": [*key.sources, "profile"]}),
            },
            "competitors": profile,
        }
    )


# ---------------------------------------------------------------- the facts
def test_each_value_is_a_fact_with_a_stable_keypath_and_the_entrys_source_and_date() -> None:
    facts = PROFILE.facts()

    assert [fact.keypath for fact in facts] == ["competitor.acme.summary", "competitor.acme.strengths"]
    summary, strengths = facts
    assert summary.label == "Acme: Summary"
    assert summary.value == "Acme sells widgets.\n\nSource: Analyst report (2026-11-02)"
    assert summary.context_key == "facts.audience"
    assert summary.value_hash == value_hash(summary.value)
    # A list is one fact: bullet lines (a position in a list is not a stable ID).
    assert strengths.value == "- Fast\n- Cheap\n\nSource: Analyst report (2026-11-02)"


def test_blank_items_and_stray_spaces_never_reach_a_fact() -> None:
    """The validator refuses blank items; the facts still guard against them."""
    messy = ACME.model_copy(update={"values": {"strengths": ["  Fast ", "   ", ""], "summary": "  "}})
    (fact,) = CompetitorProfile(fields=FIELDS, competitors=[messy]).facts()
    assert (fact.keypath, fact.value.split("\n\n")[0]) == ("competitor.acme.strengths", "- Fast")


def test_a_changed_source_or_date_is_a_changed_fact_and_a_changed_competitor_keeps_its_keypaths() -> None:
    before = {fact.keypath: fact.value_hash for fact in PROFILE.facts()}

    def edited(**changes: object) -> dict[str, str]:
        profile = PROFILE.model_copy(update={"competitors": [ACME.model_copy(update=changes)]})
        return {fact.keypath: fact.value_hash for fact in profile.facts()}

    for changes in ({"source": "Customer interview"}, {"date": datetime.date(2026, 12, 1)}):
        after = edited(**changes)
        assert after.keys() == before.keys()
        assert all(after[key] != before[key] for key in before)
    renamed = edited(name="Acme Corp")  # the name is only in the label, which is not part of the hash
    assert renamed == before


def test_order_is_competitor_then_field_in_file_order_and_missing_values_are_skipped() -> None:
    other = Competitor(
        key="beta", name="Beta", source="S", date=datetime.date(2026, 1, 1), values={"strengths": "Big"}
    )
    profile = CompetitorProfile(fields=FIELDS, competitors=[other, ACME])

    assert [fact.keypath for fact in profile.facts()] == [
        "competitor.beta.strengths",
        "competitor.acme.summary",
        "competitor.acme.strengths",
    ]
    assert CompetitorProfile().facts() == []
    assert CompetitorProfile(fields=FIELDS).facts() == []


def test_a_value_for_a_field_the_file_does_not_define_is_not_a_fact() -> None:
    stray = ACME.model_copy(update={"values": {"unlisted": "Never shown"}})
    assert CompetitorProfile(fields=FIELDS, competitors=[stray]).facts() == []


# --------------------------------------------------------- when a plan needs it
def test_a_plan_needs_the_profile_when_an_asset_in_it_requires_a_context_key_the_profile_feeds(
    catalog_min: Catalog,
) -> None:
    catalog = with_profile(catalog_min)

    assert profile_applies(catalog, "tier_big") is True  # deep_dive is core there
    assert profile_applies(catalog, "tier_small") is False  # brief and classify need only facts.summary
    assert profile_applies(catalog, None) is False
    assert profile_applies(catalog, "no_such_tier") is False


def test_no_competitors_or_no_matching_key_means_no_profile(catalog_min: Catalog) -> None:
    assert profile_applies(with_profile(catalog_min, CompetitorProfile(fields=FIELDS)), "tier_big") is False
    elsewhere = CompetitorProfile(
        fields=[ProfileField(key="summary", label="Summary", context_key="facts.launch_date")],
        competitors=[ACME],
    )
    assert profile_applies(with_profile(catalog_min, elsewhere), "tier_big") is False
    assert profile_applies(catalog_min, "tier_big") is False  # the catalog as shipped has no profile


# ------------------------------------------------------------- the validator
def _issues(catalog: Catalog) -> list[Issue]:
    return validate(catalog, families=KNOWN_FAMILIES, formats=KNOWN_FORMATS)


def _profile_errors(catalog: Catalog) -> list[str]:
    return [
        f"{i.where} | {i.message}"
        for i in _issues(catalog)
        if i.level == "error" and "competitors" in i.where
    ]


def _with_entry(catalog_min: Catalog, **changes: object) -> Catalog:
    entry = ACME.model_copy(update=changes)
    return with_profile(catalog_min, PROFILE.model_copy(update={"competitors": [entry]}))


def test_a_good_profile_has_no_issues(catalog_min: Catalog) -> None:
    assert _issues(with_profile(catalog_min)) == []


@pytest.mark.parametrize("source", ["", "   "])
def test_an_entry_without_a_source_is_an_error(catalog_min: Catalog, source: str) -> None:
    assert _profile_errors(_with_entry(catalog_min, source=source)) == [
        "competitors.yaml: competitors[acme].source | "
        "an entry needs a source: where its values were taken from"
    ]


def test_an_empty_value_or_an_entry_with_no_values_is_an_error(catalog_min: Catalog) -> None:
    assert _profile_errors(_with_entry(catalog_min, values={"summary": "  "})) == [
        "competitors.yaml: competitors[acme].values | the entry has no values",
        "competitors.yaml: competitors[acme].values.summary | empty: leave the field out or give it text",
    ]
    assert _profile_errors(_with_entry(catalog_min, values={"summary": "ok", "strengths": []})) == [
        "competitors.yaml: competitors[acme].values.strengths | empty: leave the field out or give it text"
    ]
    assert _profile_errors(_with_entry(catalog_min, values={"summary": "ok", "strengths": ["a", ""]})) == [
        "competitors.yaml: competitors[acme].values.strengths | empty: leave the field out or give it text"
    ]


def test_a_value_for_an_undefined_field_is_an_error(catalog_min: Catalog) -> None:
    assert _profile_errors(_with_entry(catalog_min, values={"summary": "ok", "unlisted": "x"})) == [
        "competitors.yaml: competitors[acme].values | unknown field 'unlisted': define it under fields"
    ]


def test_keys_must_be_unique_and_fit_a_keypath(catalog_min: Catalog) -> None:
    twin = ACME.model_copy(update={"name": "Acme again"})
    twice = with_profile(catalog_min, PROFILE.model_copy(update={"competitors": [ACME, twin]}))
    assert _profile_errors(twice) == ["competitors.yaml: competitors | duplicate competitor key 'acme'"]

    dotted = _with_entry(catalog_min, key="acme.corp")
    assert (
        "competitors.yaml: competitors[acme.corp] | competitor key 'acme.corp' must match [a-z0-9_]{1,60}"
        in (_profile_errors(dotted))
    )

    fields = [*FIELDS, ProfileField(key="summary", label="Again", context_key="facts.audience")]
    assert _profile_errors(with_profile(catalog_min, PROFILE.model_copy(update={"fields": fields}))) == [
        "competitors.yaml: fields | duplicate field key 'summary'"
    ]


def test_a_field_must_name_a_context_key_that_lists_profile_as_a_source(catalog_min: Catalog) -> None:
    unknown = [ProfileField(key="summary", label="Summary", context_key="facts.nope"), FIELDS[1]]
    assert _profile_errors(with_profile(catalog_min, PROFILE.model_copy(update={"fields": unknown}))) == [
        "competitors.yaml: fields[summary].context_key | unknown context key 'facts.nope'"
    ]
    # facts.summary does not accept the profile as a source.
    closed = [ProfileField(key="summary", label="Summary", context_key="facts.summary"), FIELDS[1]]
    assert _profile_errors(with_profile(catalog_min, PROFILE.model_copy(update={"fields": closed}))) == [
        "competitors.yaml: fields[summary].context_key | "
        "context key 'facts.summary' does not list 'profile' among its sources"
    ]


def test_competitors_with_no_fields_are_an_error(catalog_min: Catalog) -> None:
    bare = with_profile(catalog_min, CompetitorProfile(competitors=[ACME]))
    assert "competitors.yaml: fields | competitors are listed but no fields are defined" in _profile_errors(
        bare
    )
