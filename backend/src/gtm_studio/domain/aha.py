"""Aha! export files: how a table's columns are read and how one row becomes facts (ADR-0007). Pure: no IO.

Exports differ from one solution to the next, so nothing here depends on a fixed column set. **Every
non-empty cell of the chosen row becomes a fact** that keeps its header as its label, keypath
``aha.<slug>``. An alias list (``AhaColumnsConfig``, loaded from ``config/aha_columns.yaml``) only *tags* a
fact with a catalog context key: it never renames, drops or duplicates one. Columns that hold discussion
(comments, to-dos) are *ignored* by default and can be switched on per import.
"""

import re
import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from gtm_studio.domain.catalog import Tier
from gtm_studio.domain.errors import InvalidInputError
from gtm_studio.domain.solution import LABEL_MAX_CHARS, SourceRef, slugify

ColumnRole = Literal["recognised", "passed_through", "ignored"]

Cell = tuple[str, ...]
"""One cell's text: no pieces for an empty cell, one for most, several when it was longer than the chunk
limit (the reader cuts it with the document chunker)."""

KEYPATH_PREFIX = "aha."
CSV_SHEET_NAME = "CSV"  # a CSV file has one table, and this is its name
PICKER_ROWS = 200  # how many row labels a preview lists per sheet
SAMPLE_CHARS = 200  # how much of a cell a column preview shows
_LABEL_HEADROOM = 24  # room for " (part 12 of 40)" inside the label limit


@dataclass(frozen=True)
class AhaLimits:
    """What an export may be. ``Settings`` carries the same defaults (a test keeps them equal)."""

    max_file_bytes: int = 10 * 1024 * 1024
    max_unzipped_bytes: int = 50 * 1024 * 1024  # an .xlsx is a ZIP: what its members may expand to
    max_sheets: int = 20
    max_rows: int = 5_000  # data rows in one sheet
    max_columns: int = 200
    max_row_facts: int = 400  # the facts one imported row may produce, long cells counted in pieces
    chunk_chars: int = 2_500  # a longer cell is split at this size (the document chunker's limit)


@dataclass(frozen=True)
class SheetTable:
    """One sheet (or the CSV) as text. Every row has one cell per header, and a row with nothing in it is
    left out, so a row's position is its index in ``rows``."""

    name: str
    headers: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]


@dataclass(frozen=True)
class Concept:
    """A catalog context key and the header names that may hold it, in priority order."""

    context_key: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class AhaColumnsConfig:
    """``config/aha_columns.yaml`` as values. ``ignore_patterns`` are regular expressions that must match a
    whole *normalised* header (``normalise_header``); ``record_prefixes`` are the record types an export may
    put before a header (``Feature launch tier``)."""

    row_name_aliases: tuple[str, ...] = ()
    concepts: tuple[Concept, ...] = ()
    ignore_patterns: tuple[str, ...] = ()
    record_prefixes: tuple[str, ...] = ()
    tier_context_key: str | None = None  # the concept whose value is read as a tier hint

    def restricted_to(self, known_keys: Collection[str]) -> tuple["AhaColumnsConfig", tuple[str, ...]]:
        """The config without the concepts whose context key the catalog doesn't have, and those keys.
        A tier concept the catalog lacks is dropped too (its column is then just passed through)."""
        skipped = [c.context_key for c in self.concepts if c.context_key not in known_keys]
        tier_key = self.tier_context_key
        if tier_key is not None and tier_key not in known_keys:
            tier_key = None
        kept = tuple(c for c in self.concepts if c.context_key in known_keys)
        return replace(self, concepts=kept, tier_context_key=tier_key), tuple(skipped)


@dataclass(frozen=True)
class ColumnInfo:
    header: str
    slug: str
    role: ColumnRole
    context_key: str | None


@dataclass(frozen=True)
class FactDraft:
    """A fact an imported row would write: not stored yet."""

    keypath: str
    label: str
    value: str
    context_key: str | None


@dataclass(frozen=True)
class AhaUpload:
    """An export a person uploaded for a preview. Only that person may import from it."""

    id: str
    blob_key: str
    filename: str
    size: int
    uploaded_by_user_id: str


# ---------------------------------------------------------------- what a preview returns
@dataclass(frozen=True)
class RowRef:
    index: int
    label: str


