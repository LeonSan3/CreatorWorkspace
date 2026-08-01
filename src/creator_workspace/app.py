from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from creator_workspace.core.config import get_settings
from creator_workspace.core.logging import configure_logging
from creator_workspace.db.session import create_sqlite_engine, make_session_factory, migrate_database
from creator_workspace.services.inbox_service import InboxService
from creator_workspace.services.job_service import JobService
from creator_workspace.services.idea_service import IdeaService
from creator_workspace.services.app_setting_service import AppSettingService
from creator_workspace.services.ai_call_log_service import AiCallLogService
from creator_workspace.services.secret_store import KeyringSecretStore
from creator_workspace.services.search_service import SearchService
from creator_workspace.services.project_service import ProjectService
from creator_workspace.services.cloud_sync_service import CloudSyncService
from creator_workspace.services.database_sync_service import DatabaseSyncService
from creator_workspace.integrations.gemini.client import GeminiClient
from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.note_segmentation_service import (
    GeminiSegmentationProvider,
    NoteSegmentationService,
)
from creator_workspace.services.source_document_service import SourceDocumentService
from creator_workspace.services.summary_service import (
    DisabledSummaryProvider,
    GeminiSummaryProvider,
    SummaryService,
)
from creator_workspace.services.transcription_service import RoutedTranscriptionBackend, TranscriptionService
from creator_workspace.ui.main_window import MainWindow
from creator_workspace.ui.theme_manager import ThemeManager


def create_application(argv: list[str] | None = None) -> tuple[QApplication, MainWindow]:
    application = QApplication.instance() or QApplication(argv or sys.argv)
    settings = get_settings()
    configure_logging(settings.log_path, settings.log_level)
    migrate_database(settings.database_path)
    engine = create_sqlite_engine(settings.database_path)
    factory = make_session_factory(engine)
    inbox_service = InboxService(factory, settings.data_dir)
    job_service = JobService(factory)
    idea_service = IdeaService(factory)
    app_setting_service = AppSettingService(factory)
    secret_store = KeyringSecretStore(
        settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None,
        settings.openai_api_key.get_secret_value() if settings.openai_api_key else None,
    )
    gemini_client = GeminiClient(secret_store, AiCallLogService(factory))
    search_service = SearchService(factory)
    project_service = ProjectService(factory)
    cloud_sync_service = CloudSyncService(factory)
    database_sync_service = DatabaseSyncService(engine, settings.database_path)
    default_model = settings.gemini_model
    def resolve_model(key: str) -> str:
        configured = app_setting_service.get(key, "") or ""
        if configured and configured != "__default__":
            return configured
        return app_setting_service.get("gemini_default_model", default_model) or default_model
    document_service = SourceDocumentService(factory)
    fragment_service = FragmentService(factory)
    theme_manager = ThemeManager(application, app_setting_service)
    theme_manager.apply()
    job_service.recover_interrupted()
    transcription_service = TranscriptionService(
        RoutedTranscriptionBackend(app_setting_service, settings, secret_store, gemini_client),
        language=settings.whisper_language,
    )
    provider = GeminiSummaryProvider(gemini_client, resolve_model)
    summary_service = SummaryService(provider)
    segmentation_provider = GeminiSegmentationProvider(gemini_client, resolve_model)
    segmentation_service = NoteSegmentationService(segmentation_provider)
    return application, MainWindow(
        inbox_service,
        job_service,
        idea_service,
        transcription_service,
        summary_service,
        document_service,
        fragment_service,
        segmentation_service,
        theme_manager,
        settings,
        search_service=search_service,
        app_setting_service=app_setting_service,
        secret_store=secret_store,
        gemini_client=gemini_client,
        project_service=project_service,
        cloud_sync_service=cloud_sync_service,
        database_sync_service=database_sync_service,
    )
