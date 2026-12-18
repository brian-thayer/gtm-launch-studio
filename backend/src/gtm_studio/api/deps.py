"""Shared FastAPI dependencies. Per-request wiring only: no business rules."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from gtm_studio.adapters.aha import aha_limits, build_aha_reader, load_aha_columns
from gtm_studio.adapters.docs import build_document_extractor, document_limits
from gtm_studio.adapters.freshness import load_freshness_rules
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.llm import build_llm_client
from gtm_studio.adapters.storage import build_blob_store
from gtm_studio.auth.oidc import OidcAuthProvider
from gtm_studio.db.deps import get_session as get_session  # re-export: routers import deps from here
from gtm_studio.db.deps import get_uow_factory
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.board import BoardService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.directory import DirectoryService
from gtm_studio.services.drafts import DraftService
from gtm_studio.services.freshness import FreshnessService
from gtm_studio.services.imports import ImportService
from gtm_studio.services.jobs import JobService
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.llm import LlmService
from gtm_studio.services.packs import PackService
from gtm_studio.services.ports import LLMClient, UnitOfWorkFactory
from gtm_studio.services.reviews import ReviewService
from gtm_studio.services.solutions import SolutionService
from gtm_studio.services.workers import WorkerStatus
from gtm_studio.settings import Settings


def get_settings(request: Request) -> Settings:
    """The Settings instance ``create_app`` stored on the app. Override it in tests with
    ``app.dependency_overrides``."""
    settings: Settings = request.app.state.settings
    return settings


def get_worker_status(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> WorkerStatus:
    """What the workers say they are doing (S46e). Read from their heartbeat rows, never from the API's own
    settings: the worker is another process and may have been started differently."""
    return WorkerStatus(uow_factory)


WorkerStatusDep = Annotated[WorkerStatus, Depends(get_worker_status)]


def get_activity_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> ActivityService:
    return ActivityService(uow_factory)


ActivityServiceDep = Annotated[ActivityService, Depends(get_activity_service)]


def get_catalog_service(request: Request) -> CatalogService:
    """The one ``CatalogService`` the lifespan built. It holds the loaded catalog in memory, so unlike the
    other services it is shared, not built per request from the unit-of-work factory."""
    service: CatalogService | None = getattr(request.app.state, "catalog_service", None)
    if service is None:
        raise RuntimeError("no catalog service: the app lifespan did not run (use `with TestClient(app)`)")
    return service


CatalogServiceDep = Annotated[CatalogService, Depends(get_catalog_service)]


def get_solution_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
) -> SolutionService:
    return SolutionService(uow_factory, catalog)


SolutionServiceDep = Annotated[SolutionService, Depends(get_solution_service)]


def get_launch_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LaunchService:
    """Built per request. ``launch_naming.yaml`` is read each time (a few lines), so an edit applies at once;
    a broken file is a 422 naming it."""
    return LaunchService(uow_factory, load_launch_naming(settings.launch_naming_file))


LaunchServiceDep = Annotated[LaunchService, Depends(get_launch_service)]


def get_directory_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> DirectoryService:
    return DirectoryService(uow_factory)


DirectoryServiceDep = Annotated[DirectoryService, Depends(get_directory_service)]


def get_context_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    settings: Annotated[Settings, Depends(get_settings)],
    catalog: CatalogServiceDep,
) -> ContextService:
    """Built per request. Making the blob store and the extractor does no IO and imports no document
    library (those load on the first upload). The catalog brings the shared competitor profile."""
    return ContextService(
        uow_factory,
        blobs=build_blob_store(settings),
        extractor=build_document_extractor(settings),
        limits=document_limits(settings),
        catalog=catalog,
    )


ContextServiceDep = Annotated[ContextService, Depends(get_context_service)]


def get_aha_import_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AhaImportService:
    """Built per request. ``aha_columns.yaml`` and ``launch_naming.yaml`` are read each time (a few lines),
    so an edit applies at once; a broken file is a 422 naming it. The blob store and the reader do no IO
    until used."""
    return AhaImportService(
        uow_factory,
        catalog,
        load_aha_columns(settings.aha_columns_file),
        naming=load_launch_naming(settings.launch_naming_file),
        blobs=build_blob_store(settings),
        reader=build_aha_reader(settings),
        limits=aha_limits(settings),
    )


AhaImportServiceDep = Annotated[AhaImportService, Depends(get_aha_import_service)]


def get_import_service(uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)]) -> ImportService:
    """The reads over import records (S17c): a launch's import history, a change report, a solution's latest
    import."""
    return ImportService(uow_factory)


ImportServiceDep = Annotated[ImportService, Depends(get_import_service)]


def get_job_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
) -> JobService:
    """Plans and queues drafts. It only builds snapshots, so its ``ContextService`` needs no blob store: the
    API never calls a model (the worker does)."""
    return JobService(uow_factory, catalog, ContextService(uow_factory, catalog=catalog))


JobServiceDep = Annotated[JobService, Depends(get_job_service)]


def get_freshness_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> FreshnessService:
    """How out of date each draft is, keeping and deferring (S37). Built per request: ``freshness.yaml`` is
    read each time (a few lines), so an edit applies at once, and a broken file is a 422 naming it. It never
    calls a model or queues a job."""
    return FreshnessService(
        uow_factory,
        catalog,
        ContextService(uow_factory, catalog=catalog),
        load_freshness_rules(settings.freshness_file),
    )


FreshnessServiceDep = Annotated[FreshnessService, Depends(get_freshness_service)]


def get_board_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
    settings: Annotated[Settings, Depends(get_settings)],
    freshness: FreshnessServiceDep,
) -> BoardService:
    """A launch's board and its launch-wide generate (S32c). It only reads, and queues jobs through
    ``JobService``: the API never calls a model (the worker does)."""
    context = ContextService(uow_factory, catalog=catalog)
    return BoardService(
        uow_factory,
        catalog,
        JobService(uow_factory, catalog, context),
        context,
        freshness,
        max_jobs=settings.launch_generate_max_jobs,
        review_above=settings.launch_generate_review_above,
    )


BoardServiceDep = Annotated[BoardService, Depends(get_board_service)]


def get_draft_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
    freshness: FreshnessServiceDep,
) -> DraftService:
    return DraftService(uow_factory, catalog, freshness)


DraftServiceDep = Annotated[DraftService, Depends(get_draft_service)]


def get_review_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
    freshness: FreshnessServiceDep,
) -> ReviewService:
    """Approve, ask for changes or reopen (S36). A stale draft that nobody has kept can't be approved (S37).
    It never calls a model or queues a job."""
    return ReviewService(uow_factory, catalog, freshness=freshness)


ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]


def get_pack_service(
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    catalog: CatalogServiceDep,
    freshness: FreshnessServiceDep,
) -> PackService:
    """Gathers a solution's drafts and plan for the asset pack. It reads only: nothing here calls a model."""
    context = ContextService(uow_factory, catalog=catalog)
    return PackService(uow_factory, catalog, JobService(uow_factory, catalog, context), freshness)


PackServiceDep = Annotated[PackService, Depends(get_pack_service)]


def get_llm_service(
    request: Request,
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LlmService:
    """A ``LlmService`` over the process's one ``LLMClient`` (``app.state.llm_client``). The client is built
    on first use, not in the lifespan, so selecting a provider that isn't built yet (Bedrock, before S29)
    fails the call that needs it and not the whole app. A test sets ``app.state.llm_client`` to a
    ``MockLLM``."""
    client: LLMClient | None = getattr(request.app.state, "llm_client", None)
    if client is None:
        client = build_llm_client(settings)
        request.app.state.llm_client = client
    return LlmService(client, uow_factory)


LlmServiceDep = Annotated[LlmService, Depends(get_llm_service)]


def get_oidc_provider(request: Request) -> OidcAuthProvider:
    """The OIDC provider the lifespan built, or 404 when the app isn't configured for OIDC (the routes are
    mounted either way so the OpenAPI schema never changes)."""
    provider: OidcAuthProvider | None = getattr(request.app.state, "oidc_provider", None)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    return provider


OidcProviderDep = Annotated[OidcAuthProvider, Depends(get_oidc_provider)]
