"""``ContextService``: notes, sources, current facts and snapshots, on a migrated database. Fact versions that
a note can't produce (a second value for one keypath) are added through the repository, as S17 will."""

import json

import pytest

from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import InvalidInputError, NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import (
    LABEL_MAX_CHARS,
    NOTE_MAX_CHARS,
    ContextSource,
    Solution,
    snapshot_hash,
    value_hash,
)
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory

PMM_ID = "00000000-0000-4000-8000-000000000003"


# ------------------------------------------------------------------ helpers
@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


@pytest.fixture
def solution(uow_factory: UnitOfWorkFactory, pmm: Actor) -> Solution:
    with uow_factory() as uow:
        return uow.solutions.create("Alpha", None, pmm.id, at=utcnow())


@pytest.fixture
def context(uow_factory: UnitOfWorkFactory) -> ContextService:
    return ContextService(uow_factory)


def _source(uow_factory: UnitOfWorkFactory, pmm: Actor, solution: Solution) -> ContextSource:
    """A source the way S17 or S21 would add one, for tests that need a second value for a keypath."""
    with uow_factory() as uow:
        return uow.context.add_source(solution.id, "aha_file", "Export", pmm.id, at=utcnow())


def _put(
    uow_factory: UnitOfWorkFactory, solution: Solution, source: ContextSource, keypath: str, value: str
) -> tuple[int, bool]:
    with uow_factory() as uow:
        version, created = uow.context.add_fact_version(
            solution.id, keypath, source_id=source.id, label=keypath, value=value
        )
    return version.version, created


def _events(uow_factory: UnitOfWorkFactory, solution: Solution) -> list[AuditEventView]:
    """The solution's audit events, oldest first."""
    filters = AuditFilters(entity_type="solution", entity_id=solution.id)
    return list(reversed(ActivityService(uow_factory).list_events(filters, limit=100).items))


def _snapshot_values(uow_factory: UnitOfWorkFactory, snapshot_id: str) -> dict[str, tuple[int, str]]:
    with uow_factory() as uow:
        return {f.keypath: (f.version, f.value) for f in uow.context.snapshot_facts(snapshot_id)}


# ------------------------------------------------------------------ notes
def test_two_notes_get_note_1_and_note_2(context: ContextService, pmm: Actor, solution: Solution) -> None:
    first = context.add_note(pmm, solution.id, "The launch is in May.", "Timing")
    second = context.add_note(pmm, solution.id, "Pricing is unchanged.", None)

    assert (first.keypath, first.id, second.keypath, second.id) == (
        "note.1",
        "F:note.1",
        "note.2",
        "F:note.2",
    )
    assert (first.label, second.label) == ("Timing", "Note")  # a title, else the default
    assert (first.source.seq, first.source.kind, first.source.label) == (1, "note", "Timing")
    assert (first.version, first.value, first.confirmed, first.context_key) == (
        1,
        "The launch is in May.",
        True,
        None,
    )
    assert [f.id for f in context.current_facts(solution.id)] == ["F:note.1", "F:note.2"]


def test_a_note_is_stored_stripped_and_its_hash_ignores_spacing(
    context: ContextService, pmm: Actor, solution: Solution
) -> None:
    fact = context.add_note(pmm, solution.id, "  Two   words\n", "  Heading  ")
    assert (fact.value, fact.label) == ("Two   words", "Heading")
    assert fact.value_hash == value_hash("Two words")


@pytest.mark.parametrize(
    ("text", "title"),
    [("", None), (" \n\t ", None), ("x" * (NOTE_MAX_CHARS + 1), None), ("ok", "t" * (LABEL_MAX_CHARS + 1))],
)
def test_an_empty_or_over_long_note_is_refused(
    context: ContextService, pmm: Actor, solution: Solution, text: str, title: str | None
) -> None:
    with pytest.raises(InvalidInputError):
        context.add_note(pmm, solution.id, text, title)
    assert context.current_facts(solution.id) == []


def test_a_note_at_the_limit_is_accepted(context: ContextService, pmm: Actor, solution: Solution) -> None:
    assert context.add_note(pmm, solution.id, "x" * NOTE_MAX_CHARS).keypath == "note.1"


def test_a_note_for_an_unknown_solution_is_not_found(context: ContextService, pmm: Actor) -> None:
    with pytest.raises(NotFoundError):
        context.add_note(pmm, "no-such-solution", "text")
    with pytest.raises(NotFoundError):
        context.current_facts("no-such-solution")


def test_facts_belong_to_their_own_solution(
    context: ContextService, uow_factory: UnitOfWorkFactory, pmm: Actor, solution: Solution
) -> None:
    with uow_factory() as uow:
        other = uow.solutions.create("Beta", None, pmm.id, at=utcnow())
    context.add_note(pmm, solution.id, "alpha only")
    assert context.current_facts(other.id) == []
    assert context.add_note(pmm, other.id, "beta only").keypath == "note.1"  # its own sequence


