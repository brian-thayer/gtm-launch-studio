"""The planner (ported from the old POC's planning rules that V1 keeps): core inheritance, the foundation
first, only the tier decider before a tier is set, and undefined or unsupported assets listed, not fatal.
Run against ``catalog_min``, the demo catalog and the real ``gtm_catalog/``."""

import pytest

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.drafting import FAMILIES
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.planner import plan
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
    """S13b. Neither depends on the positioning asset (core at T1 only), and both are internal. S32 plans core
    assets only: the T2 battlecard waits for its trigger fact to be applied (S32b), so here it is "available
    later". Their family has no writer schema yet (S34b), so at T1 they are listed, not drafted."""
    t1 = {item.asset_key: item for item in plan(REAL, "t1").items}
    assert {"battlecard", "pitch_deck"} <= t1.keys()
    assert {t1[key].status for key in ("battlecard", "pitch_deck")} == {"family_not_supported"}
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
