"""Wire the demo launch seeder the way the API wires its services (S46a)."""

from gtm_studio.adapters.aha import aha_limits, build_aha_reader, load_aha_columns
from gtm_studio.adapters.launches import load_launch_naming
from gtm_studio.adapters.storage import build_blob_store
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.demo import DemoLaunchSeeder
from gtm_studio.services.jobs import JobService
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings


def build_demo_seeder(
    settings: Settings, uow_factory: UnitOfWorkFactory, catalog: CatalogService
) -> DemoLaunchSeeder:
    """The services behind the API's launch import, tier and queue routes, built from the same settings and
    files. A broken ``aha_columns.yaml`` or ``launch_naming.yaml`` is a ``DomainError`` naming the file."""
    naming = load_launch_naming(settings.launch_naming_file)
    return DemoLaunchSeeder(
        uow_factory,
        catalog,
        AhaImportService(
            uow_factory,
            catalog,
            load_aha_columns(settings.aha_columns_file),
            naming=naming,
            blobs=build_blob_store(settings),
            reader=build_aha_reader(settings),
            limits=aha_limits(settings),
        ),
        LaunchService(uow_factory, naming),
        SolutionService(uow_factory, catalog),
        JobService(uow_factory, catalog, ContextService(uow_factory, catalog=catalog)),
    )
