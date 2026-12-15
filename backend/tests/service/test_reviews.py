"""``ReviewService``, the board's review statuses and the writer's reviewer feedback on a migrated database
(S36, ADR-0010, invariant 4), on a copy of ``catalog_min`` whose approver roles are ``pmm`` (gate one) and
``product_enablement`` (gate two), so the dev users can hold them. ``brief`` and ``classify`` are gate one
(``classify`` also lets ``product`` decide), ``deep_dive`` is gate two. ``tier_big`` plans all three.

The rules under test: only a holder of the asset's approver role decides (an administrator alone does not);
a decision needs the newest draft and no job in flight; an approval belongs to one version; the comment of a
"request changes" reaches the next draft's prompt after the cached blocks; and the decision, its audit event
and the review row commit together."""

import dataclasses
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.review import AssetReview
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.review import STATE_DECISIONS, Decision, ReviewState
from gtm_studio.domain.solution import Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.reviews import Decided, ReviewService, feedback_for_next_draft
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

ADMIN_ID = "00000000-0000-4000-8000-000000000001"
VIEWER_ID = "00000000-0000-4000-8000-000000000002"
PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"
CS_ID = "00000000-0000-4000-8000-000000000005"
PEYTON_ID = "00000000-0000-4000-8000-000000000009"  # product_enablement: gate two


@pytest.fixture
def settings(settings: Settings, dev_role_catalog_dir: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": dev_role_catalog_dir})


def _actor(uow_factory: UnitOfWorkFactory, user_id: str) -> Actor:
    actor = IdentityService(uow_factory).get_actor(user_id)
    assert actor is not None
    return actor


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PMM_ID)


@pytest.fixture
def product(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PRODUCT_ID)


@pytest.fixture
def peyton(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, PEYTON_ID)


@pytest.fixture
def admin(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, ADMIN_ID)


@pytest.fixture
def viewer(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, VIEWER_ID)


