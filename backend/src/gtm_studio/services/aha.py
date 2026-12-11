"""Aha! export import: preview an uploaded file, then turn rows into solutions and facts (ADR-0007, ADR-0010).

Two ways in, one rule. ``import_row`` takes one row; ``launch_import`` takes a whole export in one reviewed
step: the rows are grouped by the launch name they carry, each group maps to a launch, a new launch or Skip,
and every row becomes (or updates) the solution that holds its Aha! **Solution ID**. Both need the identifier
columns (``config/aha_columns.yaml``), so the two paths can't diverge.

Importing never sets a tier unless the person ticked it for that row, and never starts generation (invariant
2). Every state change is audited in the unit of work that makes it. A launch import is **one transaction**:
a failure leaves nothing written. The audit ``details`` hold IDs, counts and the sheet name, never a cell's
text.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog

from gtm_studio.domain.aha import (
    PICKER_ROWS,
    SAMPLE_CHARS,
    AhaColumnsConfig,
    AhaImported,
    AhaLimits,
    AhaPreview,
    AhaUpload,
    ColumnInfo,
    ColumnPreview,
    FactDraft,
    IdPair,
    MissingColumnsError,
    RowColumns,
    RowMatch,
    RowRef,
    SelectedRow,
    SheetSummary,
    SheetTable,
    cell_text,
    classify_columns,
    expected_headers,
    file_duplicates,
    launch_value,
    match_row,
    plan_row,
    protected_slugs,
    required_columns,
    retired_keypaths,
    row_columns,
    row_ids,
    row_label,
    tier_hint,
)
from gtm_studio.domain.aha_launch import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    REASON_ARCHIVED,
    REASON_BAD_LINK,
    REASON_CANNOT_MOVE,
    REASON_CONFLICT,
    REASON_MISSING_ID,
    REASON_NO_TARGET,
    REASON_NO_VALUES,
    REASON_NOT_YOURS,
    REASON_REPEATED,
    REASON_SKIPPED_GROUP,
    REASON_TOO_MANY_FACTS,
    SKIP,
    FactCounts,
    GroupMatch,
    GroupTarget,
    LaunchCreated,
    LaunchGroup,
    LaunchImported,
    LaunchImportRequest,
    LaunchPreview,
    LaunchRow,
    RowChoice,
    RowSkipped,
    SolutionCreated,
    SolutionMoved,
    SolutionUpdated,
    TierApplied,
)
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import Tier
from gtm_studio.domain.changes import ImportSolutionRow, StoredOutcome, summarize
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.documents import display_file_name, file_suffix
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.domain.launch import Launch, LaunchAlias
from gtm_studio.domain.launch_naming import NamingRules, conforms, match, normalize
from gtm_studio.domain.solution import (
    LABEL_MAX_CHARS,
    NAME_MAX_CHARS,
    SOLUTION_ENTITY,
    FactView,
    Solution,
    SourceRef,
    fact_display_id,
    value_hash,
)
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.launches import (
    LaunchAccess,
    add_alias_in,
    create_launch_in,
    may_move,
    move_solution_in,
)
from gtm_studio.services.ports import AhaTableReader, BlobStore, UnitOfWork, UnitOfWorkFactory
from gtm_studio.services.solutions import set_tier_in

log = structlog.get_logger()

AHA_UPLOAD_ENTITY = "aha_upload"  # audit_events.entity_type, and the entity_id is the aha_uploads row's ID
_NOT_AN_IMPORTER = "you may not import Aha! exports"
_NO_IDENTIFIER_CONFIG = (
    "The Aha! columns file does not name the Solution ID and Solution reference # columns, so a launch "
    "import can't match rows to solutions."
)


@dataclass
class _Written:
    """What writing one row's facts did."""

    source: SourceRef | None
    added: list[str]
    changed: list[str]
    unchanged: list[str]
    retired: list[str] = field(default_factory=list[str])


@dataclass
class _ImportRecord:
    """The ``aha_imports`` row of one import, made the first time something is written (a source, or at the
    end for an import that only moved solutions or made launches), so an import that changes nothing leaves
    no record. ``rows`` collects what happened to each solution handled."""

    upload_id: str
    sheet: str
    user_id: str
    at: datetime
    id: str | None = None
    rows: list[ImportSolutionRow] = field(default_factory=list[ImportSolutionRow])

    def ensure(self, uow: UnitOfWork) -> str:
        if self.id is None:
            self.id = uow.aha_imports.create(self.upload_id, self.sheet, self.user_id, at=self.at).id
        return self.id

    def close(self, uow: UnitOfWork, *, wrote: bool) -> str | None:
        """Save the per-solution rows and the counts, when anything was written. None otherwise."""
        if not wrote and self.id is None:
            return None
        import_id = self.ensure(uow)
        uow.aha_imports.add_solutions(import_id, self.rows)
        uow.aha_imports.set_summary(import_id, summarize(self.rows).as_dict())
        return import_id

    def row(
        self,
        solution_id: str,
        outcome: StoredOutcome,
        written: "_Written",
        *,
        launch_id: str | None,
        from_launch_id: str | None,
        moved: bool,
    ) -> None:
        self.rows.append(
            ImportSolutionRow(
                solution_id,
                outcome,
                launch_id,
                from_launch_id,
                moved,
                len(written.added),
                len(written.changed),
                len(written.retired),
            )
        )


