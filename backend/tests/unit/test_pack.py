"""The asset pack zip (``render.pack``, S43) from hand-made contents: layout, names, manifest, determinism,
the draft label on every file, and a format that cannot be made is listed, not fatal."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from zipfile import ZipFile

import pytest

from gtm_studio.domain.asset import (
    APPROVED_STATUS,
    CHANGES_REQUESTED_STATUS,
    DRAFT_STATUS,
    DRAFT_STATUS_LABEL,
    AssetVersionView,
    summarize_checks,
)
from gtm_studio.domain.drafting import Claim, GenericDraft, Section
from gtm_studio.domain.freshness import FreshnessSummary
from gtm_studio.domain.pack import NOT_DRAFTED, PackAsset, PackContents, PackMissing
from gtm_studio.domain.review import ReviewStamp, ReviewState
from gtm_studio.render.model import Theme
from gtm_studio.render.pack import MANIFEST, ZIP_TYPE, build_pack, pack_folder

THEME = Theme(colors={"primary": "#112233"}, fonts={"heading": "Sans", "body": "Serif"})
WHEN = datetime(2026, 12, 9, 10, 30, 15, tzinfo=UTC)
HOSTILE = '<script>alert("x")</script>'


def _version(asset_key: str, text: str = "Agents can pause.") -> AssetVersionView:
    draft = GenericDraft(
        title=f"Title of {asset_key}",
        sections=[Section(heading="What changed", claims=[Claim(text=text, fact_ids=["F:note.1"])])],
        missing_inputs=[],
    )
    return AssetVersionView(
        id=f"draft-{asset_key}",
        asset_id=f"asset-{asset_key}",
        solution_id="sol-1",
        asset_type_key=asset_key,
        version=3,
        snapshot_id="snap-1",
        snapshot_hash="s" * 12,
        catalog_version_hash="c" * 12,
        tier_key="t1",
        content=draft.model_dump(),
        rendered_md=f"# Title of {asset_key}\n\n{text}\n",
        manifest=[["F:note.1", "abc"]],
        checks={"grounding": {"ok": True}, "brand": {"hard": [], "soft": []}},
        missing_inputs=[],
        llm_call_id="call-1",
        created_by_user_id=None,
        created_at=datetime(2026, 12, 8, 9, 0, tzinfo=UTC),
    )


def _asset(
    key: str = "release_notes",
    *,
    audience: str = "external",
    formats: tuple[str, ...] = ("html", "md", "json"),
    text: str = "Agents can pause.",
) -> PackAsset:
    version = _version(key, text)
    return PackAsset(
        asset_key=key,
        name=key.replace("_", " ").capitalize(),
        audience="external" if audience == "external" else "internal",
        gate="g1",
        family="generic_doc",
        formats=formats,
        primary_format=formats[0],
        max_slides=None,
        tier_label="Tier 1",
        version=version,
        checks=summarize_checks(version.checks),
        freshness=FreshnessSummary.unmeasured(),
        model="model-x",
        prompt_hash="p" * 64,
    )


APPROVED_AT = datetime(2026, 12, 10, 14, 5, tzinfo=UTC)


def _reviewed(asset: PackAsset, state: ReviewState, name: str = "Priya Marketing") -> PackAsset:
    stamp = ReviewStamp(state, "user-1", name, APPROVED_AT)
    return replace(asset, review=stamp)


def _contents(
    *assets: PackAsset, name: str = "Recording pause", missing: tuple[PackMissing, ...] = ()
) -> PackContents:
    return PackContents(
        solution_id="sol-1",
        solution_name=name,
        tier_key="t1",
        tier_label="Tier 1",
        catalog_version_hash="c" * 12,
        tier_labels={"t1": "Tier 1"},
        generated_at=WHEN,
        assets=assets,
        missing=missing,
    )


def _open(data: bytes) -> ZipFile:
    return ZipFile(BytesIO(data))


@pytest.mark.parametrize(
    ("name", "folder"),
    [
        ("Recording pause", "recording-pause"),
        ("  AI: proactive outreach (v2)!  ", "ai-proactive-outreach-v2"),
        ("Café Pläne", "cafe-plane"),
        ("", "solution"),
        ("***", "solution"),
        ("../../etc/passwd", "etc-passwd"),
        ("C:\\Windows\\System32", "c-windows-system32"),
    ],
)
def test_the_folder_is_a_safe_slug_of_the_solutions_name(name: str, folder: str) -> None:
    assert pack_folder(name) == folder


def test_a_long_name_is_cut() -> None:
    assert len(pack_folder("a" * 300)) <= 60


def test_the_zip_has_one_folder_with_the_manifest_and_files_by_audience() -> None:
    pack = build_pack(
        _contents(_asset("release_notes"), _asset("sales_play", audience="internal")), THEME, "primary"
    )

    assert pack.media_type == ZIP_TYPE and pack.file_name == "recording-pause-pack.zip"
    names = _open(pack.content).namelist()
    assert names == [
        f"recording-pause/{MANIFEST}",
        "recording-pause/external/release-notes.html",
        "recording-pause/internal/sales-play.html",
    ]
    assert all(".." not in name and not name.startswith("/") for name in names)


def test_all_formats_adds_every_format_the_asset_type_offers_with_stable_names() -> None:
    primary = build_pack(_contents(_asset()), THEME, "primary")
    everything = build_pack(_contents(_asset()), THEME, "all")

    assert _open(primary.content).namelist()[1:] == ["recording-pause/external/release-notes.html"]
    assert _open(everything.content).namelist()[1:] == [
        "recording-pause/external/release-notes.html",
        "recording-pause/external/release-notes.md",
        "recording-pause/external/release-notes.json",
    ]


def test_a_file_name_has_no_version_so_a_redraft_keeps_it() -> None:
    first = _open(build_pack(_contents(_asset()), THEME, "primary").content).namelist()
    newer = replace(_asset(), version=replace(_version("release_notes"), version=9, id="draft-2"))
    second = _open(build_pack(_contents(newer), THEME, "primary").content).namelist()

    assert first[1:] == second[1:]
    manifest = json.loads(_open(build_pack(_contents(newer), THEME, "primary").content).read(first[0]))
    assert manifest["assets"][0]["version"] == 9 and manifest["assets"][0]["draft_id"] == "draft-2"


def test_every_file_says_draft_not_approved() -> None:
    pack = build_pack(_contents(_asset()), THEME, "all")
    archive = _open(pack.content)
    texts = {name: archive.read(name).decode() for name in archive.namelist()}

    assert DRAFT_STATUS_LABEL in texts["recording-pause/external/release-notes.html"]
    assert texts["recording-pause/external/release-notes.md"].startswith(f"> {DRAFT_STATUS_LABEL}\n\n# Title")
    assert json.loads(texts["recording-pause/external/release-notes.json"])["status"] == DRAFT_STATUS
    manifest = json.loads(texts[f"recording-pause/{MANIFEST}"])
    assert manifest["status"] == DRAFT_STATUS and manifest["status_label"] == DRAFT_STATUS_LABEL
    assert manifest["assets"][0]["status"] == DRAFT_STATUS
    for text in texts.values():
        assert "published" not in text.lower() and "not reviewed" not in text.lower()


def test_the_manifest_gives_each_assets_provenance_and_what_is_missing() -> None:
    missing = (
        PackMissing("battlecard", "Battlecard", "internal", "g1", NOT_DRAFTED),
        PackMissing("webinar", "webinar", None, None, "no asset type is defined for it yet"),
    )
    pack = build_pack(_contents(_asset(), missing=missing), THEME, "primary")
    manifest = json.loads(_open(pack.content).read(f"recording-pause/{MANIFEST}"))

    assert manifest["solution"] == {
        "id": "sol-1",
        "name": "Recording pause",
        "tier": "t1",
        "tier_label": "Tier 1",
    }
    assert manifest["generated_at"] == WHEN.isoformat() and manifest["formats"] == "primary"
    assert manifest["catalog_version_hash"] == "c" * 12
    assert manifest["counts"] == {"drafts": 1, "files": 1, "missing": 2, "by_status": {DRAFT_STATUS: 1}}
    assert manifest["assets"] == [
        {
            "asset_key": "release_notes",
            "name": "Release notes",
            "audience": "external",
            "gate": "g1",
            "tier": "t1",
            "tier_label": "Tier 1",
            "status": DRAFT_STATUS,
            "status_label": DRAFT_STATUS_LABEL,
            "primary_format": "html",
            "files": ["external/release-notes.html"],
            "not_rendered": [],
            "draft_id": "draft-release_notes",
            "aha_solution_id": None,
            "aha_reference": None,
            "version": 3,
            "snapshot_id": "snap-1",
            "snapshot_hash": "s" * 12,
            "catalog_version_hash": "c" * 12,
            "generated_at": "2026-12-08T09:00:00+00:00",
            "model": "model-x",
            "prompt_hash": "p" * 64,
            "context_changed": False,
            "freshness": {
                "stale": False,
                "severity": None,
                "changed_count": 0,
                "cited_total": 0,
                "deferred": False,
            },
            "checks": {
                "grounding_ok": True,
                "unknown_ids": 0,
                "uncited_claims": 0,
                "brand_hard": 0,
                "brand_soft": 0,
                "tier_ok": None,
            },
        }
    ]
    assert manifest["missing"] == [
        {
            "asset_key": "battlecard",
            "name": "Battlecard",
            "audience": "internal",
            "gate": "g1",
            "reason": "not drafted yet",
        },
        {
            "asset_key": "webinar",
            "name": "webinar",
            "audience": None,
            "gate": None,
            "reason": "no asset type is defined for it yet",
        },
    ]


def test_the_manifest_names_the_aha_solution_a_draft_was_written_for() -> None:
    asset = _asset()
    linked = replace(
        asset,
        version=replace(asset.version, aha_solution_id="7100000000000000001", aha_reference="SOL-1"),
    )

    manifest = json.loads(
        _open(build_pack(_contents(linked), THEME, "primary").content).read(f"recording-pause/{MANIFEST}")
    )

    entry = manifest["assets"][0]
    assert (entry["aha_solution_id"], entry["aha_reference"]) == ("7100000000000000001", "SOL-1")


def test_a_format_that_cannot_be_made_is_listed_and_the_rest_of_the_pack_is_kept() -> None:
    # `mp4` has no renderer for this family: a DomainError the pack records instead of failing on.
    asset = _asset(formats=("html", "mp4", "md"))
    manifest = json.loads(
        _open(build_pack(_contents(asset), THEME, "all").content).read(f"recording-pause/{MANIFEST}")
    )
    entry = manifest["assets"][0]

    assert entry["files"] == ["external/release-notes.html", "external/release-notes.md"]
    assert entry["not_rendered"] == [
        {"format": "mp4", "reason": "mp4 is not available yet for Release notes"}
    ]
    assert manifest["counts"]["files"] == 2


def test_an_empty_pack_is_a_manifest_alone() -> None:
    pack = build_pack(_contents(), THEME, "primary")

    assert _open(pack.content).namelist() == [f"recording-pause/{MANIFEST}"]


def test_the_same_contents_give_the_same_bytes() -> None:
    assert (
        build_pack(_contents(_asset()), THEME, "all").content
        == build_pack(_contents(_asset()), THEME, "all").content
    )


def test_hostile_text_never_reaches_a_path_or_breaks_the_page() -> None:
    pack = build_pack(_contents(_asset(text=HOSTILE), name=HOSTILE), THEME, "primary")
    archive = _open(pack.content)

    assert pack.file_name == "script-alert-x-script-pack.zip"
    assert all(name.startswith("script-alert-x-script/") for name in archive.namelist())
    page = archive.read("script-alert-x-script/external/release-notes.html").decode()
    assert HOSTILE not in page and "&lt;script&gt;" in page


def test_an_account_id_in_the_model_is_masked_in_the_manifest() -> None:
    arn = "arn:aws:bedrock:us-east-1:123456789012:application-inference-profile/abc123"
    asset = replace(_asset(), model=arn)
    manifest = json.loads(
        _open(build_pack(_contents(asset), THEME, "primary").content).read(f"recording-pause/{MANIFEST}")
    )

    assert manifest["assets"][0]["model"] == (
        "arn:aws:bedrock:us-east-1:************:application-inference-profile/abc123"
    )
    assert "123456789012" not in json.dumps(manifest)


def test_an_odd_asset_key_cannot_make_a_path() -> None:
    names = _open(build_pack(_contents(_asset("../Odd Key!")), THEME, "primary").content).namelist()

    assert names[1] == "recording-pause/external/odd-key.html"


# ------------------------------------------------------------------ review status (S36)
def test_an_approved_asset_says_who_approved_it_and_when_in_every_file() -> None:
    approved = _reviewed(_asset(), ReviewState.APPROVED)
    pack = build_pack(_contents(approved), THEME, "all")
    archive = _open(pack.content)
    texts = {name: archive.read(name).decode() for name in archive.namelist()}
    words = "Approved by Priya Marketing, 10 Dec 2026"

    assert texts["recording-pause/external/release-notes.md"].startswith(f"> {words}\n\n# Title")
    assert words in texts["recording-pause/external/release-notes.html"]
    as_json = json.loads(texts["recording-pause/external/release-notes.json"])
    assert (as_json["status"], as_json["status_label"]) == (APPROVED_STATUS, words)
    entry = json.loads(texts[f"recording-pause/{MANIFEST}"])["assets"][0]
    assert (entry["status"], entry["status_label"]) == (APPROVED_STATUS, words)
    assert DRAFT_STATUS_LABEL not in texts["recording-pause/external/release-notes.md"]


def test_a_version_asked_to_change_is_never_called_approved_or_a_plain_draft() -> None:
    asked = _reviewed(_asset(), ReviewState.CHANGES_REQUESTED)
    pack = build_pack(_contents(asked), THEME, "primary")
    archive = _open(pack.content)

    manifest = json.loads(archive.read(f"recording-pause/{MANIFEST}"))
    assert manifest["assets"][0]["status"] == CHANGES_REQUESTED_STATUS
    assert manifest["assets"][0]["status_label"] == "Changes requested"
    assert archive.read("recording-pause/external/release-notes.html").decode().count("Approved") == 0
    assert manifest["status"] == DRAFT_STATUS  # the pack is not approved


def test_a_name_with_markup_in_an_approval_is_escaped_in_the_page() -> None:
    hostile = _reviewed(_asset(), ReviewState.APPROVED, name=HOSTILE)
    pack = build_pack(_contents(hostile), THEME, "primary")
    page = _open(pack.content).read("recording-pause/external/release-notes.html").decode()

    assert HOSTILE not in page
    assert "&lt;script&gt;" in page


def test_the_pack_is_approved_only_when_it_holds_a_file_every_file_is_approved_and_nothing_is_missing() -> (
    None
):
    one = _reviewed(_asset("a_one"), ReviewState.APPROVED)
    two = _reviewed(_asset("a_two"), ReviewState.APPROVED)
    draft = _asset("a_three")
    gap = PackMissing("battlecard", "Battlecard", "internal", "g1", NOT_DRAFTED)

    assert _contents(one, two).status == APPROVED_STATUS
    assert _contents(one, two).status_label == "Approved"
    assert _contents(one, draft).status == DRAFT_STATUS
    assert _contents(one, two, missing=(gap,)).status == DRAFT_STATUS  # a planned asset has no file
    assert _contents().status == DRAFT_STATUS  # an empty pack approves nothing
    assert _contents(one, _reviewed(draft, ReviewState.CHANGES_REQUESTED)).status == DRAFT_STATUS


def test_the_manifest_counts_the_drafts_by_status() -> None:
    contents = _contents(
        _reviewed(_asset("a_one"), ReviewState.APPROVED),
        _asset("a_two"),
        _reviewed(_asset("a_three"), ReviewState.CHANGES_REQUESTED),
        _asset("a_four"),
    )

    assert contents.counts_by_status() == {
        APPROVED_STATUS: 1,
        DRAFT_STATUS: 2,
        CHANGES_REQUESTED_STATUS: 1,
    }
    manifest = json.loads(
        _open(build_pack(contents, THEME, "primary").content).read(f"recording-pause/{MANIFEST}")
    )
    assert manifest["counts"]["by_status"] == contents.counts_by_status()
