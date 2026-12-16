"""Who approves what in the **real** catalog (S36, S46f, ADR-0012, invariant 4): two working roles, ``pmm``
and ``enablement``, and the administrator, who approves nothing.

PMM approves the battlecard, the pitch deck, the release notes, the changelog and the tier classification, and
is the only role that sets a tier; Enablement approves the sales play, the SE demo, the support impact KB and
the CS impact, and is refused on the battlecard. Drafted through ``gtm solution generate`` on ``MockLLM``
(invariant 8), like ``test_cli_solution.py``."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.cli import app
from gtm_studio.db.models.asset import Asset
from gtm_studio.db.models.asset import AssetVersion as AssetVersionRow
from gtm_studio.domain.errors import NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.review import (
    Decision,
    ReviewState,
    can_set_tier,
    reviewable_asset_keys,
    tier_setter_roles,
)
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.reviews import ReviewService
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import REPO_ROOT, Settings

runner = CliRunner()
REAL_DIR = REPO_ROOT / "gtm_catalog"
REAL = load_catalog(REAL_DIR)
IDS = {
    "admin": "00000000-0000-4000-8000-000000000001",
    "viewer": "00000000-0000-4000-8000-000000000002",
    "pmm": "00000000-0000-4000-8000-000000000003",
    "enablement": "00000000-0000-4000-8000-000000000009",
}
PMM_ASSETS = ["battlecard", "pitch_deck", "release_notes", "changelog", "tier_classification"]
ENABLEMENT_ASSETS = ["sales_play", "se_demo", "support_impact_kb", "cs_impact"]


@pytest.fixture(autouse=True)
def _point_the_cli_at_the_test_database(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GTM_ENV", "test")
    monkeypatch.setenv("GTM_DB_URL", settings.db_url)
    monkeypatch.setenv("GTM_CATALOG_DIR", str(REAL_DIR))
    monkeypatch.setenv("GTM_STORAGE_DIR", str(settings.storage_dir))


def _actor(uow_factory: UnitOfWorkFactory, who: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(IDS[who])
    assert actor is not None
    return actor


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory) -> CatalogService:
    service = CatalogService(FileCatalogSource(REAL_DIR), uow_factory)
    service.load_initial()
    assert service.state == "ok"
    return service


@pytest.fixture
def draft(uow_factory: UnitOfWorkFactory, seeded: SeedSummary, catalog: CatalogService, db_session: Session):
    """``draft("sales_play")``: the ID of a version of that asset, drafted on a solution at the biggest tier
    (the one that plans every asset). Priya adds the note and sets the tier."""
    solutions = SolutionService(uow_factory, catalog)
    solution = solutions.create(_actor(uow_factory, "pmm"), "Recording pause")
    ContextService(uow_factory).add_note(
        _actor(uow_factory, "pmm"), solution.id, "Agents can pause a call recording.", "What changes"
    )
    solutions.set_tier(_actor(uow_factory, "pmm"), solution.id, REAL.tiers_by_rank()[0].key)

    def make(asset_key: str) -> str:
        result = runner.invoke(app, ["solution", "generate", solution.id, "--asset", asset_key])
        assert result.exit_code == 0, result.output
        return db_session.scalars(
            select(AssetVersionRow.id)
            .join(Asset, Asset.id == AssetVersionRow.asset_id)
            .where(Asset.solution_id == solution.id, Asset.asset_type_key == asset_key)
        ).one()

    return make


def test_the_catalog_declares_exactly_two_working_roles() -> None:
    assert sorted(role.key for role in REAL.lifecycle.roles) == ["enablement", "pmm"]
    assert [role.label for role in REAL.lifecycle.roles] == ["Product Marketing (PMM)", "Enablement"]


def test_only_pmm_sets_a_tier_in_the_real_catalog() -> None:
    assert tier_setter_roles(REAL) == ["pmm"]


@pytest.mark.parametrize(
    ("who", "may"), [("pmm", True), ("enablement", False), ("admin", False), ("viewer", False)]
)
def test_who_may_set_a_tier(
    who: str, may: bool, uow_factory: UnitOfWorkFactory, seeded: SeedSummary, catalog: CatalogService
) -> None:
    actor = _actor(uow_factory, who)
    assert can_set_tier(actor, REAL) is may
    solutions = SolutionService(uow_factory, catalog)
    solution = solutions.create(_actor(uow_factory, "pmm"), "Recording pause")
    tier = REAL.tiers_by_rank()[-1].key
    if may:
        assert solutions.set_tier(actor, solution.id, tier).tier_key == tier
    else:
        with pytest.raises(NotPermittedError, match="Only Product Marketing"):
            solutions.set_tier(actor, solution.id, tier)


def test_each_role_may_review_the_assets_the_mapping_gives_it(
    uow_factory: UnitOfWorkFactory, seeded: SeedSummary
) -> None:
    """The approver map of ADR-0012 on the real catalog, read from the catalog (no asset or role in code)."""
    pmm = reviewable_asset_keys(_actor(uow_factory, "pmm"), REAL)
    enablement = reviewable_asset_keys(_actor(uow_factory, "enablement"), REAL)

    assert set(PMM_ASSETS) <= pmm
    assert set(ENABLEMENT_ASSETS) <= enablement
    assert not set(PMM_ASSETS) & enablement
    assert not set(ENABLEMENT_ASSETS) & pmm
    assert reviewable_asset_keys(_actor(uow_factory, "admin"), REAL) == frozenset()  # invariant 4
    assert reviewable_asset_keys(_actor(uow_factory, "viewer"), REAL) == frozenset()


def test_enablement_cannot_approve_a_battlecard_and_the_refusal_names_product_marketing(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, draft
) -> None:
    reviews = ReviewService(uow_factory, catalog)

    with pytest.raises(NotPermittedError) as refused:
        reviews.decide(_actor(uow_factory, "enablement"), draft("battlecard"), Decision.APPROVE)

    assert "Product Marketing (PMM)" in refused.value.detail


@pytest.mark.parametrize("asset_key", ["battlecard", "pitch_deck"])
def test_priya_approves_what_pmm_owns(
    asset_key: str, uow_factory: UnitOfWorkFactory, catalog: CatalogService, draft
) -> None:
    done = ReviewService(uow_factory, catalog).decide(
        _actor(uow_factory, "pmm"), draft(asset_key), Decision.APPROVE
    )

    assert done.state is ReviewState.APPROVED
    assert done.decided_by_name == "Priya Marketing"


@pytest.mark.parametrize("asset_key", ["sales_play", "se_demo"])
def test_peyton_approves_what_enablement_owns_and_pmm_is_refused(
    asset_key: str, uow_factory: UnitOfWorkFactory, catalog: CatalogService, draft
) -> None:
    reviews = ReviewService(uow_factory, catalog)
    version = draft(asset_key)

    with pytest.raises(NotPermittedError) as refused:
        reviews.decide(_actor(uow_factory, "pmm"), version, Decision.APPROVE)
    done = reviews.decide(_actor(uow_factory, "enablement"), version, Decision.APPROVE)

    assert "Enablement" in refused.value.detail
    assert done.state is ReviewState.APPROVED
    assert done.decided_by_name == "Peyton Enablement"


def test_an_administrator_cannot_approve_the_battlecard(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, draft
) -> None:
    with pytest.raises(NotPermittedError):
        ReviewService(uow_factory, catalog).decide(
            _actor(uow_factory, "admin"), draft("battlecard"), Decision.APPROVE
        )
