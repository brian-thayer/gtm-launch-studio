"""What every renderer receives and returns."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Theme:
    """The brand's look, from the catalog's ``brand/visual.yaml``. Nothing here is hardcoded."""

    colors: dict[str, str]
    fonts: dict[str, str]
    logo: bytes | None = None
    logo_media_type: str | None = None
    icons: dict[str, bytes] = field(default_factory=dict[str, bytes])  # the writer's icon library, by key


@dataclass(frozen=True)
class RenderInput:
    asset_key: str
    asset_name: str
    family: str
    version: int
    created_at: datetime
    tier_key: str | None
    tier_labels: dict[str, str]
    content: dict[str, Any]  # the structured draft
    rendered_md: str
    manifest: list[list[str]]
    checks: dict[str, Any]
    missing_inputs: list[str]
    snapshot_hash: str
    catalog_version_hash: str
    theme: Theme = field(default_factory=lambda: Theme({}, {}))


@dataclass(frozen=True)
class Rendered:
    content: bytes
    media_type: str
    file_name: str
