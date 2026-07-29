from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from sqlalchemy import select, func

from creator_workspace.db.models import Project, Task, ProjectScene, StoryboardShot, SceneReference
from creator_workspace.db.session import session_scope


class ProjectService:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    def list_projects(self, include_archived=False):
        with session_scope(self.session_factory) as session:
            statement = select(Project).order_by(Project.updated_at.desc())
            if not include_archived:
                statement = statement.where(Project.status != "archived")
            return list(session.scalars(statement))

    def get(self, project_id):
        with session_scope(self.session_factory) as session:
            return session.get(Project, project_id)

    def create(self, title="未命名项目"):
        with session_scope(self.session_factory) as session:
            project = Project(title=title.strip() or "未命名项目", status="idea", project_type="video")
            session.add(project); session.flush(); return project

    def update(self, project_id, **values):
        with session_scope(self.session_factory) as session:
            project = session.get(Project, project_id)
            if not project: raise LookupError(project_id)
            for key in ("title", "description", "project_type", "status", "current_stage", "next_action", "blocker", "script_content", "storyboard_notes", "scene_reference_notes"):
                if key in values: setattr(project, key, values[key])
            project.title = project.title.strip() or "未命名项目"
            session.flush(); return project

    def archive(self, project_id):
        return self.update(project_id, status="archived")

    def list_tasks(self, project_id):
        with session_scope(self.session_factory) as session:
            return list(session.scalars(select(Task).where(Task.project_id == project_id).order_by(Task.status, Task.priority.desc(), Task.id)))

    def create_task(self, project_id, title):
        with session_scope(self.session_factory) as session:
            task = Task(project_id=project_id, title=title.strip() or "未命名任务", status="todo")
            session.add(task); session.flush(); return task

    def set_task_status(self, task_id, status):
        with session_scope(self.session_factory) as session:
            task = session.get(Task, task_id)
            if not task: raise LookupError(task_id)
            task.status = status; session.flush(); return task

    def delete_task(self, task_id):
        with session_scope(self.session_factory) as session:
            task = session.get(Task, task_id)
            if task: session.delete(task)

    def list_scenes(self, project_id, include_deleted=False):
        with session_scope(self.session_factory) as session:
            statement = select(ProjectScene).where(ProjectScene.project_id == project_id)
            if not include_deleted: statement = statement.where(ProjectScene.deleted_at.is_(None))
            return list(session.scalars(statement.order_by(ProjectScene.sequence_number, ProjectScene.id)))

    def get_scene(self, scene_id):
        with session_scope(self.session_factory) as session: return session.get(ProjectScene, scene_id)

    def create_scene(self, project_id, title="未命名场次", **values):
        with session_scope(self.session_factory) as session:
            number = (session.scalar(select(func.max(ProjectScene.sequence_number)).where(ProjectScene.project_id == project_id, ProjectScene.deleted_at.is_(None))) or 0) + 1
            scene = ProjectScene(project_id=project_id, sequence_number=number, title=title.strip() or "未命名场次")
            for key, value in values.items():
                if hasattr(scene, key): setattr(scene, key, value)
            session.add(scene); session.flush(); return scene

    def update_scene(self, scene_id, **values):
        allowed={"title","scene_type","location","time_of_day","weather","lighting","characters","purpose","action_text","dialogue_text","voiceover_text","sound_music_notes","shooting_notes","status","estimated_duration_seconds"}
        with session_scope(self.session_factory) as session:
            scene=session.get(ProjectScene,scene_id)
            if not scene: raise LookupError(scene_id)
            for key,value in values.items():
                if key in allowed: setattr(scene,key,value)
            scene.title=scene.title.strip() or "未命名场次"; session.flush(); return scene

    def duplicate_scene(self, scene_id):
        source=self.get_scene(scene_id)
        if not source: raise LookupError(scene_id)
        fields={key:getattr(source,key) for key in ("scene_type","location","time_of_day","weather","lighting","characters","purpose","action_text","dialogue_text","voiceover_text","sound_music_notes","shooting_notes","status","estimated_duration_seconds")}
        return self.create_scene(source.project_id, f"{source.title}（副本）", **fields)

    def delete_scene(self, scene_id):
        with session_scope(self.session_factory) as session:
            scene=session.get(ProjectScene,scene_id)
            if scene: scene.deleted_at=datetime.now(timezone.utc); self._renumber(session,ProjectScene,scene.project_id)

    def restore_scene(self, scene_id):
        with session_scope(self.session_factory) as session:
            scene=session.get(ProjectScene,scene_id)
            if not scene: raise LookupError(scene_id)
            scene.deleted_at=None; self._renumber(session,ProjectScene,scene.project_id); session.flush(); return scene

    def move_scene(self, scene_id, delta):
        scene=self.get_scene(scene_id)
        if not scene: raise LookupError(scene_id)
        rows=self.list_scenes(scene.project_id); index=next(i for i,x in enumerate(rows) if x.id==scene_id); target=max(0,min(len(rows)-1,index+delta))
        if target==index: return scene
        with session_scope(self.session_factory) as session:
            a=session.get(ProjectScene,rows[index].id); b=session.get(ProjectScene,rows[target].id)
            a.sequence_number,b.sequence_number=b.sequence_number,a.sequence_number; session.flush(); return a

    def list_shots(self, project_id, scene_id=None, include_deleted=False):
        with session_scope(self.session_factory) as session:
            statement=select(StoryboardShot).where(StoryboardShot.project_id==project_id)
            if scene_id is not None: statement=statement.where(StoryboardShot.scene_id==scene_id)
            if not include_deleted: statement=statement.where(StoryboardShot.deleted_at.is_(None))
            return list(session.scalars(statement.order_by(StoryboardShot.sequence_number,StoryboardShot.id)))

    def get_shot(self, shot_id):
        with session_scope(self.session_factory) as session: return session.get(StoryboardShot,shot_id)

    def create_shot(self, project_id, scene_id=None, title="未命名镜头", **values):
        with session_scope(self.session_factory) as session:
            number=(session.scalar(select(func.max(StoryboardShot.sequence_number)).where(StoryboardShot.project_id==project_id,StoryboardShot.deleted_at.is_(None))) or 0)+1
            shot=StoryboardShot(project_id=project_id,scene_id=scene_id,sequence_number=number,title=title.strip() or "未命名镜头")
            for key,value in values.items():
                if hasattr(shot,key): setattr(shot,key,value)
            session.add(shot);session.flush();return shot

    def update_shot(self, shot_id, **values):
        allowed={"scene_id","title","shot_size","camera_angle","camera_movement","visual_description","action_description","dialogue_excerpt","sound_notes","duration_seconds","status","reference_image_path"}
        with session_scope(self.session_factory) as session:
            shot=session.get(StoryboardShot,shot_id)
            if not shot: raise LookupError(shot_id)
            for key,value in values.items():
                if key in allowed:setattr(shot,key,value)
            shot.title=shot.title.strip() or "未命名镜头";session.flush();return shot

    def duplicate_shot(self, shot_id):
        source=self.get_shot(shot_id)
        fields={key:getattr(source,key) for key in ("shot_size","camera_angle","camera_movement","visual_description","action_description","dialogue_excerpt","sound_notes","duration_seconds","status","reference_image_path")}
        return self.create_shot(source.project_id,source.scene_id,f"{source.title}（副本）",**fields)

    def delete_shot(self, shot_id):
        with session_scope(self.session_factory) as session:
            shot=session.get(StoryboardShot,shot_id)
            if shot: shot.deleted_at=datetime.now(timezone.utc); self._renumber(session,StoryboardShot,shot.project_id)

    def move_shot(self, shot_id, delta):
        shot=self.get_shot(shot_id); rows=self.list_shots(shot.project_id); index=next(i for i,x in enumerate(rows) if x.id==shot_id); target=max(0,min(len(rows)-1,index+delta))
        if target==index:return shot
        with session_scope(self.session_factory) as session:
            a=session.get(StoryboardShot,rows[index].id);b=session.get(StoryboardShot,rows[target].id);a.sequence_number,b.sequence_number=b.sequence_number,a.sequence_number;session.flush();return a

    def add_reference(self, project_id, file_path, scene_id=None, shot_id=None, **values):
        path=Path(file_path).resolve(); digest=sha256(path.read_bytes()).hexdigest() if path.exists() else None
        with session_scope(self.session_factory) as session:
            number=(session.scalar(select(func.max(SceneReference.sequence_number)).where(SceneReference.project_id==project_id,SceneReference.deleted_at.is_(None))) or 0)+1
            ref=SceneReference(project_id=project_id,scene_id=scene_id,shot_id=shot_id,file_path=str(path),title=values.pop("title",path.stem),sequence_number=number,file_hash=digest,file_missing=not path.exists(),**values)
            session.add(ref);session.flush();return ref

    def list_references(self, project_id):
        with session_scope(self.session_factory) as session:
            rows=list(session.scalars(select(SceneReference).where(SceneReference.project_id==project_id,SceneReference.deleted_at.is_(None)).order_by(SceneReference.sequence_number)))
            for row in rows: row.file_missing=not Path(row.file_path).exists()
            return rows

    def get_reference(self, reference_id):
        with session_scope(self.session_factory) as session: return session.get(SceneReference, reference_id)

    def set_reference_thumbnail(self, reference_id, thumbnail_path):
        with session_scope(self.session_factory) as session:
            ref=session.get(SceneReference,reference_id)
            if not ref: raise LookupError(reference_id)
            ref.thumbnail_path=thumbnail_path;ref.file_missing=not Path(ref.file_path).exists();session.flush();return ref

    @staticmethod
    def _renumber(session, model, project_id):
        rows=list(session.scalars(select(model).where(model.project_id==project_id,model.deleted_at.is_(None)).order_by(model.sequence_number,model.id)))
        for number,row in enumerate(rows,1): row.sequence_number=number
