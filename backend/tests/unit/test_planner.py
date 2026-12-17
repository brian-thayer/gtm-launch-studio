"""The planner (ported from the old POC's planning rules that V1 keeps): core inheritance, the foundation
first, only the tier decider before a tier is set, and undefined or unsupported assets listed, not fatal.
Run against ``catalog_min``, the demo catalog and the real ``gtm_catalog/``."""

import pytest

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.catalog import Catalog, Trigger
from gtm_studio.domain.drafting import FAMILIES
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.planner import OPT_IN_REASON, PlanChoices, is_true, plan, true_context_keys
from gtm_studio.domain.solution import FactView, SourceRef
from gtm_studio.settings import REPO_ROOT

DEMO = load_catalog(REPO_ROOT / "fixtures" / "demo" / "catalog")
REAL = load_catalog(REPO_ROOT / "gtm_catalog")
MIN = load_catalog(REPO_ROOT / "backend" / "tests" / "fixtures" / "catalog_min")
CATALOGS = [pytest.param(MIN, id="catalog_min"), pytest.param(DEMO, id="demo"), pytest.param(REAL, id="real")]
TIERS = [
    pytest.param(catalog, tier.key, id=f"{name}-{tier.key}")
    for name, catalog in (("min", MIN), ("demo", DEMO), ("real", REAL))
    for tier in catalog.tiers_by_rank()
]


@pytest.mark.parametrize(("catalog", "tier_key"), TIERS)
def test_the_plan_is_the_tiers_core_assets_with_inheritance(catalog: Catalog, tier_key: str) -> None:
    result = plan(catalog, tier_key)

    assert result.tier_key == tier_key
    assert {item.asset_key for item in result.items} == set(catalog.core_assets(tier_key))
    assert len(result.items) == len({item.asset_key for item in result.items})


@pytest.mark.parametrize(("catalog", "tier_key"), TIERS)
def test_the_foundation_comes_first_and_the_rest_keep_catalog_order(catalog: Catalog, tier_key: str) -> None:
    items = plan(catalog, tier_key).items
    foundation = [item.asset_key for item in items if item.foundation]
    rest = [item.asset_key for item in items if not item.foundation]

    assert [item.asset_key for item in items] == foundation + rest
    assert rest == [key for key in catalog.core_assets(tier_key) if key not in foundation]


def test_a_bigger_tier_includes_every_smaller_tiers_assets() -> None:
    assert [item.asset_key for item in plan(MIN, "tier_small").items] == ["brief", "classify"]
    assert [item.asset_key for item in plan(MIN, "tier_big").items] == ["brief", "classify", "deep_dive"]
    keys = {
        tier.key: {item.asset_key for item in plan(REAL, tier.key).items} for tier in REAL.tiers_by_rank()
    }
    assert keys["t3"] == {"tier_classification", "release_notes", "changelog"}
    assert keys["t3"] < keys["t2"] < keys["t1"]
    assert keys["t2"] - keys["t3"] == {"enablement_snippet", "community_hub_entry"}


def test_the_foundation_of_each_real_tier_is_listed_first() -> None:
    t1 = plan(REAL, "t1").items
    assert [item.asset_key for item in t1[:2]] == ["customer_value_positioning", "tier_classification"]
    assert plan(REAL, "t3").items[0].asset_key == "tier_classification"


def test_the_battlecard_is_core_at_t1_and_offered_at_t2_and_the_pitch_deck_is_t1_only() -> None:
    """S13b. Neither depends on the positioning asset (core at T1 only), and both are internal. With no
    trigger fact the T2 battlecard is "available later" (S32b plans it when the fact is true). S34b gave
    their families a writer schema, so at T1 they are drafted."""
    t1 = {item.asset_key: item for item in plan(REAL, "t1").items}
    assert {"battlecard", "pitch_deck"} <= t1.keys()
    assert {t1[key].status for key in ("battlecard", "pitch_deck")} == {"plannable"}
    assert {t1[key].audience for key in ("battlecard", "pitch_deck")} == {"internal"}
    assert not REAL.asset_types["battlecard"].spec.depends_on
    assert not REAL.asset_types["pitch_deck"].spec.depends_on

    t2 = plan(REAL, "t2")
    later = {item.asset_key: item.why for item in t2.available_later}
    assert t2.items and {"battlecard", "pitch_deck"}.isdisjoint(item.asset_key for item in t2.items)
    assert "When needed: Customer conversations change." in later["battlecard"]
    assert "pitch_deck" not in later

    t3 = plan(REAL, "t3")
    assert {"battlecard", "pitch_deck"}.isdisjoint(item.asset_key for item in t3.items)
    assert {"battlecard", "pitch_deck"}.isdisjoint(item.asset_key for item in t3.available_later)


