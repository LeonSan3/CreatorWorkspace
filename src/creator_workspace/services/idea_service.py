from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.db.models import Idea, InboxItem
from creator_workspace.db.session import session_scope


class IdeaService:
    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    def list_ideas(self, *, include_discarded: bool = False) -> list[Idea]:
        with session_scope(self.session_factory) as session:
            statement = select(Idea).order_by(Idea.updated_at.desc())
            if not include_discarded:
                statement = statement.where(Idea.status != "discarded")
            return list(session.scalars(statement))

    def get(self, idea_id: int) -> Idea | None:
        with session_scope(self.session_factory) as session:
            return session.get(Idea, idea_id)

    def get_by_source(self, inbox_item_id: int) -> Idea | None:
        with session_scope(self.session_factory) as session:
            return session.scalar(select(Idea).where(Idea.source_inbox_item_id == inbox_item_id))

    def convert_from_inbox(self, inbox_item_id: int) -> tuple[Idea, bool]:
        existing = self.get_by_source(inbox_item_id)
        if existing:
            return existing, False
        with session_scope(self.session_factory) as session:
            source_item = session.get(InboxItem, inbox_item_id)
            if source_item and source_item.source_fragment_id:
                fragment_idea = session.scalar(
                    select(Idea).where(Idea.source_fragment_id == source_item.source_fragment_id)
                )
                if fragment_idea:
                    source_item.status = "converted_to_idea"
                    return fragment_idea, False
        try:
            with session_scope(self.session_factory) as session:
                item = session.get(InboxItem, inbox_item_id)
                if item is None:
                    raise LookupError(inbox_item_id)
                content = item.effective_transcript or item.raw_text or ""
                title = item.title.strip() or (item.summary or content[:40] or "未命名 Idea")
                idea = Idea(
                    title=title,
                    content=content,
                    summary=item.summary,
                    status="active",
                    source_inbox_item_id=item.id,
                    source_fragment_id=item.source_fragment_id,
                )
                session.add(idea)
                item.status = "converted_to_idea"
                session.flush()
                return idea, True
        except IntegrityError:
            existing = self.get_by_source(inbox_item_id)
            if existing:
                return existing, False
            raise

    def update(self, idea_id: int, *, title: str, content: str, summary: str, status: str) -> Idea:
        with session_scope(self.session_factory) as session:
            idea = session.get(Idea, idea_id)
            if idea is None:
                raise LookupError(idea_id)
            idea.title = title.strip() or "未命名 Idea"
            idea.content = content
            idea.summary = summary
            idea.status = status
            session.flush()
            return idea

    def archive(self, idea_id: int) -> Idea:
        idea = self.get(idea_id)
        if idea is None:
            raise LookupError(idea_id)
        return self.update(
            idea_id, title=idea.title, content=idea.content or "", summary=idea.summary or "", status="archived"
        )

    def delete(self, idea_id: int) -> Idea:
        idea = self.get(idea_id)
        if idea is None:
            raise LookupError(idea_id)
        return self.update(
            idea_id, title=idea.title, content=idea.content or "", summary=idea.summary or "", status="discarded"
        )

    def delete_many(self, idea_ids: list[int]) -> int:
        unique_ids = list(dict.fromkeys(idea_ids))
        if not unique_ids:
            return 0
        with session_scope(self.session_factory) as session:
            ideas = list(session.scalars(select(Idea).where(Idea.id.in_(unique_ids))))
            for idea in ideas:
                idea.status = "discarded"
            return len(ideas)
