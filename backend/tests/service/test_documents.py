"""``ContextService.add_document`` on a migrated database, with the real blob store and extractor (both are
local and fast). The unit tests cover what each adapter refuses; these cover what the service does with it:
the facts, the same-bytes rule, removal, the audit event and the rollback."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from gtm_studio.adapters.docs import LocalDocumentExtractor
from gtm_studio.adapters.storage import LocalBlobStore
from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.documents import DocumentLimits
from gtm_studio.domain.errors import InvalidInputError, NotFoundError, PayloadTooLargeError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import Solution
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory

PMM_ID = "00000000-0000-4000-8000-000000000003"

PRD = b"""# Launch brief

Preface line.

## Pricing
Free for the first year.

## Timing
Launch in May.

## Pricing
Paid plans follow.
"""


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
def blobs(tmp_path: Path) -> LocalBlobStore:
    return LocalBlobStore(tmp_path / "blobs")


def _service(
    uow_factory: UnitOfWorkFactory, blobs: LocalBlobStore, limits: DocumentLimits | None = None
) -> ContextService:
    return ContextService(
        uow_factory, blobs=blobs, extractor=LocalDocumentExtractor(limits), limits=limits or DocumentLimits()
    )


@pytest.fixture
def context(uow_factory: UnitOfWorkFactory, blobs: LocalBlobStore) -> ContextService:
    return _service(uow_factory, blobs)


def _events(uow_factory: UnitOfWorkFactory, solution: Solution) -> list[AuditEventView]:
    filters = AuditFilters(entity_type="solution", entity_id=solution.id)
    return list(reversed(ActivityService(uow_factory).list_events(filters, limit=100).items))


def _stored(blobs: LocalBlobStore) -> list[Path]:
    root: Path = blobs._root  # the folder the store was built on
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


# ------------------------------------------------------------------ the facts
def test_every_chunk_becomes_a_fact_with_a_doc_keypath(
    context: ContextService, pmm: Actor, solution: Solution
) -> None:
    added = context.add_document(pmm, solution.id, "brief.md", PRD)

    assert (added.created, added.chunk_count) == (True, 4)
    assert (added.source.kind, added.source.label, added.source.seq) == ("document", "brief.md", 1)
    facts = context.current_facts(solution.id)
    # Ordered by keypath within the source.
    assert [(f.id, f.label) for f in facts] == [
        ("F:doc.1.launch_brief", "Launch brief"),
        ("F:doc.1.pricing", "Pricing"),
        ("F:doc.1.pricing_2", "Pricing"),
        ("F:doc.1.timing", "Timing"),
    ]
    by_id = {f.id: f for f in facts}
    assert by_id["F:doc.1.launch_brief"].value == "Preface line."
    assert by_id["F:doc.1.pricing_2"].value == "Paid plans follow."
    assert {f.source.id for f in facts} == {added.source.id}
    assert all(f.confirmed and f.version == 1 for f in facts)


def test_the_source_keeps_the_hash_size_chunk_count_and_stored_file(
    uow_factory: UnitOfWorkFactory,
    context: ContextService,
    blobs: LocalBlobStore,
    pmm: Actor,
    solution: Solution,
) -> None:
    added = context.add_document(pmm, solution.id, "brief.md", PRD)
    with uow_factory() as uow:
        source = uow.context.get_source(solution.id, added.source.id)
    assert source is not None
    assert source.meta is not None
    assert (source.meta["size"], source.meta["chunks"], source.meta["title"]) == (len(PRD), 4, "Launch brief")
    assert source.blob_key is not None and source.blob_key.endswith(f"{source.meta['sha256']}.md")
    assert blobs.get(source.blob_key) == PRD
    assert source.created_by_user_id == pmm.id


def test_documents_and_notes_share_one_numbering(
    context: ContextService, pmm: Actor, solution: Solution
) -> None:
    context.add_note(pmm, solution.id, "a note")
    added = context.add_document(pmm, solution.id, "brief.md", PRD)
    assert added.source.seq == 2
    assert {f.keypath.split(".")[0] for f in context.current_facts(solution.id)} == {"note", "doc"}


def test_a_document_is_part_of_the_snapshot(context: ContextService, pmm: Actor, solution: Solution) -> None:
    context.add_document(pmm, solution.id, "brief.md", PRD)
    snapshot = context.build_snapshot(pmm, solution.id)
    assert {f.keypath for f in snapshot.facts} == {f.keypath for f in context.current_facts(solution.id)}
    assert len(snapshot.facts) == 4


def test_a_docx_and_a_pdf_are_read_the_same_way(
    context: ContextService,
    pmm: Actor,
    solution: Solution,
    make_docx: Callable[..., bytes],
    make_pdf: Callable[..., bytes],
) -> None:
    context.add_document(
        pmm, solution.id, "plan.docx", make_docx([("Heading 1", "Scope"), ("Normal", "In scope.")])
    )
    context.add_document(pmm, solution.id, "deck.pdf", make_pdf(["Slide text."]))
    assert [(f.id, f.value) for f in context.current_facts(solution.id)] == [
        ("F:doc.1.scope", "In scope."),
        ("F:doc.2.page_1", "Slide text."),
    ]


# ------------------------------------------------------------------ the same bytes twice
def test_the_same_bytes_again_return_the_existing_source_and_add_nothing(
    uow_factory: UnitOfWorkFactory,
    context: ContextService,
    blobs: LocalBlobStore,
    pmm: Actor,
    solution: Solution,
) -> None:
    first = context.add_document(pmm, solution.id, "brief.md", PRD)
    before = context.current_facts(solution.id)

    again = context.add_document(pmm, solution.id, "renamed copy.md", PRD)

    assert (again.created, again.source, again.chunk_count) == (False, first.source, 4)
    assert context.current_facts(solution.id) == before
    assert len(_stored(blobs)) == 1
    # The solution was made through the repository, so the first upload's event is the only one.
    assert [e.action for e in _events(uow_factory, solution)] == ["context.document_added"]


def test_the_same_bytes_in_another_solution_are_a_new_source(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    with uow_factory() as uow:
        other = uow.solutions.create("Beta", None, pmm.id, at=utcnow())
    first = context.add_document(pmm, solution.id, "brief.md", PRD)
    second = context.add_document(pmm, other.id, "brief.md", PRD)
    assert (second.created, second.source.seq) == (True, 1)
    assert second.source.id != first.source.id
    assert len(context.current_facts(other.id)) == 4


def test_removing_the_source_hides_its_facts_and_uploading_again_brings_them_back(
    context: ContextService, pmm: Actor, solution: Solution
) -> None:
    first = context.add_document(pmm, solution.id, "brief.md", PRD)
    context.remove_source(pmm, solution.id, first.source.id)
    assert context.current_facts(solution.id) == []

    again = context.add_document(pmm, solution.id, "brief.md", PRD)

    assert (again.created, again.source.seq) == (True, 2)  # the old number is never reused
    assert {f.id for f in context.current_facts(solution.id)} == {
        "F:doc.2.launch_brief",
        "F:doc.2.pricing",
        "F:doc.2.timing",
        "F:doc.2.pricing_2",
    }


def test_two_different_files_are_two_sources(context: ContextService, pmm: Actor, solution: Solution) -> None:
    a = context.add_document(pmm, solution.id, "a.md", b"## Same\none")
    b = context.add_document(pmm, solution.id, "b.md", b"## Same\ntwo")
    assert (a.source.seq, b.source.seq) == (1, 2)
    assert [f.id for f in context.current_facts(solution.id)] == ["F:doc.1.same", "F:doc.2.same"]


# ------------------------------------------------------------------ audit
def test_the_audit_event_holds_ids_and_numbers_and_no_text(
    uow_factory: UnitOfWorkFactory, context: ContextService, pmm: Actor, solution: Solution
) -> None:
    secret = b"## CONFIDENTIAL-HEADING-9\nCONFIDENTIAL-BODY-9 appears only in the file."
    added = context.add_document(pmm, solution.id, "CONFIDENTIAL-NAME-9.md", secret)

    (event,) = [e for e in _events(uow_factory, solution) if e.action == "context.document_added"]
    assert (event.entity_type, event.entity_id, event.actor_user_id) == ("solution", solution.id, pmm.id)
    assert set(event.details) == {"source_id", "seq", "sha256", "size", "chunks"}
    assert event.details["source_id"] == added.source.id
    assert (event.details["seq"], event.details["size"], event.details["chunks"]) == (1, len(secret), 1)
    assert "CONFIDENTIAL" not in json.dumps(event.details)


def test_a_failed_audit_event_rolls_back_the_source_and_the_facts(
    uow_factory: UnitOfWorkFactory,
    audit_fails: UnitOfWorkFactory,
    blobs: LocalBlobStore,
    pmm: Actor,
    solution: Solution,
) -> None:
    failing = _service(audit_fails, blobs)
    with pytest.raises(RuntimeError, match="audit failed"):
        failing.add_document(pmm, solution.id, "brief.md", PRD)

    healthy = _service(uow_factory, blobs)
    assert healthy.current_facts(solution.id) == []
    # The file is stored first (named by its content), so it stays; the next upload reuses it and gets seq 1.
    assert len(_stored(blobs)) == 1
    again = healthy.add_document(pmm, solution.id, "brief.md", PRD)
    assert (again.created, again.source.seq, len(_stored(blobs))) == (True, 1, 1)


# ------------------------------------------------------------------ refusals leave nothing behind
@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("empty.md", b""),
        ("blank.md", b"  \n\n"),
        ("only-a-heading.md", b"# Title\n"),
        ("program.md", b"MZ\x90\x00\x03\x00"),
        ("slides.pptx", b"PK\x03\x04"),
        ("broken.pdf", b"%PDF-1.4 broken"),
    ],
)
def test_a_refused_file_stores_nothing_and_audits_nothing(
    uow_factory: UnitOfWorkFactory,
    context: ContextService,
    blobs: LocalBlobStore,
    pmm: Actor,
    solution: Solution,
    name: str,
    data: bytes,
) -> None:
    with pytest.raises(InvalidInputError):
        context.add_document(pmm, solution.id, name, data)
    assert context.current_facts(solution.id) == []
    assert _stored(blobs) == []
    assert [e.action for e in _events(uow_factory, solution)] == []


def test_a_file_over_the_limit_is_refused_before_anything_is_read(
    uow_factory: UnitOfWorkFactory, blobs: LocalBlobStore, pmm: Actor, solution: Solution
) -> None:
    small = _service(uow_factory, blobs, DocumentLimits(max_upload_bytes=100))
    with pytest.raises(PayloadTooLargeError, match="larger than 100 bytes"):
        small.add_document(pmm, solution.id, "big.md", b"x" * 101)
    with pytest.raises(PayloadTooLargeError, match="larger than 10 MB"):  # the default limit, in words
        _service(uow_factory, blobs).add_document(pmm, solution.id, "huge.md", b"x" * (10 * 1024 * 1024 + 1))
    assert small.add_document(pmm, solution.id, "ok.md", b"x" * 100).created
    assert len(_stored(blobs)) == 1


def test_an_unknown_solution_is_not_found_and_nothing_is_stored(
    context: ContextService, blobs: LocalBlobStore, pmm: Actor
) -> None:
    with pytest.raises(NotFoundError, match="no such solution"):
        context.add_document(pmm, "99999999-9999-4999-8999-999999999999", "brief.md", PRD)
    assert _stored(blobs) == []


def test_the_file_name_is_only_a_label(
    context: ContextService, blobs: LocalBlobStore, pmm: Actor, solution: Solution
) -> None:
    added = context.add_document(
        pmm, solution.id, "C:\\Users\\me\\..\\..\\evil/../notes.md\x07", b"## A\ntext"
    )
    assert added.source.label == "notes.md"
    (stored,) = _stored(blobs)
    assert "notes" not in stored.name and "evil" not in str(stored)


def test_a_very_long_file_name_keeps_its_extension(
    context: ContextService, blobs: LocalBlobStore, pmm: Actor, solution: Solution
) -> None:
    added = context.add_document(pmm, solution.id, f"{'q' * 400}.md", b"## A\ntext")
    assert len(added.source.label) == 200
    assert added.source.label.endswith("q.md")
    (stored,) = _stored(blobs)
    assert stored.suffix == ".md"


def test_a_service_built_without_the_document_ports_says_so(
    uow_factory: UnitOfWorkFactory, pmm: Actor, solution: Solution
) -> None:
    with pytest.raises(RuntimeError, match="BlobStore"):
        ContextService(uow_factory).add_document(pmm, solution.id, "a.md", b"text")