@pytest.mark.parametrize("catalog", CATALOGS)
def test_with_no_tier_only_the_asset_that_decides_the_tier_is_planned(catalog: Catalog) -> None:
    decider = catalog.tier_decider()
    assert decider is not None

    result = plan(catalog, None)

    assert result.tier_key is None
    assert [(item.asset_key, item.status) for item in result.items] == [(decider.spec.key, "plannable")]
    assert result.available_later == ()


def test_an_asset_with_no_folder_is_listed_not_fatal() -> None:
    items = {item.asset_key: item for item in plan(REAL, "t1").items}

    missing = items["customer_email"]  # the one T1 core key with no folder yet (S13e defined the other five)
    assert (missing.status, missing.name, missing.family, missing.audience) == (
        "not_defined",
        "customer_email",
        None,
        None,
    )
    assert items["customer_value_positioning"].status == "plannable"
    # Every asset with a folder is defined; it is plannable only when the writer has a schema for its family.
    defined = {key for key, item in items.items() if item.status != "not_defined"}
    assert defined == {key for key in items if key in REAL.asset_types}
    drafted = {key for key in defined if REAL.asset_types[key].spec.family in FAMILIES}
    assert {key for key, item in items.items() if item.status == "plannable"} == drafted


def test_an_asset_of_a_family_with_no_schema_is_listed_not_fatal() -> None:
    items = {item.asset_key: item for item in plan(DEMO, "tier_3").items}

    assert items["launch_video_customer"].status == "family_not_supported"
    assert items["launch_video_customer"].family == "launch_video"
    assert items["gtm_brief"].status == "plannable"
    assert [item.asset_key for item in plan(DEMO, "tier_3").plannable] == [
        key for key, item in items.items() if item.status == "plannable"
    ]


def test_the_supported_families_can_be_narrowed() -> None:
    items = plan(MIN, "tier_big", supported_families={"generic_doc"}).items

    assert {item.asset_key: item.status for item in items} == {
        "brief": "plannable",
        "classify": "family_not_supported",
        "deep_dive": "plannable",
    }


def test_an_item_carries_what_the_ui_needs() -> None:
    brief = next(item for item in plan(MIN, "tier_small").items if item.asset_key == "brief")

    assert (brief.name, brief.audience, brief.family, brief.gate, brief.foundation) == (
        MIN.asset_types["brief"].spec.name,
        "internal",
        "generic_doc",
        "gate_one",
        True,
    )
    assert brief.required_context == tuple(MIN.asset_types["brief"].spec.required_context)


def test_an_item_names_the_file_the_asset_is_meant_to_be() -> None:
    """S46b: ``primary_format`` is the spec's key (the API names it), and an undefined type has none."""
    items = {item.asset_key: item for item in plan(REAL, "t1").items}

    assert items["pitch_deck"].primary_format == "pptx"
    assert items["sales_play"].primary_format == "docx"
    assert items["customer_email"].status == "not_defined" and items["customer_email"].primary_format is None
    # Every defined item names what its spec says.
    for item in plan(MIN, "tier_small").items:
        assert item.primary_format == MIN.asset_types[item.asset_key].spec.primary_format


def test_optional_and_when_needed_assets_are_listed_but_not_planned() -> None:
    big = plan(MIN, "tier_big")
    later = {item.asset_key: item for item in big.available_later}

    assert {item.asset_key for item in big.items}.isdisjoint(later)
    assert set(later) == {"extra_note", "setup_guide"}
    assert later["extra_note"].why.startswith("Optional at Big")
    assert later["setup_guide"].name == MIN.asset_types["setup_guide"].spec.name
    assert "Needs setup" in later["setup_guide"].why
    # Optional is never inherited: the smaller tier has none, but the trigger applies to every tier.
    assert {item.asset_key for item in plan(MIN, "tier_small").available_later} == {"setup_guide"}


def test_a_triggered_asset_that_is_core_at_the_tier_is_not_listed_twice() -> None:
    # `support_impact_kb` is core at t1 but only triggered at t2 and t3.
    t1 = plan(REAL, "t1")
    assert "support_impact_kb" in {item.asset_key for item in t1.items}
    assert "support_impact_kb" not in {item.asset_key for item in t1.available_later}
    t3 = {item.asset_key: item for item in plan(REAL, "t3").available_later}
    assert t3["support_impact_kb"].why.startswith("When needed: ")
    assert "internal_launch_video" in {item.asset_key for item in t1.available_later}
    assert "No asset type is defined for it yet." in t3["technical_guide"].why
    assert t3["technical_guide"].name == "technical_guide"


def test_an_unknown_tier_is_not_found() -> None:
    with pytest.raises(NotFoundError):
        plan(MIN, "tier_nope")


