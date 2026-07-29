from creator_workspace.db.models import Idea, InboxItem, MediaAsset
from creator_workspace.db.session import session_scope
from creator_workspace.services.cloud_sync_service import CloudSyncService
from creator_workspace.services.project_service import ProjectService
from sqlalchemy import select
import json


def test_cloud_folder_round_trip_and_imports(services, tmp_path):
    inbox, _jobs, _engine = services
    projects = ProjectService(inbox.session_factory)
    project = projects.create("云端剧本")
    projects.update(project.id, script_content="初稿", storyboard_notes="中景", scene_reference_notes="蓝色")
    sync = CloudSyncService(inbox.session_factory)
    root = tmp_path / "OneDrive" / "CreatorWorkspace"
    report = sync.export_all(root)
    assert report.projects == 1
    manifest=json.loads((root/"projects"/f"project-{project.id}"/"manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"]==2 and "script.md" in manifest["file_hashes"]
    script = root / "projects" / f"project-{project.id}" / "script.md"
    script.write_text("手机端修改", encoding="utf-8")
    (root / "ideas" / "手机点子.md").write_text("新的点子", encoding="utf-8")
    (root / "inbox" / "随手记.txt").write_text("待整理内容", encoding="utf-8")
    (root / "references" / "场景.jpg").write_bytes(b"image-placeholder")
    imported = sync.import_all(root)
    assert imported.projects == 1 and imported.inbox == 1 and imported.references == 1
    assert projects.get(project.id).script_content == "手机端修改"
    sync.import_all(root)
    with session_scope(inbox.session_factory) as session:
        assert session.scalar(select(Idea).where(Idea.title == "手机点子"))
        assert len(list(session.scalars(select(InboxItem).where(InboxItem.title == "随手记")))) == 1
        assert len(list(session.scalars(select(MediaAsset)))) == 1
