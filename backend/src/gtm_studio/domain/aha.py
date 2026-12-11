"""Aha! export files: how a table's columns are read and how one row becomes facts (ADR-0007). Pure: no IO.

Exports differ from one solution to the next, so nothing here depends on a fixed column set. **Every
non-empty cell of the chosen row becomes a fact** that keeps its header as its label, keypath
``aha.<slug>``. An alias list (``AhaColumnsConfig``, loaded from ``config/aha_columns.yaml``) only *tags* a
fact with a catalog context key: it never renames, drops or duplicates one. Columns that hold discussion
(comments, to-dos) are *ignored* by default and can be switched on per import.
"""

import re
import unicodedata
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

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
    max_import_rows: int = 500  # the rows one launch import may write (ADR-0010: a cost and time cap)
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
class RowField:
    """A column the app itself reads from every row, apart from the facts (the Aha! identifiers and the
    launch name; ADR-0010). ``aliases`` are in precedence order: the first non-blank value wins, so a
    file's roll-up launch name only counts when the product launch name is blank. ``required`` refuses a
    sheet that has none of the aliases as a header."""

    aliases: tuple[str, ...]
    required: bool = False


@dataclass(frozen=True)
class AhaColumnsConfig:
    """``config/aha_columns.yaml`` as values. ``ignore_patterns`` are regular expressions that must match a
    whole *normalised* header (``normalise_header``); ``record_prefixes`` are the record types an export may
    put before a header (``Feature launch tier``). A config with no ``solution_id`` and ``solution_reference``
    reads no identifiers (the pre-launch behaviour); the shipped file names both and requires them."""

    row_name_aliases: tuple[str, ...] = ()
    concepts: tuple[Concept, ...] = ()
    ignore_patterns: tuple[str, ...] = ()
    record_prefixes: tuple[str, ...] = ()
    tier_context_key: str | None = None  # the concept whose value is read as a tier hint
    solution_id: RowField | None = None
    solution_reference: RowField | None = None
    launch_name: RowField | None = None

    @property
    def reads_identifiers(self) -> bool:
        return self.solution_id is not None and self.solution_reference is not None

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
    missing_required: tuple[str, ...] = ()  # headers the sheet lacks and the config requires (ADR-0010)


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
    source: SourceRef | None  # None when nothing was added, changed or retired, so no source was written
    added: tuple[str, ...]
    changed: tuple[str, ...]
    unchanged: tuple[str, ...]
    tier_hint: str | None
    reference_changed: bool = False  # the row's Solution reference # replaced the one stored for its ID
    linked: bool = False  # a solution made by hand took the row's Aha! identifiers
    retired: tuple[str, ...] = ()  # facts the earlier imports wrote that this row no longer carries (S17c)
    import_id: str | None = None  # the import record, when anything was written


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


def column_slug(keypath: str) -> str | None:
    """The column slug of an Aha! fact's keypath (``aha.text`` and ``aha.text.2`` are both ``text``). None for
    any other keypath: a note, a document or the competitor profile is never an import's to retire."""
    if not keypath.startswith(KEYPATH_PREFIX):
        return None
    return keypath[len(KEYPATH_PREFIX) :].split(".", 1)[0] or None


def protected_slugs(
    columns: Sequence[ColumnInfo], include_ignored: Collection[str] = (), exclude: Collection[str] = ()
) -> set[str]:
    """The slugs of the columns this import leaves out **on purpose**: one the request excludes, and one the
    config ignores that the request didn't ask for. Their earlier facts are not retired, because the file
    didn't say they are gone: the person chose not to import them this time."""
    return {
        info.slug
        for info in columns
        if info.header in exclude or (info.role == "ignored" and info.header not in include_ignored)
    }


def retired_keypaths(
    previous_keypaths: Collection[str],
    planned_keypaths: Collection[str],
    protected: Collection[str] = (),
) -> list[str]:
    """The Aha! facts a re-imported row no longer carries: keypaths the earlier imports wrote that the new
    row doesn't plan. That covers a column the new export lacks, a cell that was emptied, and a cell that
    grew or shrank (``aha.x`` becomes ``aha.x.1`` to ``.3``, and back). Only ``aha.*`` keypaths are ever
    returned, and never one of a ``protected`` column (see ``protected_slugs``). Each once, in the order
    given."""
    planned, left_out = set(planned_keypaths), set(protected)
    retired: dict[str, None] = {}
    for keypath in previous_keypaths:
        slug = column_slug(keypath)
        if slug is not None and keypath not in planned and slug not in left_out:
            retired[keypath] = None
    return list(retired)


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


# ---------------------------------------------------------------- identifiers and launches (ADR-0010)
ID_MAX_CHARS = 100  # what ``solutions.aha_solution_id`` and ``aha_reference`` hold
LAUNCH_VALUE_MAX_CHARS = 200

IdPair = tuple[str, str]
"""``(Aha! Solution ID, Solution reference #)`` of one row: both filled."""


class MissingColumnsError(InvalidInputError):
    """A sheet lacks columns the config requires. ``detail`` names them (a person adds them to the Aha!
    export), and ``extra`` carries ``missing_required`` and ``expected_headers`` for the client."""

    def __init__(self, missing: Sequence[str], expected: Mapping[str, Sequence[str]]) -> None:
        names = " and ".join(missing)
        super().__init__(
            f"The export has no {names} column. Add it to the Aha! export and upload the file again."
            if len(missing) == 1
            else f"The export has no {names} columns. Add them to the Aha! export and upload the file again."
        )
        self.extra: dict[str, Any] = {
            "missing_required": list(missing),
            "expected_headers": {key: list(headers) for key, headers in expected.items()},
        }


