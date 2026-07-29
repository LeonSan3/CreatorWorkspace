from creator_workspace.db.models import AiCallLog
from creator_workspace.db.session import session_scope


class AiCallLogService:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    def record(self, **values) -> None:
        # This API deliberately accepts counts and short error metadata only.
        allowed = {column.name for column in AiCallLog.__table__.columns} - {"id", "created_at"}
        with session_scope(self.session_factory) as session:
            session.add(AiCallLog(**{key: value for key, value in values.items() if key in allowed}))

    def list_logs(self):
        with session_scope(self.session_factory) as session:
            from sqlalchemy import select
            return list(session.scalars(select(AiCallLog).order_by(AiCallLog.created_at.desc())))
