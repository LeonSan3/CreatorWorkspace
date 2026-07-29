from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Signal, QThreadPool
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget, QFileDialog,
)

from creator_workspace.core.config import Settings
from creator_workspace.ui.theme_manager import ThemeManager


class SettingsPage(QWidget):
    MODES = (("跟随系统", "system"), ("浅色", "light"), ("深色", "dark"))
    gemini_result = Signal(object)

    def __init__(
        self, theme_manager: ThemeManager, settings: Settings,
        app_settings=None, secret_store=None, gemini_client=None, search_service=None,
        job_service=None, cloud_sync_service=None,
    ):
        super().__init__()
        self.theme_manager = theme_manager
        self.app_settings = app_settings
        self.secret_store = secret_store
        self.gemini_client = gemini_client
        self.search_service = search_service
        self.job_service = job_service
        self.cloud_sync_service = cloud_sync_service
        layout = QVBoxLayout(self)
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
        ai_form.addRow("", self.save_models_button)
        layout.addWidget(ai)

        maintenance = QGroupBox("Search / 检索维护")
        maintenance_form = QFormLayout(maintenance)
        self.reindex_button = QPushButton("重建搜索索引")
        self.reindex_status = QLabel("索引由数据库自动同步")
        maintenance_form.addRow(self.reindex_button, self.reindex_status)
        layout.addWidget(maintenance)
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
        cloud_form.addRow("操作", cloud_actions)
        self.cloud_status = QLabel("手动导入/导出；不会自动覆盖内容")
        cloud_form.addRow("状态", self.cloud_status); layout.addWidget(cloud)
        environment = QGroupBox("Local configuration / 本地配置")
        env_form = QFormLayout(environment)
        env_form.addRow("数据目录", QLabel(str(settings.data_dir.resolve())))
        env_form.addRow("Whisper 模型", QLabel(settings.whisper_model_size))
        layout.addWidget(environment)
        layout.addStretch()

        self.theme_combo.currentIndexChanged.connect(self._theme_selected)
        self.show_key_button.clicked.connect(self._toggle_key)
        self.save_key_button.clicked.connect(self._save_key)
        self.delete_key_button.clicked.connect(self._delete_key)
        self.test_button.clicked.connect(lambda: self._run_gemini("test"))
        self.models_button.clicked.connect(lambda: self._run_gemini("models"))
        self.save_models_button.clicked.connect(self._save_models)
        self.reindex_button.clicked.connect(self._reindex)
        self.cloud_browse.clicked.connect(self._browse_cloud_folder)
        self.cloud_save.clicked.connect(self._save_cloud_config)
        self.cloud_import.clicked.connect(lambda: self._run_cloud_sync("sync_import"))
        self.cloud_export.clicked.connect(lambda: self._run_cloud_sync("sync_export"))
        self.gemini_result.connect(self._gemini_finished)
        self._load_state(settings.gemini_model)
        if self.app_settings:
            self.cloud_path.setText(self.app_settings.get("cloud_sync_path", "") or "")
            index = self.cloud_provider.findData(self.app_settings.get("cloud_sync_provider", "onedrive"))
            if index >= 0: self.cloud_provider.setCurrentIndex(index)
        if not self.cloud_sync_service:
            self.cloud_import.setEnabled(False); self.cloud_export.setEnabled(False)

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