@dataclass
class _Env:
    """What one unit of work knows about launches while it plans a preview or an import."""

    actor: Actor
    launches: list[Launch]  # the live (not archived) ones
    aliases: list[LaunchAlias]
    mine: set[str]  # the launches the actor is a member of
    names: dict[str, str] = field(default_factory=dict[str, str])

    @classmethod
    def load(cls, uow: UnitOfWork, actor: Actor) -> "_Env":
        launches = uow.launches.list_all()
        return cls(actor, launches, uow.launches.all_aliases(), uow.launches.member_launch_ids(actor.id))

    @property
    def is_admin(self) -> bool:
        return "admin" in self.actor.roles

    def can_use(self, launch_id: str | None) -> bool:
        """Whether the actor may import into this launch (or into no launch at all)."""
        return launch_id is None or self.is_admin or launch_id in self.mine

    def name_of(self, uow: UnitOfWork, launch_id: str | None) -> str | None:
        if launch_id is None:
            return None
        if launch_id not in self.names:
            launch = uow.launches.get(launch_id)
            self.names[launch_id] = launch.name if launch is not None else ""
        return self.names[launch_id] or None


@dataclass
class _Plan:
    """One sheet read for a launch preview or import: the table and where its special columns are."""

    table: SheetTable
    columns: list[ColumnInfo]
    where: RowColumns
    ids: list[IdPair | None]
    repeated: set[int]
    groups: list[str]  # each row's normalised launch name ("" for none)
    raw: list[str]  # each row's launch name as written ("" for none)


