"""Detectores conectables del motor de alteraciones.

Cada detector responde a una pregunta distinta y declara honestamente su
alcance. Los que requieren un modelo especializado (face swap, deepfake de
rostro) se registran como `not_available` para que la interfaz muestre la
capacidad pendiente en lugar de inventar evidencia.
"""

from __future__ import annotations

from ..domain.detection import DetectionContext, DetectionRegistry, DetectionSignal
from ..domain.enums import DetectionStatus
from .document_service import check_document
from .ocr_service import OcrService


class AiGeneratedDetector:
    """Clasificacion global de sintesis del modelo Real/Fake."""

    key = "ai_generated"
    label = "Imagen generada por IA"
    available = True
    description = "Clasificación global del modelo Real/Fake sobre la imagen completa."

    def detect(self, context: DetectionContext) -> DetectionSignal:
        evaluation = context.evaluation
        score = float(evaluation.score)
        threshold = float(evaluation.threshold)
        low = bool(evaluation.low_confidence)
        if evaluation.label == "fake":
            status = (
                DetectionStatus.DETECTED
                if score >= 0.85 and not low
                else DetectionStatus.SUSPICIOUS
            )
            detail = (
                f"El modelo estima {score * 100:.1f}% de probabilidad de sintesis, "
                f"por encima del umbral {threshold:.2f}."
            )
        elif low:
            status = DetectionStatus.INCONCLUSIVE
            detail = (
                f"El modelo favorece 'real' con {score * 100:.1f}%, pero su confianza "
                "es baja: conviene revision humana."
            )
        elif score <= max(0.0, threshold - 0.15):
            status = DetectionStatus.NOT_DETECTED
            detail = (
                f"El modelo estima {score * 100:.1f}% de sintesis, por debajo del "
                f"umbral {threshold:.2f}."
            )
        else:
            status = DetectionStatus.INCONCLUSIVE
            detail = (
                f"Resultado cercano al umbral ({score:.2f} frente a {threshold:.2f}); "
                "la etiqueta es sensible a tau."
            )
        return DetectionSignal(
            key=self.key,
            label=self.label,
            status=status,
            score=score,
            confidence=max(score, 1.0 - score),
            source=str(evaluation.model_version),
            detail=detail,
            evidence=(
                f"Score P(fake): {score:.4f}",
                f"Umbral tau: {threshold:.2f}",
                f"Baja confianza: {'si' if low else 'no'}",
            ),
        )


class DeepfakeDetector:
    """Indicio global de deepfake sin verificacion de identidad.

    El modelo binario detecta sintesis en la imagen completa; no localiza
    rostros ni compara identidades. Por eso el maximo estado posible es
    `suspicious`, nunca `detected`.
    """

    key = "deepfake"
    label = "Deepfake / rostro sintetico"
    available = True
    description = "Indicio global de síntesis facial; no verifica identidad ni puntos faciales."

    def detect(self, context: DetectionContext) -> DetectionSignal:
        evaluation = context.evaluation
        if evaluation.label == "fake":
            status = DetectionStatus.SUSPICIOUS
            detail = (
                "El modelo detecta sintesis global compatible con un deepfake, "
                "pero no verifica identidad ni puntos faciales. Requiere revision "
                "forense especializada."
            )
        elif bool(evaluation.low_confidence):
            status = DetectionStatus.INCONCLUSIVE
            detail = "Confianza insuficiente para pronunciarse sobre sintesis facial."
        else:
            status = DetectionStatus.NOT_DETECTED
            detail = "El modelo no encontro evidencia global de sintesis facial."
        return DetectionSignal(
            key=self.key,
            label=self.label,
            status=status,
            score=float(evaluation.score),
            confidence=max(float(evaluation.score), 1.0 - float(evaluation.score)),
            source=f"{evaluation.model_version} (global, sin verificacion facial)",
            detail=detail,
            evidence=("El modelo actual no localiza rostros ni compara identidades.",),
        )


