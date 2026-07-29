"""Validate a long-note workflow against a local file that remains outside Git."""
from __future__ import annotations

import argparse
from pathlib import Path

from creator_workspace.db.session import create_sqlite_engine, make_session_factory, migrate_database
from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.source_document_service import SourceDocumentService
from creator_workspace.services.note_segmentation_service import NoteSegmentationService


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("note", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path("data/manual-validation/long-note-workflow"))
    args = parser.parse_args()
    original = args.note.read_text(encoding="utf-8")
    database = args.data_dir / "database" / "creator_workspace.db"
    migrate_database(database)
    engine = create_sqlite_engine(database)
    factory = make_session_factory(engine)
    documents = SourceDocumentService(factory)
    fragments = FragmentService(factory)
    document, _created = documents.create(
        title=args.note.stem,
        source_type="text_file",
        source_device="manual validation",
        source_reference=str(args.note.resolve()),
        raw_content=original,
    )
    candidates = NoteSegmentationService().rule_split(original)
    if len(candidates) < 3:
        raise RuntimeError("Representative note was under-segmented")
    for candidate in candidates:
        if candidate.raw_text != original[candidate.start_offset:candidate.end_offset]:
            raise RuntimeError("A fragment no longer maps to the original note")
    created = []
    for method in ("rule", "ai", "rule"):
        created = fragments.replace_candidates(document.id, candidates, method=method)
        current = fragments.list_fragments(document.id)
        expected = list(range(1, len(current) + 1))
        if len(current) != len(candidates) or [item.sequence_number for item in current] != expected:
            raise RuntimeError("Repeated segmentation did not restart contiguous numbering at 1")
    first = created[0]
    fragments.update(
        first.id,
        edited_text=first.raw_text + "\n人工审核补充",
        suggested_title=first.suggested_title or "审核标题",
        summary="关于通话行为的观察与场景设想。",
        fragment_type="observation",
    )
    if fragments.get(first.id).raw_text != first.raw_text:
        raise RuntimeError("Editing overwrote the raw fragment")
    fragments.restore_original(first.id)
    for fragment in fragments.list_fragments(document.id):
        fragments.set_review_status(fragment.id, "accepted")
        if not fragment.summary:
            fragments.save_summary(fragment.id, "人工验收用的保守摘要。")
    active = fragments.list_fragments(document.id)
    inbox_item, _ = fragments.convert_to_inbox(active[0].id)
    idea, _ = fragments.convert_to_idea(active[1].id)
    converted_fragment_ids = (inbox_item.source_fragment_id, idea.source_fragment_id)
    regenerated = fragments.replace_candidates(document.id, candidates, method="rule")
    if [item.sequence_number for item in regenerated] != list(range(1, len(regenerated) + 1)):
        raise RuntimeError("Regenerated fragments are not numbered contiguously")
    if set(converted_fragment_ids) & {item.id for item in fragments.list_fragments(document.id)}:
        raise RuntimeError("Converted fragments leaked into the current review batch")
    engine.dispose()

    reopened = create_sqlite_engine(database)
    reopened_factory = make_session_factory(reopened)
    persisted_document = SourceDocumentService(reopened_factory).get(document.id)
    persisted_fragments = FragmentService(reopened_factory)
    if not persisted_document or persisted_document.raw_content != original:
        raise RuntimeError("Original note did not survive restart")
    if persisted_fragments.get(inbox_item.source_fragment_id).source_document_id != document.id:
        raise RuntimeError("Inbox source relationship failed")
    if persisted_fragments.get(idea.source_fragment_id).source_document_id != document.id:
        raise RuntimeError("Idea source relationship failed")
    reopened.dispose()
    print(
        "LONG NOTE WORKFLOW OK",
        f"characters={len(original)}",
        f"fragments={len(created)}",
        f"inbox={inbox_item.id}",
        f"idea={idea.id}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