class AhaImportService:
    """``columns`` is the parsed ``config/aha_columns.yaml``; the service drops the concepts whose context
    key the loaded catalog doesn't have, each time (the catalog can be reloaded). ``naming`` is the parsed
    ``config/launch_naming.yaml``: it decides how a launch-name value matches a launch."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        columns: AhaColumnsConfig,
        *,
        naming: NamingRules,
        blobs: BlobStore,
        reader: AhaTableReader,
        limits: AhaLimits | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._columns = columns
        self._naming = naming
        self._blobs = blobs
        self._reader = reader
        self._limits = limits or AhaLimits()
        self._clock = clock

    # ------------------------------------------------------------------ one-row preview
    def preview(
        self, actor: Actor, filename: str, data: bytes, *, sheet: str | None = None, row: int | None = None
    ) -> AhaPreview:
        """Store the upload for ``actor`` and describe it: its sheets with their row labels, and how each
        column of one row would be read (the first sheet with data and its first row unless ``sheet`` and
        ``row`` say otherwise). The first time ``actor`` uploads these bytes it is audited as
        ``import.aha_uploaded`` (blob key and size, in the same unit of work as the ``aha_uploads`` row);
        the same bytes again are the same blob and write nothing.

        ``NotFoundError`` when no catalog is loaded; ``PayloadTooLargeError`` or ``InvalidInputError`` when
        the reader refuses the file (nothing is stored then) or ``sheet`` / ``row`` name nothing;
        ``MissingColumnsError`` when the sheet lacks a column the config requires (the Solution ID and
        reference #).
        """
        config, tiers = self._reading_setup()
        name = display_file_name(filename)
        tables = self._reader.read(name, data)
        selection = _select(tables, sheet, row, config)  # a bad choice is refused before anything is stored
        if selection is not None:
            _require_columns(selection[0], config)
        blob_key = self._store_upload(actor, name, data, len(tables))
        return AhaPreview(
            blob_key=blob_key,
            sheets=tuple(_summary(table, config) for table in tables),
            selected=_selected_row(selection, config, tiers) if selection is not None else None,
        )

    # ------------------------------------------------------------------ launch preview
    def launch_preview(
        self,
        actor: Actor,
        filename: str,
        data: bytes,
        *,
        sheet: str | None = None,
        launch_id: str | None = None,
        group: str | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> LaunchPreview:
        """Store the upload and show it as an import would treat it: the launch groups (each with how its
        name matches a launch, and where it goes by default) and one page of rows (each with how it matches
        a stored solution, what would change and why it can't be imported). ``launch_id`` keeps only the
        groups that name that launch, and ``group`` only the rows of one group (its ``normalized`` key).
        Nothing is imported.

        ``NotPermittedError`` without ``import:run``. ``NotFoundError`` for no catalog or a launch
        ``actor`` isn't a member of. ``InvalidInputError`` for a bad page, an unreadable file or an unknown
        sheet. ``MissingColumnsError`` when the sheet lacks the Solution ID, reference # or launch name
        column the config requires.
        """
        if Permission.IMPORT_RUN not in actor.permissions:
            raise NotPermittedError(_NOT_AN_IMPORTER)
        if page < 1 or not 1 <= page_size <= MAX_PAGE_SIZE:
            raise InvalidInputError(f"the page must be 1 or more and the page size 1 to {MAX_PAGE_SIZE}")
        config, tiers = self._reading_setup()
        if not config.reads_identifiers:
            raise InvalidInputError(_NO_IDENTIFIER_CONFIG)
        name = display_file_name(filename)
        tables = self._reader.read(name, data)
        selection = _select(tables, sheet, None, config)
        if selection is None:  # a sheet with no rows has nothing to group
            table = tables[0] if sheet is None else next(t for t in tables if t.name == sheet)
        else:
            table = selection[0]
        _require_columns(table, config)
        if launch_id is not None:  # before anything is stored: a stranger's upload is not kept
            with self._uow_factory() as uow:
                LaunchAccess.require_launch(uow, actor, launch_id)
        blob_key = self._store_upload(actor, name, data, len(tables))
        plan = _plan_sheet(table, config)

        with self._uow_factory() as uow:
            env = _Env.load(uow, actor)
            groups = self._groups(plan, env)
            targets = {g.normalized: g.default_target for g in groups}
            kept = {
                g.normalized
                for g in groups
                if launch_id is None
                or (g.match.kind in ("exact", "alias") and g.match.launch_id == launch_id)
            }
            wanted = [
                i
                for i, key in enumerate(plan.groups)
                if key in kept and (group is None or key == normalize(group))
            ]
            shown = wanted[(page - 1) * page_size : page * page_size]
            rows = self._preview_rows(uow, env, plan, shown, targets, config, tiers)
        return LaunchPreview(
            blob_key=blob_key,
            sheets=tuple(_summary(t, config) for t in tables),
            sheet=table.name,
            groups=tuple(g for g in groups if g.normalized in kept),
            rows=tuple(rows),
            total_rows=len(wanted),
            page=page,
            page_size=page_size,
        )

    def _groups(self, plan: _Plan, env: _Env) -> list[LaunchGroup]:
        """One group per distinct normalised launch name, in the order the file first uses them."""
        order: dict[str, list[Any]] = {}
        for raw, key in zip(plan.raw, plan.groups, strict=True):
            if key not in order:
                order[key] = [raw, 0]
            order[key][1] += 1
        by_id = {launch.id: launch for launch in env.launches}
        groups: list[LaunchGroup] = []
        for key, (raw, count) in order.items():
            if not key:  # rows with no launch name at all
                groups.append(LaunchGroup("", "", count, False, GroupMatch("none"), SKIP, True))
                continue
            found = match(raw, env.launches, env.aliases, self._naming)
            launch = by_id.get(found.launch_id) if found.launch_id else None
            usable = launch is None or env.can_use(launch.id)
            if found.kind in ("exact", "alias") and launch is not None and usable:
                target = GroupTarget("launch", launch_id=launch.id)
            elif found.kind in ("exact", "alias"):
                target = SKIP  # a launch the actor can't import into: the person decides
            elif found.kind == "non_launch":
                target = SKIP
            else:  # a near match is a suggestion, never a default: it must be accepted
                target = GroupTarget("create", name=raw.strip())
            groups.append(
                LaunchGroup(
                    aha_value=raw,
                    normalized=key,
                    row_count=count,
                    conforms=conforms(raw, self._naming),
                    match=GroupMatch(
                        found.kind,
                        launch.id if launch is not None else None,
                        launch.name if launch is not None else None,
                        found.suggestion,
                    ),
                    default_target=target,
                    member=usable,
                )
            )
        return groups

    def _preview_rows(
        self,
        uow: UnitOfWork,
        env: _Env,
        plan: _Plan,
        indexes: Sequence[int],
        targets: Mapping[str, GroupTarget],
        config: AhaColumnsConfig,
        tiers: Sequence[Tier],
    ) -> list[LaunchRow]:
        pairs = [plan.ids[i] for i in indexes if plan.ids[i] is not None]
        known = uow.solutions.find_by_aha([p[0] for p in pairs if p], [p[1] for p in pairs if p])
        by_id = {s.aha_solution_id: s.id for s in known if s.aha_solution_id}
        by_ref = {s.aha_reference: s.id for s in known if s.aha_reference}
        solutions = {s.id: s for s in known}
        rows: list[LaunchRow] = []
        for i in indexes:
            pair = plan.ids[i]
            matched = match_row(pair, by_id, by_ref)
            reason = REASON_MISSING_ID if matched.kind == "missing_id" else None
            if i in plan.repeated:
                matched, reason = RowMatch("conflict"), REASON_REPEATED
            elif matched.kind == "conflict":
                matched, reason = RowMatch("conflict"), REASON_CONFLICT
            solution = solutions.get(matched.solution_id) if matched.solution_id else None
            if solution is not None and not env.can_use(solution.launch_id):
                matched, solution, reason = RowMatch("conflict"), None, REASON_NOT_YOURS
            drafts = plan_row(plan.table, i, config)
            facts = _fact_counts(uow, solution, drafts, plan.columns)
            kind = matched.kind
            if kind == "update" and facts.added == 0 and facts.changed == 0 and facts.retired == 0:
                kind = "unchanged"
            target = targets.get(plan.groups[i], SKIP)
            moves = (
                solution is not None
                and target.kind != "skip"
                and (target.kind == "create" or target.launch_id != solution.launch_id)
            )
            rows.append(
                LaunchRow(
                    index=i,
                    aha_solution_id=pair[0] if pair else None,
                    aha_reference=pair[1] if pair else None,
                    label=row_label(plan.table, i, config) or f"Row {i + 1}",
                    group=plan.groups[i],
                    match=kind,
                    solution_id=solution.id if solution is not None else None,
                    current_launch_id=solution.launch_id if solution is not None else None,
                    current_launch_name=env.name_of(uow, solution.launch_id)
                    if solution is not None
                    else None,
                    moves=moves,
                    tier_hint=_tier_hint(plan.table, i, plan.columns, config, tiers),
                    blocked_reason=reason,
                    facts=facts,
                )
            )
        return rows

    # ------------------------------------------------------------------ one-row import
    def import_row(
        self,
        actor: Actor,
        blob_key: str,
        sheet: str,
        row_index: int,
        *,
        solution_id: str | None = None,
        include_ignored: Collection[str] = (),
        exclude_columns: Collection[str] = (),
    ) -> AhaImported:
        """Turn one row of an export ``actor`` uploaded into facts, in the solution that holds the row's
        Aha! Solution ID (a new one when none does, named after the row) or in ``solution_id``, a solution
        made by hand that takes the row's identifiers. One ``aha_file`` source, tied to the import's record,
        holds the new and changed values and a tombstone for each Aha! fact the row no longer carries (a
        column this file lacks, a cell that was emptied or that grew or shrank into other pieces); a value
        that is already the fact's current one adds nothing. A column left out on purpose (in
        ``exclude_columns``, or an ignored one not in ``include_ignored``) keeps its facts. When nothing is
        new, changed or gone (and no solution is created or linked) nothing is written, not even a source, a
        record or an audit event.

        ``NotFoundError`` for an upload that isn't ``actor``'s, a solution or a catalog that doesn't exist;
        ``InvalidInputError`` for a sheet, row or column that isn't in the file, a row with no values, a row
        with no Solution ID or reference #, or one that would make more facts than the limit;
        ``MissingColumnsError`` for a sheet without the identifier columns; ``ConflictError`` when the row's
        identifiers belong to two solutions, or to a solution other than ``solution_id``.
        """
        config, tiers = self._reading_setup()
        upload = self._upload(actor, blob_key)
        tables = self._reader.read(upload.filename, self._blobs.get(blob_key))
        table = next((t for t in tables if t.name == sheet), None)
        if table is None:
            raise InvalidInputError("no such sheet")
        where = row_columns(table, config)
        _require_columns(table, config, where)
        columns = classify_columns(table, config)
        known = {info.header for info in columns}
        for header in (*include_ignored, *exclude_columns):
            if header not in known:
                raise InvalidInputError("a column named in the request is not in the file")
        drafts = plan_row(table, row_index, config, include_ignored, exclude_columns)
        if not drafts:
            raise InvalidInputError("the row has no values to import")
        if len(drafts) > self._limits.max_row_facts:
            raise InvalidInputError(f"the row would make more than {self._limits.max_row_facts} facts")
        pair = row_ids(table, row_index, config, where)
        if config.reads_identifiers and pair is None:
            raise InvalidInputError(REASON_MISSING_ID)
        label = row_label(table, row_index, config)
        hint = _tier_hint(table, row_index, columns, config, tiers)
        now = self._clock()
        record = _ImportRecord(upload.id, sheet, actor.id, now)

        with self._uow_factory() as uow:
            existing = None
            if solution_id is not None:
                existing = uow.solutions.get(solution_id)
                if existing is None:
                    raise NotFoundError("no such solution")
                LaunchAccess.require(uow, actor, existing)
            reference_changed = linked = False
            if pair is not None:
                found = uow.solutions.find_by_aha([pair[0]], [pair[1]])
                matched = match_row(
                    pair,
                    {s.aha_solution_id: s.id for s in found if s.aha_solution_id},
                    {s.aha_reference: s.id for s in found if s.aha_reference},
                )
                if matched.kind == "conflict":
                    raise ConflictError(REASON_CONFLICT)
                holder = next((s for s in found if s.id == matched.solution_id), None)
                if existing is None and holder is not None:
                    LaunchAccess.require(uow, actor, holder)
                    existing = holder
                elif existing is not None and (
                    (holder is not None and holder.id != existing.id)
                    or existing.aha_solution_id not in (None, pair[0])
                ):
                    raise ConflictError("this row is a different Aha! solution than the one you chose")
                if existing is not None and existing.aha_solution_id is None:
                    existing = _link(uow, actor, existing, pair, now)
                    linked = True
                elif existing is not None and matched.kind == "reference_changed":
                    existing = uow.solutions.set_aha_ids(existing.id, pair[0], pair[1], at=now)
                    reference_changed = True
            created = None
            if existing is None:
                created = uow.solutions.create(
                    (label or f"{upload.filename} row {row_index + 1}")[:NAME_MAX_CHARS],
                    None,
                    actor.id,
                    at=now,
                    aha_solution_id=pair[0] if pair else None,
                    aha_reference=pair[1] if pair else None,
                )
                uow.audit.record(
                    actor,
                    AuditAction.SOLUTION_CREATED,
                    SOLUTION_ENTITY,
                    created.id,
                    details={"name": created.name},
                )
            target = created or existing
            assert target is not None  # noqa: S101  (one of the two was just set)
            written = self._write_facts(
                uow,
                actor,
                target.id,
                drafts,
                upload=upload,
                sheet=sheet,
                row_index=row_index,
                label=label,
                columns=columns,
                include_ignored=include_ignored,
                exclude=exclude_columns,
                created=created is not None,
                flags={"reference_changed": reference_changed, "linked": linked},
                record=record,
            )
            wrote = created is not None or written.source is not None or linked or reference_changed
            if created is not None:
                outcome: StoredOutcome = "created"
            else:
                outcome = "updated" if wrote else "unchanged"
            record.row(
                target.id,
                outcome,
                written,
                launch_id=target.launch_id,
                from_launch_id=target.launch_id,
                moved=False,
            )
            import_id = record.close(uow, wrote=wrote)
        return AhaImported(
            solution_id=target.id,
            created_solution=created is not None,
            source=written.source,
            added=tuple(written.added),
            changed=tuple(written.changed),
            unchanged=tuple(written.unchanged),
            tier_hint=hint,
            reference_changed=reference_changed,
            linked=linked,
            retired=tuple(written.retired),
            import_id=import_id,
        )

    # ------------------------------------------------------------------ launch import
    def launch_import(self, actor: Actor, request: LaunchImportRequest) -> LaunchImported:
        """Import the ticked rows of an export you uploaded, in **one transaction**: a failure writes
        nothing. Each launch group goes to an existing launch (``actor`` must be a member), a launch created
        for it (``actor`` becomes its owner) or nowhere. Each ticked row becomes the solution that holds its
        Aha! Solution ID, or a new one, in its group's launch; the facts are written like ``import_row``.

        What it refuses to write is listed in ``skipped`` with a reason, not raised: a row with no
        identifiers, an ID and a reference # that belong to different solutions, a repeat of an earlier row
        of the file, a row whose group is Skip, and a move to another launch that wasn't confirmed or that
        ``actor`` may not make. A tier is set only for a row with ``apply_tier`` and a tier hint. Nothing
        queues a job (invariant 2).

        ``NotPermittedError`` without ``import:run`` and ``context:write``. ``NotFoundError`` for an upload
        that isn't ``actor``'s or a launch they aren't a member of. ``InvalidInputError`` for a request that
        names a sheet, row or column the file lacks, lists a launch name twice, or ticks more rows than the
        import limit; ``MissingColumnsError`` for a sheet without the identifier or launch name columns.
        ``ConflictError`` for a launch name that is taken, or an archived launch.
        """
        if not {Permission.IMPORT_RUN, Permission.CONTEXT_WRITE} <= set(actor.permissions):
            raise NotPermittedError(_NOT_AN_IMPORTER)
        config, tiers = self._reading_setup()
        if not config.reads_identifiers:
            raise InvalidInputError(_NO_IDENTIFIER_CONFIG)
        upload = self._upload(actor, request.blob_key)
        tables = self._reader.read(upload.filename, self._blobs.get(request.blob_key))
        table = next((t for t in tables if t.name == request.sheet), None)
        if table is None:
            raise InvalidInputError("no such sheet")
        _require_columns(table, config)
        plan = _plan_sheet(table, config)
        known = {info.header for info in plan.columns}
        if any(h not in known for h in (*request.include_ignored, *request.exclude)):
            raise InvalidInputError("a column named in the request is not in the file")
        choices = self._validated_rows(request, len(table.rows))
        group_keys = [normalize(g.aha_value) for g in request.groups]
        if len(set(group_keys)) != len(group_keys):
            raise InvalidInputError("a launch name is listed twice")
        now = self._clock()

        with self._uow_factory() as uow:
            env = _Env.load(uow, actor)
            targets, created_launches = self._resolve_groups(uow, actor, request, env, now)
            wanted = [plan.ids[c.index] for c in choices]
            found = uow.solutions.find_by_aha(
                [p[0] for p in wanted if p is not None], [p[1] for p in wanted if p is not None]
            )
            context = _ImportContext(
                actor=actor,
                request=request,
                plan=plan,
                config=config,
                tiers=tiers,
                upload=upload,
                env=env,
                targets=targets,
                by_id={s.aha_solution_id: s.id for s in found if s.aha_solution_id},
                by_ref={s.aha_reference: s.id for s in found if s.aha_reference},
                solutions={s.id: s for s in found},
                now=now,
                record=_ImportRecord(upload.id, request.sheet, actor.id, now),
            )
            outcome = _Outcome(launches_created=list(created_launches))
            for choice in choices:
                reason = self._import_one(uow, context, choice, outcome)
                if reason is not None:
                    outcome.skipped.append(RowSkipped(choice.index, reason))
            wrote = outcome.wrote_anything()
            import_id = context.record.close(uow, wrote=wrote)
            if wrote:
                uow.audit.record(
                    actor,
                    AuditAction.IMPORT_LAUNCH_ROWS,
                    AHA_UPLOAD_ENTITY,
                    upload.id,
                    details={
                        "blob_key": request.blob_key,
                        "sheet": request.sheet,
                        "import_id": import_id,
                        **outcome.counts(),
                    },
                )
        log.info("aha_launch_import", rows=len(choices), **outcome.counts())
        return outcome.result(import_id)

    def _validated_rows(self, request: LaunchImportRequest, row_count: int) -> list[RowChoice]:
        """The ticked rows by index, once each. ``InvalidInputError`` for a row outside the sheet, a repeated
        one, or more than ``max_import_rows`` ticked."""
        seen: set[int] = set()
        for choice in request.rows:
            if not 0 <= choice.index < row_count:
                raise InvalidInputError("no such row")
            if choice.index in seen:
                raise InvalidInputError("a row is listed twice")
            seen.add(choice.index)
        ticked = sorted((c for c in request.rows if c.include), key=lambda c: c.index)
        if len(ticked) > self._limits.max_import_rows:
            raise InvalidInputError(
                f"an import may write at most {self._limits.max_import_rows} rows at once"
            )
        return ticked

    def _resolve_groups(
        self, uow: UnitOfWork, actor: Actor, request: LaunchImportRequest, env: _Env, now: datetime
    ) -> tuple[dict[str, Launch | None], list[LaunchCreated]]:
        """Each group's launch (None for Skip): an existing one needs membership, a new one is created with
        ``actor`` as its owner. A saved alias is added in the same transaction."""
        targets: dict[str, Launch | None] = {}
        created: list[LaunchCreated] = []
        for choice in request.groups:
            key = normalize(choice.aha_value)
            target = choice.target
            launch: Launch | None = None
            if target.kind == "launch":
                if target.launch_id is None:
                    raise InvalidInputError("a launch group needs a launch")
                launch, _members = LaunchAccess.require_launch(uow, actor, target.launch_id)
                if launch.is_archived:
                    raise ConflictError(REASON_ARCHIVED)
            elif target.kind == "create":
                launch, _warnings = create_launch_in(
                    uow, actor, target.name or "", None, target.target_date, self._naming, now
                )
                created.append(LaunchCreated(launch.id, launch.name))
            targets[key] = launch
            if launch is not None and choice.save_alias and key and key != normalize(launch.name):
                add_alias_in(uow, actor, launch.id, choice.aha_value, now)
        return targets, created

    def _import_one(
        self, uow: UnitOfWork, ctx: "_ImportContext", choice: RowChoice, outcome: "_Outcome"
    ) -> str | None:
        """Import one ticked row. Returns the reason it was skipped, or None when it was handled. It decides
        everything that could skip the row before it writes anything for it."""
        i = choice.index
        plan = ctx.plan
        key = plan.groups[i]
        if key not in ctx.targets:
            return REASON_NO_TARGET
        launch = ctx.targets[key]
        if launch is None:
            return REASON_SKIPPED_GROUP
        pair = plan.ids[i]
        if pair is None:
            return REASON_MISSING_ID
        if i in plan.repeated:
            return REASON_REPEATED
        matched = match_row(pair, ctx.by_id, ctx.by_ref)
        if matched.kind == "conflict":
            return REASON_CONFLICT
        existing: Solution | None = None
        linking = False
        if matched.solution_id is not None:
            existing = ctx.solutions[matched.solution_id]
            if not ctx.env.can_use(existing.launch_id):
                return REASON_NOT_YOURS
        elif choice.link_to_solution_id is not None:
            existing = uow.solutions.get(choice.link_to_solution_id)
            if (
                existing is None
                or existing.aha_solution_id is not None
                or not ctx.env.can_use(existing.launch_id)
            ):
                return REASON_BAD_LINK
            linking = True
        drafts = plan_row(plan.table, i, ctx.config, ctx.request.include_ignored, ctx.request.exclude)
        if not drafts:
            return REASON_NO_VALUES
        if len(drafts) > self._limits.max_row_facts:
            return REASON_TOO_MANY_FACTS
        moving = existing is not None and existing.launch_id != launch.id
        if moving and existing is not None:
            if not choice.confirm_move:
                came_from = ctx.env.name_of(uow, existing.launch_id) or "no launch"
                return f"Moves from {came_from}; not confirmed"
            if not may_move(uow, ctx.actor, existing, launch.id):
                return REASON_CANNOT_MOVE

        label = row_label(plan.table, i, ctx.config)
        reference_changed = matched.kind == "reference_changed"
        if existing is None:
            solution = uow.solutions.create(
                (label or f"{ctx.upload.filename} row {i + 1}")[:NAME_MAX_CHARS],
                None,
                ctx.actor.id,
                at=ctx.now,
                launch_id=launch.id,
                aha_solution_id=pair[0],
                aha_reference=pair[1],
            )
            uow.audit.record(
                ctx.actor,
                AuditAction.SOLUTION_CREATED,
                SOLUTION_ENTITY,
                solution.id,
                details={"name": solution.name, "launch_id": launch.id},
            )
            outcome.created.append(SolutionCreated(i, solution.id, launch.id))
        else:
            solution = existing
            if moving:
                solution = move_solution_in(uow, ctx.actor, solution, launch.id, ctx.now)
                outcome.moved.append(SolutionMoved(i, solution.id, existing.launch_id, launch.id))
            if linking:
                solution = _link(uow, ctx.actor, solution, pair, ctx.now)
            elif reference_changed:
                solution = uow.solutions.set_aha_ids(solution.id, pair[0], pair[1], at=ctx.now)
        written = self._write_facts(
            uow,
            ctx.actor,
            solution.id,
            drafts,
            upload=ctx.upload,
            sheet=ctx.request.sheet,
            row_index=i,
            label=label,
            columns=plan.columns,
            include_ignored=ctx.request.include_ignored,
            exclude=ctx.request.exclude,
            created=existing is None,
            flags={"reference_changed": reference_changed, "linked": linking, "launch_id": launch.id},
            record=ctx.record,
        )
        touched = existing is None or written.source is not None or linking or reference_changed
        ctx.record.row(
            solution.id,
            "created" if existing is None else "updated" if touched else "unchanged",
            written,
            launch_id=launch.id,
            from_launch_id=existing.launch_id if existing is not None else None,
            moved=moving,
        )
        if existing is not None:
            outcome.updated.append(
                SolutionUpdated(i, solution.id, written.source is None, reference_changed, linking)
            )
        hint = _tier_hint(plan.table, i, plan.columns, ctx.config, ctx.tiers)
        if choice.apply_tier and hint is not None and solution.tier_key != hint:
            set_tier_in(uow, ctx.actor, solution, hint, ctx.now)
            outcome.tiers.append(TierApplied(i, solution.id, hint))
        ctx.solutions[solution.id] = solution
        return None

    # ------------------------------------------------------------------ helpers
    def _write_facts(
        self,
        uow: UnitOfWork,
        actor: Actor,
        target: str,
        drafts: Sequence[FactDraft],
        *,
        upload: AhaUpload,
        sheet: str,
        row_index: int,
        label: str | None,
        columns: Sequence[ColumnInfo],
        include_ignored: Collection[str],
        exclude: Collection[str],
        created: bool,
        flags: Mapping[str, Any],
        record: _ImportRecord,
    ) -> _Written:
        """One row's facts into ``target``, in the caller's unit of work: one ``aha_file`` source (tied to
        the import record) holding the new and changed values and a tombstone for each Aha! fact the row no
        longer carries, and ``import.aha_row_imported`` with the counts. When every value is already the
        fact's current one, nothing is gone and the solution already existed, nothing is written."""
        views = uow.context.current_facts(target)
        current = {fact.keypath: fact.value_hash for fact in views}
        retiring = _facts_to_retire(views, drafts, columns, include_ignored, exclude)
        if (
            not created
            and not retiring
            and all(current.get(d.keypath) == value_hash(d.value) for d in drafts)
        ):
            return _Written(None, [], [], [fact_display_id(d.keypath) for d in drafts])
        shown = label or f"Row {row_index + 1}"
        import_id = record.ensure(uow)
        source = uow.context.add_source(
            target,
            "aha_file",
            f"{shown} ({upload.filename})"[:LABEL_MAX_CHARS],
            actor.id,
            at=self._clock(),
            blob_key=upload.blob_key,
            meta=_source_meta(sheet, row_index, label, columns, include_ignored, exclude),
            import_id=import_id,
        )
        added: list[str] = []
        changed: list[str] = []
        unchanged: list[str] = []
        for draft in drafts:
            _, written = uow.context.add_fact_version(
                target,
                draft.keypath,
                source_id=source.id,
                label=draft.label,
                value=draft.value,
                context_key=draft.context_key,
            )
            bucket = unchanged if not written else changed if draft.keypath in current else added
            bucket.append(fact_display_id(draft.keypath))
        retired = [
            fact_display_id(keypath)
            for keypath in retiring
            if uow.context.retire_fact(target, keypath, source_id=source.id) is not None
        ]
        uow.audit.record(
            actor,
            AuditAction.IMPORT_AHA_ROW_IMPORTED,
            SOLUTION_ENTITY,
            target,
            details={
                "source_id": source.id,
                "seq": source.seq,
                "sheet": sheet,
                "row_index": row_index,
                "added": len(added),
                "changed": len(changed),
                "unchanged": len(unchanged),
                "retired": len(retired),
                "import_id": import_id,
                "created_solution": created,
                **flags,
            },
        )
        return _Written(
            SourceRef(id=source.id, kind=source.kind, label=source.label, seq=source.seq),
            added,
            changed,
            unchanged,
            retired,
        )

    def _store_upload(self, actor: Actor, name: str, data: bytes, sheets: int) -> str:
        """Keep the bytes for ``actor`` (audited the first time they upload these exact bytes). Returns the
        blob key."""
        blob = self._blobs.put(data, suffix=file_suffix(name))
        with self._uow_factory() as uow:
            upload, is_new = uow.aha_uploads.record(actor.id, blob.key, name, blob.size, at=self._clock())
            if is_new:  # previewing the same file again (another row) changes nothing, so it is not audited
                uow.audit.record(
                    actor,
                    AuditAction.IMPORT_AHA_UPLOADED,
                    AHA_UPLOAD_ENTITY,
                    upload.id,
                    details={"blob_key": blob.key, "size": blob.size},
                )
        log.info("aha_file_uploaded", blob_key=blob.key, size=blob.size, sheets=sheets)
        return blob.key

    def _reading_setup(self) -> tuple[AhaColumnsConfig, Sequence[Tier]]:
        """The aliases the loaded catalog can use, and its tiers. ``NotFoundError`` with no catalog."""
        catalog = self._catalog.current
        config, skipped = self._columns.restricted_to(catalog.context_keys)
        if skipped:
            log.warning("aha_columns_skipped", reason="context key not in the catalog", keys=list(skipped))
        return config, catalog.tiers_by_rank()

    def _upload(self, actor: Actor, blob_key: str) -> AhaUpload:
        with self._uow_factory() as uow:
            upload = uow.aha_uploads.get(actor.id, blob_key)
        if upload is None:  # someone else's upload looks exactly like none at all
            raise NotFoundError("no such upload")
        return upload


@dataclass
class _ImportContext:
    """Everything one launch import's rows share."""

    actor: Actor
    request: LaunchImportRequest
    plan: _Plan
    config: AhaColumnsConfig
    tiers: Sequence[Tier]
    upload: AhaUpload
    env: _Env
    targets: dict[str, Launch | None]
    by_id: dict[str, str]
    by_ref: dict[str, str]
    solutions: dict[str, Solution]
    now: datetime
    record: _ImportRecord


@dataclass
class _Outcome:
    launches_created: list[LaunchCreated] = field(default_factory=list[LaunchCreated])
    created: list[SolutionCreated] = field(default_factory=list[SolutionCreated])
    updated: list[SolutionUpdated] = field(default_factory=list[SolutionUpdated])
    moved: list[SolutionMoved] = field(default_factory=list[SolutionMoved])
    tiers: list[TierApplied] = field(default_factory=list[TierApplied])
    skipped: list[RowSkipped] = field(default_factory=list[RowSkipped])

    def wrote_anything(self) -> bool:
        """Whether anything changed. A re-import of an unchanged file changes nothing and isn't audited."""
        return bool(
            self.launches_created
            or self.created
            or self.moved
            or self.tiers
            or any(not u.unchanged or u.linked or u.reference_changed for u in self.updated)
        )

    def counts(self) -> dict[str, int]:
        return {
            "launches_created": len(self.launches_created),
            "solutions_created": len(self.created),
            "solutions_updated": sum(1 for u in self.updated if not u.unchanged),
            "solutions_unchanged": sum(1 for u in self.updated if u.unchanged),
            "solutions_moved": len(self.moved),
            "tiers_set": len(self.tiers),
            "skipped": len(self.skipped),
        }

    def result(self, import_id: str | None) -> LaunchImported:
        return LaunchImported(
            tuple(self.launches_created),
            tuple(self.created),
            tuple(self.updated),
            tuple(self.moved),
            tuple(self.tiers),
            tuple(self.skipped),
            import_id,
        )


def _link(uow: UnitOfWork, actor: Actor, solution: Solution, pair: IdPair, now: datetime) -> Solution:
    """A solution made by hand takes a row's Aha! identifiers: an explicit choice, audited."""
    linked = uow.solutions.set_aha_ids(solution.id, pair[0], pair[1], at=now)
    uow.audit.record(
        actor,
        AuditAction.SOLUTION_AHA_LINKED,
        SOLUTION_ENTITY,
        solution.id,
        details={"aha_solution_id": pair[0], "aha_reference": pair[1]},
    )
    return linked


def _plan_sheet(table: SheetTable, config: AhaColumnsConfig) -> _Plan:
    where = row_columns(table, config)
    ids = [row_ids(table, i, config, where) for i in range(len(table.rows))]
    raw = [launch_value(table, i, config, where) or "" for i in range(len(table.rows))]
    return _Plan(
        table=table,
        columns=classify_columns(table, config),
        where=where,
        ids=ids,
        repeated=file_duplicates(ids),
        groups=[normalize(value) for value in raw],
        raw=raw,
    )


def _facts_to_retire(
    views: Sequence[FactView],
    drafts: Sequence[FactDraft],
    columns: Sequence[ColumnInfo],
    include_ignored: Collection[str],
    exclude: Collection[str],
) -> list[str]:
    """The Aha! facts the solution holds now that the row no longer carries. A note, a document and the
    profile are never listed, and neither is a column this import leaves out on purpose."""
    return retired_keypaths(
        [view.keypath for view in views if view.source.kind == "aha_file"],
        [draft.keypath for draft in drafts],
        protected_slugs(columns, include_ignored, exclude),
    )


def _fact_counts(
    uow: UnitOfWork, solution: Solution | None, drafts: Sequence[FactDraft], columns: Sequence[ColumnInfo]
) -> FactCounts:
    """How many of the row's facts are new, different from the stored ones, or already the same, and how
    many stored Aha! facts the row no longer carries."""
    if solution is None:
        return FactCounts(len(drafts), 0, 0)
    views = uow.context.current_facts(solution.id)
    current = {fact.keypath: fact.value_hash for fact in views}
    retired = len(_facts_to_retire(views, drafts, columns, (), ()))
    added = changed = unchanged = 0
    for draft in drafts:
        stored = current.get(draft.keypath)
        if stored is None:
            added += 1
        elif stored != value_hash(draft.value):
            changed += 1
        else:
            unchanged += 1
    return FactCounts(added, changed, unchanged, retired)


def _require_columns(table: SheetTable, config: AhaColumnsConfig, where: RowColumns | None = None) -> None:
    """``MissingColumnsError`` naming every required header the sheet lacks."""
    missing = required_columns(table, config, where)
    if missing:
        raise MissingColumnsError(missing, expected_headers(config))


def _select(
    tables: Sequence[SheetTable], sheet: str | None, row: int | None, config: AhaColumnsConfig
) -> tuple[SheetTable, int] | None:
    """The table and row a preview details. Unless asked, the first table with data that has every required
    column (else the first with data), and its first row."""
    if sheet is None:
        table = (
            next((t for t in tables if t.rows and not required_columns(t, config)), None)
            or next((t for t in tables if t.rows), None)
            or tables[0]
        )
    else:
        found = next((t for t in tables if t.name == sheet), None)
        if found is None:
            raise InvalidInputError("no such sheet")
        table = found
    if not table.rows:
        if row is not None:
            raise InvalidInputError("no such row")
        return None
    index = 0 if row is None else row
    if not 0 <= index < len(table.rows):
        raise InvalidInputError("no such row")
    return table, index


def _summary(table: SheetTable, config: AhaColumnsConfig) -> SheetSummary:
    count = min(len(table.rows), PICKER_ROWS)
    return SheetSummary(
        name=table.name,
        row_count=len(table.rows),
        columns=table.headers,
        rows=tuple(RowRef(i, row_label(table, i, config) or f"Row {i + 1}") for i in range(count)),
        missing_required=tuple(required_columns(table, config)),
    )


def _sample(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= SAMPLE_CHARS else one_line[:SAMPLE_CHARS].rstrip() + "..."


def _selected_row(
    selection: tuple[SheetTable, int], config: AhaColumnsConfig, tiers: Sequence[Tier]
) -> SelectedRow:
    table, index = selection
    columns = classify_columns(table, config)
    cells = table.rows[index]
    return SelectedRow(
        sheet=table.name,
        row=index,
        label=row_label(table, index, config) or f"Row {index + 1}",
        columns=tuple(
            ColumnPreview(
                header=info.header,
                slug=info.slug,
                role=info.role,
                context_key=info.context_key,
                has_value=bool(cell),
                sample=_sample(cell_text(cell)),
            )
            for info, cell in zip(columns, cells, strict=True)
        ),
        tier_hint=_tier_hint(table, index, columns, config, tiers),
    )


def _tier_hint(
    table: SheetTable,
    row_index: int,
    columns: Sequence[ColumnInfo],
    config: AhaColumnsConfig,
    tiers: Sequence[Tier],
) -> str | None:
    """The tier the row's tier column names, if the config has one and the value is a tier."""
    if config.tier_context_key is None:
        return None
    for info, cell in zip(columns, table.rows[row_index], strict=True):
        if info.context_key == config.tier_context_key and cell:
            return tier_hint(cell_text(cell), tiers)
    return None


def _source_meta(
    sheet: str,
    row_index: int,
    label: str | None,
    columns: Sequence[ColumnInfo],
    include_ignored: Collection[str],
    exclude: Collection[str],
) -> dict[str, Any]:
    """How the file was read: the sheet, the row's position and label and each column's role. Never a
    cell's text (the label is the one value taken from a cell, because it names the row)."""
    return {
        "sheet": sheet,
        "row_index": row_index,
        "row_label": label,
        "columns": [
            {
                "header": info.header,
                "slug": info.slug,
                "role": info.role,
                "context_key": info.context_key,
                "imported": info.header not in exclude
                and (info.role != "ignored" or info.header in include_ignored),
            }
            for info in columns
        ],
    }
