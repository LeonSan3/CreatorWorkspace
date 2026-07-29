from __future__ import annotations

import re
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.db.models import (
    Idea, InboxItem, NoteFragment, SegmentationBatch, SourceDocument, utcnow,
)
from creator_workspace.db.session import session_scope
from creator_workspace.services.note_segmentation_service import FragmentCandidate


class FragmentService:
    HIDDEN_STATUSES = {
        "merged", "discarded", "superseded", "converted",
        "converted_to_inbox", "converted_to_idea", "converted_to_both",
    }

    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    def replace_candidates(
        self, document_id: int, candidates: list[FragmentCandidate], *, method: str = "rule"
    ) -> list[NoteFragment]:
        with session_scope(self.session_factory) as session:
            document = session.get(SourceDocument, document_id)
            if document is None:
                raise LookupError(document_id)
            active_batches = list(
                session.scalars(
                    select(SegmentationBatch).where(
                        SegmentationBatch.source_document_id == document_id,
                        SegmentationBatch.is_active.is_(True),
                    )
                )
            )
            for batch in active_batches:
                batch.is_active = False
                batch.status = "superseded"
                batch.completed_at = utcnow()
                for fragment in batch.fragments:
                    if fragment.review_status not in {
                        "converted", "converted_to_inbox", "converted_to_idea", "converted_to_both"
                    }:
                        fragment.review_status = "superseded"
            batch = SegmentationBatch(
                source_document_id=document_id,
                method=method,
                status="completed",
                is_active=True,
                completed_at=utcnow(),
            )
            session.add(batch)
            session.flush()
            created = []
            for index, candidate in enumerate(candidates, 1):
                fragment = NoteFragment(
                    source_document_id=document_id,
                    segmentation_batch_id=batch.id,
                    sequence_number=index,
                    raw_text=document.raw_content[candidate.start_offset:candidate.end_offset],
                    suggested_title=candidate.suggested_title,
                    summary=candidate.summary,
                    fragment_type=candidate.fragment_type,
                    review_status="pending",
                    start_offset=candidate.start_offset,
                    end_offset=candidate.end_offset,
                )
                session.add(fragment)
                created.append(fragment)
            document.status = "processing"
            session.flush()
            return created

    def list_fragments(self, document_id: int, *, include_hidden: bool = False) -> list[NoteFragment]:
        with session_scope(self.session_factory) as session:
            statement = (
                select(NoteFragment)
                .join(SegmentationBatch, NoteFragment.segmentation_batch_id == SegmentationBatch.id)
                .where(
                    NoteFragment.source_document_id == document_id,
                    SegmentationBatch.is_active.is_(True),
                )
            )
            if not include_hidden:
                statement = statement.where(
                    NoteFragment.review_status.notin_(self.HIDDEN_STATUSES)
                )
            return list(session.scalars(statement.order_by(NoteFragment.sequence_number)))

    def current_batch(self, document_id: int) -> SegmentationBatch | None:
        with session_scope(self.session_factory) as session:
            return session.scalar(
                select(SegmentationBatch)
                .where(
                    SegmentationBatch.source_document_id == document_id,
                    SegmentationBatch.is_active.is_(True),
                )
                .order_by(SegmentationBatch.created_at.desc())
            )

    def has_converted_content(self, document_id: int) -> bool:
        with session_scope(self.session_factory) as session:
            inbox_exists = session.scalar(
                select(InboxItem.id).where(InboxItem.source_document_id == document_id).limit(1)
            )
            idea_exists = session.scalar(
                select(Idea.id)
                .join(NoteFragment, Idea.source_fragment_id == NoteFragment.id)
                .where(NoteFragment.source_document_id == document_id)
                .limit(1)
            )
            return bool(inbox_exists or idea_exists)

    def get(self, fragment_id: int) -> NoteFragment | None:
        with session_scope(self.session_factory) as session:
            return session.get(NoteFragment, fragment_id)

    def update(
        self,
        fragment_id: int,
        *,
        edited_text: str,
        suggested_title: str,
        summary: str,
        fragment_type: str,
    ) -> NoteFragment:
        return self._update(
            fragment_id,
            edited_text=edited_text,
            suggested_title=suggested_title.strip() or "未命名片段",
            summary=summary,
            fragment_type=fragment_type,
        )

    def set_review_status(self, fragment_id: int, status: str) -> NoteFragment:
        fragment = self._update(fragment_id, review_status=status)
        self.normalize_sequence_numbers(fragment.source_document_id)
        return self.get(fragment_id) or fragment

    def set_review_status_many(self, fragment_ids: list[int], status: str) -> int:
        ids = list(dict.fromkeys(fragment_ids))
        if not ids:
            return 0
        with session_scope(self.session_factory) as session:
            rows = list(session.scalars(select(NoteFragment).where(NoteFragment.id.in_(ids))))
            document_ids = {row.source_document_id for row in rows}
            for row in rows:
                row.review_status = status
            session.flush()
            for document_id in document_ids:
                self._normalize_sequence_numbers(session, document_id)
            return len(rows)

    def restore_original(self, fragment_id: int) -> NoteFragment:
        return self._update(fragment_id, edited_text=None)

    def save_summary(self, fragment_id: int, summary: str) -> NoteFragment:
        return self._update(fragment_id, summary=summary)

    def merge(self, fragment_id: int, direction: int) -> NoteFragment:
        current = self.get(fragment_id)
        if current is None:
            raise LookupError(fragment_id)
        active = self.list_fragments(current.source_document_id)
        position = next(i for i, item in enumerate(active) if item.id == fragment_id)
        other_position = position + direction
        if other_position < 0 or other_position >= len(active):
            raise ValueError("没有可合并的相邻片段")
        other = active[other_position]
        start, end = min(current.start_offset, other.start_offset), max(current.end_offset, other.end_offset)
        with session_scope(self.session_factory) as session:
            document = session.get(SourceDocument, current.source_document_id)
            target = session.get(NoteFragment, current.id)
            merged = session.get(NoteFragment, other.id)
            if not document or not target or not merged:
                raise LookupError(fragment_id)
            edited = None
            if target.edited_text is not None or merged.edited_text is not None:
                ordered = sorted((target, merged), key=lambda item: item.start_offset)
                edited = "\n\n".join(item.effective_text for item in ordered)
            target.start_offset = start
            target.end_offset = end
            target.raw_text = document.raw_content[start:end]
            target.edited_text = edited
            merged.review_status = "merged"
            session.flush()
            target_id = target.id
            document_id = target.source_document_id
        self.normalize_sequence_numbers(document_id)
        result = self.get(target_id)
        if result is None:
            raise LookupError(target_id)
        return result

    def split(self, fragment_id: int, cursor_position: int) -> tuple[NoteFragment, NoteFragment]:
        fragment = self.get(fragment_id)
        if fragment is None:
            raise LookupError(fragment_id)
        if cursor_position <= 0 or cursor_position >= len(fragment.raw_text):
            raise ValueError("拆分位置必须位于原始片段正文中间")
        with session_scope(self.session_factory) as session:
            target = session.get(NoteFragment, fragment_id)
            raw_left, raw_right = target.raw_text[:cursor_position], target.raw_text[cursor_position:]
            edited = target.edited_text
            target.raw_text = raw_left
            target.end_offset = target.start_offset + cursor_position
            target.edited_text = edited[:cursor_position] if edited is not None else None
            second = NoteFragment(
                source_document_id=target.source_document_id,
                segmentation_batch_id=target.segmentation_batch_id,
                sequence_number=target.sequence_number + 1,
                raw_text=raw_right,
                edited_text=edited[cursor_position:] if edited is not None else None,
                suggested_title=(raw_right.strip().splitlines() or ["未命名片段"])[0][:60],
                fragment_type=target.fragment_type,
                review_status="pending",
                start_offset=target.end_offset,
                end_offset=fragment.end_offset,
            )
            following = list(
                session.scalars(
                    select(NoteFragment).where(
                        NoteFragment.segmentation_batch_id == target.segmentation_batch_id,
                        NoteFragment.sequence_number > target.sequence_number,
                    ).order_by(NoteFragment.sequence_number.desc())
                )
            )
            # Move neighbours out of the unique-key range before closing the gap.
            # Updating 2 -> 3 while 3 still exists can otherwise fail on SQLite.
            original_sequences = {later.id: later.sequence_number for later in following}
            for offset, later in enumerate(following, 1):
                later.sequence_number = 1_000_000 + offset
            session.flush()
            for later in following:
                later.sequence_number = original_sequences[later.id] + 1
            session.add(second)
            session.flush()
            target_id, second_id = target.id, second.id
            document_id = target.source_document_id
        self.normalize_sequence_numbers(document_id)
        left, right = self.get(target_id), self.get(second_id)
        if not left or not right:
            raise LookupError(fragment_id)
        return left, right

    def convert_to_inbox(self, fragment_id: int) -> tuple[InboxItem, bool]:
        with session_scope(self.session_factory) as session:
            existing = session.scalar(
                select(InboxItem).where(InboxItem.source_fragment_id == fragment_id)
            )
            if existing:
                return existing, False
            fragment = session.get(NoteFragment, fragment_id)
            if fragment is None:
                raise LookupError(fragment_id)
            item = InboxItem(
                content_type="text",
                title=fragment.suggested_title or fragment.effective_text[:60] or "未命名片段",
                raw_text=fragment.effective_text,
                summary=fragment.summary,
                source="long_note_import",
                source_document_id=fragment.source_document_id,
                source_fragment_id=fragment.id,
                status="unprocessed",
            )
            session.add(item)
            if fragment.review_status == "converted_to_idea":
                fragment.review_status = "converted_to_both"
            else:
                fragment.review_status = "converted_to_inbox"
            session.flush()
            document_id = fragment.source_document_id
        self.normalize_sequence_numbers(document_id)
        return item, True

    def convert_many_to_inbox(self, fragment_ids: list[int]) -> list[InboxItem]:
        ids = list(dict.fromkeys(fragment_ids))
        if not ids:
            return []
        with session_scope(self.session_factory) as session:
            existing_ids = set(session.scalars(
                select(InboxItem.source_fragment_id).where(InboxItem.source_fragment_id.in_(ids))
            ))
            fragments = list(session.scalars(
                select(NoteFragment).where(NoteFragment.id.in_(ids)).order_by(NoteFragment.sequence_number)
            ))
            created = []
            document_ids = set()
            for fragment in fragments:
                if fragment.id in existing_ids:
                    continue
                item = InboxItem(
                    content_type="text",
                    title=fragment.suggested_title or fragment.effective_text[:60] or "未命名片段",
                    raw_text=fragment.effective_text,
                    summary=fragment.summary,
                    source="long_note_import",
                    source_document_id=fragment.source_document_id,
                    source_fragment_id=fragment.id,
                    status="unprocessed",
                )
                session.add(item)
                fragment.review_status = (
                    "converted_to_both" if fragment.review_status == "converted_to_idea"
                    else "converted_to_inbox"
                )
                created.append(item)
                document_ids.add(fragment.source_document_id)
            session.flush()
            for document_id in document_ids:
                self._normalize_sequence_numbers(session, document_id)
            return created

    def convert_to_idea(self, fragment_id: int) -> tuple[Idea, bool]:
        with session_scope(self.session_factory) as session:
            existing = session.scalar(select(Idea).where(Idea.source_fragment_id == fragment_id))
            if existing:
                return existing, False
            fragment = session.get(NoteFragment, fragment_id)
            if fragment is None:
                raise LookupError(fragment_id)
            idea = Idea(
                title=fragment.suggested_title or fragment.effective_text[:60] or "未命名 Idea",
                content=fragment.effective_text,
                summary=fragment.summary,
                status="active",
                source_fragment_id=fragment.id,
            )
            session.add(idea)
            if fragment.review_status == "converted_to_inbox":
                fragment.review_status = "converted_to_both"
            else:
                fragment.review_status = "converted_to_idea"
            session.flush()
            document_id = fragment.source_document_id
        self.normalize_sequence_numbers(document_id)
        return idea, True

    def convert_many_to_idea(self, fragment_ids: list[int]) -> list[Idea]:
        ids = list(dict.fromkeys(fragment_ids))
        if not ids:
            return []
        with session_scope(self.session_factory) as session:
            existing_ids = set(session.scalars(
                select(Idea.source_fragment_id).where(Idea.source_fragment_id.in_(ids))
            ))
            fragments = list(session.scalars(
                select(NoteFragment).where(NoteFragment.id.in_(ids)).order_by(NoteFragment.sequence_number)
            ))
            created = []
            document_ids = set()
            for fragment in fragments:
                if fragment.id in existing_ids:
                    continue
                idea = Idea(
                    title=fragment.suggested_title or fragment.effective_text[:60] or "未命名 Idea",
                    content=fragment.effective_text,
                    summary=fragment.summary,
                    status="active",
                    source_fragment_id=fragment.id,
                )
                session.add(idea)
                fragment.review_status = (
                    "converted_to_both" if fragment.review_status == "converted_to_inbox"
                    else "converted_to_idea"
                )
                created.append(idea)
                document_ids.add(fragment.source_document_id)
            session.flush()
            for document_id in document_ids:
                self._normalize_sequence_numbers(session, document_id)
            return created

    def normalize_sequence_numbers(self, document_id: int) -> None:
        with session_scope(self.session_factory) as session:
            self._normalize_sequence_numbers(session, document_id)

    def _normalize_sequence_numbers(self, session: Session, document_id: int) -> None:
            batch = session.scalar(
                select(SegmentationBatch).where(
                    SegmentationBatch.source_document_id == document_id,
                    SegmentationBatch.is_active.is_(True),
                )
            )
            if not batch:
                return
            fragments = list(
                session.scalars(
                    select(NoteFragment)
                    .where(NoteFragment.segmentation_batch_id == batch.id)
                    .order_by(NoteFragment.sequence_number, NoteFragment.id)
                )
            )
            for offset, fragment in enumerate(fragments, 1):
                fragment.sequence_number = 1_000_000 + offset
            session.flush()
            visible = [item for item in fragments if item.review_status not in self.HIDDEN_STATUSES]
            hidden = [item for item in fragments if item.review_status in self.HIDDEN_STATUSES]
            for sequence, fragment in enumerate(visible, 1):
                fragment.sequence_number = sequence
            for sequence, fragment in enumerate(hidden, 1):
                fragment.sequence_number = -sequence

    def duplicate_hint(self, fragment_id: int, threshold: float = 0.82) -> tuple[str, int, float] | None:
        fragment = self.get(fragment_id)
        if fragment is None:
            return None
        needle = self._normalize(fragment.effective_text)
        if not needle:
            return None
        best: tuple[str, int, float] | None = None
        with session_scope(self.session_factory) as session:
            for idea in session.scalars(select(Idea)):
                score = SequenceMatcher(None, needle, self._normalize(idea.content or "")).ratio()
                if score >= threshold and (best is None or score > best[2]):
                    best = ("Idea", idea.id, score)
            for item in session.scalars(select(InboxItem).where(InboxItem.status != "deleted")):
                text = item.effective_transcript or item.raw_text or ""
                score = SequenceMatcher(None, needle, self._normalize(text)).ratio()
                if score >= threshold and (best is None or score > best[2]):
                    best = ("Inbox", item.id, score)
        return best

    def _update(self, fragment_id: int, **values: object) -> NoteFragment:
        with session_scope(self.session_factory) as session:
            fragment = session.get(NoteFragment, fragment_id)
            if fragment is None:
                raise LookupError(fragment_id)
            for key, value in values.items():
                setattr(fragment, key, value)
            session.flush()
            return fragment

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", "", text).lower()