# ------------------------------------------------------------------ applied triggers and opt-ins (S32b)
CONVERSATIONS = "solution.changes_customer_conversations"
NEEDS_SETUP = "facts.needs_setup"


def _fact(context_key: str | None, value: str, *, confirmed: bool = True, keypath: str = "aha.x") -> FactView:
    return FactView(
        keypath=keypath,
        label="Label",
        value=value,
        value_hash="h",
        version=1,
        version_id="v",
        context_key=context_key,
        confirmed=confirmed,
        source=SourceRef(id="s", kind="aha_file", label="export.csv", seq=1),
    )


def _with_triggers(catalog: Catalog, *triggers: Trigger) -> Catalog:
    return catalog.model_copy(update={"tiers": catalog.tiers.model_copy(update={"triggers": list(triggers)})})


@pytest.mark.parametrize("text", ["true", "True", "TRUE", " yes ", "Y", "1"])
def test_a_yes_is_true(text: str) -> None:
    assert is_true(text)


@pytest.mark.parametrize("text", ["false", "no", "0", "", "maybe", "true story", "not true"])
def test_anything_else_is_not_true(text: str) -> None:
    assert not is_true(text)


def test_only_a_confirmed_tagged_yes_makes_a_context_key_true() -> None:
    facts = [
        _fact(CONVERSATIONS, "Yes"),
        _fact(NEEDS_SETUP, "no", keypath="aha.b"),
        _fact(None, "true", keypath="aha.c"),  # not tagged with a catalog key
        _fact("facts.other", "true", confirmed=False, keypath="aha.d"),  # not confirmed
    ]

    assert true_context_keys(facts) == {CONVERSATIONS}


def test_one_true_fact_is_enough_when_two_facts_tag_one_key() -> None:
    facts = [_fact(NEEDS_SETUP, "no", keypath="aha.a"), _fact(NEEDS_SETUP, "yes", keypath="aha.b")]

    assert true_context_keys(facts) == {NEEDS_SETUP}


def test_a_true_trigger_fact_plans_the_battlecard_at_t2_with_its_reason() -> None:
    """The acceptance case: T2 with the conversations-change fact true plans the battlecard and says why."""
    with_fact = plan(REAL, "t2", PlanChoices(true_context_keys=frozenset({CONVERSATIONS})))
    without = plan(REAL, "t2", PlanChoices())

    battlecard = {item.asset_key: item for item in with_fact.items}["battlecard"]
    assert (battlecard.origin, battlecard.reason) == (
        "trigger",
        "Planned because: Customer conversations change",
    )
    assert battlecard.name == REAL.asset_types["battlecard"].spec.name
    assert "battlecard" not in {item.asset_key for item in without.items}
    assert "battlecard" in {item.asset_key for item in without.available_later}
    assert "battlecard" not in {item.asset_key for item in with_fact.available_later}
    # Everything else about the plan is the same.
    core = [item.asset_key for item in with_fact.items if item.origin == "core"]
    assert core == [item.asset_key for item in without.items]


def test_a_trigger_fact_does_nothing_at_a_tier_the_trigger_does_not_name() -> None:
    choices = PlanChoices(true_context_keys=frozenset({CONVERSATIONS}))
    t3 = plan(REAL, "t3", choices)

    assert "battlecard" not in {item.asset_key for item in t3.items}
    assert "battlecard" not in {item.asset_key for item in t3.available_later}


def test_a_trigger_for_an_asset_that_is_core_does_not_repeat_it() -> None:
    t1 = plan(REAL, "t1", PlanChoices(true_context_keys=frozenset({CONVERSATIONS})))

    items = {item.asset_key: item for item in t1.items}
    assert [item.asset_key for item in t1.items].count("battlecard") == 1
    assert (items["battlecard"].origin, items["battlecard"].reason) == ("core", None)


def test_a_trigger_that_names_every_tier_applies_at_each() -> None:
    choices = PlanChoices(true_context_keys=frozenset({NEEDS_SETUP}))

    for tier in ("tier_small", "tier_big"):
        added = [item for item in plan(MIN, tier, choices).items if item.origin == "trigger"]
        assert [item.asset_key for item in added] == ["setup_guide"]
        assert added[0].reason == "Planned because: Needs setup"
        assert added[0].status == "plannable"


def test_a_trigger_that_a_person_decides_never_applies_from_facts() -> None:
    """``context_key: null`` (press and analyst content, the webinar) has no fact to read: nothing records the
    person's decision yet, so it is not planned whatever the facts say."""
    every_key = PlanChoices(true_context_keys=frozenset(REAL.context_keys))
    person = next(t for t in REAL.tiers.triggers if t.context_key is None)

    planned = {item.asset_key: item for item in plan(REAL, "t1", every_key).items}

    assert not set(person.assets) & {key for key, item in planned.items() if item.origin == "trigger"}


