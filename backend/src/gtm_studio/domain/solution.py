"""Solutions, context sources, facts and snapshots (ADR-0003, ADR-0007). Pure: no IO, no framework.

A **fact** is identified by ``(solution_id, keypath)`` and shown as ``F:<keypath>``. A keypath never holds a
position that can change (``note.<seq>``, ``doc.<seq>.<slug>``, ``aha.<column_slug>``), so a citation keeps
pointing at the same fact when more context arrives. Each change of a fact's value is a new **version**: an
integer counter, because the Windows clock ties. A **snapshot** freezes the current facts of one solution;
its hash covers content only, so equal content gives an equal hash.
"""

import hashlib
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from gtm_studio.domain.audit import canonical_hash
from gtm_studio.domain.errors import InvalidInputError

ContextSourceKind = Literal["note", "document", "aha_file", "profile"]

# The shared competitor profile (S13c): the one source kind a person doesn't supply. The catalog does.
PROFILE_SOURCE_KIND: ContextSourceKind = "profile"
PROFILE_SOURCE_LABEL = "Competitor profile"
PROFILE_SOURCE_ID = "profile"  # the id of the not-yet-stored source in a solution's facts (never a UUID)

NAME_MAX_CHARS = 200
DESCRIPTION_MAX_CHARS = 5_000
LABEL_MAX_CHARS = 200  # a note's title, and a source's label
NOTE_MAX_CHARS = 20_000

FACT_ID_PREFIX = "F:"

SOLUTION_ENTITY = "solution"  # audit_events.entity_type, and the entity_id is the solution's ID


def clean_name_and_description(name: str, description: str | None) -> tuple[str, str | None]:
    """The trimmed name and description of a new solution or launch. ``InvalidInputError`` for an empty or
    over-long name or an over-long description. A blank description is None."""
    name = name.strip()
    if not name:
        raise InvalidInputError("the name is empty")
    if len(name) > NAME_MAX_CHARS:
        raise InvalidInputError(f"the name is longer than {NAME_MAX_CHARS} characters")
    description = (description or "").strip() or None
    if description is not None and len(description) > DESCRIPTION_MAX_CHARS:
        raise InvalidInputError(f"the description is longer than {DESCRIPTION_MAX_CHARS} characters")
    return name, description


def fact_display_id(keypath: str) -> str:
    """``F:<keypath>``: the ID a draft cites. Stable across rebuilds, because the keypath is."""
    return f"{FACT_ID_PREFIX}{keypath}"


def normalise_text(value: str) -> str:
    """The text a fact's identity is judged on: Unicode NFC, surrounding whitespace removed, every run of
    whitespace (spaces, tabs, line breaks, no-break spaces) one space. Letter case is kept."""
    return " ".join(unicodedata.normalize("NFC", value).split())


def value_hash(value: str) -> str:
    """sha256 (hex) of the normalised text. Two values that differ only in whitespace or Unicode
    normalisation have the same hash; anything else, letter case included, does not."""
    return hashlib.sha256(normalise_text(value).encode("utf-8")).hexdigest()


_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(text: str, *, max_length: int = 60) -> str:
    """A keypath segment from free text: ASCII letters and digits in lower case, runs of anything else as
    one ``_`` (the catalog's own keys use ``_``), at most ``max_length`` characters, and no leading or
    trailing ``_``. Accents are dropped to their base letter. ``""`` when nothing is left: the caller picks
    a fallback."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return _NOT_SLUG.sub("_", folded).strip("_")[:max_length].rstrip("_")


@dataclass(frozen=True)
class Solution:
    id: str
    name: str
    description: str | None
    tier_key: str | None
    tier_set_by_user_id: str | None
    tier_set_at: datetime | None
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    launch_id: str | None = None  # the launch it belongs to (ADR-0010); None keeps today's open access
    # The Aha! identifiers of the record it was imported from (ADR-0010); both None for one made by hand.
    aha_solution_id: str | None = None
    aha_reference: str | None = None


@dataclass(frozen=True)
class ContextSource:
    """One input event: a note, a document or an Aha! file. Removing it hides its facts and keeps the row,
    so its ``seq`` is never given to another source."""

    id: str
    solution_id: str
    seq: int  # per solution, assigned once, never reused
    kind: ContextSourceKind
    label: str
    blob_key: str | None
    meta: dict[str, Any] | None
    created_by_user_id: str | None  # None: the system (a profile source made for a background job)
    created_at: datetime
    removed_at: datetime | None
    removed_by_user_id: str | None
    import_id: str | None = None  # the Aha! import that wrote it (S17c); None for a note, document or profile

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None


@dataclass(frozen=True)
class Fact:
    id: str
    solution_id: str
    keypath: str
    created_at: datetime

    @property
    def display_id(self) -> str:
        return fact_display_id(self.keypath)


@dataclass(frozen=True)
class FactVersion:
    id: str
    fact_id: str
    version: int  # 1, 2, ...: the order of changes (a timestamp would tie)
    source_id: str
    label: str  # the heading or column header the value came with
    value: str
    value_hash: str
    context_key: str | None  # the catalog key an alias tagged it with (S17)
    confirmed: bool  # true in V1: the user supplied it
    created_at: datetime
    # A tombstone (S17c): the import that wrote it found the fact gone from the row. Its value is empty, and
    # a fact whose current version is one is not current. The earlier versions stay readable.
    retired: bool = False
    replaces_version: int | None = None  # the version this one replaced as a reader saw it (None: none)


@dataclass(frozen=True)
class SourceRef:
    id: str
    kind: ContextSourceKind
    label: str
    seq: int
    # Who supplied the source and through which Aha! import (S37: who changed a fact). None for the system
    # and for the shared profile, which the catalog supplies.
    created_by_user_id: str | None = None
    import_id: str | None = None


@dataclass(frozen=True)
class FactView:
    """A fact at one version, with where it came from: what a draft cites and what the API lists."""

    keypath: str
    label: str
    value: str
    value_hash: str
    version: int
    version_id: str  # the ``fact_versions`` row, which a snapshot points at
    context_key: str | None
    confirmed: bool
    source: SourceRef
    created_at: datetime | None = None  # when this version was written; None for a profile fact not stored

    @property
    def id(self) -> str:
        return fact_display_id(self.keypath)


@dataclass(frozen=True)
class Snapshot:
    id: str
    solution_id: str
    content_hash: str
    created_at: datetime


@dataclass(frozen=True)
class SnapshotView:
    """A snapshot with the fact versions it froze, ordered as ``current_facts`` orders them."""

    snapshot: Snapshot
    facts: tuple[FactView, ...]


def snapshot_hash(facts: Iterable[FactView]) -> str:
    """sha256 (hex) over the sorted ``(keypath, value_hash)`` pairs, so equal content gives an equal hash
    whatever the order, the version numbers or the sources."""
    return canonical_hash(sorted([fact.keypath, fact.value_hash] for fact in facts))
