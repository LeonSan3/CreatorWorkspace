from creator_workspace.services.project_service import ProjectService


def test_project_and_task_workflow(services):
    inbox, _jobs, _engine = services
    service = ProjectService(inbox.session_factory)
    project = service.create("短片项目")
    service.update(project.id, status="active", project_type="short", current_stage="剪辑", next_action="完成粗剪", description="城市观察", script_content="第一场", storyboard_notes="全景", scene_reference_notes="雨夜")
    loaded = service.get(project.id)
    assert loaded.status == "active" and loaded.next_action == "完成粗剪"
    assert (loaded.script_content, loaded.storyboard_notes, loaded.scene_reference_notes) == ("第一场", "全景", "雨夜")
    task = service.create_task(project.id, "整理素材")
    assert service.set_task_status(task.id, "done").status == "done"
    assert len(service.list_tasks(project.id)) == 1
    service.delete_task(task.id)
    assert service.list_tasks(project.id) == []
    service.archive(project.id)
    assert service.list_projects() == []
