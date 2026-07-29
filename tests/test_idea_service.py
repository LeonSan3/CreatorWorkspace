from creator_workspace.services.idea_service import IdeaService


def test_convert_inbox_to_idea_and_prevent_duplicate(services):
    inbox, _jobs, engine = services
    ideas = IdeaService(inbox.session_factory)
    item = inbox.create_text("雨天 Vlog", "记录雨天城市散步")
    inbox.save_summary(item.id, "记录一段雨天城市散步。")
    idea, created = ideas.convert_from_inbox(item.id)
    duplicate, created_again = ideas.convert_from_inbox(item.id)
    assert created is True
    assert created_again is False
    assert duplicate.id == idea.id
    assert idea.content == "记录雨天城市散步"
    assert idea.summary == "记录一段雨天城市散步。"
    assert idea.source_inbox_item_id == item.id
    assert inbox.get(item.id).status == "converted_to_idea"


def test_update_and_archive_idea(services):
    inbox, _jobs, _engine = services
    ideas = IdeaService(inbox.session_factory)
    item = inbox.create_text("初始标题", "正文")
    idea, _ = ideas.convert_from_inbox(item.id)
    updated = ideas.update(idea.id, title="新标题", content="新正文", summary="摘要", status="active")
    assert updated.title == "新标题"
    assert ideas.archive(idea.id).status == "archived"
