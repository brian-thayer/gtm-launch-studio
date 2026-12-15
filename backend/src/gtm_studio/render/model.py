"""What every renderer receives and returns."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from gtm_studio.domain.asset import AssetVersionView, status_label_of, status_of
from gtm_studio.domain.review import ReviewStamp


@dataclass(frozen=True)
class OfficeTheme:
    """``brand/visual.yaml``'s ``office`` block for DOCX and PPTX (S40): one font family per role, the deck
    template's bytes, layout hint to layout name, and theme slot to a colour role. ``font_files`` holds the
    font files' bytes by family name, so text can be measured (S40b); a family without one is estimated."""

    fonts: dict[str, str] = field(default_factory=dict[str, str])
    deck_template: bytes | None = None
    layouts: dict[str, str] = field(default_factory=dict[str, str])
    theme_colors: dict[str, str] = field(default_factory=dict[str, str])
    font_files: dict[str, bytes] = field(default_factory=dict[str, bytes])


@dataclass(frozen=True)
class Theme:
    """The brand's look, from the catalog's ``brand/visual.yaml``. Nothing here is hardcoded."""

    colors: dict[str, str]
    fonts: dict[str, str]
    logo: bytes | None = None
    logo_media_type: str | None = None
    icons: dict[str, bytes] = field(default_factory=dict[str, bytes])  # the writer's icon library, by key
    office: OfficeTheme = field(default_factory=OfficeTheme)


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
    max_slides: int | None = None  # the asset type's ``length.max_slides``: a PPTX over it is flagged
    review: ReviewStamp | None = None  # None: a draft nobody has reviewed (S36)

    @property
    def status(self) -> str:
        """``draft_not_approved``, ``approved`` or ``changes_requested``: what a file's data says."""
        return status_of(self.review)

    @property
    def status_label(self) -> str:
        """What a file says on its face. Only an approved version names the person and the date, so a banner
        can never say "Approved" of a draft nobody approved."""
        return status_label_of(self.review)

    @classmethod
    def from_version(
        cls,
        version: AssetVersionView,
        *,
        name: str,
        family: str,
        tier_labels: dict[str, str],
        theme: Theme,
        max_slides: int | None = None,
        review: ReviewStamp | None = None,
    ) -> "RenderInput":
        """What a renderer needs for one stored draft. The catalog's side (name, family, labels, theme) is
        passed in: a renderer reads no catalog."""
        return cls(
            asset_key=version.asset_type_key,
            asset_name=name,
            family=family,
            version=version.version,
            created_at=version.created_at,
            tier_key=version.tier_key,
            tier_labels=tier_labels,
            content=version.content,
            rendered_md=version.rendered_md,
            manifest=version.manifest,
            checks=version.checks,
            missing_inputs=version.missing_inputs,
            snapshot_hash=version.snapshot_hash,
            catalog_version_hash=version.catalog_version_hash,
            theme=theme,
            max_slides=max_slides,
            review=review,
        )


@dataclass(frozen=True)
class Rendered:
    content: bytes
    media_type: str
    file_name: str
