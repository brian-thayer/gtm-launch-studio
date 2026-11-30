"""The real catalog (``gtm_catalog/``, the user's GTM framework as data) loads, validates and matches the
dev users. Few tests read it (the ``settings`` fixture points the rest at ``catalog_min``). ``sources/`` is
never read."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from gtm_studio.auth.dev_users import load_dev_users
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.catalog.source import check_catalog
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.identity import SYSTEM_ROLES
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
    demo_only = {"tier_1", "tier_2", "tier_3", "beta_approved", "launch_owner"}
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
