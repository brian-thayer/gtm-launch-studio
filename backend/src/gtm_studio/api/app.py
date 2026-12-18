"""FastAPI application factory.

Run it with ``uvicorn gtm_studio.api.app:create_app --factory``.

Rules that keep the generated OpenAPI contract stable (see ``api/openapi.py``):
- Every router sets ``tags``. Operation IDs are ``<tag>_<function name>``.
- The set of routes and their schemas never depends on ``Settings``. Mount routes unconditionally and
  decide inside the handler (a disabled feature answers 404), so ``gtm openapi`` is the same everywhere.
- ``create_app`` does no IO. The database engine is built in the lifespan, so ``gtm openapi`` and
  ``app.openapi()`` never touch it.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from starlette.middleware.sessions import SessionMiddleware

from gtm_studio import __version__
from gtm_studio.api.errors import register_exception_handlers
from gtm_studio.api.routes import (
    activity,
    aha,
    auth,
    branding,
    catalog,
    drafts,
    freshness,
    generation,
    health,
    imports,
    launches,
    llm,
    packs,
    reviews,
    solutions,
    users,
)
from gtm_studio.audit.logging import configure_logging
from gtm_studio.audit.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from gtm_studio.auth.csrf import CsrfHeaderMiddleware
from gtm_studio.auth.oidc import OidcAuthProvider, load_role_map
from gtm_studio.auth.session import SESSION_COOKIE, SESSION_MAX_AGE
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.engine import make_engine, make_session_factory
from gtm_studio.db.uow import SqlUnitOfWork
from gtm_studio.render.pdf import configure_pdf_gate
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.identity import IdentityService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import DEV_SESSION_SECRET, Settings

API_PREFIX = "/api"

log = structlog.get_logger()


def _operation_id(route: APIRoute) -> str:
    tag = route.tags[0] if route.tags else "default"
    return f"{tag}_{route.name}"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the database for the life of the process. It does not migrate: run ``gtm db upgrade``."""
    settings: Settings = app.state.settings
    # Here and not in create_app: it changes process-wide logging, and building the app must stay silent.
    # uvicorn starts without going through the `gtm` CLI, so this is where the served API gets JSON logs.
    configure_logging(settings)
    configure_pdf_gate(settings.pdf_max_concurrent, settings.pdf_wait_seconds)
    if settings.env == "dev" and settings.session_secret.get_secret_value() == DEV_SESSION_SECRET:
        # Here and not in create_app: building the app must stay silent (`gtm openapi` prints to stdout).
        log.warning("using the built-in session secret: set GTM_SESSION_SECRET before sharing this instance")
    engine = make_engine(settings)
    session_factory = make_session_factory(engine)
    uow_factory: UnitOfWorkFactory = partial(SqlUnitOfWork, session_factory)
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.uow_factory = uow_factory
    app.state.oidc_provider = None
    try:
        # After the engine: the role sync writes to the database. No catalog is a state (endpoints answer
        # 404); one with errors raises CatalogStartupError and the app does not start (ADR-0005).
        catalog_service = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
        catalog_service.load_initial()
        app.state.catalog_service = catalog_service
        if settings.auth_provider == "oidc":
            # Read the group -> role map now: a missing or malformed file stops the API at start-up
            # instead of failing someone's first sign-in. Building the provider does no network IO; the
            # IdP's metadata is fetched on first use.
            app.state.oidc_provider = OidcAuthProvider(
                settings, load_role_map(settings.oidc_role_map_file), IdentityService(uow_factory)
            )
        yield
    finally:
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    # Interactive docs live under /api so the dev proxy reaches them, and are off when hosted.
    expose_docs = settings.env != "production"
    app = FastAPI(
        title="GTM Launch Studio",
        version=__version__,
        docs_url=f"{API_PREFIX}/docs" if expose_docs else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if expose_docs else None,
        swagger_ui_oauth2_redirect_url=None,  # we don't authorize through Swagger UI
        generate_unique_id_function=_operation_id,
        lifespan=_lifespan,
    )
    app.state.settings = settings
    # Middleware runs in reverse order of adding: the request context first (so every response, a CSRF 403
    # or a CORS preflight included, carries an X-Request-ID and gets an access line), then CORS (so even a
    # CSRF 403 carries CORS headers), then the CSRF header check, then the session. Middleware adds no
    # routes, so none of this changes the OpenAPI schema.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret.get_secret_value(),
        session_cookie=SESSION_COOKIE,
        max_age=SESSION_MAX_AGE,
        same_site="lax",
        https_only=settings.env == "production",
    )
    app.add_middleware(CsrfHeaderMiddleware, prefix=API_PREFIX)
    if settings.cors_origins:
        # Off by default: the Vite proxy makes the browser see one origin.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,  # the session cookie
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-Requested-With", REQUEST_ID_HEADER],
            expose_headers=[REQUEST_ID_HEADER],  # so the frontend can show it in an error message
        )
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)  # domain errors -> 404/409/422/403 (adds no routes)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(auth.router, prefix=API_PREFIX)
    app.include_router(activity.router, prefix=API_PREFIX)
    app.include_router(catalog.router, prefix=API_PREFIX)
    app.include_router(branding.router, prefix=API_PREFIX)
    app.include_router(solutions.router, prefix=API_PREFIX)
    app.include_router(aha.router, prefix=API_PREFIX)
    app.include_router(generation.router, prefix=API_PREFIX)
    app.include_router(drafts.router, prefix=API_PREFIX)
    app.include_router(packs.router, prefix=API_PREFIX)
    app.include_router(reviews.router, prefix=API_PREFIX)
    app.include_router(freshness.router, prefix=API_PREFIX)
    app.include_router(launches.router, prefix=API_PREFIX)
    app.include_router(imports.router, prefix=API_PREFIX)
    app.include_router(users.router, prefix=API_PREFIX)
    app.include_router(llm.router, prefix=API_PREFIX)
    return app
