from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


SCOPES = {"inbox", "idea", "source_document", "fragment", "project", "scene", "shot", "reference"}


@dataclass(frozen=True)
class SearchResult:
    entity_type: str
    entity_id: int
    title: str
    snippet: str
    match_fields: list[str] = field(default_factory=list)
    score: float | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    status: str | None = None
    source_label: str | None = None


@dataclass(frozen=True)
class SearchFilters:
    statuses: tuple[str, ...] = ()
    content_types: tuple[str, ...] = ()
    date_from: datetime | None = None
    date_to: datetime | None = None
    include_archived: bool = False
    include_deleted: bool = False


@dataclass(frozen=True)
class SearchPage:
    items: list[SearchResult]
    total: int
    limit: int
    offset: int


class SearchService:
    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    @staticmethod
    def normalize(value: str) -> str:
        value = unicodedata.normalize("NFKC", value).lower()
        value = re.sub(r"[，。！？；：、,.!?;:]+", " ", value)
        return re.sub(r"\s+", " ", value).strip()

    def search(
        self,
        query: str,
        scopes: set[str] | None = None,
        filters: SearchFilters | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> SearchPage:
        normalized = self.normalize(query)
        if not normalized:
            return SearchPage([], 0, limit, offset)
        selected = scopes or SCOPES
        selected = selected & SCOPES
        if not selected:
            return SearchPage([], 0, limit, offset)
        filters = filters or SearchFilters()
        params: dict[str, object] = {
            "match": " AND ".join(f'"{token.replace(chr(34), chr(34) * 2)}"' for token in normalized.split()),
            "like": f"%{normalized}%", "limit": min(max(limit, 1), 100), "offset": max(offset, 0),
        }
        scope_names = []
        for index, scope in enumerate(sorted(selected)):
            key = f"scope_{index}"
            params[key] = scope
            scope_names.append(f":{key}")
        clauses = [f"entity_type IN ({','.join(scope_names)})"]
        if not filters.include_archived:
            clauses.append("status != 'archived'")
        if not filters.include_deleted:
            clauses.append("status NOT IN ('deleted','discarded','superseded','merged')")
        if filters.statuses:
            names = []
            for index, status in enumerate(filters.statuses):
                key = f"status_{index}"; params[key] = status; names.append(f":{key}")
            clauses.append(f"status IN ({','.join(names)})")
        if filters.content_types:
            names = []
            for index, value in enumerate(filters.content_types):
                key = f"type_{index}"; params[key] = value; names.append(f":{key}")
            clauses.append(f"content_type IN ({','.join(names)})")
        if filters.date_from:
            clauses.append("created_at >= :date_from"); params["date_from"] = filters.date_from.isoformat()
        if filters.date_to:
            clauses.append("created_at <= :date_to"); params["date_to"] = filters.date_to.isoformat()
        where = " AND ".join(clauses)
        sql = text(f"""
            WITH hits AS (
              SELECT rowid, entity_type, entity_id, title, body, summary, source_label,
                     status, content_type, created_at, updated_at, bm25(search_index) AS rank
              FROM search_index WHERE search_index MATCH :match AND {where}
              UNION ALL
              SELECT rowid, entity_type, entity_id, title, body, summary, source_label,
                     status, content_type, created_at, updated_at, 1000.0 AS rank
              FROM search_index WHERE {where}
                AND normalized_text LIKE :like
            ), unique_hits AS (
              SELECT *, ROW_NUMBER() OVER (PARTITION BY entity_type, entity_id ORDER BY rank) AS n
              FROM hits
            )
            SELECT * FROM unique_hits WHERE n=1 ORDER BY rank, updated_at DESC
            LIMIT :limit OFFSET :offset
        """)
        with self.session_factory() as session:
            rows = list(session.execute(sql, params).mappings())
        items = [self._result(row, normalized) for row in rows]
        return SearchPage(items, len(items), int(params["limit"]), int(params["offset"]))

    def rebuild(self) -> int:
        with self.session_factory.begin() as session:
            session.execute(text("DELETE FROM search_index"))
            for statement in REBUILD_SQL:
                session.execute(text(statement))
            return int(session.execute(text("SELECT count(*) FROM search_index")).scalar_one())

    @staticmethod
    def ensure_schema(engine: Engine) -> None:
        with engine.begin() as connection:
            connection.exec_driver_sql(SEARCH_TABLE_SQL)
            for statement in TRIGGER_SQL:
                connection.exec_driver_sql(statement)

    @staticmethod
    def _result(row, query: str) -> SearchResult:
        fields = [name for name in ("title", "body", "summary", "source_label") if query in SearchService.normalize(row[name] or "")]
        source = row["body"] or row["summary"] or row["title"] or ""
        normalized_source = SearchService.normalize(source)
        at = normalized_source.find(query)
        start = max(0, at - 55) if at >= 0 else 0
        snippet = source[start:start + 150].replace("\n", " ")
        return SearchResult(
            row["entity_type"], int(row["entity_id"]), row["title"] or "未命名", snippet,
            fields, float(row["rank"]), SearchService._date(row["created_at"]),
            SearchService._date(row["updated_at"]), row["status"], row["source_label"],
        )

    @staticmethod
    def _date(value: str | None) -> datetime | None:
        if not value: return None
        try: return datetime.fromisoformat(value)
        except ValueError: return None


REBUILD_SQL = (
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'inbox',id,title,coalesce(transcript_edited,transcript_raw,transcript,raw_text,''),coalesce(summary,''),coalesce(audio_path,attachment_path,source,''),status,content_type,created_at,updated_at,lower(title||' '||coalesce(transcript_edited,transcript_raw,transcript,raw_text,'')||' '||coalesce(summary,'')||' '||coalesce(audio_path,attachment_path,'')) FROM inbox_items",
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'idea',id,title,coalesce(content,''),coalesce(summary,''),CASE WHEN source_fragment_id IS NOT NULL THEN 'Long Notes' WHEN source_inbox_item_id IS NOT NULL THEN 'Inbox' ELSE '手动' END,status,'idea',created_at,updated_at,lower(title||' '||coalesce(content,'')||' '||coalesce(summary,'')) FROM ideas",
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'source_document',id,title,raw_content,'',coalesce(source_device,source_reference,''),status,source_type,created_at,updated_at,lower(title||' '||raw_content||' '||coalesce(source_device,'')||' '||coalesce(source_reference,'')) FROM source_documents",
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'fragment',f.id,coalesce(f.suggested_title,'候选片段'),coalesce(f.edited_text,f.raw_text),coalesce(f.summary,''),d.title,f.review_status,f.fragment_type,f.created_at,f.updated_at,lower(coalesce(f.suggested_title,'')||' '||coalesce(f.edited_text,f.raw_text)||' '||coalesce(f.summary,'')||' '||d.title) FROM note_fragments f JOIN source_documents d ON d.id=f.source_document_id",
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'project',id,title,coalesce(description,'')||' '||coalesce(script_content,'')||' '||coalesce(storyboard_notes,'')||' '||coalesce(scene_reference_notes,''),'',title,status,project_type,created_at,updated_at,lower(title||' '||coalesce(description,'')||' '||coalesce(script_content,'')||' '||coalesce(storyboard_notes,'')||' '||coalesce(scene_reference_notes,'')) FROM projects",
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'scene',s.id,s.title,coalesce(s.location,'')||' '||coalesce(s.action_text,'')||' '||coalesce(s.dialogue_text,'')||' '||coalesce(s.voiceover_text,'')||' '||coalesce(s.shooting_notes,''),'',p.title,s.status,'scene',s.created_at,s.updated_at,lower(s.title||' '||coalesce(s.location,'')||' '||coalesce(s.action_text,'')||' '||coalesce(s.dialogue_text,'')||' '||coalesce(s.voiceover_text,'')||' '||coalesce(s.shooting_notes,'')) FROM project_scenes s JOIN projects p ON p.id=s.project_id WHERE s.deleted_at IS NULL",
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'shot',s.id,s.title,coalesce(s.visual_description,'')||' '||coalesce(s.action_description,'')||' '||coalesce(s.dialogue_excerpt,'')||' '||coalesce(s.sound_notes,''),'',p.title,s.status,'shot',s.created_at,s.updated_at,lower(s.title||' '||coalesce(s.visual_description,'')||' '||coalesce(s.action_description,'')||' '||coalesce(s.dialogue_excerpt,'')||' '||coalesce(s.sound_notes,'')) FROM storyboard_shots s JOIN projects p ON p.id=s.project_id WHERE s.deleted_at IS NULL",
    "INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) SELECT 'reference',r.id,r.title,coalesce(r.description,'')||' '||coalesce(r.tags,'')||' '||r.file_path,'',p.title,CASE WHEN r.file_missing THEN 'offline' ELSE 'active' END,'reference',r.created_at,r.updated_at,lower(r.title||' '||coalesce(r.description,'')||' '||coalesce(r.tags,'')||' '||r.file_path) FROM scene_references r JOIN projects p ON p.id=r.project_id WHERE r.deleted_at IS NULL",
)


SEARCH_TABLE_SQL = """CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
entity_type UNINDEXED, entity_id UNINDEXED, title, body, summary, source_label,
status UNINDEXED, content_type UNINDEXED, created_at UNINDEXED, updated_at UNINDEXED,
normalized_text, tokenize='unicode61 remove_diacritics 2')"""


def _triggers(table: str, entity: str, values_sql: str) -> tuple[str, str, str]:
    delete = f"DELETE FROM search_index WHERE entity_type='{entity}' AND entity_id=OLD.id;"
    insert = f"INSERT INTO search_index(entity_type,entity_id,title,body,summary,source_label,status,content_type,created_at,updated_at,normalized_text) {values_sql};"
    return (
        f"CREATE TRIGGER IF NOT EXISTS search_{table}_ai AFTER INSERT ON {table} BEGIN {insert} END",
        f"CREATE TRIGGER IF NOT EXISTS search_{table}_au AFTER UPDATE ON {table} BEGIN {delete} {insert} END",
        f"CREATE TRIGGER IF NOT EXISTS search_{table}_ad AFTER DELETE ON {table} BEGIN {delete} END",
    )


TRIGGER_SQL = sum((
    _triggers("inbox_items", "inbox", "SELECT 'inbox',NEW.id,NEW.title,coalesce(NEW.transcript_edited,NEW.transcript_raw,NEW.transcript,NEW.raw_text,''),coalesce(NEW.summary,''),coalesce(NEW.audio_path,NEW.attachment_path,NEW.source,''),NEW.status,NEW.content_type,NEW.created_at,NEW.updated_at,lower(NEW.title||' '||coalesce(NEW.transcript_edited,NEW.transcript_raw,NEW.transcript,NEW.raw_text,'')||' '||coalesce(NEW.summary,'')||' '||coalesce(NEW.audio_path,NEW.attachment_path,''))"),
    _triggers("ideas", "idea", "SELECT 'idea',NEW.id,NEW.title,coalesce(NEW.content,''),coalesce(NEW.summary,''),CASE WHEN NEW.source_fragment_id IS NOT NULL THEN 'Long Notes' WHEN NEW.source_inbox_item_id IS NOT NULL THEN 'Inbox' ELSE '手动' END,NEW.status,'idea',NEW.created_at,NEW.updated_at,lower(NEW.title||' '||coalesce(NEW.content,'')||' '||coalesce(NEW.summary,''))"),
    _triggers("source_documents", "source_document", "SELECT 'source_document',NEW.id,NEW.title,NEW.raw_content,'',coalesce(NEW.source_device,NEW.source_reference,''),NEW.status,NEW.source_type,NEW.created_at,NEW.updated_at,lower(NEW.title||' '||NEW.raw_content||' '||coalesce(NEW.source_device,'')||' '||coalesce(NEW.source_reference,''))"),
    _triggers("note_fragments", "fragment", "SELECT 'fragment',NEW.id,coalesce(NEW.suggested_title,'候选片段'),coalesce(NEW.edited_text,NEW.raw_text),coalesce(NEW.summary,''),(SELECT title FROM source_documents WHERE id=NEW.source_document_id),NEW.review_status,NEW.fragment_type,NEW.created_at,NEW.updated_at,lower(coalesce(NEW.suggested_title,'')||' '||coalesce(NEW.edited_text,NEW.raw_text)||' '||coalesce(NEW.summary,'')||' '||coalesce((SELECT title FROM source_documents WHERE id=NEW.source_document_id),''))"),
    _triggers("projects", "project", "SELECT 'project',NEW.id,NEW.title,coalesce(NEW.description,'')||' '||coalesce(NEW.script_content,'')||' '||coalesce(NEW.storyboard_notes,'')||' '||coalesce(NEW.scene_reference_notes,''),'',NEW.title,NEW.status,NEW.project_type,NEW.created_at,NEW.updated_at,lower(NEW.title||' '||coalesce(NEW.description,'')||' '||coalesce(NEW.script_content,'')||' '||coalesce(NEW.storyboard_notes,'')||' '||coalesce(NEW.scene_reference_notes,''))"),
    _triggers("project_scenes", "scene", "SELECT 'scene',NEW.id,NEW.title,coalesce(NEW.location,'')||' '||coalesce(NEW.action_text,'')||' '||coalesce(NEW.dialogue_text,'')||' '||coalesce(NEW.voiceover_text,'')||' '||coalesce(NEW.shooting_notes,''),'',(SELECT title FROM projects WHERE id=NEW.project_id),NEW.status,'scene',NEW.created_at,NEW.updated_at,lower(NEW.title||' '||coalesce(NEW.location,'')||' '||coalesce(NEW.action_text,'')||' '||coalesce(NEW.dialogue_text,'')||' '||coalesce(NEW.voiceover_text,'')||' '||coalesce(NEW.shooting_notes,'')) WHERE NEW.deleted_at IS NULL"),
    _triggers("storyboard_shots", "shot", "SELECT 'shot',NEW.id,NEW.title,coalesce(NEW.visual_description,'')||' '||coalesce(NEW.action_description,'')||' '||coalesce(NEW.dialogue_excerpt,'')||' '||coalesce(NEW.sound_notes,''),'',(SELECT title FROM projects WHERE id=NEW.project_id),NEW.status,'shot',NEW.created_at,NEW.updated_at,lower(NEW.title||' '||coalesce(NEW.visual_description,'')||' '||coalesce(NEW.action_description,'')||' '||coalesce(NEW.dialogue_excerpt,'')||' '||coalesce(NEW.sound_notes,'')) WHERE NEW.deleted_at IS NULL"),
    _triggers("scene_references", "reference", "SELECT 'reference',NEW.id,NEW.title,coalesce(NEW.description,'')||' '||coalesce(NEW.tags,'')||' '||NEW.file_path,'',(SELECT title FROM projects WHERE id=NEW.project_id),CASE WHEN NEW.file_missing THEN 'offline' ELSE 'active' END,'reference',NEW.created_at,NEW.updated_at,lower(NEW.title||' '||coalesce(NEW.description,'')||' '||coalesce(NEW.tags,'')||' '||NEW.file_path) WHERE NEW.deleted_at IS NULL"),
), ())
