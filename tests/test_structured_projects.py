from pathlib import Path
from sqlalchemy import select

from creator_workspace.db.models import Project, ProjectScene, StoryboardShot
from creator_workspace.db.session import session_scope
from creator_workspace.services.project_service import ProjectService
from creator_workspace.services.search_service import SearchService


def test_scene_crud_copy_order_soft_delete_restore(services):
    inbox, _jobs, _engine = services; service=ProjectService(inbox.session_factory); project=service.create("结构化短片")
    first=service.create_scene(project.id,"开场",location="厨房",dialogue_text="今天吃什么")
    second=service.create_scene(project.id,"结尾")
    copy=service.duplicate_scene(first.id); assert copy.title.endswith("（副本）")
    service.move_scene(copy.id,-1); assert [x.sequence_number for x in service.list_scenes(project.id)]==[1,2,3]
    service.delete_scene(second.id); assert second.id not in {x.id for x in service.list_scenes(project.id)}
    service.restore_scene(second.id); assert [x.sequence_number for x in service.list_scenes(project.id)]==[1,2,3]
    service.update_scene(first.id,action_text="拿起手机",status="ready"); assert service.get_scene(first.id).status=="ready"


def test_shot_scene_reference_and_project_search(services,tmp_path):
    inbox,_jobs,_engine=services;service=ProjectService(inbox.session_factory);search=SearchService(inbox.session_factory);project=service.create("雨夜项目");service.update(project.id,script_content="城市漫游自由稿")
    scene=service.create_scene(project.id,"电话亭",location="柏林",dialogue_text="独特对白关键词")
    shot=service.create_shot(project.id,scene.id,"雨滴特写",visual_description="霓虹倒影画面",reference_image_path="image.jpg")
    loose=service.create_shot(project.id,None,"未关联镜头"); assert loose.scene_id is None
    service.duplicate_shot(shot.id);service.move_shot(loose.id,-1);service.delete_shot(loose.id)
    image=tmp_path/"reference.jpg";image.write_bytes(b"reference-image")
    ref=service.add_reference(project.id,image,scene.id,shot.id,title="蓝色霓虹",tags="雨夜 城市")
    assert ref.file_hash and not service.list_references(project.id)[0].file_missing
    assert search.search("城市漫游",{"project"}).items[0].entity_id==project.id
    assert search.search("独特对白",{"scene"}).items[0].entity_id==scene.id
    assert shot.id in {x.entity_id for x in search.search("霓虹倒影",{"shot"}).items}
    assert search.search("雨夜 城市",{"reference"}).items[0].entity_id==ref.id


def test_project_hard_delete_cascades_scenes_and_shots(services):
    inbox,_jobs,_engine=services;service=ProjectService(inbox.session_factory);project=service.create("临时项目");scene=service.create_scene(project.id);service.create_shot(project.id,scene.id)
    with session_scope(inbox.session_factory) as session:session.delete(session.get(Project,project.id))
    with session_scope(inbox.session_factory) as session:
        assert list(session.scalars(select(ProjectScene)))==[];assert list(session.scalars(select(StoryboardShot)))==[]
