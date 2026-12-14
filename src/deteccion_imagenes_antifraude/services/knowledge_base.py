"""Base de conocimiento sobre análisis de imágenes reales/fake.

Es local y curada a propósito: el asistente puede explicar conceptos y citar
fuentes públicas sin enviar la imagen ni datos del caso a Internet. Cada
concepto declara sus fuentes para que el analista profundice por su cuenta.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Source:
    """Referencia pública de un concepto."""

    label: str
    url: str


@dataclass(frozen=True, slots=True)
class Concept:
    """Definición breve con detalle y fuentes verificables."""

    key: str
    title: str
    aliases: tuple[str, ...]
    summary: str
    detail: str
    sources: tuple[Source, ...]


CONCEPTS: tuple[Concept, ...] = (
    Concept(
        key="score-threshold",
        title="Score, umbral y etiqueta",
        aliases=("score", "umbral", "tau", "threshold", "probabilidad"),
        summary=(
            "El score es la probabilidad agregada de que la imagen sea fake; "
            "el umbral (tau) es el punto de corte que la convierte en etiqueta."
        ),
        detail=(
            "Con score >= tau el modelo etiqueta fake; por debajo, real. La etiqueta "
            "del modelo no es una decisión de fraude: solo prioriza la revisión. "
            "Recalibrar tau cambia el equilibrio entre recall (detectar fakes) y "
            "falsos positivos (marcar reales como fake)."
        ),
        sources=(
            Source("Curva ROC (Wikipedia)", "https://es.wikipedia.org/wiki/Curva_ROC"),
            Source(
                "Métricas de clasificación (scikit-learn)",
                "https://scikit-learn.org/stable/modules/model_evaluation.html",
            ),
        ),
    ),
    Concept(
        key="exif",
        title="Metadatos EXIF",
        aliases=("exif", "metadato", "metadata", "camara", "cámara"),
        summary=(
            "EXIF es la ficha que muchos archivos guardan con cámara, fecha, lente y software."
        ),
        detail=(
            "Sirve como indicio contextual: software de edición, ausencia total de EXIF o "
            "fechas incoherentes merecen revisión. No prueba nada por sí solo, porque es "
            "fácil de editar o eliminar; un EXIF intacto tampoco garantiza autenticidad."
        ),
        sources=(
            Source("Estándar EXIF (CIPA)", "https://www.cipa.jp/e/std/std-sec.html"),
            Source("EXIF (Wikipedia)", "https://es.wikipedia.org/wiki/EXIF"),
        ),
    ),
    Concept(
        key="ela",
        title="Error Level Analysis (ELA)",
        aliases=("ela", "error level", "nivel de error"),
        summary=(
            "ELA recompresa la imagen y resalta las zonas que cambian más, "
            "útil para ubicar retoques."
        ),
        detail=(
            "Las regiones editadas suelen tener un nivel de error distinto del resto. Es un "
            "indicio visual, no una prueba: la recompresión, el redimensionado o el ruido "
            "pueden producir el mismo efecto. Se interpreta junto con metadatos y otras señales."
        ),
        sources=(
            Source("Tutorial de ELA (FotoForensics)", "https://fotoforensics.com/tutorial.php"),
        ),
    ),
    Concept(
        key="grad-cam",
        title="Grad-CAM y mapas de saliencia",
        aliases=("grad-cam", "gradcam", "mapa de calor", "heatmap", "saliencia"),
        summary=(
            "Grad-CAM pinta las zonas de la imagen que más pesaron en la predicción del modelo."
        ),
        detail=(
            "No es una prueba forense ni una lesión: muestra atención del modelo. Una zona "
            "caliente indica que el modelo la miró, no que ahí haya manipulación. Sirve para "
            "priorizar la inspección manual y contrastar con ELA o metadatos."
        ),
        sources=(Source("Grad-CAM (Selvaraju et al.)", "https://arxiv.org/abs/1610.02391"),),
    ),
    Concept(
        key="phash",
        title="Hash perceptual (pHash)",
        aliases=("phash", "hash perceptual", "perceptual hash", "similitud visual"),
        summary=(
            "El pHash resume la imagen en una huella que cambia poco con recortes o recompresión."
        ),
        detail=(
            "A diferencia del SHA-256 (identidad exacta), el pHash tolera variaciones menores y "
            "sirve para encontrar evidencias visualmente relacionadas. La distancia de Hamming "
            "indica cuán parecidas son; una coincidencia es una señal para comparar, no una "
            "conclusión de reutilización."
        ),
        sources=(
            Source(
                "Hash perceptual (Wikipedia)",
                "https://es.wikipedia.org/wiki/Funci%C3%B3n_hash_perceptual",
            ),
        ),
    ),
    Concept(
        key="c2pa",
        title="C2PA y Content Credentials",
        aliases=("c2pa", "content credentials", "procedencia", "provenance"),
        summary=("C2PA es un estándar de credenciales de procedencia firmadas dentro del archivo."),
        detail=(
            "Si la imagen tiene Content Credentials válidas, se puede ver qué herramienta la "
            "produjo o editó y cuándo. Su ausencia no prueba manipulación: la mayoría de "
            "cámaras y editores aún no las emiten. Una credencial presente sí debe verificarse "
            "con la herramienta oficial antes de confiar en ella."
        ),
        sources=(
            Source("C2PA", "https://c2pa.org/"),
            Source("Verificar Content Credentials", "https://contentcredentials.org/verify"),
        ),
    ),
    Concept(
        key="deepfake-vs-ai",
        title="Deepfake vs. imagen generada por IA",
        aliases=("deepfake", "generada", "generative", "sintetica", "sintética", "ia"),
        summary=(
            "Un deepfake sustituye o manipula rasgos (cara, voz); "
            "una imagen generada por IA se crea completa."
        ),
        detail=(
            "Ambos son contenido sintético, pero el tipo de evidencia difiere: el deepfake "
            "suele mezclar una fuente real con zonas generadas, mientras la generación "
            "completa puede ser más coherente globalmente. El modelo de score detecta la "
            "señal global; los metadatos y el forense ayudan a distinguir el tipo."
        ),
        sources=(
            Source("Deepfake (Wikipedia)", "https://es.wikipedia.org/wiki/Deepfake"),
            Source(
                "Modelo base del proyecto",
                "https://huggingface.co/king1oo1/deepfake-model",
            ),
        ),
    ),
    Concept(
        key="calibration",
        title="Calibración del score (ECE y Brier)",
        aliases=("calibracion", "calibración", "ece", "brier"),
        summary=(
            "Un score está calibrado si, cuando dice 70 %, "
            "acierta aproximadamente 70 % de las veces."
        ),
        detail=(
            "ECE mide la desviación media entre probabilidad y frecuencia observada; Brier "
            "combina calibración y poder discriminativo. Un modelo puede ordenar bien y estar "
            "mal calibrado: eso afecta la confianza del umbral. Se estima con la clasificación "
            "humana como referencia, nunca con la etiqueta del propio modelo."
        ),
        sources=(
            Source(
                "Calibración de probabilidades (scikit-learn)",
                "https://scikit-learn.org/stable/modules/calibration.html",
            ),
        ),
    ),
    Concept(
        key="kappa",
        title="Kappa de Cohen y acuerdo entre revisores",
        aliases=("kappa", "cohen", "acuerdo", "concordancia"),
        summary=(
            "Kappa mide el acuerdo entre dos clasificadores descontando lo esperable por azar."
        ),
        detail=(
            "Es clave cuando la referencia es humana: un acuerdo del 90 % puede ser trivial si "
            "una clase domina. Kappa cercana a 1 es acuerdo casi perfecto; 0 es azar. Con pocos "
            "casos el intervalo es amplio y no debería presentarse como definitivo."
        ),
        sources=(
            Source("Kappa de Cohen (Wikipedia)", "https://es.wikipedia.org/wiki/Kappa_de_Cohen"),
            Source(
                "cohen_kappa_score (scikit-learn)",
                "https://scikit-learn.org/stable/modules/generated/sklearn.metrics.cohen_kappa_score.html",
            ),
        ),
    ),
    Concept(
        key="human-in-the-loop",
        title="Human-in-the-loop",
        aliases=("human in the loop", "humano", "analista", "decision", "decisión"),
        summary=(
            "El sistema prioriza y explica; una persona clasifica, cierra y valida cada caso."
        ),
        detail=(
            "En antifraude el coste de un falso positivo (acusar a un cliente legítimo) es alto. "
            "El diseño correcto es asistir: score auditable, explicación con límites y decisión "
            "final humana. La IA no bloquea, no sanciona y no cierra casos."
        ),
        sources=(
            Source(
                "Human-in-the-loop (Wikipedia)",
                "https://es.wikipedia.org/wiki/Human-in-the-loop",
            ),
        ),
    ),
)

_BY_KEY = {concept.key: concept for concept in CONCEPTS}


def match_concept(question: str) -> Concept | None:
    """Concepto con más alias presentes en la pregunta, si hay alguno."""
    normalized = _normalize(question)
    best: Concept | None = None
    best_score = 0
    for concept in CONCEPTS:
        score = sum(1 for alias in concept.aliases if _contains_alias(normalized, alias))
        if score > best_score:
            best, best_score = concept, score
    return best


def related_concepts(concept: Concept, limit: int = 3) -> list[Concept]:
    """Otros conceptos cercanos (orden estable, sin el propio)."""
    others = [item for item in CONCEPTS if item.key != concept.key]
    return others[:limit]


def concept_prompts(limit: int = 4) -> list[str]:
    """Preguntas cortas para ofrecer como sugerencias."""
    return [f"¿Qué es {concept.title}?" for concept in CONCEPTS[:limit]]


def concept_by_key(key: str) -> Concept | None:
    return _BY_KEY.get(key)


def _contains_alias(text: str, alias: str) -> bool:
    """Coincidencia por palabra completa para alias cortos (``ia``, ``ela``)."""
    normalized = _normalize(alias)
    if len(normalized) <= 3:
        return re.search(rf"\b{re.escape(normalized)}\b", text) is not None
    return normalized in text


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


__all__ = [
    "CONCEPTS",
    "Concept",
    "Source",
    "concept_by_key",
    "concept_prompts",
    "match_concept",
    "related_concepts",
]