@dataclass(frozen=True)
class SheetSummary:
    name: str
    row_count: int
    columns: tuple[str, ...]
    rows: tuple[RowRef, ...]  # the first ``PICKER_ROWS``


@dataclass(frozen=True)
class ColumnPreview:
    header: str
    slug: str
    role: ColumnRole
    context_key: str | None
    has_value: bool
    sample: str  # the start of the cell, for the person choosing what to import


@dataclass(frozen=True)
class SelectedRow:
    sheet: str
    row: int
    label: str
    columns: tuple[ColumnPreview, ...]
    tier_hint: str | None


@dataclass(frozen=True)
class AhaPreview:
    blob_key: str
    sheets: tuple[SheetSummary, ...]
    selected: SelectedRow | None


@dataclass(frozen=True)
class AhaImported:
    """What importing a row did. The lists hold fact IDs (``F:aha.<slug>``), never values."""

    solution_id: str
    created_solution: bool
    source: SourceRef | None  # None when nothing was added or changed, so no source was written
    added: tuple[str, ...]
    changed: tuple[str, ...]
    unchanged: tuple[str, ...]
    tier_hint: str | None


# ---------------------------------------------------------------- headers
_NOT_WORD = re.compile(r"[\W_]+")


def normalise_header(text: str) -> str:
    """``'Reference #'`` is ``'reference'`` and ``' Launch-Tier: '`` is ``'launch tier'``: case, punctuation
    and spacing are ignored, accents are kept (``'Solución'`` stays one word)."""
    folded = unicodedata.normalize("NFKC", text.replace("﻿", "")).casefold()
    return " ".join(_NOT_WORD.sub(" ", folded).split())


def slug(header: str) -> str:
    """The keypath segment for a header: ``[a-z0-9_]``, at most 60 characters. ``""`` when the header has
    no ASCII letter or digit (``classify_columns`` then falls back to ``column_<n>``)."""
    return slugify(header)


def _unique_slugs(headers: Sequence[str]) -> list[str]:
    """A slug for each header, in header order: ``name``, ``name_2``, ``name_3`` for repeats (two different
    headers can slug alike, such as ``Launch Tier`` and ``launch-tier``)."""
    used: set[str] = set()
    result: list[str] = []
    for position, header in enumerate(headers, start=1):
        base = slug(header) or f"column_{position}"
        candidate, number = base, 2
        while candidate in used:
            candidate = f"{base}_{number}"
            number += 1
        used.add(candidate)
        result.append(candidate)
    return result


# ---------------------------------------------------------------- reading the columns
def _alias_targets(alias: str, prefixes: Sequence[str]) -> tuple[list[str], list[str]]:
    """``(the alias itself, the alias behind each record-type prefix)``, all normalised."""
    base = normalise_header(alias)
    return [base], [f"{normalise_header(prefix)} {base}" for prefix in prefixes]


def _matching_column(
    normalised: Sequence[str], targets: Sequence[str], available: Collection[int]
) -> int | None:
    for target in targets:
        for index, header in enumerate(normalised):
            if index in available and header == target:
                return index
    return None


def _tag_columns(
    normalised: Sequence[str], ignored: Collection[int], config: AhaColumnsConfig
) -> dict[int, str]:
    """Which column carries which context key. Each column feeds at most one key. First the exact aliases
    (keys in config order, aliases in priority order), then the aliases behind a record-type prefix for the
    keys still unmatched."""
    available = {i for i in range(len(normalised)) if i not in ignored}
    tags: dict[int, str] = {}
    for concept in config.concepts:
        targets = [t for alias in concept.aliases for t in _alias_targets(alias, ())[0]]
        index = _matching_column(normalised, targets, available)
        if index is not None:
            tags[index] = concept.context_key
            available.discard(index)
    tagged = set(tags.values())
    for concept in config.concepts:
        if concept.context_key in tagged:
            continue
        targets = [t for alias in concept.aliases for t in _alias_targets(alias, config.record_prefixes)[1]]
        index = _matching_column(normalised, targets, available)
        if index is not None:
            tags[index] = concept.context_key
            available.discard(index)
    return tags


