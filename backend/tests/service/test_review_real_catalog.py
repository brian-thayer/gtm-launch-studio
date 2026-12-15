"""Who approves what in the **real** catalog (S36, invariant 4): the battlecard's approver role is ``pmm``, so
Pat (``product``) is refused with the role named and Priya (``pmm``) approves; only ``product`` sets a tier.
Drafted through ``gtm solution generate`` on ``MockLLM`` (invariant 8), like ``test_cli_solution.py``."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.cli import app
from gtm_studio.db.models.asset import AssetVersion as AssetVersionRow
from gtm_studio.domain.errors import NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.review import Decision, ReviewState, can_set_tier, tier_setter_roles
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
    "product": "00000000-0000-4000-8000-000000000004",
    "cs": "00000000-0000-4000-8000-000000000005",
    "product_enablement": "00000000-0000-4000-8000-000000000009",
}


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
def battlecard_version(
    uow_factory: UnitOfWorkFactory, seeded: SeedSummary, catalog: CatalogService, db_session: Session
) -> str:
    """A drafted battlecard: Priya adds the note, Pat sets a tier that plans a battlecard."""
    solutions = SolutionService(uow_factory, catalog)
    solution = solutions.create(_actor(uow_factory, "pmm"), "Recording pause")
    ContextService(uow_factory).add_note(
        _actor(uow_factory, "pmm"), solution.id, "Agents can pause a call recording.", "What changes"
    )
    tier = next(t.key for t in REAL.tiers_by_rank() if "battlecard" in REAL.core_assets(t.key))
    solutions.set_tier(_actor(uow_factory, "product"), solution.id, tier)
    result = runner.invoke(app, ["solution", "generate", solution.id, "--asset", "battlecard"])
    assert result.exit_code == 0, result.output
    return db_session.scalars(select(AssetVersionRow.id)).one()


def test_only_the_product_role_sets_a_tier_in_the_real_catalog() -> None:
    assert tier_setter_roles(REAL) == ["product"]


@pytest.mark.parametrize(
    ("who", "may"),
    [("product", True), ("pmm", False), ("admin", False), ("cs", False), ("product_enablement", False)],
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
        with pytest.raises(NotPermittedError, match="Only Product Manager"):
            solutions.set_tier(actor, solution.id, tier)


def test_pat_cannot_approve_a_battlecard_and_the_refusal_names_product_marketing(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, battlecard_version: str
) -> None:
    reviews = ReviewService(uow_factory, catalog)

    with pytest.raises(NotPermittedError) as refused:
        reviews.decide(_actor(uow_factory, "product"), battlecard_version, Decision.APPROVE)

    assert "Product Marketing (PMM)" in refused.value.detail


def test_priya_approves_the_battlecard(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, battlecard_version: str
) -> None:
    done = ReviewService(uow_factory, catalog).decide(
        _actor(uow_factory, "pmm"), battlecard_version, Decision.APPROVE
    )

    assert done.state is ReviewState.APPROVED
    assert done.decided_by_name == "Priya Marketing"


def test_an_administrator_cannot_approve_the_battlecard(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, battlecard_version: str
) -> None:
    with pytest.raises(NotPermittedError):
        ReviewService(uow_factory, catalog).decide(
            _actor(uow_factory, "admin"), battlecard_version, Decision.APPROVE
        )
