"""DTOs de la API (Pydantic v2).

Los DTOs son la frontera entre el dominio y el mundo HTTP: validan entrada,
documentan OpenAPI y evitan exponer campos internos como el hash de contrasena.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    WithJsonSchema,
)

RoleName = Literal["admin", "support", "supervisor", "analyst", "auditor"]
CaseStatusName = Literal["pending", "in_review", "escalated", "closed", "definitive", "returned"]
ValidationName = Literal["pending", "confirmed", "rejected"]
RiskName = Literal["low", "medium", "high", "critical"]
ResultName = Literal["real", "fake"]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _normalize_email(value: str) -> str:
    """Acepta dominios internos (`.local`) que email-validator rechaza."""
    cleaned = value.strip()
    if not _EMAIL_RE.match(cleaned):
        raise ValueError("correo electronico invalido")
    return cleaned.lower()


Email = Annotated[
    str,
    StringConstraints(max_length=254),
    AfterValidator(_normalize_email),
    WithJsonSchema({"type": "string", "format": "email"}),
]


class ApiMessage(BaseModel):
    """Respuesta simple de estado."""

    status: str = "ok"
    message: str | None = None


class PrediccionResponse(BaseModel):
    """Contrato delgado de prediccion (API v1).

    Conserva los nombres de la guia de referencia (`etiqueta`, `probabilidad`,
    `modelo`) para que el contrato externo sea el mismo.
    """

    etiqueta: str
    probabilidad: float = Field(ge=0.0, le=1.0)
    modelo: str


class SaludResponse(BaseModel):
    """Estado del servicio con la version expuesta (API v1)."""

    status: str
    version: str
    time: str | None = None


class LoginRequest(BaseModel):
    """Credenciales de acceso."""

    email: Email
    password: str = Field(min_length=1, max_length=256)
    otp: str | None = Field(
        default=None,
        max_length=32,
        description="Codigo TOTP o de recuperacion, si la cuenta tiene MFA",
    )


class UserResponse(BaseModel):
    """Usuario publico con permisos efectivos."""

    id: str
    email: str
    full_name: str
    role: RoleName
    role_label: str
    is_active: bool
    created_at: str
    last_login_at: str | None = None
    must_change_password: bool = False
    mfa_enabled: bool = False
    permissions: list[str] = Field(default_factory=list)


class SessionResponse(BaseModel):
    """Sesion emitida tras autenticar."""

    user: UserResponse
    expires_at: str
    token_type: str = "cookie"
    # Solo se expone cuando el cliente pide token explicito (integraciones).
    access_token: str | None = None


class PasswordChangeRequest(BaseModel):
    """Cambio de contrasena propia."""

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


class MfaCodeRequest(BaseModel):
    """Codigo de seis digitos del autenticador."""

    code: str = Field(min_length=6, max_length=32)


class MfaDisableRequest(BaseModel):
    """Desactivacion protegida por contrasena y segundo factor."""

    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=32)


class MfaSetupResponse(BaseModel):
    """Secreto y URI para configurar el autenticador."""

    secret: str
    otpauth_url: str


class MfaEnableResponse(BaseModel):
    """Codigos de recuperacion de un solo uso."""

    recovery_codes: list[str]


class CaseSummary(BaseModel):
    """Fila de la tabla de casos."""

    model_config = ConfigDict(extra="allow")

    id: str
    created_at: str
    updated_at: str
    status: CaseStatusName
    status_label: str
    status_detail_label: str = ""
    is_definitive: bool = False
    decision: ResultName | None = None
    decision_label: str | None = None
    decision_by: str | None = None
    decision_by_name: str | None = None
    decision_at: str | None = None
    audit_validation: ValidationName | None = None
    audit_validation_label: str | None = None
    evidence_source: Literal["local", "url"] = "local"
    evidence_source_label: str = "Archivo local"
    source_url: str | None = None
    downloaded_at: str | None = None
    perceptual_hash: str | None = None
    risk_level: RiskName
    risk_label: str
    result: ResultName
    result_label: str
    score: float
    score_percent: float
    threshold: float
    image_filename: str
    image_format: str
    image_width: int
    image_height: int
    model_version: str
    source: str
    low_confidence: bool
    assigned_to: str | None = None
    assigned_to_name: str | None = None
    review_level: int = 1
    review_level_label: str = "Nivel 1 · Analista"
    created_by: str
    created_by_name: str
    is_open: bool


class ResponsibleOption(BaseModel):
    """Responsable disponible para el filtro de casos."""

    email: str
    full_name: str
    role: RoleName
    role_label: str


class SimilarCase(BaseModel):
    """Coincidencia visual por pHash con su porcentaje de similitud."""

    case_id: str
    created_at: str
    assigned_to_name: str | None = None
    status: CaseStatusName
    status_label: str
    result: ResultName
    result_label: str
    decision: ResultName | None = None
    decision_label: str | None = None
    similarity: float


class CaseNoteResponse(BaseModel):
    """Observacion del analista."""

    id: int
    case_id: str
    author: str
    author_name: str
    note: str
    created_at: str
    edited_at: str | None = None
    edited_by: str | None = None
    is_edited: bool = False


class CaseFeedbackResponse(BaseModel):
    """Retroalimentacion vigente del analista."""

    available: bool
    case_id: str
    agreement: Literal["agree", "disagree", "unsure"] | None = None
    final_label: Literal["real", "fake", "inconclusive"] | None = None
    reason: str = ""
    created_by: str | None = None
    created_by_name: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class AuditEventResponse(BaseModel):
    """Evento del historial auditable."""

    model_config = ConfigDict(extra="allow")

    id: int
    created_at: str
    action: str
    action_label: str
    actor: str
    actor_name: str
    case_id: str | None = None
    result: str
    description: str
    detail: dict[str, Any] = Field(default_factory=dict)
    ip_address: str | None = None
    user_agent: str | None = None


class CaseDetail(CaseSummary):
    """Caso con evidencia, explicabilidad e historial."""

    image_hash: str
    image_size_bytes: int
    recommendation: str
    audit_line: int
    retention_days: int
    latency_ms: float | None = None
    resolution: str | None = None
    closed_at: str | None = None
    closed_by: str | None = None
    closed_by_role: str | None = None
    audit_validated_by: str | None = None
    audit_validated_by_name: str | None = None
    audit_validated_at: str | None = None
    audit_validation_note: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    detections: dict[str, Any] = Field(default_factory=dict)
    explanation: dict[str, Any] = Field(default_factory=dict)
    has_original: bool = False
    has_heatmap: bool = False
    notes: list[CaseNoteResponse] = Field(default_factory=list)
    history: list[AuditEventResponse] = Field(default_factory=list)
    image_url: str | None = None
    heatmap_url: str | None = None
    sla: dict[str, Any] = Field(default_factory=dict)
    activation: dict[str, Any] = Field(default_factory=dict)
    similar_cases: list[SimilarCase] = Field(default_factory=list)
    watchlist_hits: list[dict[str, Any]] = Field(default_factory=list)


class CaseListResponse(BaseModel):
    """Pagina de casos."""

    total: int
    page: int
    page_size: int
    pages: int
    items: list[CaseSummary]


class AnalyzeResponse(BaseModel):
    """Resultado completo de un analisis."""

    case: CaseDetail
    record: dict[str, Any]
    priority: RiskName
    explanation: dict[str, Any]
    metadata: dict[str, Any]
    detections: dict[str, Any]
    forensics: dict[str, Any]
    latency_ms: float
    image_url: str
    heatmap_url: str | None = None


class BatchAnalysisResponse(BaseModel):
    """Resultado de un lote con errores por archivo."""

    results: list[AnalyzeResponse]
    errors: list[dict[str, Any]]
    threshold: float
    total: int


class BatchJobResponse(BaseModel):
    """Cabecera de un lote asincrono."""

    job_id: str
    status: str
    total: int
    processed: int
    succeeded: int
    failed: int
    created_by: str
    error: str | None = None
    created_at: str
    updated_at: str


class BatchJobItemResponse(BaseModel):
    """Resultado o error de un archivo del lote."""

    id: int
    job_id: str
    filename: str
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None
    code: int | None = None
    updated_at: str


class BatchJobStatusResponse(BatchJobResponse):
    """Lote con el detalle de sus archivos."""

    items: list[BatchJobItemResponse] = Field(default_factory=list)


class UrlPreviewRequest(BaseModel):
    """URL de imagen remota que se desea previsualizar."""

    url: str = Field(min_length=1, max_length=2048)


class NoteCreateRequest(BaseModel):
    """Nueva observacion."""

    note: str = Field(min_length=3, max_length=2000)


class CaseFeedbackRequest(BaseModel):
    """Acuerdo del analista con la sugerencia del modelo."""

    agreement: Literal["agree", "disagree", "unsure"]
    final_label: Literal["real", "fake", "inconclusive"] | None = None
    reason: str = Field(default="", max_length=1000)


class BulkAssignRequest(BaseModel):
    """Asignacion masiva de casos."""

    case_ids: list[str] = Field(min_length=1, max_length=50)
    email: str = Field(min_length=3, max_length=254)


class BulkRiskRequest(BaseModel):
    """Cambio masivo de prioridad."""

    case_ids: list[str] = Field(min_length=1, max_length=50)
    risk_level: RiskName
    reason: str = Field(default="", max_length=2000)


class WebhookRequest(BaseModel):
    """Alta de un webhook saliente."""

    url: str = Field(min_length=1, max_length=500)
    secret: str = Field(min_length=16, max_length=200)
    description: str = Field(default="", max_length=120)
    events: list[str] = Field(default_factory=list, max_length=50)


class WebhookUpdateRequest(BaseModel):
    """Cambios permitidos sobre un webhook."""

    url: str | None = Field(default=None, min_length=1, max_length=500)
    secret: str | None = Field(default=None, min_length=16, max_length=200)
    description: str | None = Field(default=None, max_length=120)
    events: list[str] | None = Field(default=None, max_length=50)
    active: bool | None = None


class WebhookResponse(BaseModel):
    """Webhook serializado sin exponer el secreto."""

    id: int
    url: str
    description: str
    events: list[str]
    active: bool
    last_audit_id: int
    created_by: str
    created_at: str
    updated_at: str


class WatchlistEntryRequest(BaseModel):
    """Nueva entrada de vigilancia."""

    entry_type: Literal["hash", "phash", "domain", "email"]
    value: str = Field(min_length=1, max_length=254)
    label: str = Field(default="", max_length=120)


class WatchlistUpdateRequest(BaseModel):
    """Cambios permitidos sobre una entrada existente."""

    value: str | None = Field(default=None, min_length=1, max_length=254)
    label: str | None = Field(default=None, max_length=120)
    active: bool | None = None


class WatchlistEntryResponse(BaseModel):
    """Entrada serializada para la API."""

    id: int
    entry_type: str
    value: str
    label: str
    active: bool
    created_by: str
    created_at: str
    updated_at: str


class SpellingCheckRequest(BaseModel):
    """Texto de una observacion que se quiere revisar."""

    text: str = Field(min_length=1, max_length=2000)


class SpellingSuggestionResponse(BaseModel):
    """Palabra dudosa y reemplazos propuestos."""

    word: str
    start: int
    end: int
    suggestions: list[str]


class SpellingCheckResponse(BaseModel):
    """Lista de sugerencias sin aplicar."""

    suggestions: list[SpellingSuggestionResponse]


class CaseLinkRequest(BaseModel):
    """Vinculo explicito con otro caso."""

    linked_case_id: str = Field(min_length=1, max_length=80)
    reason: str = Field(default="", max_length=500)


class CaseLinkResponse(BaseModel):
    """Vinculo serializado con el resumen del caso relacionado."""

    id: int
    case_id: str
    direction: str
    reason: str
    created_by: str
    created_by_name: str
    created_at: str
    status: str
    status_label: str
    result: str
    result_label: str
    risk_level: str
    assigned_to_name: str | None = None


class StatusChangeRequest(BaseModel):
    """Transicion de estado con motivo auditable y clasificacion humana."""

    status: CaseStatusName
    reason: str = Field(default="", max_length=2000)
    decision: ResultName | None = Field(
        default=None,
        description="Clasificacion humana obligatoria al cerrar: real o fake",
    )


class ValidationRequest(BaseModel):
    """Validacion final del auditor sobre el cierre de un caso."""

    confirmed: bool = Field(description="True confirma la decision; False la devuelve")
    reason: str = Field(default="", max_length=2000)


class RiskChangeRequest(BaseModel):
    """Ajuste manual de prioridad."""

    risk_level: RiskName
    reason: str = Field(default="", max_length=2000)


class AssignRequest(BaseModel):
    """Asignacion obligatoria del responsable del caso."""

    email: Email


class SendReportRequest(BaseModel):
    """Envio del paquete de evidencia por correo."""

    case_id: str = Field(min_length=3, max_length=120)
    recipients: list[Email] = Field(min_length=1, max_length=10)
    message: str = Field(default="", max_length=2000)


class SendReportResponse(BaseModel):
    """Confirmacion de entrega."""

    case_id: str
    recipients: list[str]
    message_id: str
    attachments: list[str]
    sent_at: str


class UserCreateRequest(BaseModel):
    """Alta de usuario (solo administracion)."""

    email: Email
    full_name: str = Field(min_length=2, max_length=120)
    role: RoleName
    password: str = Field(min_length=10, max_length=256)


class UserUpdateRequest(BaseModel):
    """Actualizacion parcial de usuario."""

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role: RoleName | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=256)


class AuditListResponse(BaseModel):
    """Pagina del historial auditable."""

    total: int
    page: int
    page_size: int
    pages: int
    items: list[AuditEventResponse]


class DashboardResponse(BaseModel):
    """Tablero ejecutivo; las series se mantienen flexibles para evolucionar."""

    generated_at: str
    range: dict[str, Any]
    kpis: dict[str, Any]
    risk_distribution: dict[str, int]
    status_distribution: dict[str, int]
    label_distribution: dict[str, int]
    score_bins: list[int]
    score_bin_labels: list[str]
    daily: list[dict[str, Any]]
    monthly: list[dict[str, Any]]
    sla: dict[str, Any] = Field(default_factory=dict)
    comparison: dict[str, Any] = Field(default_factory=dict)
    by_responsible: list[dict[str, Any]] = Field(default_factory=list)
    recent_cases: list[CaseSummary]


class AnalyticsOverviewResponse(BaseModel):
    """KPIs y distribuciones del tablero de inteligencia."""

    generated_at: str
    filters: dict[str, Any]
    kpis: dict[str, Any]
    executive_summary: dict[str, Any] = Field(default_factory=dict)
    risk_distribution: dict[str, Any]
    status_distribution: dict[str, Any]
    label_distribution: dict[str, int]
    source_distribution: list[dict[str, Any]] = Field(default_factory=list)
    format_distribution: list[dict[str, Any]] = Field(default_factory=list)
    responsible_distribution: list[dict[str, Any]] = Field(default_factory=list)
    score: dict[str, Any]
    coverage: dict[str, Any]
    attention: dict[str, list[CaseSummary]]
    daily: list[dict[str, Any]] = Field(default_factory=list)
    threshold: float


class AnalyticsTrendsResponse(BaseModel):
    """Series temporales, comparación y pronóstico."""

    generated_at: str
    filters: dict[str, Any]
    period: str
    series: dict[str, list[dict[str, Any]]]
    daily: list[dict[str, Any]]
    comparison: dict[str, Any]
    anomalies: list[dict[str, Any]]
    forecast: list[dict[str, Any]]
    insights: list[str]


class AnalyticsRiskResponse(BaseModel):
    """Concentración de riesgo, incertidumbre y colas de trabajo."""

    generated_at: str
    filters: dict[str, Any]
    totals: dict[str, Any]
    risk_distribution: dict[str, Any]
    status_distribution: dict[str, Any]
    matrix: dict[str, Any]
    score: dict[str, Any]
    responsible: list[dict[str, Any]]
    reassignments: list[dict[str, Any]]
    reassignment_cases: list[CaseSummary]
    queues: dict[str, list[CaseSummary]]


class AnalyticsDriftResponse(BaseModel):
    """Deriva de la distribución del score frente al periodo anterior."""

    available: bool
    insufficient: bool
    minimum_sample: int
    period: dict[str, Any]
    previous_period: dict[str, Any]
    current: dict[str, Any]
    previous: dict[str, Any]
    psi: float | None = None
    ks: float | None = None
    level: str | None = None
    label: str | None = None
    interpretation: str | None = None
    bins: list[dict[str, Any]] = Field(default_factory=list)


class AnalyticsModelResponse(BaseModel):
    """Calidad supervisada del modelo y cobertura de etiquetas."""

    generated_at: str
    filters: dict[str, Any]
    coverage: dict[str, Any]
    confusion: dict[str, Any]
    by_source: list[dict[str, Any]] = Field(default_factory=list)
    calibration: list[dict[str, Any]]
    calibration_quality: dict[str, Any] = Field(default_factory=dict)
    uncertainty: dict[str, Any] = Field(default_factory=dict)
    reviewers: list[dict[str, Any]] = Field(default_factory=list)
    reviewer_summary: dict[str, Any] = Field(default_factory=dict)
    frozen: dict[str, Any] = Field(default_factory=dict)
    disagreements: list[CaseSummary]
    low_confidence: list[CaseSummary]
    insights: list[str]


class AnalyticsAuditResponse(BaseModel):
    """Actividad del historial inmutable."""

    generated_at: str
    range: dict[str, Any]
    total: int
    by_action: list[dict[str, Any]]
    by_actor: list[dict[str, Any]]
    by_day: list[dict[str, Any]]
    by_hour: list[dict[str, Any]]
    activity_heatmap: dict[str, Any]
    recent: list[dict[str, Any]]


class AiRunRequest(BaseModel):
    """Peticion de una capacidad de IA."""

    capability: str = Field(min_length=1, max_length=60)
    case_id: str | None = Field(default=None, max_length=80)
    question: str | None = Field(default=None, max_length=2000)
    screen: str | None = Field(default=None, max_length=60)


class AiResultResponse(BaseModel):
    """Resultado uniforme de una capacidad de IA."""

    capability: str
    status: str
    text: str
    provider: str
    citations: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class AiCapabilitiesResponse(BaseModel):
    """Proveedor activo y capacidades registradas."""

    provider: dict[str, Any]
    capabilities: list[dict[str, Any]] = Field(default_factory=list)


class AlertItem(BaseModel):
    """Alerta operativa con los casos que la motivan."""

    key: str
    severity: str
    title: str
    detail: str
    count: int
    case_ids: list[str] = Field(default_factory=list)
    action: str | None = None


class AlertsResponse(BaseModel):
    """Alertas vigentes derivadas de reglas sobre los casos."""

    generated_at: str
    total: int
    by_severity: dict[str, int]
    alerts: list[AlertItem] = Field(default_factory=list)


class SemanticSearchResult(BaseModel):
    """Caso recuperado por similitud semántica."""

    case_id: str
    similarity: float
    status: str
    status_label: str
    result: str
    result_label: str
    risk_level: str
    score: float
    filename: str


class SemanticSearchResponse(BaseModel):
    """Resultado de la búsqueda semántica local."""

    available: bool
    provider: str
    model: str
    indexed: int = 0
    results: list[SemanticSearchResult] = Field(default_factory=list)
    hint: str | None = None


class SemanticIndexResponse(BaseModel):
    """Resumen de una reindexación incremental."""

    available: bool
    provider: str
    model: str
    indexed: int = 0
    skipped: int = 0
    total: int = 0


class CapabilitiesResponse(BaseModel):
    """Capacidades del despliegue."""

    detectors: list[dict[str, Any]]
    email_configured: bool
    smtp_from: str | None = None
    roles: list[str]
    statuses: list[str]
    risk_levels: list[str]
    max_upload_bytes: int
    max_batch_files: int
    threshold: float
    threshold_source: str = "config/threshold.yaml"
    frozen_threshold: float | None = None
    threshold_consistent: bool | None = None