class FaceSwapDetector:
    """Capacidad pendiente: requiere un modelo de face swap."""

    key = "face_swap"
    label = "Face swap"
    available = False
    description = "Requiere un modelo especializado de intercambio de rostro; aún no conectado."

    def detect(self, context: DetectionContext) -> DetectionSignal:
        return DetectionSignal(
            key=self.key,
            label=self.label,
            status=DetectionStatus.NOT_AVAILABLE,
            score=None,
            confidence=None,
            source="registro-de-detectores",
            detail=(
                "No hay un modelo de face swap conectado. La arquitectura acepta uno "
                "nuevo implementando el contrato Detector, sin cambios de API ni UI."
            ),
            evidence=("Capacidad declarada como no disponible; no se infiere evidencia.",),
        )


class DigitalManipulationDetector:
    """Indicios de retoque o manipulacion digital."""

    key = "digital_manipulation"
    label = "Manipulacion digital"
    available = True
    description = "Análisis forense de ELA, ruido y coherencia de compresión."

    def detect(self, context: DetectionContext) -> DetectionSignal:
        forensics = context.forensics or {}
        metadata = context.metadata or {}
        if not forensics.get("available"):
            return DetectionSignal(
                key=self.key,
                label=self.label,
                status=DetectionStatus.INCONCLUSIVE,
                score=None,
                confidence=None,
                source="forense-digital",
                detail="El analisis forense no pudo completarse para esta imagen.",
            )
        index = float(forensics.get("manipulation_index", 0.0))
        editors = metadata.get("editing_tools") or []
        flags = metadata.get("flags") or []
        strong_metadata = any(flag.get("severity") == "high" for flag in flags)
        if strong_metadata:
            status = DetectionStatus.SUSPICIOUS
            detail = (
                "Los metadatos contienen firmas de herramientas de sintesis o "
                "edicion intensiva. Revisar el contexto de origen."
            )
        elif index >= 0.6:
            status = DetectionStatus.SUSPICIOUS
            detail = (
                f"El indice forense es alto ({index:.2f}): hay zonas con historiales "
                "de compresion/ruido distintos. Es un indicio, no una prueba."
            )
        elif index >= 0.3 or editors:
            status = DetectionStatus.INCONCLUSIVE
            detail = (
                f"Indicios moderados de edicion (indice {index:.2f}"
                f"{', software: ' + ', '.join(editors) if editors else ''}). "
                "Puede deberse a retoque legitimo o recompresion."
            )
        else:
            status = DetectionStatus.NOT_DETECTED
            detail = f"No se observan inconsistencias forenses relevantes (indice {index:.2f})."
        evidence = []
        ela = forensics.get("ela") or {}
        noise = forensics.get("noise") or {}
        if ela:
            evidence.append(f"ELA p99: {ela.get('p99_difference')}")
        if noise:
            evidence.append(f"Inconsistencia de ruido: {noise.get('inconsistency')}")
        if editors:
            evidence.append(f"Software declarado: {', '.join(editors)}")
        return DetectionSignal(
            key=self.key,
            label=self.label,
            status=status,
            score=index,
            confidence=index,
            source="forense-digital (ELA + ruido + metadatos)",
            detail=detail,
            evidence=tuple(evidence),
        )


