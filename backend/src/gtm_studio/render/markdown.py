"""Markdown and JSON renderers. They work for every family: the Markdown is stored with the draft."""

import json

from gtm_studio.domain.asset import DRAFT_STATUS
from gtm_studio.render.model import Rendered, RenderInput


def render_md(item: RenderInput) -> Rendered:
    return Rendered(
        item.rendered_md.encode("utf-8"),
        "text/markdown; charset=utf-8",
        f"{item.asset_key}-v{item.version}.md",
    )


def render_json(item: RenderInput) -> Rendered:
    """The draft with its manifest and checks. ``status`` says what V1 knows: nobody has approved it."""
    document = {
        "asset": item.asset_key,
        "name": item.asset_name,
        "family": item.family,
        "version": item.version,
        "status": DRAFT_STATUS,
        "created_at": item.created_at.isoformat(),
        "tier_key": item.tier_key,
        "snapshot_hash": item.snapshot_hash,
        "catalog_version_hash": item.catalog_version_hash,
        "draft": item.content,
        "manifest": item.manifest,
        "checks": item.checks,
        "missing_inputs": item.missing_inputs,
    }
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    return Rendered(text.encode("utf-8"), "application/json", f"{item.asset_key}-v{item.version}.json")