def classify_columns(table: SheetTable, config: AhaColumnsConfig) -> list[ColumnInfo]:
    """How each column of the table is read, in header order: ``ignored`` (a discussion column),
    ``recognised`` (an alias tagged it with a context key) or ``passed_through`` (everything else)."""
    normalised = [normalise_header(h) for h in table.headers]
    patterns = [re.compile(p, re.IGNORECASE) for p in config.ignore_patterns]
    ignored = {i for i, n in enumerate(normalised) if any(p.fullmatch(n) for p in patterns)}
    tags = _tag_columns(normalised, ignored, config)
    slugs = _unique_slugs(table.headers)
    columns: list[ColumnInfo] = []
    for index, header in enumerate(table.headers):
        role: ColumnRole = (
            "ignored" if index in ignored else "recognised" if index in tags else "passed_through"
        )
        columns.append(ColumnInfo(header, slugs[index], role, tags.get(index)))
    return columns


# ---------------------------------------------------------------- one row
def cell_text(cell: Cell) -> str:
    """The cell's text as one string (pieces joined by a blank line, as the chunker cut them)."""
    return "\n\n".join(cell)


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip()


def plan_row(
    table: SheetTable,
    row_index: int,
    config: AhaColumnsConfig,
    include_ignored: Collection[str] = (),
    exclude: Collection[str] = (),
) -> list[FactDraft]:
    """The facts one row would write, in header order. Every non-empty cell is one, whatever its column:
    ``aha.<slug>`` with the header as the label, and ``aha.<slug>.1``, ``.2`` when the cell was cut into
    pieces. ``context_key`` is only the alias tag. A column the config ignores gives nothing unless its
    header is in ``include_ignored``; a header in ``exclude`` gives nothing whatever its role.

    ``InvalidInputError`` for a row index outside the table. The row index never appears in a keypath.
    """
    if not 0 <= row_index < len(table.rows):
        raise InvalidInputError("no such row")
    drafts: list[FactDraft] = []
    for info, cell in zip(classify_columns(table, config), table.rows[row_index], strict=True):
        if not cell or info.header in exclude:
            continue
        if info.role == "ignored" and info.header not in include_ignored:
            continue
        label = _clip(info.header, LABEL_MAX_CHARS - _LABEL_HEADROOM)
        if len(cell) == 1:
            drafts.append(FactDraft(f"{KEYPATH_PREFIX}{info.slug}", label, cell[0], info.context_key))
            continue
        for number, piece in enumerate(cell, start=1):
            drafts.append(
                FactDraft(
                    f"{KEYPATH_PREFIX}{info.slug}.{number}",
                    f"{label} (part {number} of {len(cell)})",
                    piece,
                    info.context_key,
                )
            )
    return drafts


def row_label(table: SheetTable, row_index: int, config: AhaColumnsConfig) -> str | None:
    """What to call a row: the first non-empty cell among the ``row_name_aliases`` columns, in alias
    order, on one line. None when the table has no such column or the row's are empty (the caller shows
    ``Row N``; that fallback is for the picker only, never for a fact ID)."""
    normalised = [normalise_header(h) for h in table.headers]
    row = table.rows[row_index]
    for alias in config.row_name_aliases:
        targets = _alias_targets(alias, config.record_prefixes)
        index = _matching_column(normalised, [*targets[0], *targets[1]], range(len(normalised)))
        if index is None or not row[index]:
            continue
        return _clip(" ".join(cell_text(row[index]).split()), LABEL_MAX_CHARS)
    return None


# ---------------------------------------------------------------- tier hint
# On a normalised value: "tier 1" or "t1", optionally followed by more words ("tier 1 strategic"), or a bare
# number that is the whole value. A number inside other text ("3 months", "q1 launch") is not a tier.
_TIER_TOKEN = re.compile(r"(?:(?:tier |t)(\d+)(?: .*)?|(\d+))")


def tier_hint(value: str, tiers: Sequence[Tier]) -> str | None:
    """The key of the tier a file's value names: ``Tier 1``, ``T1`` and a bare ``1`` all match a tier of rank
    1, ``Tier 1 - strategic`` too, and so does a tier's own key or label (``"T1: Strategic launch"``).
    Anything else, and a number no tier has, is None. A hint only: a person sets the tier."""
    text = normalise_header(value)
    if not text:
        return None
    for tier in tiers:
        if text in (normalise_header(tier.key), normalise_header(tier.label)):
            return tier.key
    match = _TIER_TOKEN.fullmatch(text)
    if match is not None:
        number = int(match.group(1) or match.group(2))
        for tier in tiers:
            if tier.rank == number:
                return tier.key
    return None
