from pathlib import Path

from PySide6.QtCore import Qt, Signal, QUrl, QSize, QThreadPool, QStandardPaths
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut, QImage, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
    QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)
from creator_workspace.ui.widgets import vertical_text_splitter


class ProjectsPage(QWidget):
    ai_requested = Signal(object)
    ai_finished = Signal(object)
    thumbnail_ready = Signal(object)

    def __init__(self, service, app_settings=None, gemini_client=None, job_service=None):
        super().__init__(); self.service=service; self.app_settings=app_settings; self.gemini_client=gemini_client; self.job_service=job_service
        self.current_project_id=None; self.current_scene_id=None; self.current_shot_id=None; self.projects=[]; self.scenes=[]; self.shots=[]; self.references=[]; self.tasks=[]
        root=QVBoxLayout(self); header=QHBoxLayout(); title=QLabel("Projects / 项目创作工作区"); title.setObjectName("pageTitle"); header.addWidget(title)
        self.search_edit=QLineEdit(); self.search_edit.setPlaceholderText("搜索项目")
        self.inside_search=QLineEdit(); self.inside_search.setPlaceholderText("搜索当前项目… Ctrl+F")
        self.new_button=QPushButton("新建项目"); self.archive_button=QPushButton("归档项目")
        header.addWidget(self.search_edit,1); header.addWidget(self.inside_search,1); header.addWidget(self.new_button); header.addWidget(self.archive_button); root.addLayout(header)
        outer=QSplitter(); self.table=QTableWidget(0,4); self.table.setHorizontalHeaderLabels(("项目","类型","状态","下一步")); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); outer.addWidget(self.table)
        detail=QWidget(); detail_box=QVBoxLayout(detail); self.tabs=QTabWidget(); self.workspace_tabs=self.tabs
        self._build_overview(); self._build_script(); self._build_scenes(); self._build_shots(); self._build_references(); self._build_tasks(); self._build_ai()
        detail_box.addWidget(self.tabs,1); self.save_button=QPushButton("保存当前内容（Ctrl+S）"); detail_box.addWidget(self.save_button)
        outer.addWidget(detail); outer.setSizes((430,1100)); root.addWidget(outer,1)
        self.new_button.clicked.connect(self.create_project); self.save_button.clicked.connect(self.save); self.archive_button.clicked.connect(self.archive)
        self.search_edit.textChanged.connect(self.refresh); self.inside_search.textChanged.connect(self.refresh_project_content); self.table.itemSelectionChanged.connect(self._selected)
        self._shortcuts=[]; self._shortcut("Ctrl+N",self.new_context_item); self._shortcut("Ctrl+D",self.duplicate_context_item); self._shortcut("Alt+Up",lambda:self.move_context_item(-1)); self._shortcut("Alt+Down",lambda:self.move_context_item(1)); self._shortcut("Delete",self.delete_context_item)
        self._thumbnail_pending=set(); self.ai_finished.connect(self._ai_finished); self.thumbnail_ready.connect(self._thumbnail_finished)
        if self.app_settings:
            view=self.app_settings.get("project_shot_view","table");index=self.shot_view.findData(view)
            if index>=0:self.shot_view.setCurrentIndex(index)
        self.refresh(); self._enabled(False)

    def _build_overview(self):
        page=QWidget(); box=QVBoxLayout(page); form=QFormLayout(); self.title_edit=QLineEdit(); self.type_combo=QComboBox(); self.type_combo.addItems(("video","short","documentary","series","other")); self.status_combo=QComboBox(); self.status_combo.addItems(("idea","planning","active","paused","completed","archived")); self.stage_edit=QLineEdit(); self.next_edit=QTextEdit(); self.blocker_edit=QTextEdit(); self.description_edit=QTextEdit()
        for label,widget in (("标题",self.title_edit),("类型",self.type_combo),("状态",self.status_combo),("当前阶段",self.stage_edit)): form.addRow(label,widget)
        box.addLayout(form); self.project_text_splitter=vertical_text_splitter([("下一步",self.next_edit),("阻碍",self.blocker_edit),("说明",self.description_edit)],[100,90,220]); box.addWidget(self.project_text_splitter,1); self.tabs.addTab(page,"项目概览")

    def _build_script(self):
        page=QWidget(); box=QVBoxLayout(page); modes=QHBoxLayout(); modes.addWidget(QLabel("自由稿与结构化场次并存；结构化内容不会覆盖自由稿。")); modes.addStretch(); self.scene_from_selection=QPushButton("将选中文本转为 Scene"); modes.addWidget(self.scene_from_selection); box.addLayout(modes); self.script_edit=QTextEdit(); self.script_edit.setPlaceholderText("自由剧本全文……"); self.storyboard_edit=QTextEdit(); self.storyboard_edit.setPlaceholderText("兼容保留：原有分镜设计文字"); box.addWidget(vertical_text_splitter([("自由剧本全文",self.script_edit),("原有分镜文字",self.storyboard_edit)],[500,160]),1); self.scene_from_selection.clicked.connect(self.create_scene_from_selection); self.tabs.addTab(page,"自由剧本")

    def _build_scenes(self):
        page=QWidget(); box=QVBoxLayout(page); actions=QHBoxLayout(); self.add_scene=QPushButton("新增"); self.copy_scene=QPushButton("复制"); self.delete_scene=QPushButton("删除"); self.restore_scene=QPushButton("恢复删除"); self.scene_up=QPushButton("上移"); self.scene_down=QPushButton("下移")
        for b in (self.add_scene,self.copy_scene,self.delete_scene,self.restore_scene,self.scene_up,self.scene_down):actions.addWidget(b)
        actions.addStretch(); box.addLayout(actions); split=QSplitter(); self.scene_table=QTableWidget(0,7); self.scene_table.setHorizontalHeaderLabels(("#","标题","地点","时间","状态","时长","镜头")); self.scene_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.scene_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); split.addWidget(self.scene_table)
        editor=QWidget(); form=QFormLayout(editor); self.scene_title=QLineEdit(); self.scene_type=QComboBox(); self.scene_type.addItems(("unspecified","interior","exterior","mixed")); self.scene_location=QLineEdit(); self.scene_time=QLineEdit(); self.scene_weather=QLineEdit(); self.scene_lighting=QLineEdit(); self.scene_characters=QLineEdit(); self.scene_status=QComboBox(); self.scene_status.addItems(("draft","ready","planned","shot","editing","completed","discarded")); self.scene_duration=QLineEdit()
        self.scene_purpose=QTextEdit(); self.scene_action=QTextEdit(); self.scene_dialogue=QTextEdit(); self.scene_voiceover=QTextEdit(); self.scene_sound=QTextEdit(); self.scene_notes=QTextEdit()
        for label,w in (("标题",self.scene_title),("内/外景",self.scene_type),("地点",self.scene_location),("时间",self.scene_time),("天气",self.scene_weather),("灯光",self.scene_lighting),("人物",self.scene_characters),("状态",self.scene_status),("预计秒数",self.scene_duration)):form.addRow(label,w)
        form.addRow(vertical_text_splitter([("场景目的",self.scene_purpose),("动作",self.scene_action),("对白",self.scene_dialogue),("旁白",self.scene_voiceover),("声音/音乐",self.scene_sound),("拍摄备注",self.scene_notes)],[70]*6)); split.addWidget(editor); split.setSizes((520,720)); box.addWidget(split,1); self.tabs.addTab(page,"Scenes / 场次")
        self.add_scene.clicked.connect(self.create_scene); self.copy_scene.clicked.connect(self.duplicate_scene); self.delete_scene.clicked.connect(self.remove_scene); self.restore_scene.clicked.connect(self.restore_last_scene); self.scene_up.clicked.connect(lambda:self.move_scene(-1)); self.scene_down.clicked.connect(lambda:self.move_scene(1)); self.scene_table.itemSelectionChanged.connect(self._scene_selected)

    def _build_shots(self):
        page=QWidget(); box=QVBoxLayout(page); actions=QHBoxLayout(); self.shot_view=QComboBox(); self.shot_view.addItem("表格视图","table"); self.shot_view.addItem("卡片视图","cards"); self.add_shot=QPushButton("新增镜头"); self.copy_shot=QPushButton("复制"); self.delete_shot=QPushButton("删除"); self.shot_up=QPushButton("上移"); self.shot_down=QPushButton("下移")
        for w in (self.shot_view,self.add_shot,self.copy_shot,self.delete_shot,self.shot_up,self.shot_down):actions.addWidget(w)
        actions.addStretch();box.addLayout(actions); split=QSplitter(); self.shot_views=QStackedWidget(); self.shot_table=QTableWidget(0,8); self.shot_table.setHorizontalHeaderLabels(("#","Scene","标题","景别","画面","动作","时长","状态")); self.shot_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self.shot_cards=QListWidget(); self.shot_cards.setViewMode(QListWidget.ViewMode.IconMode); self.shot_cards.setWordWrap(True); self.shot_cards.setGridSize(QSize(220,150)); self.shot_views.addWidget(self.shot_table); self.shot_views.addWidget(self.shot_cards); split.addWidget(self.shot_views)
        editor=QWidget(); form=QFormLayout(editor); self.shot_title=QLineEdit(); self.shot_scene=QComboBox(); self.shot_size=QComboBox(); self.shot_size.addItems(("unspecified","extreme_wide","wide","medium","medium_close","close_up","extreme_close_up","insert")); self.shot_angle=QLineEdit(); self.shot_movement=QLineEdit(); self.shot_status=QComboBox(); self.shot_status.addItems(("draft","planned","ready","shot","selected","discarded")); self.shot_duration=QLineEdit(); self.shot_image=QLineEdit(); self.shot_visual=QTextEdit(); self.shot_action=QTextEdit(); self.shot_dialogue=QTextEdit(); self.shot_sound=QTextEdit()
        for label,w in (("标题",self.shot_title),("关联 Scene",self.shot_scene),("景别",self.shot_size),("角度",self.shot_angle),("运动",self.shot_movement),("状态",self.shot_status),("时长秒",self.shot_duration),("参考图",self.shot_image)):form.addRow(label,w)
        form.addRow(vertical_text_splitter([("画面说明",self.shot_visual),("动作",self.shot_action),("台词",self.shot_dialogue),("声音",self.shot_sound)],[100]*4));split.addWidget(editor);split.setSizes((650,600));box.addWidget(split,1);self.tabs.addTab(page,"Storyboard / 分镜")
        self.shot_view.currentIndexChanged.connect(self._change_shot_view); self.add_shot.clicked.connect(self.create_shot); self.copy_shot.clicked.connect(self.duplicate_shot); self.delete_shot.clicked.connect(self.remove_shot); self.shot_up.clicked.connect(lambda:self.move_shot(-1)); self.shot_down.clicked.connect(lambda:self.move_shot(1)); self.shot_table.itemSelectionChanged.connect(self._shot_selected); self.shot_cards.itemSelectionChanged.connect(self._shot_card_selected)

    def _build_references(self):
        page=QWidget();box=QVBoxLayout(page);actions=QHBoxLayout();self.import_reference=QPushButton("导入图片");self.open_reference=QPushButton("打开原文件");self.open_reference_folder=QPushButton("打开位置");actions.addWidget(self.import_reference);actions.addWidget(self.open_reference);actions.addWidget(self.open_reference_folder);actions.addStretch();box.addLayout(actions);self.reference_gallery=QListWidget();self.reference_gallery.setViewMode(QListWidget.ViewMode.IconMode);self.reference_gallery.setGridSize(QSize(190,130));box.addWidget(self.reference_gallery,1);self.scene_reference_edit=QTextEdit();self.scene_reference_edit.setPlaceholderText("兼容保留：自由场景参考说明");box.addWidget(self.scene_reference_edit);self.tabs.addTab(page,"场景与参考资料")
        self.import_reference.clicked.connect(self.add_reference);self.open_reference.clicked.connect(self.open_selected_reference);self.open_reference_folder.clicked.connect(lambda:self.open_selected_reference(True))

    def _build_tasks(self):
        page=QWidget();box=QVBoxLayout(page);actions=QHBoxLayout();self.add_task_button=QPushButton("添加任务");self.toggle_task_button=QPushButton("切换完成");self.delete_task_button=QPushButton("删除任务");actions.addStretch();[actions.addWidget(x) for x in (self.add_task_button,self.toggle_task_button,self.delete_task_button)];box.addLayout(actions);self.task_table=QTableWidget(0,2);self.task_table.setHorizontalHeaderLabels(("任务","状态"));box.addWidget(self.task_table);self.tabs.addTab(page,"Tasks");self.add_task_button.clicked.connect(self.add_task);self.toggle_task_button.clicked.connect(self.toggle_task);self.delete_task_button.clicked.connect(self.delete_task)

    def _build_ai(self):
        page=QWidget();box=QVBoxLayout(page);box.addWidget(QLabel("AI 只会接收你明确勾选的内容，执行前可检查字符数。"));self.ai_checks=[]
        for text,key in (("项目概览","overview"),("自由剧本","script"),("全部 Scenes","scenes"),("选中的 Scene","selected_scene"),("全部 Shots","shots"),("选中的 Shot","selected_shot"),("参考资料说明","references")):
            c=QCheckBox(text);c.setProperty("contextKey",key);c.stateChanged.connect(self.update_ai_context);box.addWidget(c);self.ai_checks.append(c)
        self.ai_context_info=QLabel("未选择上下文");box.addWidget(self.ai_context_info);actions=QHBoxLayout();self.ai_summary=QPushButton("生成项目摘要");self.ai_gaps=QPushButton("检查内容缺口");actions.addWidget(self.ai_summary);actions.addWidget(self.ai_gaps);box.addLayout(actions);self.ai_output=QTextEdit();self.ai_output.setReadOnly(True);box.addWidget(self.ai_output,1);self.tabs.addTab(page,"AI 工具");self.ai_summary.clicked.connect(lambda:self.request_ai("summary"));self.ai_gaps.clicked.connect(lambda:self.request_ai("gaps"))

    def _shortcut(self,key,callback): s=QShortcut(QKeySequence(key),self);s.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut);s.activated.connect(callback);self._shortcuts.append(s)
    def refresh(self):
        q=self.search_edit.text().strip().casefold();rows=self.service.list_projects();self.projects=[p for p in rows if not q or q in " ".join((p.title,p.description or "",p.script_content or "")).casefold()];self.table.setRowCount(len(self.projects))
        for r,p in enumerate(self.projects):
            for c,v in enumerate((p.title,p.project_type,p.status,p.next_action or "")):self.table.setItem(r,c,QTableWidgetItem(str(v)))
    def show_project(self,project_id,scene_id=None,shot_id=None):
        p=self.service.get(project_id)
        if not p:return
        self.current_project_id=p.id;self.title_edit.setText(p.title);self.type_combo.setCurrentText(p.project_type);self.status_combo.setCurrentText(p.status);self.stage_edit.setText(p.current_stage or "");self.next_edit.setPlainText(p.next_action or "");self.blocker_edit.setPlainText(p.blocker or "");self.description_edit.setPlainText(p.description or "");self.script_edit.setPlainText(p.script_content or "");self.storyboard_edit.setPlainText(p.storyboard_notes or "");self.scene_reference_edit.setPlainText(p.scene_reference_notes or "");self._enabled(True);self.refresh_project_content()
        if scene_id:self.tabs.setCurrentIndex(2);self.select_scene(scene_id)
        if shot_id:self.tabs.setCurrentIndex(3);self.select_shot(shot_id)
    def refresh_project_content(self):
        if not self.current_project_id:return
        q=self.inside_search.text().strip().casefold();self.scenes=self.service.list_scenes(self.current_project_id);self.shots=self.service.list_shots(self.current_project_id);self.references=self.service.list_references(self.current_project_id);self.tasks=self.service.list_tasks(self.current_project_id)
        if q:self.scenes=[x for x in self.scenes if q in " ".join((x.title,x.location or "",x.action_text or "",x.dialogue_text or "")).casefold()];self.shots=[x for x in self.shots if q in " ".join((x.title,x.visual_description or "",x.action_description or "")).casefold()];self.references=[x for x in self.references if q in " ".join((x.title,x.description or "",x.tags or "",Path(x.file_path).name)).casefold()]
        self.refresh_scenes();self.refresh_shots();self.refresh_references();self.refresh_tasks();self.update_ai_context()
    def save(self):
        if not self.current_project_id:return
        self.service.update(self.current_project_id,title=self.title_edit.text(),description=self.description_edit.toPlainText(),project_type=self.type_combo.currentText(),status=self.status_combo.currentText(),current_stage=self.stage_edit.text(),next_action=self.next_edit.toPlainText(),blocker=self.blocker_edit.toPlainText(),script_content=self.script_edit.toPlainText(),storyboard_notes=self.storyboard_edit.toPlainText(),scene_reference_notes=self.scene_reference_edit.toPlainText());self.save_scene();self.save_shot();self.refresh()
    def create_project(self):p=self.service.create();self.refresh();self.show_project(p.id)
    def archive(self):
        if self.current_project_id and QMessageBox.question(self,"归档项目","将当前项目归档？")==QMessageBox.StandardButton.Yes:self.service.archive(self.current_project_id);self.current_project_id=None;self.refresh();self._enabled(False)
    def _selected(self):
        r=self.table.currentRow()
        if 0<=r<len(self.projects):self.show_project(self.projects[r].id)
    def refresh_scenes(self):
        self.scene_table.setRowCount(len(self.scenes));counts={s.id:0 for s in self.scenes}
        for shot in self.shots:
            if shot.scene_id in counts:counts[shot.scene_id]+=1
        for r,s in enumerate(self.scenes):
            for c,v in enumerate((s.sequence_number,s.title,s.location or "",s.time_of_day or "",s.status,s.estimated_duration_seconds or "",counts[s.id])):self.scene_table.setItem(r,c,QTableWidgetItem(str(v)))
        self.shot_scene.clear();self.shot_scene.addItem("未关联 Scene",None)
        for s in self.scenes:self.shot_scene.addItem(f"{s.sequence_number}. {s.title}",s.id)
    def _scene_selected(self):
        r=self.scene_table.currentRow()
        if 0<=r<len(self.scenes):self.load_scene(self.scenes[r])
    def load_scene(self,s):
        self.current_scene_id=s.id;self.scene_title.setText(s.title);self.scene_type.setCurrentText(s.scene_type);self.scene_location.setText(s.location or "");self.scene_time.setText(s.time_of_day or "");self.scene_weather.setText(s.weather or "");self.scene_lighting.setText(s.lighting or "");self.scene_characters.setText(s.characters or "");self.scene_status.setCurrentText(s.status);self.scene_duration.setText(str(s.estimated_duration_seconds or ""));self.scene_purpose.setPlainText(s.purpose or "");self.scene_action.setPlainText(s.action_text or "");self.scene_dialogue.setPlainText(s.dialogue_text or "");self.scene_voiceover.setPlainText(s.voiceover_text or "");self.scene_sound.setPlainText(s.sound_music_notes or "");self.scene_notes.setPlainText(s.shooting_notes or "")
    def save_scene(self):
        if self.current_scene_id:self.service.update_scene(self.current_scene_id,title=self.scene_title.text(),scene_type=self.scene_type.currentText(),location=self.scene_location.text(),time_of_day=self.scene_time.text(),weather=self.scene_weather.text(),lighting=self.scene_lighting.text(),characters=self.scene_characters.text(),purpose=self.scene_purpose.toPlainText(),action_text=self.scene_action.toPlainText(),dialogue_text=self.scene_dialogue.toPlainText(),voiceover_text=self.scene_voiceover.toPlainText(),sound_music_notes=self.scene_sound.toPlainText(),shooting_notes=self.scene_notes.toPlainText(),status=self.scene_status.currentText(),estimated_duration_seconds=self._number(self.scene_duration.text()))
    def create_scene(self):
        if self.current_project_id:self.save_scene();s=self.service.create_scene(self.current_project_id);self.refresh_project_content();self.select_scene(s.id)
    def create_scene_from_selection(self):
        text=self.script_edit.textCursor().selectedText().replace("\u2029","\n").strip()
        if not text:QMessageBox.information(self,"未选择文本","请先在自由剧本中选择要转换的文字。");return
        s=self.service.create_scene(self.current_project_id,text.splitlines()[0][:80],action_text=text);self.refresh_project_content();self.tabs.setCurrentIndex(2);self.select_scene(s.id)
    def duplicate_scene(self):
        if self.current_scene_id:self.service.duplicate_scene(self.current_scene_id);self.refresh_project_content()
    def remove_scene(self):
        ids=[self.scenes[i.row()].id for i in self.scene_table.selectionModel().selectedRows()]
        for value in ids:self.service.delete_scene(value)
        self.current_scene_id=None;self.refresh_project_content()
    def restore_last_scene(self):
        deleted=[x for x in self.service.list_scenes(self.current_project_id,True) if x.deleted_at]
        if deleted:self.service.restore_scene(deleted[-1].id);self.refresh_project_content()
    def move_scene(self,d):
        if self.current_scene_id:self.save_scene();self.service.move_scene(self.current_scene_id,d);self.refresh_project_content();self.select_scene(self.current_scene_id)
    def select_scene(self,id):
        for r,x in enumerate(self.scenes):
            if x.id==id:self.scene_table.selectRow(r);break
    def refresh_shots(self):
        scene_names={s.id:f"{s.sequence_number}. {s.title}" for s in self.scenes};self.shot_table.setRowCount(len(self.shots));self.shot_cards.clear()
        for r,s in enumerate(self.shots):
            vals=(s.sequence_number,scene_names.get(s.scene_id,"未关联"),s.title,s.shot_size,s.visual_description or "",s.action_description or "",s.duration_seconds or "",s.status)
            for c,v in enumerate(vals):self.shot_table.setItem(r,c,QTableWidgetItem(str(v)))
            item=QListWidgetItem(f"#{s.sequence_number}  {s.title}\n{s.shot_size} · {s.duration_seconds or 0}s · {s.status}\n{(s.visual_description or '')[:80]}");item.setData(Qt.ItemDataRole.UserRole,s.id);self.shot_cards.addItem(item)
    def _change_shot_view(self,index):self.shot_views.setCurrentIndex(index);self.app_settings and self.app_settings.set("project_shot_view",self.shot_view.currentData())
    def _shot_selected(self):
        r=self.shot_table.currentRow()
        if 0<=r<len(self.shots):self.load_shot(self.shots[r])
    def _shot_card_selected(self):
        item=self.shot_cards.currentItem()
        if item:self.select_shot(item.data(Qt.ItemDataRole.UserRole),load_only=True)
    def load_shot(self,s):
        self.current_shot_id=s.id;self.shot_title.setText(s.title);self.shot_scene.setCurrentIndex(max(0,self.shot_scene.findData(s.scene_id)));self.shot_size.setCurrentText(s.shot_size);self.shot_angle.setText(s.camera_angle or "");self.shot_movement.setText(s.camera_movement or "");self.shot_status.setCurrentText(s.status);self.shot_duration.setText(str(s.duration_seconds or ""));self.shot_image.setText(s.reference_image_path or "");self.shot_visual.setPlainText(s.visual_description or "");self.shot_action.setPlainText(s.action_description or "");self.shot_dialogue.setPlainText(s.dialogue_excerpt or "");self.shot_sound.setPlainText(s.sound_notes or "")
    def save_shot(self):
        if self.current_shot_id:self.service.update_shot(self.current_shot_id,title=self.shot_title.text(),scene_id=self.shot_scene.currentData(),shot_size=self.shot_size.currentText(),camera_angle=self.shot_angle.text(),camera_movement=self.shot_movement.text(),visual_description=self.shot_visual.toPlainText(),action_description=self.shot_action.toPlainText(),dialogue_excerpt=self.shot_dialogue.toPlainText(),sound_notes=self.shot_sound.toPlainText(),duration_seconds=self._number(self.shot_duration.text()),status=self.shot_status.currentText(),reference_image_path=self.shot_image.text())
    def create_shot(self):
        if self.current_project_id:self.save_shot();s=self.service.create_shot(self.current_project_id,self.current_scene_id);self.refresh_project_content();self.select_shot(s.id)
    def duplicate_shot(self):
        if self.current_shot_id:self.service.duplicate_shot(self.current_shot_id);self.refresh_project_content()
    def remove_shot(self):
        if self.current_shot_id:self.service.delete_shot(self.current_shot_id);self.current_shot_id=None;self.refresh_project_content()
    def move_shot(self,d):
        if self.current_shot_id:self.save_shot();self.service.move_shot(self.current_shot_id,d);self.refresh_project_content();self.select_shot(self.current_shot_id)
    def select_shot(self,id,load_only=False):
        for r,x in enumerate(self.shots):
            if x.id==id:
                self.load_shot(x)
                if not load_only:self.shot_table.selectRow(r)
                break
    def refresh_references(self):
        self.reference_gallery.clear()
        for r in self.references:
            item=QListWidgetItem(f"{r.title}\n{'离线' if r.file_missing else Path(r.file_path).name}\n{r.tags or ''}");item.setData(Qt.ItemDataRole.UserRole,r.id)
            if r.thumbnail_path and Path(r.thumbnail_path).exists():item.setIcon(QIcon(r.thumbnail_path))
            elif not r.file_missing:self._queue_thumbnail(r)
            self.reference_gallery.addItem(item)
    def _queue_thumbnail(self,ref):
        if ref.id in self._thumbnail_pending:return
        self._thumbnail_pending.add(ref.id);cache=Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))/"thumbnails";target=cache/f"reference-{ref.id}.jpg"
        def work():
            try:
                cache.mkdir(parents=True,exist_ok=True);image=QImage(ref.file_path)
                if image.isNull():raise ValueError("无法读取图片")
                image.scaled(320,240,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation).save(str(target),"JPG",85);self.thumbnail_ready.emit((ref.id,str(target),None))
            except Exception as exc:self.thumbnail_ready.emit((ref.id,None,exc))
        QThreadPool.globalInstance().start(work)
    def _thumbnail_finished(self,payload):
        ref_id,path,error=payload;self._thumbnail_pending.discard(ref_id)
        if path:
            self.service.set_reference_thumbnail(ref_id,path)
            for i in range(self.reference_gallery.count()):
                item=self.reference_gallery.item(i)
                if item.data(Qt.ItemDataRole.UserRole)==ref_id:item.setIcon(QIcon(path));break
    def add_reference(self):
        if not self.current_project_id:return
        files,_=QFileDialog.getOpenFileNames(self,"导入场景参考图","","图片 (*.png *.jpg *.jpeg *.webp *.gif *.bmp)")
        for file in files:self.service.add_reference(self.current_project_id,file,self.current_scene_id,self.current_shot_id)
        self.refresh_project_content()
    def open_selected_reference(self,folder=False):
        item=self.reference_gallery.currentItem()
        if not item:return
        ref=next((x for x in self.references if x.id==item.data(Qt.ItemDataRole.UserRole)),None)
        if ref:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ref.file_path).parent if folder else ref.file_path)))
    def refresh_tasks(self):
        self.task_table.setRowCount(len(self.tasks))
        for r,t in enumerate(self.tasks):self.task_table.setItem(r,0,QTableWidgetItem(t.title));self.task_table.setItem(r,1,QTableWidgetItem(t.status))
    def add_task(self):
        title,ok=QInputDialog.getText(self,"添加任务","任务标题")
        if ok and title.strip():self.service.create_task(self.current_project_id,title);self.refresh_project_content()
    def toggle_task(self):
        r=self.task_table.currentRow()
        if 0<=r<len(self.tasks):self.service.set_task_status(self.tasks[r].id,"done" if self.tasks[r].status!="done" else "todo");self.refresh_project_content()
    def delete_task(self):
        r=self.task_table.currentRow()
        if 0<=r<len(self.tasks):self.service.delete_task(self.tasks[r].id);self.refresh_project_content()
    def selected_context(self):
        parts=[]
        for check in self.ai_checks:
            if not check.isChecked():continue
            key=check.property("contextKey")
            if key=="overview":parts.append(f"项目：{self.title_edit.text()}\n简介：{self.description_edit.toPlainText()}\n阶段：{self.stage_edit.text()}\n下一步：{self.next_edit.toPlainText()}")
            elif key=="script":parts.append("自由剧本：\n"+self.script_edit.toPlainText())
            elif key in ("scenes","selected_scene"):
                rows=self.scenes if key=="scenes" else [x for x in self.scenes if x.id==self.current_scene_id];parts.extend(f"Scene {x.sequence_number} {x.title}\n地点：{x.location or ''}\n动作：{x.action_text or ''}\n对白：{x.dialogue_text or ''}" for x in rows)
            elif key in ("shots","selected_shot"):
                rows=self.shots if key=="shots" else [x for x in self.shots if x.id==self.current_shot_id];parts.extend(f"Shot {x.sequence_number} {x.title}\n画面：{x.visual_description or ''}\n动作：{x.action_description or ''}" for x in rows)
            elif key=="references":parts.extend(f"参考：{x.title} {x.description or ''} {x.tags or ''}" for x in self.references)
        return "\n\n".join(parts)
    def update_ai_context(self):
        text=self.selected_context();self.ai_context_info.setText(f"已选 {sum(x.isChecked() for x in self.ai_checks)} 项 · {len(text)} 字符 · 约 {(len(text)+3)//4} Token")
    def request_ai(self,action):
        context=self.selected_context()
        if not context:QMessageBox.information(self,"未选择上下文","请先明确勾选要发送的项目内容。");return
        if action=="gaps":
            gaps=[]
            for s in self.scenes:
                if not s.location or not s.time_of_day:gaps.append(f"Scene {s.sequence_number} 缺少地点或时间")
                if not (s.action_text or '').strip():gaps.append(f"Scene {s.sequence_number} 没有明确动作")
                if not any(x.scene_id==s.id for x in self.shots):gaps.append(f"Scene {s.sequence_number} 尚无 Shot")
            gaps += [f"Shot {x.sequence_number} 未关联 Scene" for x in self.shots if x.scene_id is None]
            if not self.next_edit.toPlainText().strip():gaps.append("项目缺少下一步行动")
            self.ai_output.setPlainText("内容缺口检查（只读建议）\n\n"+("\n".join("• "+x for x in gaps) if gaps else "未发现基础结构缺口。"))
        else:
            if not self.gemini_client or not self.gemini_client.configured:
                self.ai_output.setPlainText("尚未配置 Gemini。请先在 Settings 中配置；项目内容没有被发送。")
                return
            if QMessageBox.question(self,"确认发送 AI 上下文",f"将发送 {len(context)} 个字符（约 {(len(context)+3)//4} Token）。继续？")!=QMessageBox.StandardButton.Yes:return
            model=(self.app_settings.get("gemini_default_model","") if self.app_settings else "") or "gemini-2.5-flash"
            job=self.job_service.create("project_summary","project",self.current_project_id) if self.job_service else None
            self.ai_summary.setEnabled(False);self.ai_output.setPlainText("正在生成项目摘要…")
            prompt="请根据以下用户明确选择的项目上下文生成中文项目摘要。分为【项目已有信息】和【AI建议】两部分；包含创作方向、主体、核心场景、已有内容、制作阶段和下一步建议。不得虚构或修改项目。\n\n"+context
            def work():
                try:
                    if job:self.job_service.start(job.id)
                    value=self.gemini_client.generate_text(model,prompt,task_type="project_summary")
                    if job:self.job_service.complete(job.id)
                    self.ai_finished.emit((value,None))
                except Exception as exc:
                    if job:self.job_service.fail(job.id,str(exc))
                    self.ai_finished.emit((None,exc))
            QThreadPool.globalInstance().start(work)
    def _ai_finished(self,payload):
        value,error=payload;self.ai_summary.setEnabled(True);self.ai_output.setPlainText(str(error) if error else value)
    def new_context_item(self):
        if self.tabs.currentIndex()==2:self.create_scene()
        elif self.tabs.currentIndex()==3:self.create_shot()
        else:self.create_project()
    def duplicate_context_item(self):
        if self.tabs.currentIndex()==2:self.duplicate_scene()
        elif self.tabs.currentIndex()==3:self.duplicate_shot()
    def move_context_item(self,d):
        if self.tabs.currentIndex()==2:self.move_scene(d)
        elif self.tabs.currentIndex()==3:self.move_shot(d)
    def delete_context_item(self):
        if self.tabs.currentIndex()==2:self.remove_scene()
        elif self.tabs.currentIndex()==3:self.remove_shot()
    @staticmethod
    def _number(text):
        try:return int(text)
        except ValueError:return None
    def _enabled(self,enabled):
        for w in (self.tabs,self.save_button,self.archive_button):w.setEnabled(enabled)
