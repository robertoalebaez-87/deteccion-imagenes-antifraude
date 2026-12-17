"""Composicion de dependencias (inyeccion manual, sin framework DI)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import load_config
from .db.database import Database
from .inference import configure_model_revision
from .infrastructure.llm import (
    OllamaEmbeddingProvider,
    OllamaProvider,
    UnavailableEmbeddingProvider,
    UnavailableProvider,
)
from .infrastructure.mailer import SmtpMailer
from .infrastructure.storage import CaseStorage
from .infrastructure.url_fetcher import UrlImageFetcher
from .repositories.analysis_job_repository import AnalysisJobRepository
from .repositories.analytics_repository import AnalyticsRepository
from .repositories.audit_repository import AuditRepository
from .repositories.case_link_repository import CaseLinkRepository
from .repositories.case_repository import CaseRepository
from .repositories.embedding_repository import EmbeddingRepository
from .repositories.feedback_repository import FeedbackRepository
from .repositories.login_attempt_repository import LoginAttemptRepository
from .repositories.token_repository import TokenRepository
from .repositories.user_repository import UserRepository
from .repositories.watchlist_repository import WatchlistRepository
from .repositories.webhook_repository import WebhookRepository
from .services.ai_service import AiService
from .services.alert_service import AlertService
from .services.analysis_job_service import AnalysisJobService
from .services.analysis_service import AnalysisService, Evaluator, Saliency
from .services.analytics_export_service import AnalyticsExportService
from .services.analytics_service import AnalyticsService
from .services.audit_service import AuditService
from .services.auth_service import AuthService
from .services.case_link_service import CaseLinkService
from .services.case_service import CaseService
from .services.dashboard_service import DashboardService
from .services.detection_service import DetectionService
from .services.feedback_service import FeedbackService
from .services.report_service import ReportService
from .services.semantic_search_service import SemanticSearchService
from .services.spelling_service import SpellingService
from .services.watchlist_service import WatchlistService
from .services.webhook_service import WebhookService
from .settings import Settings, load_settings

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class Container:
    """Grafo de objetos de la aplicacion, construido una vez por proceso."""

    settings: Settings
    database: Database
    users: UserRepository
    tokens: TokenRepository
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
    feedback: FeedbackService
    links: CaseLinkService
    spelling: SpellingService
    watchlist: WatchlistService
    webhooks: WebhookService
    analysis: AnalysisService
    jobs: AnalysisJobService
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
        configure_model_revision(resolved.model_revision)
        database = Database(resolved.database_path)
        users = UserRepository(database)
        tokens = TokenRepository(database)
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
            tokens,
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
        feedback = FeedbackService(
            cases_repository,
            FeedbackRepository(database),
            audit,
        )
        links = CaseLinkService(
            cases_repository,
            CaseLinkRepository(database),
            audit,
        )
        watchlist = WatchlistService(WatchlistRepository(database), audit)
        webhooks = WebhookService(WebhookRepository(database), audit)
        spelling = SpellingService()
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
            watchlist=watchlist,
            **analysis_kwargs,
        )
        jobs = AnalysisJobService(AnalysisJobRepository(database), analysis)
        dashboard = DashboardService(cases_repository, resolved)
        analytics = AnalyticsService(
            analytics_repository,
            cases_repository,
            resolved,
            threshold_provider=lambda: load_config().threshold,
        )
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
            tokens=tokens,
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
            feedback=feedback,
            links=links,
            spelling=spelling,
            watchlist=watchlist,
            webhooks=webhooks,
            analysis=analysis,
            jobs=jobs,
            dashboard=dashboard,
            analytics=analytics,
            analytics_export=analytics_export,
            mailer=mailer,
            reports=reports,
        )

    def startup(self) -> list[str]:
        """Aplica migraciones, garantiza el administrador y valida el umbral."""
        applied = self.database.migrate()
        self.auth.ensure_seed_admin()
        self.jobs.recover_interrupted()
        summary = self.analytics.threshold_summary()
        if summary["consistent"] is False:
            _LOGGER.warning(
                "Umbral operativo %.4f distinto del umbral del reporte congelado %.4f; "
                "revisa config/threshold.yaml antes de interpretar las metricas.",
                summary["active"],
                summary["frozen"],
            )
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
