"""The asset pack zip (S43): every drafted asset of a solution in its primary format (or in every format it
can be rendered in), laid out by audience, with a ``manifest.json`` of where each file came from.

Layout, under one folder named for the solution so an unzip never spills into the current folder::

    <solution>/manifest.json
    <solution>/<audience>/<asset-key>.<format>

A file name is the asset type's key with ``-`` for ``_``, with no version in it, so it is the same after a
redraft and a catalog rename of the display name changes nothing. Every file says what its version is:
"Draft, not approved", "Changes requested" or "Approved by <name>, <date>" (S36). The renderers write it on
theirs, and a Markdown file gets the same line as its first line. A file that cannot
be made (Edge missing for a PDF, a layout the catalog names wrongly) is left out and listed in the manifest
under ``not_rendered`` with the reason, so one failing format never costs the rest of the pack.
"""

import json
import re
from dataclasses import asdict
from datetime import datetime
from io import BytesIO
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from gtm_studio.domain.errors import DomainError
from gtm_studio.domain.pack import PackAsset, PackContents, PackFormats, PackMissing
from gtm_studio.domain.solution import slugify
from gtm_studio.render.model import Rendered, RenderInput, Theme
from gtm_studio.render.registry import render

ZIP_TYPE = "application/zip"
MANIFEST = "manifest.json"
_FALLBACK_FOLDER = "solution"
_UNSAFE = re.compile(r"[^a-z0-9-]+")
_ACCOUNT_ID = re.compile(r"(?<=:)\d{12}(?=:)")  # the account part of an ARN


def _file_stem(asset_key: str) -> str:
    """An asset type's key as a file name: the same characters as the folder, so no key can make a path."""
    return _UNSAFE.sub("-", asset_key.lower().replace("_", "-")).strip("-") or "asset"


def _public_model(model: str | None) -> str | None:
    """The model as the manifest shows it. A route that names an inference-profile ARN holds the AWS account
    ID, and a pack is meant to be passed around, so the account part is masked."""
    return _ACCOUNT_ID.sub("************", model) if model else model


def pack_folder(solution_name: str) -> str:
    """The folder (and the zip's name) for a solution: lower-case letters, digits and ``-``."""
    return _UNSAFE.sub("-", slugify(solution_name).replace("_", "-")).strip("-") or _FALLBACK_FOLDER


def build_pack(contents: PackContents, theme: Theme, formats: PackFormats) -> Rendered:
    """The pack as a zip. ``formats="primary"`` renders each asset's primary format only, ``"all"`` every
    format its asset type offers that has a renderer. The zip's entries carry the pack's own time and a
    fixed mode, so the same contents give the same bytes."""
    folder = pack_folder(contents.solution_name)
    files: dict[str, bytes] = {}
    entries: list[dict[str, Any]] = []
    for asset in contents.assets:
        entries.append(_add_asset(asset, contents.tier_labels, theme, formats, folder, files))

    manifest = _manifest(contents, formats, entries)
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        _write(archive, f"{folder}/{MANIFEST}", manifest, contents.generated_at)
        for path, data in files.items():
            _write(archive, path, data, contents.generated_at)
    return Rendered(buffer.getvalue(), ZIP_TYPE, f"{folder}-pack.zip")


def _add_asset(
    asset: PackAsset,
    tier_labels: dict[str, str],
    theme: Theme,
    formats: PackFormats,
    folder: str,
    files: dict[str, bytes],
) -> dict[str, Any]:
    """Render one asset's files into ``files`` and return its manifest entry."""
    wanted = [asset.primary_format] if formats == "primary" else list(asset.formats)
    item = RenderInput.from_version(
        asset.version,
        name=asset.name,
        family=asset.family,
        tier_labels=tier_labels,
        theme=theme,
        max_slides=asset.max_slides,
        review=asset.review,
    )
    made: list[str] = []
    not_rendered: list[dict[str, str]] = []
    for fmt in wanted:
        try:
            rendered = render(item, fmt, list(asset.formats))
        except DomainError as exc:  # no renderer yet, no Edge, a bad layout name: say so, keep the rest
            not_rendered.append({"format": fmt, "reason": exc.detail})
            continue
        data = rendered.content
        if fmt == "md":
            data = f"> {item.status_label}\n\n".encode() + data
        relative = f"{asset.audience}/{_file_stem(asset.asset_key)}.{fmt}"
        files[f"{folder}/{relative}"] = data
        made.append(relative)
    return _asset_entry(asset, made, not_rendered)


def _asset_entry(asset: PackAsset, files: list[str], not_rendered: list[dict[str, str]]) -> dict[str, Any]:
    version = asset.version
    return {
        "asset_key": asset.asset_key,
        "name": asset.name,
        "audience": asset.audience,
        "gate": asset.gate,
        "tier": version.tier_key,
        "tier_label": asset.tier_label,
        "status": asset.status,
        "status_label": asset.status_label,
        "primary_format": asset.primary_format,
        "files": files,
        "not_rendered": not_rendered,
        "draft_id": version.id,
        "aha_solution_id": version.aha_solution_id,
        "aha_reference": version.aha_reference,
        "version": version.version,
        "snapshot_id": version.snapshot_id,
        "snapshot_hash": version.snapshot_hash,
        "catalog_version_hash": version.catalog_version_hash,
        "generated_at": version.created_at.isoformat(),
        "model": _public_model(asset.model),
        "prompt_hash": asset.prompt_hash,
        "context_changed": asset.context_changed,
        "freshness": asdict(asset.freshness),
        "checks": asdict(asset.checks),
    }


def _missing_entry(missing: PackMissing) -> dict[str, Any]:
    return {
        "asset_key": missing.asset_key,
        "name": missing.name,
        "audience": missing.audience,
        "gate": missing.gate,
        "reason": missing.reason,
    }


def _manifest(contents: PackContents, formats: PackFormats, entries: list[dict[str, Any]]) -> bytes:
    document = {
        "status": contents.status,
        "status_label": contents.status_label,
        "generated_at": contents.generated_at.isoformat(),
        "formats": formats,
        "solution": {
            "id": contents.solution_id,
            "name": contents.solution_name,
            "tier": contents.tier_key,
            "tier_label": contents.tier_label,
        },
        "catalog_version_hash": contents.catalog_version_hash,
        "counts": {
            "drafts": len(entries),
            "files": sum(len(entry["files"]) for entry in entries),
            "missing": len(contents.missing),
            "by_status": contents.counts_by_status(),
        },
        "assets": entries,
        "missing": [_missing_entry(missing) for missing in contents.missing],
    }
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _write(archive: ZipFile, path: str, data: bytes, at: datetime) -> None:
    info = ZipInfo(path, date_time=(max(at.year, 1980), at.month, at.day, at.hour, at.minute, at.second))
    info.compress_type = ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    archive.writestr(info, data)