@pytest.fixture
def cs(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    return _actor(uow_factory, CS_ID)


@dataclass
class World:
    uow_factory: UnitOfWorkFactory
    settings: Settings
    catalog: CatalogService
    jobs: JobService
    solutions: SolutionService
    context: ContextService
    reviews: ReviewService
    llm: MockLLM

    def solution(self, actor: Actor, name: str = "Recording pause") -> Solution:
        """A solution at ``tier_big`` with one note, made by ``actor`` (who must be able to set a tier)."""
        solution = self.solutions.create(actor, name)
        self.context.add_note(actor, solution.id, f"{name} lets agents pause a recording.", "What changes")
        return self.solutions.set_tier(actor, solution.id, "tier_big")

    def draft(self, actor: Actor, solution: Solution, asset_key: str, *, again: bool = False) -> str:
        """Queue the asset's draft and run the worker once. Returns the new version's ID."""
        self.jobs.enqueue_generation(actor, solution.id, [asset_key], regenerate=again)
        run_worker(self.settings, llm_client=self.llm, once=True)
        with self.uow_factory() as uow:
            newest = uow.assets.latest_versions([solution.id])[(solution.id, asset_key)]
        return newest.version_id

    def decide(
        self, actor: Actor, version_id: str, decision: Decision, comment: str | None = None
    ) -> Decided:
        return self.reviews.decide(actor, version_id, decision, comment)

    def state(self, version_id: str) -> ReviewState:
        with self.uow_factory() as uow:
            record = uow.reviews.latest_by_version([version_id]).get(version_id)
        return record.state if record else ReviewState.READY_FOR_REVIEW


@pytest.fixture
def world(uow_factory: UnitOfWorkFactory, settings: Settings) -> World:
    catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
    catalog.load_initial()
    assert catalog.state == "ok"
    context = ContextService(uow_factory, catalog=catalog)
    return World(
        uow_factory,
        settings,
        catalog,
        JobService(uow_factory, catalog, context),
        SolutionService(uow_factory, catalog),
        context,
        ReviewService(uow_factory, catalog),
        MockLLM(),
    )


# ------------------------------------------------------------------------------ who may decide
def test_the_approver_role_approves_and_the_decision_is_stored_and_audited_together(
    world: World, pmm: Actor, db_session: Session
) -> None:
    solution = world.solution(pmm)
    version_id = world.draft(pmm, solution, "brief")

    done = world.decide(pmm, version_id, Decision.APPROVE)

    assert done.state is ReviewState.APPROVED
    assert (done.decided_by_user_id, done.decided_by_name) == (pmm.id, pmm.display_name)
    rows = list(db_session.scalars(select(AssetReview)))
    events = list(
        db_session.scalars(select(AuditEvent).where(AuditEvent.action == AuditAction.ASSET_APPROVED))
    )
    assert [(r.asset_version_id, r.decision, r.seq, r.reviewer_user_id) for r in rows] == [
        (version_id, "approve", 1, pmm.id)
    ]
    (event,) = events
    assert (event.entity_type, event.entity_id, event.actor_user_id) == ("solution", solution.id, pmm.id)
    assert event.details["asset_type_key"] == "brief"
    assert (event.details["from_state"], event.details["to_state"]) == ("ready_for_review", "approved")
    assert event.details["review_id"] == rows[0].id


def test_a_person_without_the_approver_role_is_refused_and_the_message_names_the_role(
    world: World, pmm: Actor, product: Actor
) -> None:
    """Pat (product) can set a tier but doesn't approve gate one: ``pmm`` does."""
    version_id = world.draft(pmm, world.solution(pmm), "brief")

    with pytest.raises(NotPermittedError) as refused:
        world.decide(product, version_id, Decision.APPROVE)

    assert "Product marketing" in refused.value.detail
    assert world.state(version_id) is ReviewState.READY_FOR_REVIEW


def test_an_admin_with_no_approver_role_cannot_approve(world: World, pmm: Actor, admin: Actor) -> None:
    """Invariant 4: administering is not approving."""
    version_id = world.draft(pmm, world.solution(pmm), "brief")

    with pytest.raises(NotPermittedError):
        world.decide(admin, version_id, Decision.APPROVE)
    with pytest.raises(NotPermittedError):
        world.decide(admin, version_id, Decision.REQUEST_CHANGES, "Rewrite it.")

    assert world.state(version_id) is ReviewState.READY_FOR_REVIEW


def test_an_admin_who_also_holds_the_approver_role_can_approve(
    world: World, pmm: Actor, admin: Actor
) -> None:
    version_id = world.draft(pmm, world.solution(pmm), "brief")
    both = dataclasses.replace(admin, roles=admin.roles | {"pmm"})

    assert world.decide(both, version_id, Decision.APPROVE).state is ReviewState.APPROVED


def test_a_viewer_cannot_review_even_a_gate_their_role_is_listed_on(
    world: World, pmm: Actor, viewer: Actor
) -> None:
    version_id = world.draft(pmm, world.solution(pmm), "brief")

    with pytest.raises(NotPermittedError):
        world.decide(viewer, version_id, Decision.APPROVE)


def test_the_approver_of_a_gate_decides_only_on_that_gates_assets(
    world: World, pmm: Actor, peyton: Actor
) -> None:
    solution = world.solution(pmm)
    brief = world.draft(pmm, solution, "brief")  # gate one: pmm
    deep_dive = world.draft(pmm, solution, "deep_dive")  # gate two: product_enablement

    with pytest.raises(NotPermittedError):
        world.decide(peyton, brief, Decision.APPROVE)
    with pytest.raises(NotPermittedError):
        world.decide(pmm, deep_dive, Decision.APPROVE)
    assert world.decide(peyton, deep_dive, Decision.APPROVE).state is ReviewState.APPROVED


def test_being_on_the_launch_team_is_not_required(world: World, pmm: Actor) -> None:
    """ADR-0011: launches are open. A solution in no launch is reviewed by the role alone."""
    version_id = world.draft(pmm, world.solution(pmm), "brief")

    assert world.decide(pmm, version_id, Decision.APPROVE).state is ReviewState.APPROVED


def test_an_unknown_version_is_not_found(world: World, pmm: Actor) -> None:
    with pytest.raises(NotFoundError):
        world.decide(pmm, "no-such-version", Decision.APPROVE)


# ---------------------------------------------------------------------- comments and transitions
def test_request_changes_and_reopen_need_a_comment_and_leave_nothing_behind_without_one(
    world: World, pmm: Actor, db_session: Session
) -> None:
    version_id = world.draft(pmm, world.solution(pmm), "brief")

    for blank in (None, "", "   "):
        with pytest.raises(InvalidInputError):
            world.decide(pmm, version_id, Decision.REQUEST_CHANGES, blank)
    world.decide(pmm, version_id, Decision.APPROVE)
    with pytest.raises(InvalidInputError):
        world.decide(pmm, version_id, Decision.REOPEN, " ")

    assert len(list(db_session.scalars(select(AssetReview)))) == 1
    assert world.state(version_id) is ReviewState.APPROVED


def test_the_whole_transition_table_through_the_service(world: World, pmm: Actor) -> None:
    version_id = world.draft(pmm, world.solution(pmm), "brief")

    with pytest.raises(ConflictError):  # nothing to reopen yet
        world.decide(pmm, version_id, Decision.REOPEN, "Why not.")
    assert world.decide(pmm, version_id, Decision.APPROVE).state is ReviewState.APPROVED
    with pytest.raises(ConflictError):  # approved twice
        world.decide(pmm, version_id, Decision.APPROVE)
    with pytest.raises(ConflictError):  # an approval is reopened, not sent back
        world.decide(pmm, version_id, Decision.REQUEST_CHANGES, "Change it.")
    assert (
        world.decide(pmm, version_id, Decision.REOPEN, "A fact moved.").state is ReviewState.READY_FOR_REVIEW
    )
    assert (
        world.decide(pmm, version_id, Decision.REQUEST_CHANGES, "Shorter, please.").state
        is ReviewState.CHANGES_REQUESTED
    )
    for decision in STATE_DECISIONS:  # a version that was sent back waits for its redraft
        with pytest.raises(ConflictError):
            world.decide(pmm, version_id, decision, "Anything.")


def test_a_conflict_writes_no_row_and_no_event(world: World, pmm: Actor, db_session: Session) -> None:
    version_id = world.draft(pmm, world.solution(pmm), "brief")
    world.decide(pmm, version_id, Decision.APPROVE)
    with pytest.raises(ConflictError):
        world.decide(pmm, version_id, Decision.APPROVE)

    assert len(list(db_session.scalars(select(AssetReview)))) == 1
    approved = db_session.scalars(select(AuditEvent).where(AuditEvent.action == AuditAction.ASSET_APPROVED))
    assert len(list(approved)) == 1


def test_the_comment_is_kept_in_the_review_row_and_never_in_the_audit_trail(
    world: World, pmm: Actor, db_session: Session
) -> None:
    version_id = world.draft(pmm, world.solution(pmm), "brief")
    comment = "The pricing slide leaks the Acme discount."

    world.decide(pmm, version_id, Decision.REQUEST_CHANGES, f"  {comment}  ")

    (row,) = list(db_session.scalars(select(AssetReview)))
    events = [e for e in db_session.scalars(select(AuditEvent)) if e.action.startswith("asset.")]
    assert row.comment == comment
    assert comment not in repr([(e.details, e.before_hash, e.after_hash) for e in events])
    assert {e.action for e in events} >= {AuditAction.ASSET_CHANGES_REQUESTED}


# ------------------------------------------------------------- the newest draft, and no job in flight
def test_only_the_newest_version_can_be_decided_on(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    first = world.draft(pmm, solution, "brief")
    second = world.draft(pmm, solution, "brief", again=True)

    with pytest.raises(ConflictError) as stale:
        world.decide(pmm, first, Decision.APPROVE)
    assert "latest" in stale.value.detail
    assert world.decide(pmm, second, Decision.APPROVE).state is ReviewState.APPROVED


def test_nothing_is_decided_while_a_job_for_the_asset_is_queued_or_running(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    version_id = world.draft(pmm, solution, "brief")
    world.jobs.enqueue_generation(pmm, solution.id, ["brief"], regenerate=True)  # queued, not run

    with pytest.raises(ConflictError) as busy:
        world.decide(pmm, version_id, Decision.APPROVE)
    assert "being made" in busy.value.detail

    run_worker(world.settings, llm_client=world.llm, once=True)  # the redraft lands as version 2
    with pytest.raises(ConflictError):  # and the old version is no longer the newest
        world.decide(pmm, version_id, Decision.APPROVE)


def test_a_job_for_another_asset_does_not_block_a_decision(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    version_id = world.draft(pmm, solution, "brief")
    world.jobs.enqueue_generation(pmm, solution.id, ["deep_dive"])  # queued

    assert world.decide(pmm, version_id, Decision.APPROVE).state is ReviewState.APPROVED


def test_an_approval_belongs_to_one_version_and_a_new_draft_starts_ready_for_review(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)
    first = world.draft(pmm, solution, "brief")
    world.decide(pmm, first, Decision.APPROVE)

    second = world.draft(pmm, solution, "brief", again=True)

    assert world.state(first) is ReviewState.APPROVED  # the old approval stays what it was
    assert world.state(second) is ReviewState.READY_FOR_REVIEW
    assert world.decide(pmm, second, Decision.APPROVE).state is ReviewState.APPROVED


def test_a_failed_review_decision_rolls_back_with_its_audit_event(
    world: World, pmm: Actor, db_session: Session, audit_fails: UnitOfWorkFactory
) -> None:
    """The row and the event are one transaction: when the event can't be written the row isn't either."""
    version_id = world.draft(pmm, world.solution(pmm), "brief")
    failing = ReviewService(audit_fails, world.catalog)

    with pytest.raises(RuntimeError, match="audit failed"):
        failing.decide(pmm, version_id, Decision.APPROVE)

    assert list(db_session.scalars(select(AssetReview))) == []


def test_two_reviewers_deciding_at_once_meet_on_the_unique_key(
    world: World, pmm: Actor, uow_factory: UnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second writer reads the same "last decision" as the first (none) and so asks for the same ``seq``:
    the unique key turns that into a retryable conflict, never two answers for one version."""
    version_id = world.draft(pmm, world.solution(pmm), "brief")
    world.decide(pmm, version_id, Decision.APPROVE)
    original = Session.scalar

    def stale_max(self: Session, statement: object, *args: object, **kwargs: object) -> object:
        if "max(asset_reviews.seq)" in str(statement):
            return None  # a writer that read before the first one committed
        return original(self, statement, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Session, "scalar", stale_max)
    with (
        pytest.raises(ConflictError),
        uow_factory() as uow,
    ):  # the error leaves the unit of work: it rolls back
        uow.reviews.add(version_id, Decision.REOPEN, "Too late.", pmm.id, at=utcnow())


class _SqliteError(Exception):
    """Stands in for the driver's error: ``sqlite_errorcode`` is what the repository reads."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.sqlite_errorcode = code


def test_a_busy_database_is_a_conflict_too_and_any_other_database_error_is_not(
    world: World, pmm: Actor, uow_factory: UnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two writers that really run at once make SQLite answer "busy" or "locked" (codes 5 and 6), not a unique
    clash: that is the same retryable 409. A different error (here code 1, a plain SQL error) still passes
    through as the bug it is."""
    version_id = world.draft(pmm, world.solution(pmm), "brief")

    original = Session.flush

    def fail_with(code: int) -> None:
        def flush(self: Session, *args: object, **kwargs: object) -> None:
            if any(
                isinstance(row, AssetReview) for row in self.new
            ):  # the decision's insert, not an autoflush
                raise OperationalError(
                    "INSERT INTO asset_reviews", {}, _SqliteError("database is locked", code)
                )
            original(self, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(Session, "flush", flush)

    for code in (5, 6):
        fail_with(code)
        with pytest.raises(ConflictError, match="busy"), uow_factory() as uow:
            uow.reviews.add(version_id, Decision.APPROVE, "", pmm.id, at=utcnow())
    fail_with(1)
    with pytest.raises(OperationalError), uow_factory() as uow:
        uow.reviews.add(version_id, Decision.APPROVE, "", pmm.id, at=utcnow())


def test_review_rows_cannot_be_updated_or_deleted(world: World, pmm: Actor, migrated_engine: Engine) -> None:
    world.decide(pmm, world.draft(pmm, world.solution(pmm), "brief"), Decision.APPROVE)

    for statement in ("UPDATE asset_reviews SET comment = 'x'", "DELETE FROM asset_reviews"):
        with migrated_engine.begin() as connection, pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text(statement))


# ------------------------------------------------------------------------------------- history
def test_history_lists_every_decision_with_the_person_and_their_roles(
    world: World, pmm: Actor, peyton: Actor
) -> None:
    solution = world.solution(pmm)
    first = world.draft(pmm, solution, "brief")
    world.decide(pmm, first, Decision.REQUEST_CHANGES, "Add a landmine.")
    second = world.draft(pmm, solution, "brief", again=True)
    world.decide(pmm, second, Decision.APPROVE)
    world.decide(pmm, second, Decision.REOPEN, "A fact moved.")
    world.draft(peyton, solution, "deep_dive")  # another asset: not in this history

    entries = world.reviews.history(solution.id, "brief")

    assert [(e.record.version, e.record.decision, e.record.comment) for e in entries] == [
        (1, Decision.REQUEST_CHANGES, "Add a landmine."),
        (2, Decision.APPROVE, ""),
        (2, Decision.REOPEN, "A fact moved."),
    ]
    assert {e.reviewer.display_name for e in entries} == {pmm.display_name}
    assert entries[0].reviewer.role_labels == ("Product marketing",)
    assert [e.record.seq for e in entries] == [1, 1, 2]  # seq counts per version


def test_the_history_of_an_unreviewed_asset_is_empty_and_an_unknown_solution_is_not_found(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)

    assert world.reviews.history(solution.id, "brief") == []
    with pytest.raises(NotFoundError):
        world.reviews.history("no-such-solution", "brief")


# ------------------------------------------------------------- the writer reads a reviewer's feedback
def test_a_redraft_after_request_changes_carries_the_comment_after_the_cached_blocks(
    world: World, pmm: Actor
) -> None:
    solution = world.solution(pmm)
    first = world.draft(pmm, solution, "brief")
    plain_call = world.llm.calls[-1]
    assert "<reviewer_feedback>" not in plain_call.user
    world.decide(pmm, first, Decision.REQUEST_CHANGES, "Add a consent-auditing landmine.")

    world.draft(pmm, solution, "brief", again=True)
    call = world.llm.calls[-1]

    assert "Add a consent-auditing landmine." in call.user
    assert "A reviewer (Product marketing)" in call.user
    assert pmm.display_name not in call.user  # the role, not the person
    # The cache-stable prefix is byte-identical: the comment is only in the asset layer.
    assert call.system_blocks == plain_call.system_blocks


def test_the_feedback_applies_to_one_redraft_only(world: World, pmm: Actor) -> None:
    solution = world.solution(pmm)
    first = world.draft(pmm, solution, "brief")
    world.decide(pmm, first, Decision.REQUEST_CHANGES, "Tighten the opening.")
    world.draft(pmm, solution, "brief", again=True)  # reads the comment
    world.draft(pmm, solution, "brief", again=True)  # version 2 was not sent back: nothing to read

    assert "Tighten the opening." not in world.llm.calls[-1].user


@pytest.mark.parametrize("decision", [Decision.APPROVE, None])
def test_an_approved_or_undecided_draft_adds_no_feedback_to_a_redraft(
    world: World, pmm: Actor, decision: Decision | None
) -> None:
    solution = world.solution(pmm)
    first = world.draft(pmm, solution, "brief")
    if decision is not None:
        world.decide(pmm, first, decision)

    world.draft(pmm, solution, "brief", again=True)

    assert "<reviewer_feedback>" not in world.llm.calls[-1].user


def test_feedback_names_a_generic_role_when_the_reviewer_no_longer_holds_one(
    world: World, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    solution = world.solution(pmm)
    first = world.draft(pmm, solution, "brief")
    world.decide(pmm, first, Decision.REQUEST_CHANGES, "Needs a proof point.")
    with uow_factory() as uow:
        uow.identity.set_roles(PMM_ID, ["cs"], source="dev_seed")

    with uow_factory() as uow:
        feedback = feedback_for_next_draft(uow, world.catalog.current, solution.id, "brief")

    assert feedback is not None
    assert (feedback.role_label, feedback.comment, feedback.version) == (
        "Reviewer",
        "Needs a proof point.",
        1,
    )


def test_an_asset_with_no_draft_has_no_feedback(
    world: World, pmm: Actor, uow_factory: UnitOfWorkFactory
) -> None:
    solution = world.solution(pmm)

    with uow_factory() as uow:
        assert feedback_for_next_draft(uow, world.catalog.current, solution.id, "brief") is None
