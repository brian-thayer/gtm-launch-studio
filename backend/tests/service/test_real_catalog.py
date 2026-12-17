"""The real catalog (``gtm_catalog/``, the user's GTM framework as data) loads, validates and matches the
dev users. Few tests read it (the ``settings`` fixture points the rest at ``catalog_min``). ``sources/`` is
never read."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from gtm_studio.auth.dev_users import load_dev_users
from gtm_studio.catalog.families import KNOWN_FORMATS, format_label
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.catalog.source import check_catalog
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.identity import SYSTEM_ROLES
from gtm_studio.domain.planner import plan
from gtm_studio.domain.readiness import board_columns
from gtm_studio.settings import REPO_ROOT, Settings

REAL = REPO_ROOT / "gtm_catalog"


@pytest.fixture(scope="module")
def real() -> Catalog:
    return load_catalog(REAL)


def test_the_real_catalog_has_no_errors() -> None:
    catalog, issues = check_catalog(REAL)
    assert catalog is not None
    assert [i for i in issues if i.level == "error"] == []


def test_the_demo_taxonomy_has_not_leaked_into_the_real_catalog(real: Catalog) -> None:
    """The synthetic demo's keys must never end up in the user's catalog."""
    demo_only = {"tier_1", "tier_2", "tier_3", "beta_approved"}
    keys = {tier.key for tier in real.tiers.tiers} | {gate.key for gate in real.lifecycle.gates}
    keys |= {role.key for role in real.lifecycle.roles}
    assert keys.isdisjoint(demo_only)


def test_the_dev_users_hold_exactly_the_real_catalogs_roles(real: Catalog) -> None:
    """One dev user per role of the real catalog, so a sign-in can approve at every gate. Add a user to
    ``config/dev_users.yaml`` when the catalog gains a role. (The demo catalog's roles are not covered: e2e
    runs on it and signs in as the admin.)"""
    seeds = load_dev_users(REPO_ROOT / "config" / "dev_users.yaml")
    held = {role for seed in seeds for role in seed.roles} - SYSTEM_ROLES
    assert held == {role.key for role in real.lifecycle.roles}
    assert all(len(seed.roles) == 1 for seed in seeds)  # one role each: a dev user is one role's person


def test_one_asset_decides_the_tier_and_every_tier_plans_it(real: Catalog) -> None:
    """The planner has to draft the tier decider before it knows the tier, so every tier must include it
    (S13: it sits in the smallest tier's core, which every tier inherits)."""
    decider = real.tier_decider()
    assert decider is not None
    assert decider.spec.foundation
    for tier in real.tiers.tiers:
        assert decider.spec.key in real.core_assets(tier.key), tier.key


def test_the_board_names_each_assets_approvers_and_the_file_it_is_meant_to_be(real: Catalog) -> None:
    """S46b, on the real catalog: the pitch deck is a PowerPoint that PMM approves, the sales play a Word
    document that Enablement approves, and the board's columns say so without a second lookup."""
    labels = {role.key: role.label for role in real.lifecycle.roles}
    columns = {c.asset_key: c for c in board_columns(real, [plan(real, "t1").items], labels)}

    deck, play = columns["pitch_deck"], columns["sales_play"]
    assert [r.key for r in deck.approver_roles] == ["pmm"]
    assert [r.key for r in play.approver_roles] == ["enablement"]
    assert [r.label for r in deck.approver_roles] == [labels["pmm"]]
    assert (format_label(deck.primary_format), format_label(play.primary_format)) == (
        "PowerPoint (.pptx)",
        "Word (.docx)",
    )
    # A planned asset with no asset type yet has neither.
    undefined = columns["customer_email"]
    assert undefined.approver_roles == () and undefined.primary_format is None
    # Everything the catalog defines has a person who can approve it (nothing is left without a reviewer).
    assert all(c.approver_roles for key, c in columns.items() if key in real.asset_types)


def test_every_rubric_checks_grounding_and_external_ones_also_brand_and_compliance(real: Catalog) -> None:
    """The add-asset-type convention: grounding always, plus brand and terminology and compliance for an
    external audience. Keeps later asset types (S13's follow-ups, S14) honest."""
    assert real.asset_types
    for key, asset in real.asset_types.items():
        criteria = {criterion.key for criterion in asset.rubric.criteria}
        assert "grounding" in criteria, key
        if asset.spec.audience == "external":
            assert {"brand_and_terminology", "compliance"} <= criteria, key


def test_every_asset_has_a_primary_format_that_it_offers_and_the_backend_knows(real: Catalog) -> None:
    """S13b: the renderers and the viewer read ``primary_format`` to know what each asset is meant to be."""
    assert real.asset_types
    for key, asset in real.asset_types.items():
        spec = asset.spec
        assert spec.primary_format in spec.formats, key
        assert set(spec.formats) <= KNOWN_FORMATS, key
        assert len(spec.formats) == len(set(spec.formats)), key


def test_no_asset_depends_on_one_that_its_tier_does_not_plan(real: Catalog) -> None:
    """S13e: every T1-only asset depends on the positioning brief, which is core at T1 only. So an asset
    that can appear at a smaller tier (core, optional or triggered there) must not depend on a larger
    tier's asset, or its draft would wait for something that tier never plans."""
    for tier in real.tiers_by_rank():
        core = set(real.core_assets(tier.key))
        can_appear = core | set(tier.optional)
        for trigger in real.tiers.triggers:
            if trigger.tiers is None or tier.key in trigger.tiers:
                can_appear |= set(trigger.assets)
        for key in sorted(can_appear & real.asset_types.keys()):
            missing = set(real.asset_types[key].spec.depends_on) - core
            assert not missing, (
                f"{key} at {tier.key} depends on {sorted(missing)}, which {tier.key} does not plan"
            )


def test_the_t1_field_assets_are_defined_and_depend_on_the_positioning_brief(real: Catalog) -> None:
    """S13e: the five T1 core types the sources name besides the battlecard, deck, KB and email."""
    five = ["sales_play", "product_page", "se_demo", "internal_briefing_training", "cs_impact"]
    assert set(five) <= real.asset_types.keys()
    assert set(five) <= set(real.core_assets("t1"))
    assert set(five).isdisjoint(real.core_assets("t2"))
    for key in five:
        assert real.asset_types[key].spec.depends_on == ["customer_value_positioning"], key


def test_the_asset_types_that_ask_for_competitor_facts_name_keys_the_catalog_has(real: Catalog) -> None:
    """S13b: the battlecard draws on competitor facts, so its required context must be keys with a label and
    a description, as lists (one item per competitor, difference or objection)."""
    for key in ("solution.competitors", "solution.differentiators", "solution.objections"):
        context_key = real.context_keys[key]
        assert context_key.type == "list", key
        assert context_key.label and context_key.description, key
    required = set(real.asset_types["battlecard"].spec.required_context)
    assert {"solution.competitors", "solution.differentiators"} <= required
    assert "solution.objections" not in required  # optional: the prompt uses it when the snapshot has it


@pytest.fixture
def settings(settings: Settings) -> Settings:
    """Shadows the shared fixture: the app in this module's tests serves the real catalog."""
    return settings.model_copy(update={"catalog_dir": REAL})


def test_the_app_starts_on_the_real_catalog_and_serves_it(
    login_as: Callable[..., TestClient], real: Catalog
) -> None:
    """Start-up validates the catalog and syncs its roles; the admin then reads it through the API."""
    body = login_as("admin").get("/api/catalog").json()
    assert body["version_hash"] == real.version_hash
    assert body["issues"]["errors"] == 0
    assert [gate["key"] for gate in body["gates"]] == [gate.key for gate in real.gates_in_order()]
    assert {role["key"] for role in body["roles"]} == {role.key for role in real.lifecycle.roles}
    assert [tier["key"] for tier in body["tiers"]] == [tier.key for tier in real.tiers_by_rank()]


def test_the_real_catalog_themes_the_app(client: TestClient, real: Catalog) -> None:
    """ADR-0008: the logo and every mapped pictogram are served, and the stripe has a gradient."""
    body = client.get("/api/branding").json()
    assert body["logo_url"] and len(body["gradient"]) >= 2
    assert set(body["icons"]) == set(real.brand.visual.ui.icons)
    for url in [body["logo_url"], *body["icons"].values()]:
        response = client.get(url)
        assert (response.status_code, response.headers["content-type"]) == (200, "image/svg+xml"), url
