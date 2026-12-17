"""Analisis de metadatos y busqueda de posibles evidencias.

No convierte un metadato en un veredicto: cada hallazgo se etiqueta con su
severidad y se explica su alcance. Un `Software: Adobe Photoshop` indica
edicion, no fraude; un parametro de Stable Diffusion si es una senal fuerte.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image, UnidentifiedImageError

from ..domain.errors import ValidationError

_GENERATIVE_TOKENS = (
    "midjourney",
    "stable diffusion",
    "stablediffusion",
    "comfyui",
    "automatic1111",
    "dall-e",
    "dall·e",
    "firefly",
    "flux",
    "leonardo",
    "playground ai",
    "generative",
    "ai generated",
    "synthid",
)
_EDITOR_TOKENS = (
    "photoshop",
    "gimp",
    "lightroom",
    "affinity",
    "pixelmator",
    "capture one",
    "darktable",
    "paint.net",
    "canva",
    "snapseed",
    "picsart",
    "facetune",
    "rembrandt",
)
_GENERATION_KEYS = ("parameters", "prompt", "workflow", "sd-metadata", "invokeai")

_DATE_KEYS = ("DateTimeOriginal", "DateTimeDigitized", "DateTime")
_MAX_TEXT = 400
_C2PA_SCAN_BYTES = 8 * 1024 * 1024


def analyze_metadata(path: Path) -> dict[str, Any]:
    """Extrae metadatos tecnicos y senales contextuales de una imagen."""
    image_path = Path(path)
    try:
        size_bytes = image_path.stat().st_size
    except OSError as exc:
        raise ValidationError(f"no se pudo leer la imagen: {image_path}") from exc
    try:
        with Image.open(image_path) as image:
            width, height = image.size
            image_format = (image.format or "").upper()
            mode = image.mode
            info = dict(image.info)
            try:
                exif = image.getexif()
            except Exception:
                exif = None
            quantization = getattr(image, "quantization", None)
            icc_profile = bool(info.get("icc_profile"))
            dpi = info.get("dpi")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationError(f"imagen ilegible para metadatos: {image_path}") from exc

    tags = _read_exif_tags(exif)
    png_text = _read_png_text(info)
    software = _collect_software(tags, png_text)
    generative = _matching_tools(software, _GENERATIVE_TOKENS)
    editors = _matching_tools(software, _EDITOR_TOKENS)
    created_at = _creation_date(tags)
    gps = "GPSInfo" in tags or _has_gps(exif)
    camera = _camera_info(tags)
    c2pa = _has_c2pa(image_path)

    megapixels = round((width * height) / 1_000_000, 2)
    flags: list[dict[str, Any]] = []
    if generative:
        flags.append(
            _flag(
                "generative_signature",
                "Firma de herramienta generativa",
                "high",
                f"Los metadatos mencionan: {', '.join(generative)}. Es una senal "
                "fuerte de sintesis o postprocesado con IA, no una prueba absoluta.",
            )
        )
    if editors:
        camera_note = (
            f" Ademas declara camara {camera['label']}: combinacion tipica de una foto "
            "real reeditada."
            if camera["label"]
            else ""
        )
        flags.append(
            _flag(
                "editing_software",
                "Software de edicion detectado",
                "warning",
                f"La imagen declara haber pasado por: {', '.join(editors)}. "
                f"Indica edicion; su relevancia depende del contexto del caso.{camera_note}",
            )
        )
    original_date = _parse_exif_date(tags.get("DateTimeOriginal"))
    modified_date = _parse_exif_date(tags.get("DateTime"))
    if original_date and modified_date and abs((original_date - modified_date).days) >= 1:
        flags.append(
            _flag(
                "exif_date_mismatch",
                "Fechas EXIF inconsistentes",
                "warning",
                f"La fecha original ({original_date:%Y-%m-%d}) difiere de la de "
                f"modificacion ({modified_date:%Y-%m-%d}); sugiere reprocesado o edicion.",
            )
        )
    if c2pa:
        flags.append(
            _flag(
                "c2pa_present",
                "Credenciales de procedencia (C2PA)",
                "info",
                "El archivo declara procedencia con C2PA. Verifica el manifiesto con la "
                "herramienta oficial: indica origen declarado, no autenticidad garantizada.",
            )
        )
    if image_format == "JPEG" and not tags:
        flags.append(
            _flag(
                "missing_exif",
                "Sin metadatos EXIF",
                "info",
                "La ausencia de EXIF es comun tras mensajeria y redes sociales; "
                "por si sola no implica manipulacion.",
            )
        )
    if gps:
        flags.append(
            _flag(
                "gps_present",
                "Coordenadas GPS presentes",
                "info",
                "Los metadatos incluyen geolocalizacion. Tratar como dato personal.",
            )
        )
    if width < 256 or height < 256:
        flags.append(
            _flag(
                "low_resolution",
                "Resolucion baja",
                "info",
                f"La imagen mide {width}x{height} px; el detalle disponible es limitado.",
            )
        )
    if width and height and max(width / height, height / width) > 3:
        flags.append(
            _flag(
                "extreme_aspect",
                "Relacion de aspecto atipica",
                "info",
                f"Proporcion {width}x{height}; revisar si el encuadre corresponde al documento.",
            )
        )
    if created_at and created_at > datetime.now(UTC):
        flags.append(
            _flag(
                "future_date",
                "Fecha de creacion futura",
                "warning",
                f"El EXIF declara {created_at.isoformat()}, posterior a la fecha actual.",
            )
        )

    suspicion = _suspicion_score(flags)
    return {
        "width": width,
        "height": height,
        "megapixels": megapixels,
        "size_bytes": size_bytes,
        "format": image_format.lower() or "desconocido",
        "mode": mode,
        "aspect_ratio": round(width / height, 3) if height else None,
        "created_at": created_at.isoformat().replace("+00:00", "Z") if created_at else None,
        "camera_make": camera["make"],
        "camera_model": camera["model"],
        "camera_lens": camera["lens"],
        "camera_label": camera["label"],
        "exif_present": bool(tags),
        "c2pa_present": c2pa,
        "exif_tags": tags,
        "gps_present": gps,
        "icc_profile": icc_profile,
        # PIL puede exponer el DPI como IFDRational (EXIF XResolution/YResolution);
        # se normaliza a float para que el metadato sea serializable a JSON.
        "dpi": [float(item) for item in dpi] if isinstance(dpi, (tuple, list)) else None,
        "software": software,
        "generative_tools": generative,
        "editing_tools": editors,
        "png_text": png_text,
        "quantization_tables": len(quantization) if isinstance(quantization, dict) else 0,
        "flags": flags,
        "suspicion_score": suspicion,
        "summary": _summary(image_format, width, height, size_bytes, software, flags),
    }


def _read_exif_tags(exif: Any) -> dict[str, Any]:
    if not exif:
        return {}
    tags: dict[str, Any] = {}
    try:
        items = list(exif.items())
    except Exception:
        return {}
    for key, value in items[:80]:
        name = ExifTags.TAGS.get(key, str(key))
        if name == "GPSInfo":
            tags["GPSInfo"] = True
            continue
        cleaned = _jsonable(value)
        if cleaned is not None:
            tags[str(name)] = cleaned
    return tags


def _has_gps(exif: Any) -> bool:
    if not exif:
        return False
    try:
        return bool(exif.get_ifd(0x8825))
    except Exception:
        return False


def _read_png_text(info: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key in _GENERATION_KEYS:
        value = info.get(key)
        if value:
            result[key] = _truncate(_stringify(value))
    software = info.get("Software")
    if software:
        result["Software"] = _truncate(_stringify(software))
    comment = info.get("Comment")
    if comment:
        result["Comment"] = _truncate(_stringify(comment))
    return result


def _collect_software(tags: dict[str, Any], png_text: dict[str, str]) -> list[str]:
    found: list[str] = []
    for value in (tags.get("Software"), tags.get("ProcessingSoftware"), png_text.get("Software")):
        if value:
            found.append(_stringify(value))
    for key in _GENERATION_KEYS:
        if png_text.get(key):
            found.append(f"{key}: {png_text[key][:120]}")
    clean: list[str] = []
    for value in found:
        text = " ".join(value.split())[:160]
        if text and text not in clean:
            clean.append(text)
    return clean


def _matching_tools(software: list[str], tokens: tuple[str, ...]) -> list[str]:
    matched: list[str] = []
    haystack = " ".join(software).lower()
    for token in tokens:
        if token in haystack and token not in matched:
            matched.append(token)
    return matched


def _camera_info(tags: dict[str, Any]) -> dict[str, str | None]:
    """Marca, modelo y lente declarados por el EXIF (si existen)."""
    make = _short(tags.get("Make"))
    model = _short(tags.get("Model"))
    lens = _short(tags.get("LensModel"))
    label = " ".join(part for part in (make, model) if part) or None
    return {"make": make, "model": model, "lens": lens, "label": label}


def _short(value: Any) -> str | None:
    if value in (None, ""):
        return None
    text = " ".join(str(value).split())
    return text[:120] or None


def _parse_exif_date(value: Any) -> datetime | None:
    """Interpreta las fechas EXIF habituales; devuelve None si no aplica."""
    if not value:
        return None
    text = str(value).strip()
    for pattern in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, pattern).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _creation_date(tags: dict[str, Any]) -> datetime | None:
    for key in _DATE_KEYS:
        parsed = _parse_exif_date(tags.get(key))
        if parsed is not None:
            return parsed
    return None


def _has_c2pa(path: Path) -> bool:
    """Busca credenciales de procedencia C2PA en el inicio del archivo.

    Se limita a los primeros megabytes porque el manifiesto viaja junto a los
    metadatos, no al final del flujo comprimido.
    """
    try:
        with path.open("rb") as handle:
            head = handle.read(_C2PA_SCAN_BYTES)
    except OSError:
        return False
    return b"c2pa" in head.lower()


def _suspicion_score(flags: list[dict[str, Any]]) -> float:
    weights = {"high": 0.5, "warning": 0.22, "info": 0.04}
    score = sum(weights.get(str(flag["severity"]), 0.0) for flag in flags)
    return round(min(1.0, score), 3)


def _summary(
    image_format: str,
    width: int,
    height: int,
    size_bytes: int,
    software: list[str],
    flags: list[dict[str, Any]],
) -> str:
    parts = [f"{image_format or 'Imagen'} de {width}x{height} px, {_human_size(size_bytes)}."]
    if software:
        parts.append(f"Declara software: {software[0]}.")
    if flags:
        highlights = [str(flag["label"]).lower() for flag in flags if flag["severity"] != "info"]
        if highlights:
            parts.append(f"Hallazgos relevantes: {', '.join(highlights)}.")
        else:
            parts.append("Sin hallazgos de severidad alta; hay observaciones informativas.")
    else:
        parts.append("Sin hallazgos de metadatos.")
    return " ".join(parts)


def _flag(code: str, label: str, severity: str, detail: str) -> dict[str, Any]:
    return {"code": code, "label": label, "severity": severity, "detail": detail}


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _jsonable(value: Any) -> Any:
    if isinstance(value, bytes):
        return _truncate(value.hex())
    if isinstance(value, (str, int, float, bool)):
        return value if not isinstance(value, str) else _truncate(value)
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value if _jsonable(item) is not None]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    try:
        number = float(value)
    except (TypeError, ValueError):
        return _truncate(str(value))
    return number


def _stringify(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _truncate(value: str) -> str:
    text = " ".join(str(value).split())
    return text[:_MAX_TEXT]