def test_an_asset_named_by_two_applied_triggers_gets_each_label_once() -> None:
    first = MIN.tiers.triggers[0]
    catalog = _with_triggers(
        MIN,
        first,
        first.model_copy(update={"key": "again", "label": "Needs setup again"}),
        first.model_copy(update={"key": "same_label"}),
    )

    result = plan(catalog, "tier_big", PlanChoices(true_context_keys=frozenset({NEEDS_SETUP})))

    assert [(i.asset_key, i.reason) for i in result.items if i.origin == "trigger"] == [
        ("setup_guide", "Planned because: Needs setup; Needs setup again")
    ]


def test_an_opted_in_optional_asset_is_planned_after_the_core_with_its_reason() -> None:
    result = plan(MIN, "tier_big", PlanChoices(opted_in=frozenset({"extra_note"})))

    assert [item.asset_key for item in result.items] == ["brief", "classify", "deep_dive", "extra_note"]
    extra = result.items[-1]
    assert (extra.origin, extra.reason, extra.status) == ("opt_in", OPT_IN_REASON, "plannable")
    assert "extra_note" not in {item.asset_key for item in result.available_later}


def test_an_optional_asset_nobody_opted_into_is_available_later_and_marked_optional() -> None:
    later = {item.asset_key: item for item in plan(MIN, "tier_big").available_later}

    assert later["extra_note"].optional is True
    assert later["setup_guide"].optional is False  # a trigger's asset is planned by its fact


def test_an_opt_in_counts_only_for_an_asset_the_tier_lists_as_optional() -> None:
    # `extra_note` is optional at tier_big only (never inherited); `setup_guide` belongs to a trigger.
    choices = PlanChoices(opted_in=frozenset({"extra_note", "setup_guide", "brief", "no_such_asset"}))

    small = plan(MIN, "tier_small", choices)
    big = plan(MIN, "tier_big", choices)

    assert [item.asset_key for item in small.items] == ["brief", "classify"]
    assert [(item.asset_key, item.origin) for item in big.items] == [
        ("brief", "core"),
        ("classify", "core"),
        ("deep_dive", "core"),
        ("extra_note", "opt_in"),
    ]


def test_an_opted_in_asset_with_no_folder_or_no_schema_is_listed_with_its_status() -> None:
    t1 = plan(REAL, "t1", PlanChoices(opted_in=frozenset({"internal_launch_video"}))).items
    t3 = plan(REAL, "t3", PlanChoices(opted_in=frozenset({"team_heads_up"}))).items

    video = {item.asset_key: item for item in t1}["internal_launch_video"]
    heads_up = {item.asset_key: item for item in t3}["team_heads_up"]
    assert (video.origin, video.status) == ("opt_in", "family_not_supported")
    assert (heads_up.origin, heads_up.status, heads_up.name) == ("opt_in", "not_defined", "team_heads_up")


def test_a_trigger_keeps_an_asset_the_person_also_opted_into() -> None:
    big = next(tier for tier in MIN.tiers.tiers if tier.key == "tier_big")
    tiers = [
        big.model_copy(update={"optional": ["setup_guide"]}) if tier.key == "tier_big" else tier
        for tier in MIN.tiers.tiers
    ]
    catalog = MIN.model_copy(update={"tiers": MIN.tiers.model_copy(update={"tiers": tiers})})
    choices = PlanChoices(frozenset({NEEDS_SETUP}), frozenset({"setup_guide"}))

    items = [item for item in plan(catalog, "tier_big", choices).items if item.asset_key == "setup_guide"]

    assert [(item.origin, item.reason) for item in items] == [("trigger", "Planned because: Needs setup")]


def test_choices_change_nothing_while_no_tier_is_set() -> None:
    choices = PlanChoices(frozenset({CONVERSATIONS}), frozenset({"internal_launch_video"}))

    assert plan(REAL, None, choices) == plan(REAL, None)


def test_a_planned_foundation_asset_is_first_whatever_adds_it() -> None:
    spec = MIN.asset_types["setup_guide"].spec.model_copy(update={"foundation": True})
    catalog = MIN.model_copy(
        update={
            "asset_types": {
                **MIN.asset_types,
                "setup_guide": MIN.asset_types["setup_guide"].model_copy(update={"spec": spec}),
            }
        }
    )

    items = plan(catalog, "tier_big", PlanChoices(frozenset({NEEDS_SETUP}))).items

    keys = [item.asset_key for item in items]
    foundation = [item.asset_key for item in items if item.foundation]
    assert "setup_guide" in foundation
    assert keys[: len(foundation)] == foundation  # every foundation asset before any other
