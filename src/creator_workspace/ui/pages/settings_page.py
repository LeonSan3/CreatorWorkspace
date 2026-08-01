from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Signal, QThreadPool
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget, QFileDialog, QScrollArea,
    QSizePolicy, QFrame, QDialog, QDialogButtonBox, QTabWidget, QTextBrowser,
)

from creator_workspace.core.config import Settings
from creator_workspace.services.database_sync_service import update_env_paths
from creator_workspace.ui.theme_manager import ThemeManager


class SettingsPage(QWidget):
    MODES = (("跟随系统", "system"), ("浅色", "light"), ("深色", "dark"))
    gemini_result = Signal(object)

    def __init__(
        self, theme_manager: ThemeManager, settings: Settings,
        app_settings=None, secret_store=None, gemini_client=None, search_service=None,
        job_service=None, cloud_sync_service=None, database_sync_service=None,
    ):
        super().__init__()
        self.theme_manager = theme_manager
        self.app_settings = app_settings
        self.secret_store = secret_store
        self.gemini_client = gemini_client
        self.search_service = search_service
        self.job_service = job_service
        self.cloud_sync_service = cloud_sync_service
        self.database_sync_service = database_sync_service
        self.settings = settings
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        scroll.setWidget(content)
        outer_layout.addWidget(scroll)
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        appearance = QGroupBox("Appearance / 外观")
        form = QFormLayout(appearance)
        self.theme_combo = QComboBox()
        for label, value in self.MODES: self.theme_combo.addItem(label, value)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(theme_manager.mode)))
        form.addRow("主题", self.theme_combo)
        layout.addWidget(appearance)

        ai = QGroupBox("AI / Gemini")
        ai_form = QFormLayout(ai)
        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("已保存的 Key 不会显示；输入新 Key 可替换")
        self.show_key_button = QPushButton("显示")
        key_row.addWidget(self.api_key_edit, 1); key_row.addWidget(self.show_key_button)
        ai_form.addRow("API Key", key_row)
        key_actions = QHBoxLayout()
        self.save_key_button = QPushButton("安全保存")
        self.delete_key_button = QPushButton("删除 Key")
        self.test_button = QPushButton("测试连接")
        self.models_button = QPushButton("刷新可用模型")
        for button in (self.save_key_button, self.delete_key_button, self.test_button, self.models_button): key_actions.addWidget(button)
        key_actions.addStretch()
        ai_form.addRow("操作", key_actions)
        self.ai_status = QLabel("未配置")
        self.ai_status.setProperty("role", "secondary")
        ai_form.addRow("状态", self.ai_status)
        self.default_model = self._model_combo()
        self.summary_model = self._model_combo(inherit=True)
        self.segmentation_model = self._model_combo(inherit=True)
        self.title_model = self._model_combo(inherit=True)
        ai_form.addRow("默认文本模型", self.default_model)
        ai_form.addRow("摘要模型", self.summary_model)
        ai_form.addRow("长笔记拆分模型", self.segmentation_model)
        ai_form.addRow("标题生成模型", self.title_model)
        self.save_models_button = QPushButton("保存模型配置")
        self.save_models_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        ai_form.addRow("", self.save_models_button)
        layout.addWidget(ai)

        transcription = QGroupBox("Audio transcription / 音频转写")
        transcription_form = QFormLayout(transcription)
        self.transcription_provider = QComboBox()
        for label, value in (("本机 Faster Whisper", "local"), ("Gemini API", "gemini"), ("OpenAI API", "openai")):
            self.transcription_provider.addItem(label, value)
        self.local_transcription_model = QComboBox()
        for model in ("tiny", "base", "small", "medium", "large-v3", "turbo"):
            self.local_transcription_model.addItem(model, model)
        self.gemini_transcription_model = QComboBox(); self.gemini_transcription_model.setEditable(True)
        self.openai_transcription_model = QComboBox()
        for model in ("gpt-4o-mini-transcribe", "gpt-4o-transcribe", "gpt-4o-transcribe-diarize", "whisper-1"):
            self.openai_transcription_model.addItem(model, model)
        openai_key_row = QHBoxLayout()
        self.openai_key_edit = QLineEdit(); self.openai_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.openai_key_edit.setPlaceholderText("已保存的 Key 不显示；输入新 Key 可替换")
        self.save_openai_key_button = QPushButton("安全保存")
        self.delete_openai_key_button = QPushButton("删除 Key")
        openai_key_row.addWidget(self.openai_key_edit, 1); openai_key_row.addWidget(self.save_openai_key_button); openai_key_row.addWidget(self.delete_openai_key_button)
        self.save_transcription_settings_button = QPushButton("保存转写配置")
        self.transcription_status_label = QLabel("批量转写会使用这里选择的引擎；本机模式无需上传音频。")
        self.transcription_status_label.setWordWrap(True)
        transcription_form.addRow("转写引擎", self.transcription_provider)
        transcription_form.addRow("本机模型", self.local_transcription_model)
        transcription_form.addRow("Gemini 模型", self.gemini_transcription_model)
        transcription_form.addRow("OpenAI 模型", self.openai_transcription_model)
        transcription_form.addRow("OpenAI API Key", openai_key_row)
        transcription_form.addRow("", self.save_transcription_settings_button)
        transcription_form.addRow("说明", self.transcription_status_label)
        layout.addWidget(transcription)

        maintenance = QGroupBox("Search / 检索维护")
        maintenance_form = QFormLayout(maintenance)
        self.reindex_button = QPushButton("重建搜索索引")
        self.reindex_status = QLabel("索引由数据库自动同步")
        maintenance_form.addRow(self.reindex_button, self.reindex_status)
        layout.addWidget(maintenance)

        database_sync = QGroupBox("Database storage & sync / 数据库存储与同步")
        database_form = QFormLayout(database_sync)
        database_row = QHBoxLayout()
        self.database_path = QLineEdit(str(settings.database_path.resolve()))
        self.database_browse = QPushButton("选择…")
        database_row.addWidget(self.database_path, 1)
        database_row.addWidget(self.database_browse)
        database_form.addRow("本地数据库", database_row)
        database_form.addRow("默认路径", QLabel(str((settings.data_dir / "database" / "creator_workspace.db").resolve())))
        sync_row = QHBoxLayout()
        self.database_sync_path = QLineEdit(
            str(settings.database_sync_dir.resolve()) if settings.database_sync_dir else ""
        )
        self.database_sync_path.setPlaceholderText("例如 Google Drive/CreatorWorkspace")
        self.database_sync_browse = QPushButton("选择…")
        sync_row.addWidget(self.database_sync_path, 1)
        sync_row.addWidget(self.database_sync_browse)
        database_form.addRow("云盘同步目录", sync_row)
        database_actions = QHBoxLayout()
        self.database_configure = QPushButton("Configure / 保存路径")
        self.database_push = QPushButton("Push 本地 → 云端")
        self.database_pull = QPushButton("Pull 云端 → 本地")
        self.database_sync = QPushButton("双向同步")
        for button in (self.database_configure, self.database_sync, self.database_push, self.database_pull):
            database_actions.addWidget(button)
        database_actions.addStretch()
        database_form.addRow("操作", database_actions)
        self.database_sync_status = QLabel("Push/Pull 同步完整数据库；Pull 前会自动备份本地数据库")
        self.database_sync_status.setWordWrap(True)
        database_form.addRow("状态", self.database_sync_status)
        layout.addWidget(database_sync)

        cloud = QGroupBox("Cloud folder sync / 云盘文件夹同步")
        cloud_form = QFormLayout(cloud)
        self.cloud_provider = QComboBox()
        for label, value in (("OneDrive", "onedrive"), ("Google Drive", "google_drive"), ("其他同步目录", "custom")):
            self.cloud_provider.addItem(label, value)
        path_row = QHBoxLayout(); self.cloud_path = QLineEdit(); self.cloud_path.setPlaceholderText("选择已由云盘客户端同步的本地文件夹")
        self.cloud_browse = QPushButton("选择…"); path_row.addWidget(self.cloud_path, 1); path_row.addWidget(self.cloud_browse)
        cloud_form.addRow("服务", self.cloud_provider); cloud_form.addRow("本地同步目录", path_row)
        cloud_actions = QHBoxLayout(); self.cloud_save = QPushButton("保存配置"); self.cloud_import = QPushButton("从云盘导入"); self.cloud_export = QPushButton("导出到云盘")
        for button in (self.cloud_save, self.cloud_import, self.cloud_export): cloud_actions.addWidget(button)
        cloud_actions.addStretch()
        cloud_form.addRow("操作", cloud_actions)
        self.cloud_status = QLabel("手动导入/导出；不会自动覆盖内容")
        cloud_form.addRow("状态", self.cloud_status); layout.addWidget(cloud)
        environment = QGroupBox("Local configuration / 本地配置")
        env_form = QFormLayout(environment)
        env_form.addRow("数据目录", QLabel(str(settings.data_dir.resolve())))
        env_form.addRow("Whisper 模型", QLabel(settings.whisper_model_size))
        layout.addWidget(environment)
        self.manual_button = QPushButton("打开使用者手册")
        self.manual_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.manual_button)
        layout.addStretch()

        self.theme_combo.currentIndexChanged.connect(self._theme_selected)
        self.show_key_button.clicked.connect(self._toggle_key)
        self.save_key_button.clicked.connect(self._save_key)
        self.delete_key_button.clicked.connect(self._delete_key)
        self.test_button.clicked.connect(lambda: self._run_gemini("test"))
        self.models_button.clicked.connect(lambda: self._run_gemini("models"))
        self.save_models_button.clicked.connect(self._save_models)
        self.save_openai_key_button.clicked.connect(self._save_openai_key)
        self.delete_openai_key_button.clicked.connect(self._delete_openai_key)
        self.save_transcription_settings_button.clicked.connect(self._save_transcription_settings)
        self.manual_button.clicked.connect(self._show_user_manual)
        self.reindex_button.clicked.connect(self._reindex)
        self.database_browse.clicked.connect(self._browse_database_file)
        self.database_sync_browse.clicked.connect(self._browse_database_sync_folder)
        self.database_configure.clicked.connect(self._configure_database_paths)
        self.database_push.clicked.connect(self._push_database)
        self.database_pull.clicked.connect(self._pull_database)
        self.database_sync.clicked.connect(self._sync_database)
        self.cloud_browse.clicked.connect(self._browse_cloud_folder)
        self.cloud_save.clicked.connect(self._save_cloud_config)
        self.cloud_import.clicked.connect(lambda: self._run_cloud_sync("sync_import"))
        self.cloud_export.clicked.connect(lambda: self._run_cloud_sync("sync_export"))
        self.gemini_result.connect(self._gemini_finished)
        self._load_state(settings.gemini_model)
        self._load_transcription_state()
        if self.app_settings:
            self.cloud_path.setText(self.app_settings.get("cloud_sync_path", "") or "")
            index = self.cloud_provider.findData(self.app_settings.get("cloud_sync_provider", "onedrive"))
            if index >= 0: self.cloud_provider.setCurrentIndex(index)
        if not self.cloud_sync_service:
            self.cloud_import.setEnabled(False); self.cloud_export.setEnabled(False)
        if not self.database_sync_service:
            self.database_push.setEnabled(False); self.database_pull.setEnabled(False); self.database_sync.setEnabled(False)
        self._compact_action_buttons()

    @staticmethod
    def _model_combo(inherit=False):
        combo = QComboBox(); combo.setEditable(True)
        if inherit: combo.addItem("使用默认模型", "__default__")
        return combo

    def _load_state(self, fallback_model: str) -> None:
        if not self.app_settings or not self.secret_store:
            for widget in (self.api_key_edit, self.save_key_button, self.delete_key_button, self.test_button, self.models_button, self.save_models_button): widget.setEnabled(False)
            self.ai_status.setText("配置服务不可用")
            return
        configured = bool(self.secret_store.get("gemini_api_key"))
        storage = "Windows 凭据管理器" if self.secret_store.persistent else "仅本次会话"
        self.ai_status.setText(f"已配置 · {storage} · 尚未验证" if configured else f"未配置 · {storage}")
        values = (
            (self.default_model, "gemini_default_model", fallback_model),
            (self.summary_model, "gemini_summary_model", "__default__"),
            (self.segmentation_model, "gemini_segmentation_model", "__default__"),
            (self.title_model, "gemini_title_model", "__default__"),
        )
        for combo, key, default in values:
            value = self.app_settings.get(key, default) or default
            index = combo.findData(value)
            if index >= 0: combo.setCurrentIndex(index)
            else: combo.setEditText(value)

    def _load_transcription_state(self):
        if not self.app_settings or not self.secret_store:
            for widget in (self.transcription_provider, self.local_transcription_model, self.gemini_transcription_model, self.openai_transcription_model, self.openai_key_edit, self.save_openai_key_button, self.delete_openai_key_button, self.save_transcription_settings_button):
                widget.setEnabled(False)
            return
        values = (
            (self.transcription_provider, "transcription_provider", "local"),
            (self.local_transcription_model, "local_transcription_model", self.settings.whisper_model_size),
            (self.openai_transcription_model, "openai_transcription_model", "gpt-4o-mini-transcribe"),
        )
        for combo, key, default in values:
            index = combo.findData(self.app_settings.get(key, default) or default)
            if index >= 0:
                combo.setCurrentIndex(index)
        gemini_model = self.app_settings.get("gemini_transcription_model", "") or self.app_settings.get("gemini_default_model", self.settings.gemini_model)
        self.gemini_transcription_model.setEditText(gemini_model)
        configured = "已配置" if self.secret_store.get("openai_api_key") else "未配置"
        self.transcription_status_label.setText(f"OpenAI Key：{configured}。批量转写会使用当前保存的引擎；本机模式不会上传音频。")

    def _save_openai_key(self):
        key = self.openai_key_edit.text().strip()
        if not key:
            return
        try:
            self.secret_store.set("openai_api_key", key)
            self.openai_key_edit.clear()
            self.transcription_status_label.setText("OpenAI API Key 已安全保存，尚未发起计费请求验证。")
        except Exception as exc:
            QMessageBox.warning(self, "无法保存 OpenAI Key", str(exc))

    def _delete_openai_key(self):
        self.secret_store.delete("openai_api_key")
        self.openai_key_edit.clear()
        self.transcription_status_label.setText("OpenAI API Key 已删除。")

    def _save_transcription_settings(self):
        if not self.app_settings:
            return
        values = {
            "transcription_provider": self.transcription_provider.currentData(),
            "local_transcription_model": self.local_transcription_model.currentData(),
            "gemini_transcription_model": self.gemini_transcription_model.currentText().strip(),
            "openai_transcription_model": self.openai_transcription_model.currentData(),
        }
        for key, value in values.items():
            if value:
                self.app_settings.set(key, value)
        self.transcription_status_label.setText("转写配置已保存；之后新提交的任务会使用该配置。")

    def _show_user_manual(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Creator Workspace 使用者手册")
        dialog.resize(900, 680)
        layout = QVBoxLayout(dialog)
        tabs = QTabWidget()
        pages = {
            "快速开始": """<h2>快速开始</h2><p>Inbox 用于收集原始文本和录音；Long Notes 用于拆分长笔记；Ideas 用于保存审核后可发展的创作资产；Projects 用于剧本、场景、分镜与素材。</p><ol><li>先导入原始内容。</li><li>对录音转写，对长笔记拆分并审核。</li><li>将成熟内容转为 Idea。</li><li>Inbox 和 Long Notes 默认只显示待处理内容；可切换到“已转 Idea/已完成”检查来源并清理。</li></ol>""",
            "导入与管理": """<h2>导入</h2><p>Inbox 的“批量导入文件夹”会递归读取 MP3、WAV、M4A、FLAC、AAC、OGG、OPUS、WMA、AIFF，以及 TXT、MD、MARKDOWN。其他格式会安全跳过，不会修改源文件。</p><p>列表支持多选、筛选和按类型/标题/状态排序。音频可在内置播放器中点击或拖动进度，也可交给 Windows 默认播放器打开。</p>""",
            "转写": """<h2>音频转写</h2><p>在设置中选择本机 Faster Whisper、Gemini API 或 OpenAI API。tiny/base 较快，medium/large-v3 更重；云端服务可能产生费用并会上传音频。</p><p>在 Inbox 多选音频后点击“批量转写”。任务进度与错误可在 Jobs 查看。保存新配置后，新提交的任务才使用它。</p>""",
            "笔记与创作": """<h2>笔记、图片与项目</h2><p>TXT/Markdown 可进入 Inbox 或 Long Notes。Ideas 可按来源类型整理。Projects 中可维护剧本正文、场景、分镜和参考素材。图片目前作为项目参考素材管理，不会自动进行图像理解。</p>""",
            "备份与同步": """<h2>备份与同步</h2><p>数据库同步保存全部结构化内容；云盘文件夹同步用于导入/导出普通文件。执行 Pull 前会自动备份本地数据库。若两端都修改过，先使用“比较并合并两个版本”，确认后再采用合并结果。</p><p>Google Drive、OneDrive 等应先由各自桌面客户端同步到本机，再在这里选择对应本地目录。</p>""",
            "快捷键": """<h2>常用操作</h2><ul><li>Delete：删除当前选择</li><li>Enter：进入主要编辑区</li><li>Space：播放/暂停选中音频</li><li>Ctrl+T：开始转写</li><li>Ctrl+K：全局搜索</li><li>Ctrl + 鼠标滚轮：调整文本阅读字号</li></ul>""",
        }
        for title, html in pages.items():
            browser = QTextBrowser(); browser.setHtml(html); tabs.addTab(browser, title)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(tabs, 1); layout.addWidget(buttons)
        dialog.exec()

    def _toggle_key(self):
        visible = self.api_key_edit.echoMode() == QLineEdit.EchoMode.Normal
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password if visible else QLineEdit.EchoMode.Normal)
        self.show_key_button.setText("显示" if visible else "隐藏")

    def _save_key(self):
        key = self.api_key_edit.text().strip()
        if not key: return
        try:
            self.secret_store.set("gemini_api_key", key)
            self.app_settings.set("gemini_key_configured", "true")
            self.app_settings.delete("gemini_key_last_verified_at")
            self.api_key_edit.clear()
            storage = "Windows 凭据管理器" if self.secret_store.persistent else "仅本次会话（未写入数据库）"
            self.ai_status.setText(f"已保存到{storage}，尚未验证")
        except Exception as exc:
            QMessageBox.warning(self, "无法保存 Key", str(exc))

    def _delete_key(self):
        self.secret_store.delete("gemini_api_key")
        self.app_settings.set("gemini_key_configured", "false")
        self.app_settings.delete("gemini_key_last_verified_at")
        self.api_key_edit.clear(); self.ai_status.setText("未配置")

    def _save_models(self):
        for combo, key in ((self.default_model,"gemini_default_model"),(self.summary_model,"gemini_summary_model"),(self.segmentation_model,"gemini_segmentation_model"),(self.title_model,"gemini_title_model")):
            value = combo.currentData() or combo.currentText().strip()
            if value: self.app_settings.set(key, value)
        self.ai_status.setText("模型配置已保存，连接状态未验证")

    def _run_gemini(self, action):
        if not self.gemini_client.configured:
            self.ai_status.setText("尚未配置 API Key")
            return
        self.test_button.setEnabled(False); self.models_button.setEnabled(False)
        self.ai_status.setText("正在连接 Gemini…")
        def work():
            try:
                value = self.gemini_client.test_connection(self.default_model.currentText().strip()) if action == "test" else self.gemini_client.list_models()
                self.gemini_result.emit((action, value, None))
            except Exception as exc:
                self.gemini_result.emit((action, None, exc))
        QThreadPool.globalInstance().start(work)

    def _gemini_finished(self, payload):
        action, value, error = payload
        if action in ("sync_import", "sync_export"):
            self.cloud_import.setEnabled(True); self.cloud_export.setEnabled(True)
            self.cloud_status.setText(str(error) if error else ("导入完成 · " if action == "sync_import" else "导出完成 · ") + value.summary())
            return
        if action == "reindex":
            self.reindex_button.setEnabled(True)
            self.reindex_status.setText(str(error) if error else f"重建完成 · {value} 条索引")
            return
        self.test_button.setEnabled(True); self.models_button.setEnabled(True)
        if error:
            self.ai_status.setText(str(error)); return
        if action == "test":
            self.ai_status.setText(value.message)
            if value.ok: self.app_settings.set("gemini_key_last_verified_at", datetime.now(timezone.utc).isoformat())
            return
        current = [self.default_model.currentText(), self.summary_model.currentText(), self.segmentation_model.currentText(), self.title_model.currentText()]
        for combo in (self.default_model, self.summary_model, self.segmentation_model, self.title_model):
            inherit = combo is not self.default_model
            combo.clear()
            if inherit: combo.addItem("使用默认模型", "__default__")
            for model in value: combo.addItem(model.display_name, model.name)
        for combo, text in zip((self.default_model,self.summary_model,self.segmentation_model,self.title_model), current): combo.setEditText(text)
        self.ai_status.setText(f"已加载 {len(value)} 个支持文本生成的模型")

    def _browse_cloud_folder(self):
        path = QFileDialog.getExistingDirectory(self, "选择 OneDrive / Google Drive 同步目录", self.cloud_path.text())
        if path: self.cloud_path.setText(path)

    def _compact_action_buttons(self):
        buttons = (
            self.save_key_button, self.delete_key_button, self.test_button, self.models_button,
            self.save_models_button, self.reindex_button, self.database_configure,
            self.database_sync, self.database_push, self.database_pull, self.cloud_save,
            self.cloud_import, self.cloud_export, self.save_openai_key_button,
            self.delete_openai_key_button, self.save_transcription_settings_button,
            self.manual_button,
        )
        for button in buttons:
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _browse_database_file(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "选择本地数据库文件",
            self.database_path.text(),
            "SQLite database (*.db)",
        )
        if path:
            self.database_path.setText(path)

    def _browse_database_sync_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "选择 Google Drive / OneDrive 同步目录", self.database_sync_path.text()
        )
        if path:
            self.database_sync_path.setText(path)

    def _database_paths(self) -> tuple[Path, Path] | None:
        database_text = self.database_path.text().strip()
        sync_text = self.database_sync_path.text().strip()
        if not database_text or not sync_text:
            self.database_sync_status.setText("请同时设置本地数据库路径和云盘同步目录")
            return None
        database_path = Path(database_text).expanduser().resolve()
        sync_dir = Path(sync_text).expanduser().resolve()
        if database_path.suffix.lower() != ".db":
            self.database_sync_status.setText("本地数据库路径必须以 .db 结尾")
            return None
        if database_path == sync_dir / "creator_workspace.db":
            self.database_sync_status.setText("本地数据库与云端数据库不能是同一个文件")
            return None
        return database_path, sync_dir

    def _configure_database_paths(self):
        paths = self._database_paths()
        if not paths:
            return
        database_path, sync_dir = paths
        sync_dir.mkdir(parents=True, exist_ok=True)
        env_path = update_env_paths(database_path, sync_dir)
        restart = database_path != self.settings.database_path.resolve()
        message = f"路径已保存到 {env_path}"
        if restart:
            message += "；本地数据库路径将在重启程序后生效"
        self.database_sync_status.setText(message)

    def _push_database(self):
        paths = self._database_paths()
        if not paths or not self.database_sync_service:
            return
        database_path, sync_dir = paths
        if database_path != self.settings.database_path.resolve():
            self.database_sync_status.setText("数据库路径已改变，请先保存路径并重启程序，再执行 Push")
            return
        cloud_file = self.database_sync_service.cloud_database_path(sync_dir)
        if cloud_file.exists() and cloud_file.stat().st_mtime > self.settings.database_path.stat().st_mtime:
            answer = QMessageBox.question(
                self,
                "云端数据库较新",
                "云端数据库的修改时间比本地新。仍要用本地数据库覆盖云端吗？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            self._configure_database_paths()
            result = self.database_sync_service.push(sync_dir)
            self.database_sync_status.setText(f"Push 完成：{result.destination}")
        except Exception as exc:
            QMessageBox.warning(self, "Push 失败", str(exc))
            self.database_sync_status.setText(f"Push 失败：{exc}")

    def _pull_database(self):
        paths = self._database_paths()
        if not paths or not self.database_sync_service:
            return
        database_path, sync_dir = paths
        if database_path != self.settings.database_path.resolve():
            self.database_sync_status.setText("数据库路径已改变，请先保存路径并重启程序，再执行 Pull")
            return
        cloud_file = self.database_sync_service.cloud_database_path(sync_dir)
        if not cloud_file.exists():
            self.database_sync_status.setText(f"云端数据库不存在：{cloud_file}")
            return
        answer = QMessageBox.question(
            self,
            "确认 Pull 数据库",
            "这会用云端数据库覆盖当前本地数据库，并先自动创建本地备份。继续吗？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._configure_database_paths()
            result = self.database_sync_service.pull(sync_dir)
            backup = f"；备份：{result.backup}" if result.backup else ""
            self.database_sync_status.setText(f"Pull 完成{backup}。请立即重启程序加载全部数据。")
            QMessageBox.information(self, "Pull 完成", "数据库已更新。请重启 Creator Workspace。")
        except Exception as exc:
            QMessageBox.warning(self, "Pull 失败", str(exc))
            self.database_sync_status.setText(f"Pull 失败：{exc}")

    def _sync_database(self):
        paths = self._database_paths()
        if not paths or not self.database_sync_service:
            return
        database_path, sync_dir = paths
        if database_path != self.settings.database_path.resolve():
            self.database_sync_status.setText("数据库路径已改变，请先保存路径并重启程序，再执行同步")
            return
        try:
            self._configure_database_paths()
            result = self.database_sync_service.sync(sync_dir)
            self.database_sync_status.setText(result.message)
            if result.status != "conflict":
                if result.status == "pulled":
                    QMessageBox.information(self, "同步完成", "已采用云端版本。请重启 Creator Workspace。")
                return

            dialog = QMessageBox(self)
            dialog.setIcon(QMessageBox.Icon.Warning)
            dialog.setWindowTitle("发现数据库冲突")
            dialog.setText("本地和云端在上次同步后都发生了变化。两个版本均已安全保留。")
            dialog.setInformativeText(
                f"本地副本：{result.local_conflict_copy}\n云端副本：{result.cloud_conflict_copy}\n\n"
                "SQLite 整库无法安全自动合并，请选择要继续使用的版本。"
            )
            local_button = dialog.addButton("采用本地并上传", QMessageBox.ButtonRole.AcceptRole)
            cloud_button = dialog.addButton("采用云端并下载", QMessageBox.ButtonRole.DestructiveRole)
            merge_button = dialog.addButton("比较并合并两个版本", QMessageBox.ButtonRole.ActionRole)
            keep_button = dialog.addButton("暂时保留两份", QMessageBox.ButtonRole.RejectRole)
            dialog.exec()
            if dialog.clickedButton() is local_button:
                self.database_sync_service.push(sync_dir)
                self.database_sync_status.setText("冲突已解决：采用本地版本；冲突副本仍保留")
            elif dialog.clickedButton() is cloud_button:
                self.database_sync_service.pull(sync_dir)
                self.database_sync_status.setText("冲突已解决：采用云端版本；请重启程序")
                QMessageBox.information(self, "同步完成", "已采用云端版本。请重启 Creator Workspace。")
            elif dialog.clickedButton() is merge_button:
                self._compare_and_merge_databases(result.local_conflict_copy, result.cloud_conflict_copy, sync_dir)
            elif dialog.clickedButton() is keep_button:
                self.database_sync_status.setText("冲突尚未解决；两个版本已保存在云盘 conflicts 目录")
        except Exception as exc:
            QMessageBox.warning(self, "双向同步失败", str(exc))
            self.database_sync_status.setText(f"双向同步失败：{exc}")

    def _compare_and_merge_databases(self, local_copy, cloud_copy, sync_dir):
        try:
            comparison = self.database_sync_service.compare_conflicts(local_copy, cloud_copy)
            labels = {
                "inbox_items":"Inbox", "ideas":"Ideas", "source_documents":"Long Notes",
                "note_fragments":"Fragments", "projects":"Projects", "project_scenes":"Scenes",
                "storyboard_shots":"Shots", "scene_references":"References", "tasks":"Tasks",
                "media_assets":"Media", "annotations":"Annotations",
            }
            details=[]
            for table, counts in comparison.by_table.items():
                changed=counts["local_only"]+counts["cloud_only"]+counts["different"]
                if changed:
                    details.append(
                        f"{labels.get(table,table)}：仅本地 {counts['local_only']}，仅云端 {counts['cloud_only']}，两边不同 {counts['different']}"
                    )
            summary=(
                f"仅本地记录：{comparison.local_only}\n仅云端记录：{comparison.cloud_only}\n"
                f"同一 ID 但内容不同：{comparison.different}\n完全相同：{comparison.identical}\n\n"
                + ("\n".join(details) if details else "没有需要合并的内容。")
                + "\n\n合并会以本地副本为基础；云端独有记录会加入，同一 ID 的不同内容会另存为新记录。原始两个副本不会删除。"
            )
            if QMessageBox.question(self,"合并预览",summary+"\n\n生成新的合并数据库？")!=QMessageBox.StandardButton.Yes:
                self.database_sync_status.setText("已完成冲突比较，尚未生成合并版本");return
            merged=self.database_sync_service.merge_conflicts(local_copy,cloud_copy)
            adopt=QMessageBox.question(
                self,"合并数据库已生成",
                f"合并文件：{merged.output}\n新增记录：{merged.inserted}\n保留为副本：{merged.duplicated}\n跳过相同/受约束记录：{merged.skipped}\n\n"
                "原始冲突副本仍然保留。现在采用合并版本，并同步到云端吗？"
            )
            if adopt==QMessageBox.StandardButton.Yes:
                installed=self.database_sync_service.adopt_merged(merged.output,sync_dir)
                self.database_sync_status.setText(f"已采用合并版本；旧本地备份：{installed.backup}。请立即重启程序。")
                QMessageBox.information(self,"合并完成","本地和云端已更新为合并版本。原始冲突副本仍保留。请立即重启 Creator Workspace。")
            else:
                self.database_sync_status.setText(f"合并版本已生成但尚未采用：{merged.output}")
        except Exception as exc:
            QMessageBox.warning(self,"比较或合并失败",str(exc));self.database_sync_status.setText(f"冲突副本保持不变；合并失败：{exc}")

    def _save_cloud_config(self):
        if not self.app_settings: return
        self.app_settings.set("cloud_sync_provider", self.cloud_provider.currentData())
        self.app_settings.set("cloud_sync_path", self.cloud_path.text().strip())
        self.cloud_status.setText("配置已保存")

    def _run_cloud_sync(self, action):
        path = self.cloud_path.text().strip()
        if not path:
            self.cloud_status.setText("请先选择同步目录"); return
        self._save_cloud_config(); self.cloud_import.setEnabled(False); self.cloud_export.setEnabled(False)
        self.cloud_status.setText("正在导入…" if action == "sync_import" else "正在导出…")
        def work():
            try:
                value = self.cloud_sync_service.import_all(path) if action == "sync_import" else self.cloud_sync_service.export_all(path)
                self.gemini_result.emit((action, value, None))
            except Exception as exc: self.gemini_result.emit((action, None, exc))
        QThreadPool.globalInstance().start(work)

    def _reindex(self):
        if not self.search_service: return
        self.reindex_button.setEnabled(False); self.reindex_status.setText("正在重建…")
        job = self.job_service.create("search_reindex", "system") if self.job_service else None
        def work():
            try:
                if job: self.job_service.start(job.id)
                count = self.search_service.rebuild()
                if job: self.job_service.complete(job.id, f'{{"indexed":{count}}}')
                self.gemini_result.emit(("reindex", count, None))
            except Exception as exc:
                if job: self.job_service.fail(job.id, str(exc)[:1000])
                self.gemini_result.emit(("reindex", None, exc))
        QThreadPool.globalInstance().start(work)

    def _theme_selected(self, index: int) -> None:
        mode = self.theme_combo.itemData(index)
        if mode: self.theme_manager.set_mode(mode)