@dataclass(frozen=True)
class RowColumns:
    """Where a table keeps the columns the app reads itself: the column indexes of each field, in alias
    order. Built once per table (``row_columns``), because a sheet may have thousands of rows."""

    solution_id: tuple[int, ...]
    reference: tuple[int, ...]
    launch: tuple[int, ...]


def _field_indexes(
    normalised: Sequence[str], field: RowField | None, prefixes: Sequence[str]
) -> tuple[int, ...]:
    if field is None:
        return ()
    found: list[int] = []
    for alias in field.aliases:
        targets = _alias_targets(alias, prefixes)
        index = _matching_column(normalised, [*targets[0], *targets[1]], range(len(normalised)))
        if index is not None and index not in found:
            found.append(index)
    return tuple(found)


def row_columns(table: SheetTable, config: AhaColumnsConfig) -> RowColumns:
    normalised = [normalise_header(h) for h in table.headers]
    prefixes = config.record_prefixes
    return RowColumns(
        solution_id=_field_indexes(normalised, config.solution_id, prefixes),
        reference=_field_indexes(normalised, config.solution_reference, prefixes),
        launch=_field_indexes(normalised, config.launch_name, prefixes),
    )


def expected_headers(config: AhaColumnsConfig) -> dict[str, list[str]]:
    """The headers each required field accepts, in precedence order, by field name."""
    fields = {
        "solution_id": config.solution_id,
        "solution_reference": config.solution_reference,
        "launch_name": config.launch_name,
    }
    return {name: list(f.aliases) for name, f in fields.items() if f is not None and f.required}


def required_columns(
    table: SheetTable, config: AhaColumnsConfig, columns: RowColumns | None = None
) -> list[str]:
    """The headers (each required field's first alias) the table has no column for, in config order. Empty
    when the table is complete or the config requires nothing."""
    found = columns or row_columns(table, config)
    fields = (
        (config.solution_id, found.solution_id),
        (config.solution_reference, found.reference),
        (config.launch_name, found.launch),
    )
    return [f.aliases[0] for f, indexes in fields if f is not None and f.required and not indexes]


def _first_value(row: Sequence[Cell], indexes: Sequence[int]) -> str | None:
    for index in indexes:
        if index < len(row) and row[index]:
            text = " ".join(cell_text(row[index]).split())
            if text:
                return text
    return None


def row_ids(
    table: SheetTable, row_index: int, config: AhaColumnsConfig, columns: RowColumns | None = None
) -> IdPair | None:
    """The row's ``(Solution ID, Solution reference #)``, or None when either is blank, longer than
    ``ID_MAX_CHARS`` or the config reads no identifiers. The first filled alias wins."""
    if not config.reads_identifiers:
        return None
    found = columns or row_columns(table, config)
    row = table.rows[row_index]
    solution_id = _first_value(row, found.solution_id)
    reference = _first_value(row, found.reference)
    if solution_id is None or reference is None:
        return None
    if len(solution_id) > ID_MAX_CHARS or len(reference) > ID_MAX_CHARS:
        return None
    return solution_id, reference


def launch_value(
    table: SheetTable, row_index: int, config: AhaColumnsConfig, columns: RowColumns | None = None
) -> str | None:
    """The row's launch name: the first non-blank cell among the ``launch_name`` aliases, in precedence
    order, on one line. None when there is none."""
    found = columns or row_columns(table, config)
    value = _first_value(table.rows[row_index], found.launch)
    return None if value is None else _clip(value, LAUNCH_VALUE_MAX_CHARS)


RowMatchKind = Literal["new", "update", "unchanged", "reference_changed", "conflict", "missing_id"]


@dataclass(frozen=True)
class RowMatch:
    """How a row relates to the solutions already stored. ``solution_id`` is the solution it would update.
    ``unchanged`` is never returned by ``match_row``: the service decides it after planning the facts."""

    kind: RowMatchKind
    solution_id: str | None = None


def match_row(ids: IdPair | None, by_id: Mapping[str, str], by_reference: Mapping[str, str]) -> RowMatch:
    """Match a row to a stored solution by the Aha! Solution ID first, because it stays stable.

    ``by_id`` and ``by_reference`` map an Aha! identifier to the solution that holds it. No identifiers is
    ``missing_id``. A known ID with its stored reference is ``update``; with another or no stored reference
    it is ``reference_changed``. A known ID whose reference belongs to a different solution, and an unknown
    ID whose reference belongs to any solution, are ``conflict``. Otherwise ``new``.
    """
    if ids is None:
        return RowMatch("missing_id")
    solution_id, reference = ids
    by_the_id = by_id.get(solution_id)
    by_the_reference = by_reference.get(reference)
    if by_the_id is None:
        return RowMatch("conflict", by_the_reference) if by_the_reference is not None else RowMatch("new")
    if by_the_reference is None:
        return RowMatch("reference_changed", by_the_id)
    return RowMatch("update", by_the_id) if by_the_reference == by_the_id else RowMatch("conflict", by_the_id)


def file_duplicates(ids_by_row: Sequence[IdPair | None]) -> set[int]:
    """The rows (by position) whose Solution ID or reference # an earlier row of the same file already has:
    the first one is kept and the later ones are blocked, so one import never writes the same solution
    twice."""
    seen_ids: set[str] = set()
    seen_references: set[str] = set()
    repeated: set[int] = set()
    for index, ids in enumerate(ids_by_row):
        if ids is None:
            continue
        if ids[0] in seen_ids or ids[1] in seen_references:
            repeated.add(index)
            continue
        seen_ids.add(ids[0])
        seen_references.add(ids[1])
    return repeated