class SuspiciousAlterationDetector:
    """Agregado de senales de alteracion sospechosa."""

    key = "suspicious_alteration"
    label = "Alteracion sospechosa"
    available = True
    description = "Agregado de señales de metadatos y forense digital."

    def detect(self, context: DetectionContext) -> DetectionSignal:
        metadata = context.metadata or {}
        forensics = context.forensics or {}
        metadata_score = float(metadata.get("suspicion_score", 0.0))
        forensic_score = float(forensics.get("manipulation_index", 0.0))
        generative = metadata.get("generative_tools") or []
        combined = max(metadata_score, forensic_score)
        if generative:
            status = DetectionStatus.SUSPICIOUS
            detail = (
                "Los metadatos declaran herramientas generativas. Es la senal mas "
                "directa disponible, aunque puede corresponder a un archivo de prueba."
            )
        elif combined >= 0.55:
            status = DetectionStatus.SUSPICIOUS
            detail = (
                f"Se acumulan senales de alteracion (indice combinado {combined:.2f}). "
                "Priorizar revision manual de bordes, iluminacion y texto."
            )
        elif combined >= 0.3:
            status = DetectionStatus.INCONCLUSIVE
            detail = (
                f"Senales debiles o moderadas (indice combinado {combined:.2f}); "
                "el contexto del caso decide."
            )
        else:
            status = DetectionStatus.NOT_DETECTED
            detail = "No se acumulan senales suficientes de alteracion."
        return DetectionSignal(
            key=self.key,
            label=self.label,
            status=status,
            score=combined,
            confidence=combined,
            source="agregado (metadatos + forense)",
            detail=detail,
            evidence=(
                f"Score de metadatos: {metadata_score:.2f}",
                f"Score forense: {forensic_score:.2f}",
            ),
        )


class DocumentConsistencyDetector:
    """Contradicciones internas en documentos leidos por OCR."""

    key = "document_consistency"
    label = "Consistencia documental (OCR)"
    description = "Extrae el texto con OCR y busca totales, fechas y campos contradictorios."

    def __init__(self, ocr: OcrService | None = None) -> None:
        self._ocr = ocr or OcrService()

    @property
    def available(self) -> bool:
        return self._ocr.available

    def detect(self, context: DetectionContext) -> DetectionSignal:
        result = self._ocr.extract(context.image_path)
        if result is None:
            return DetectionSignal(
                key=self.key,
                label=self.label,
                status=DetectionStatus.NOT_AVAILABLE,
                score=None,
                confidence=None,
                source="ocr",
                detail=(
                    "El motor OCR no esta instalado. Instala el extra: uv sync --extra document"
                ),
            )
        report = check_document(result.text, [line.confidence for line in result.lines])
        if report["text_chars"] < 20:
            status = DetectionStatus.NOT_APPLICABLE
            detail = (
                "No se reconocio texto suficiente: la imagen no parece un documento "
                "o el OCR no lo pudo leer."
            )
        elif report["confidence"] < 0.5:
            status = DetectionStatus.INCONCLUSIVE
            detail = (
                f"OCR de baja calidad (confianza media {report['confidence']:.2f}); "
                "el resultado no es fiable."
            )
        elif report["findings"]:
            status = DetectionStatus.SUSPICIOUS
            labels = ", ".join(str(item["label"]) for item in report["findings"])
            detail = (
                f"Contradicciones internas: {labels}. Son indicios para revision "
                "humana, no un veredicto."
            )
        else:
            status = DetectionStatus.NOT_DETECTED
            detail = (
                "Sin contradicciones internas en el texto reconocido; esto no prueba autenticidad."
            )
        evidence_lines = [f"{item['label']}: {item['detail']}" for item in report["findings"][:4]]
        evidence_lines.append(
            f"Lineas OCR: {report['lines']} · confianza media: {report['confidence']:.2f}"
        )
        evidence = tuple(evidence_lines)
        return DetectionSignal(
            key=self.key,
            label=self.label,
            status=status,
            score=report["risk"] if status is DetectionStatus.SUSPICIOUS else None,
            confidence=report["confidence"] if report["lines"] else None,
            source="ocr + reglas documentales",
            detail=detail,
            evidence=evidence,
        )


def build_default_registry() -> DetectionRegistry:
    """Registra los detectores disponibles por defecto."""
    registry = DetectionRegistry()
    registry.register(AiGeneratedDetector())
    registry.register(DeepfakeDetector())
    registry.register(FaceSwapDetector())
    registry.register(DigitalManipulationDetector())
    registry.register(SuspiciousAlterationDetector())
    registry.register(DocumentConsistencyDetector())
    return registry