# ------------------------------------------------------------------ versions
def test_adding_an_unchanged_value_creates_no_new_version(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    source = _source(uow_factory, pmm, solution)
    assert _put(uow_factory, solution, source, "aha.status", "Ready for launch") == (1, True)
    assert _put(uow_factory, solution, source, "aha.status", "Ready for launch") == (1, False)
    assert _put(uow_factory, solution, source, "aha.status", "  Ready   for launch ") == (1, False)  # spacing
    assert [(f.version, f.value) for f in context.current_facts(solution.id)] == [(1, "Ready for launch")]


def test_a_changed_value_creates_version_2_and_the_old_snapshot_still_holds_version_1(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    source = _source(uow_factory, pmm, solution)
    _put(uow_factory, solution, source, "aha.status", "Draft")
    old = context.build_snapshot(pmm, solution.id)

    assert _put(uow_factory, solution, source, "aha.status", "Ready") == (2, True)
    assert [(f.version, f.value) for f in context.current_facts(solution.id)] == [(2, "Ready")]
    new = context.build_snapshot(pmm, solution.id)

    assert new.snapshot.id != old.snapshot.id
    assert new.snapshot.content_hash != old.snapshot.content_hash
    assert _snapshot_values(uow_factory, old.snapshot.id) == {"aha.status": (1, "Draft")}
    assert _snapshot_values(uow_factory, new.snapshot.id) == {"aha.status": (2, "Ready")}


def test_a_newer_version_from_a_live_source_wins_until_that_source_is_removed(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    first, second = _source(uow_factory, pmm, solution), _source(uow_factory, pmm, solution)
    _put(uow_factory, solution, first, "aha.status", "Draft")
    _put(uow_factory, solution, second, "aha.status", "Ready")
    [fact] = context.current_facts(solution.id)
    assert (fact.version, fact.value, fact.source.seq) == (2, "Ready", 2)

    context.remove_source(pmm, solution.id, second.id)
    [fact] = context.current_facts(solution.id)
    assert (fact.version, fact.value, fact.source.seq) == (1, "Draft", 1)  # the older live version again


def test_a_value_supplied_again_after_its_source_was_removed_is_visible_again(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    first, second = _source(uow_factory, pmm, solution), _source(uow_factory, pmm, solution)
    _put(uow_factory, solution, first, "aha.status", "Ready")
    context.remove_source(pmm, solution.id, first.id)
    assert context.current_facts(solution.id) == []

    assert _put(uow_factory, solution, second, "aha.status", "Ready") == (2, True)
    [fact] = context.current_facts(solution.id)
    assert (fact.version, fact.source.seq) == (2, 2)


def test_a_fact_cannot_take_a_source_of_another_solution(
    uow_factory: UnitOfWorkFactory, pmm: Actor, solution: Solution
) -> None:
    with uow_factory() as uow:
        other = uow.solutions.create("Beta", None, pmm.id, at=utcnow())
    foreign = _source(uow_factory, pmm, other)
    with pytest.raises(ValueError, match="does not belong"):
        _put(uow_factory, solution, foreign, "aha.status", "Ready")


# ------------------------------------------------------------------ snapshots
def test_building_a_snapshot_twice_returns_the_same_one_and_audits_once(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    context.add_note(pmm, solution.id, "one")
    context.add_note(pmm, solution.id, "two")

    first = context.build_snapshot(pmm, solution.id)
    second = context.build_snapshot(pmm, solution.id)

    assert second.snapshot == first.snapshot
    assert [f.id for f in first.facts] == [f.id for f in second.facts] == ["F:note.1", "F:note.2"]
    assert first.snapshot.content_hash == context.current_snapshot_hash(solution.id)
    assert first.snapshot.content_hash == snapshot_hash(first.facts)
    built = [e for e in _events(uow_factory, solution) if e.action == "context.snapshot_built"]
    assert len(built) == 1
    assert built[0].details == {
        "snapshot_id": first.snapshot.id,
        "content_hash": first.snapshot.content_hash,
        "fact_count": 2,
    }


def test_current_snapshot_hash_writes_nothing_and_follows_the_facts(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    empty = context.current_snapshot_hash(solution.id)
    context.add_note(pmm, solution.id, "one")
    changed = context.current_snapshot_hash(solution.id)
    assert changed != empty
    assert context.current_snapshot_hash(solution.id) == changed
    # Asking for the hash is a read: it built no snapshot and wrote no event.
    assert [e.action for e in _events(uow_factory, solution)] == ["context.note_added"]
    with uow_factory() as uow:
        assert uow.context.find_snapshot(solution.id, changed) is None


def test_a_system_job_can_build_a_snapshot(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    context.add_note(pmm, solution.id, "one")
    context.build_snapshot(None, solution.id)
    built = [e for e in _events(uow_factory, solution) if e.action == "context.snapshot_built"]
    assert [(e.actor_user_id, e.actor_display) for e in built] == [(None, "system")]


def test_removing_a_source_drops_its_facts_from_the_next_snapshot_but_not_the_earlier_one(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    keep = context.add_note(pmm, solution.id, "keep me")
    drop = context.add_note(pmm, solution.id, "drop me")
    before = context.build_snapshot(pmm, solution.id)

    context.remove_source(pmm, solution.id, drop.source.id)

    assert [f.id for f in context.current_facts(solution.id)] == [keep.id]
    after = context.build_snapshot(pmm, solution.id)
    assert after.snapshot.id != before.snapshot.id
    assert [f.id for f in after.facts] == [keep.id]
    assert _snapshot_values(uow_factory, before.snapshot.id).keys() == {"note.1", "note.2"}
    assert _snapshot_values(uow_factory, after.snapshot.id).keys() == {"note.1"}


def test_an_empty_solution_has_an_empty_snapshot(
    context: ContextService, pmm: Actor, solution: Solution
) -> None:
    snapshot = context.build_snapshot(pmm, solution.id)
    assert snapshot.facts == ()
    assert snapshot.snapshot.content_hash == snapshot_hash([])


# ------------------------------------------------------------------ sources
def test_a_removed_sources_sequence_number_is_never_reused(
    context: ContextService, pmm: Actor, solution: Solution
) -> None:
    first = context.add_note(pmm, solution.id, "one")
    second = context.add_note(pmm, solution.id, "two")
    context.remove_source(pmm, solution.id, second.source.id)  # the highest number goes
    context.remove_source(pmm, solution.id, first.source.id)

    third = context.add_note(pmm, solution.id, "three")
    assert (third.source.seq, third.keypath) == (3, "note.3")
    assert [f.keypath for f in context.current_facts(solution.id)] == ["note.3"]


def test_removing_a_source_is_audited_and_removing_it_again_changes_nothing(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    note = context.add_note(pmm, solution.id, "one")
    context.remove_source(pmm, solution.id, note.source.id)
    context.remove_source(pmm, solution.id, note.source.id)

    removed = [e for e in _events(uow_factory, solution) if e.action == "context.source_removed"]
    assert len(removed) == 1
    assert (removed[0].actor_user_id, removed[0].entity_id) == (pmm.id, solution.id)
    assert removed[0].details == {"source_id": note.source.id, "seq": 1, "kind": "note"}
    with uow_factory() as uow:
        source = uow.context.get_source(solution.id, note.source.id)
    assert source is not None
    assert (source.removed_by_user_id, source.is_removed) == (pmm.id, True)  # the row stays


def test_a_source_that_is_not_in_the_solution_is_not_found(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    with uow_factory() as uow:
        other = uow.solutions.create("Beta", None, pmm.id, at=utcnow())
    foreign = context.add_note(pmm, other.id, "beta")
    for solution_id, source_id in [
        (solution.id, "no-such-source"),
        (solution.id, foreign.source.id),  # another solution's source
        ("no-such-solution", foreign.source.id),
    ]:
        with pytest.raises(NotFoundError):
            context.remove_source(pmm, solution_id, source_id)
    assert [f.id for f in context.current_facts(other.id)] == ["F:note.1"]  # untouched


# ------------------------------------------------------------------ audit
def test_notes_are_audited_with_ids_and_hashes_never_their_text(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    note = context.add_note(pmm, solution.id, "CONFIDENTIAL pricing text", "CONFIDENTIAL title")
    [event] = [e for e in _events(uow_factory, solution) if e.action == "context.note_added"]

    assert (event.actor_user_id, event.entity_type, event.entity_id) == (pmm.id, "solution", solution.id)
    assert event.details == {
        "source_id": note.source.id,
        "seq": 1,
        "fact_id": "F:note.1",
        "value_hash": note.value_hash,
        "characters": len("CONFIDENTIAL pricing text"),
    }
    assert "CONFIDENTIAL" not in json.dumps(event.details)


@pytest.mark.parametrize("change", ["note", "remove", "snapshot"])
def test_a_failed_audit_event_rolls_the_change_back_with_it(
    uow_factory: UnitOfWorkFactory,
    audit_fails: UnitOfWorkFactory,
    context: ContextService,
    pmm: Actor,
    solution: Solution,
    change: str,
) -> None:
    kept = context.add_note(pmm, solution.id, "already there")
    failing = ContextService(audit_fails)
    with pytest.raises(RuntimeError, match="audit failed"):
        if change == "note":
            failing.add_note(pmm, solution.id, "never stored")
        elif change == "remove":
            failing.remove_source(pmm, solution.id, kept.source.id)
        else:
            failing.build_snapshot(pmm, solution.id)

    assert [f.id for f in context.current_facts(solution.id)] == ["F:note.1"]  # the source is still live
    assert (
        context.add_note(pmm, solution.id, "next").keypath == "note.2"
    )  # no source row (and no seq) was kept
    with uow_factory() as uow:
        assert uow.context.find_snapshot(solution.id, snapshot_hash([kept])) is None
