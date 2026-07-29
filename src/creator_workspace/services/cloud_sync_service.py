from __future__ import annotations

import re
import json
from datetime import datetime, timezone
from hashlib import sha256
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select

from creator_workspace.db.models import Idea, InboxItem, MediaAsset, Project, ProjectScene, StoryboardShot, SceneReference
from creator_workspace.db.session import session_scope


@dataclass
class SyncReport:
    projects: int = 0
    ideas: int = 0
    inbox: int = 0
    references: int = 0
    errors: list[str] = field(default_factory=list)

    def summary(self) -> str:
        text = f"项目 {self.projects} · Ideas {self.ideas} · Inbox {self.inbox} · 参考图 {self.references}"
        return text + (f" · 错误 {len(self.errors)}" if self.errors else "")


class CloudSyncService:
    """Explicit file exchange with a OneDrive/Google Drive Desktop synced folder."""

    IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

    def __init__(self, session_factory):
        self.session_factory = session_factory

    @staticmethod
    def _root(path: str | Path) -> Path:
        root = Path(path).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        for name in ("projects", "ideas", "inbox", "references"):
            (root / name).mkdir(exist_ok=True)
        return root

    @staticmethod
    def _write(path: Path, value: str) -> None:
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(value or "", encoding="utf-8")
        temp.replace(path)

    def export_all(self, path: str | Path) -> SyncReport:
        root, report = self._root(path), SyncReport()
        with session_scope(self.session_factory) as session:
            for project in session.scalars(select(Project)):
                folder = root / "projects" / f"project-{project.id}"
                folder.mkdir(exist_ok=True); (folder/"scenes").mkdir(exist_ok=True); (folder/"storyboard").mkdir(exist_ok=True); (folder/"references").mkdir(exist_ok=True)
                self._write(folder / "title.txt", project.title)
                self._write(folder / "project.md", f"# {project.title}\n\n{project.description or ''}\n\n## 下一步\n{project.next_action or ''}")
                self._write(folder / "script.md", project.script_content or "")
                self._write(folder / "storyboard.md", project.storyboard_notes or "")
                self._write(folder / "scene-references.md", project.scene_reference_notes or "")
                scenes=list(session.scalars(select(ProjectScene).where(ProjectScene.project_id==project.id,ProjectScene.deleted_at.is_(None)).order_by(ProjectScene.sequence_number)))
                shots=list(session.scalars(select(StoryboardShot).where(StoryboardShot.project_id==project.id,StoryboardShot.deleted_at.is_(None)).order_by(StoryboardShot.sequence_number)))
                refs=list(session.scalars(select(SceneReference).where(SceneReference.project_id==project.id,SceneReference.deleted_at.is_(None)).order_by(SceneReference.sequence_number)))
                exported=[]
                for scene in scenes:
                    relative=Path("scenes")/f"{scene.sequence_number:03d}-scene-{scene.id}.md"; body=f"# {scene.title}\n\nscene_id: {scene.id}\ntype: {scene.scene_type}\nlocation: {scene.location or ''}\ntime: {scene.time_of_day or ''}\nstatus: {scene.status}\n\n## Purpose\n{scene.purpose or ''}\n\n## Action\n{scene.action_text or ''}\n\n## Dialogue\n{scene.dialogue_text or ''}\n\n## Voiceover\n{scene.voiceover_text or ''}\n\n## Sound / Music\n{scene.sound_music_notes or ''}\n\n## Shooting Notes\n{scene.shooting_notes or ''}";self._write(folder/relative,body);exported.append(relative)
                scene_seq={x.id:x.sequence_number for x in scenes}
                for shot in shots:
                    relative=Path("storyboard")/f"{scene_seq.get(shot.scene_id,0):03d}-{shot.sequence_number:03d}-shot-{shot.id}.md";body=f"# {shot.title}\n\nshot_id: {shot.id}\nscene_id: {shot.scene_id or ''}\nshot_size: {shot.shot_size}\nstatus: {shot.status}\nduration_seconds: {shot.duration_seconds or ''}\nreference_image_path: {shot.reference_image_path or ''}\n\n## Visual\n{shot.visual_description or ''}\n\n## Action\n{shot.action_description or ''}\n\n## Dialogue\n{shot.dialogue_excerpt or ''}\n\n## Sound\n{shot.sound_notes or ''}";self._write(folder/relative,body);exported.append(relative)
                ref_index=[]
                for ref in refs:ref_index.append({"id":ref.id,"title":ref.title,"file_path":ref.file_path,"scene_id":ref.scene_id,"shot_id":ref.shot_id,"tags":ref.tags,"file_hash":ref.file_hash,"file_missing":ref.file_missing})
                ref_file=Path("references")/"index.json";self._write(folder/ref_file,json.dumps(ref_index,ensure_ascii=False,indent=2));exported.extend([Path("project.md"),Path("script.md"),Path("storyboard.md"),Path("scene-references.md"),ref_file])
                hashes={str(x).replace('\\','/'):sha256((folder/x).read_bytes()).hexdigest() for x in exported}
                manifest={"schema_version":2,"project_id":project.id,"exported_at":datetime.now(timezone.utc).isoformat(),"project_updated_at":project.updated_at.isoformat() if project.updated_at else None,"file_hashes":hashes}
                self._write(folder/"manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2))
                report.projects += 1
            for idea in session.scalars(select(Idea).where(Idea.status != "discarded")):
                self._write(root / "ideas" / f"idea-{idea.id}.md", f"# {idea.title}\n\n{idea.content or ''}")
                report.ideas += 1
        return report

    def import_all(self, path: str | Path) -> SyncReport:
        root, report = self._root(path), SyncReport()
        with session_scope(self.session_factory) as session:
            for folder in (root / "projects").glob("project-*"):
                manifest_file=folder/"manifest.json"
                if manifest_file.exists():
                    schema=json.loads(manifest_file.read_text(encoding="utf-8-sig")).get("schema_version")
                    if schema not in (1,2): report.errors.append(f"{folder.name}: 未知 schema_version {schema}"); continue
                match = re.fullmatch(r"project-(\d+)", folder.name)
                project = session.get(Project, int(match.group(1))) if match else None
                if not project:
                    continue
                mapping = {"script.md": "script_content", "storyboard.md": "storyboard_notes", "scene-references.md": "scene_reference_notes"}
                for filename, field_name in mapping.items():
                    file = folder / filename
                    if file.exists(): setattr(project, field_name, file.read_text(encoding="utf-8-sig"))
                title_file = folder / "title.txt"
                if title_file.exists() and title_file.read_text(encoding="utf-8-sig").strip(): project.title = title_file.read_text(encoding="utf-8-sig").strip()
                report.projects += 1
            existing_idea_titles = {x for x in session.scalars(select(Idea.title))}
            for file in list((root / "ideas").glob("*.md")) + list((root / "ideas").glob("*.txt")):
                text = file.read_text(encoding="utf-8-sig"); lines = text.splitlines()
                title = (lines[0][2:] if lines and lines[0].startswith("# ") else file.stem).strip()
                body = "\n".join(lines[1:]).strip() if lines and lines[0].startswith("# ") else text
                match = re.fullmatch(r"idea-(\d+)\.(?:md|txt)", file.name, re.I)
                idea = session.get(Idea, int(match.group(1))) if match else None
                if idea: idea.title, idea.content = title, body
                elif title not in existing_idea_titles:
                    session.add(Idea(title=title, content=body, status="active")); existing_idea_titles.add(title)
                else: continue
                report.ideas += 1
            existing_inbox_titles = {x for x in session.scalars(select(InboxItem.title))}
            for file in list((root / "inbox").glob("*.md")) + list((root / "inbox").glob("*.txt")):
                if file.stem in existing_inbox_titles: continue
                session.add(InboxItem(content_type="text", title=file.stem, raw_text=file.read_text(encoding="utf-8-sig"), source="cloud_folder", status="unprocessed", transcription_status="not_requested", analysis_status="not_requested"))
                existing_inbox_titles.add(file.stem); report.inbox += 1
            existing_paths = {x for x in session.scalars(select(MediaAsset.path))}
            for file in (root / "references").rglob("*"):
                absolute = str(file.resolve())
                if file.is_file() and file.suffix.lower() in self.IMAGE_SUFFIXES and absolute not in existing_paths:
                    session.add(MediaAsset(media_type="image", path=absolute, source_index_path=str(file.relative_to(root)), is_offline=0))
                    existing_paths.add(absolute); report.references += 1
        return report
