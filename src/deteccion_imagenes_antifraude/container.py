"""Composicion de dependencias (inyeccion manual, sin framework DI)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .db.database import Database
from .infrastructure.llm import (
    OllamaEmbeddingProvider,
    OllamaProvider,
    UnavailableEmbeddingProvider,
    UnavailableProvider,
)
from .infrastructure.mailer import SmtpMailer
from .infrastructure.storage import CaseStorage
from .infrastructure.url_fetcher import UrlImageFetcher
from .repositories.analytics_repository import AnalyticsRepository
from .repositories.audit_repository import AuditRepository
from .repositories.case_repository import CaseRepository
from .repositories.embedding_repository import EmbeddingRepository
from .repositories.login_attempt_repository import LoginAttemptRepository
from .repositories.user_repository import UserRepository
from .services.ai_service import AiService
from .services.alert_service import AlertService
from .services.analysis_service import AnalysisService, Evaluator, Saliency
from .services.analytics_export_service import AnalyticsExportService
from .services.analytics_service import AnalyticsService
from .services.audit_service import AuditService
from .services.auth_service import AuthService
from .services.case_service import CaseService
from .services.dashboard_service import DashboardService
from .services.detection_service import DetectionService
from .services.report_service import ReportService
from .services.semantic_search_service import SemanticSearchService
from .settings import Settings, load_settings


@dataclass(slots=True)
class Container:
    """Grafo de objetos de la aplicacion, construido una vez por proceso."""

    settings: Settings
    database: Database
    users: UserRepository
    cases_repository: CaseRepository
    audit_repository: AuditRepository
    analytics_repository: AnalyticsRepository
    audit: AuditService
    ai: AiService
    alerts: AlertService
    semantic: SemanticSearchService
    auth: AuthService
    cases: CaseService
    storage: CaseStorage
    url_fetcher: UrlImageFetcher
    detection: DetectionService
    analysis: AnalysisService
    dashboard: DashboardService
    analytics: AnalyticsService
    analytics_export: AnalyticsExportService
    mailer: SmtpMailer
    reports: ReportService

    @classmethod
    def build(
        cls,
        settings: Settings | None = None,
        *,
        evaluator: Evaluator | None = None,
        saliency: Saliency | None = None,
        metadata_analyzer: Callable[[Path], dict[str, Any]] | None = None,
        forensics_analyzer: Callable[[Path], dict[str, Any]] | None = None,
        url_fetcher: UrlImageFetcher | None = None,
    ) -> Container:
        resolved = settings or load_settings()
        resolved.ensure_directories()
        database = Database(resolved.database_path)
        users = UserRepository(database)
        cases_repository = CaseRepository(database)
        audit_repository = AuditRepository(database)
        analytics_repository = AnalyticsRepository(database)
        audit = AuditService(audit_repository)
        ai = AiService(cases_repository, provider=_ai_provider(resolved))
        alerts = AlertService(cases_repository, resolved)
        embedding_provider = _embedding_provider(resolved)
        semantic = SemanticSearchService(
            cases_repository,
            EmbeddingRepository(database),
            embedding_provider,
            model=resolved.ollama_embedding_model or embedding_provider.key,
        )
        auth = AuthService(
            users,
            audit,
            resolved,
            LoginAttemptRepository(database),
        )
        cases = CaseService(cases_repository, users, audit)
        storage = CaseStorage(resolved.storage_dir)
        fetcher = url_fetcher or UrlImageFetcher(
            max_bytes=resolved.max_upload_bytes,
            timeout=resolved.url_fetch_timeout_seconds,
        )
        detection = DetectionService()
        analysis_kwargs: dict[str, Any] = {}
        if metadata_analyzer is not None:
            analysis_kwargs["metadata_analyzer"] = metadata_analyzer
        if forensics_analyzer is not None:
            analysis_kwargs["forensics_analyzer"] = forensics_analyzer
        analysis = AnalysisService(
            settings=resolved,
            cases=cases,
            case_repository=cases_repository,
            users=users,
            storage=storage,
            detection=detection,
            evaluator=evaluator,
            saliency=saliency,
            **analysis_kwargs,
        )
        dashboard = DashboardService(cases_repository, resolved)
        analytics = AnalyticsService(analytics_repository, cases_repository, resolved)
        analytics_export = AnalyticsExportService()
        mailer = SmtpMailer(resolved)
        reports = ReportService(
            cases=cases,
            storage=storage,
            audit=audit,
            mailer=mailer,
            settings=resolved,
        )
        return cls(
            settings=resolved,
            database=database,
            users=users,
            cases_repository=cases_repository,
            audit_repository=audit_repository,
            analytics_repository=analytics_repository,
            audit=audit,
            ai=ai,
            alerts=alerts,
            semantic=semantic,
            auth=auth,
            cases=cases,
            storage=storage,
            url_fetcher=fetcher,
            detection=detection,
            analysis=analysis,
            dashboard=dashboard,
            analytics=analytics,
            analytics_export=analytics_export,
            mailer=mailer,
            reports=reports,
        )

    def startup(self) -> list[str]:
        """Aplica migraciones y garantiza el administrador inicial."""
        applied = self.database.migrate()
        self.auth.ensure_seed_admin()
        return applied


def _ai_provider(settings: Settings) -> OllamaProvider | UnavailableProvider:
    """Proveedor de IA segun configuracion; sin modelo no hay IA generativa."""
    if settings.ai_provider == "ollama":
        return OllamaProvider(
            model=settings.ollama_model,
            base_url=settings.ollama_url,
            timeout=settings.ai_timeout_seconds,
        )
    return UnavailableProvider()


def _embedding_provider(
    settings: Settings,
) -> OllamaEmbeddingProvider | UnavailableEmbeddingProvider:
    """Embeddings para busqueda semantica; sin modelo se declara no disponible."""
    if settings.embedding_provider == "ollama":
        return OllamaEmbeddingProvider(
            model=settings.ollama_embedding_model,
            base_url=settings.ollama_url,
            timeout=settings.ai_timeout_seconds,
        )
    return UnavailableEmbeddingProvider()
