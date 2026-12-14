"""Sugerencias ortograficas para observaciones, sin modificar el texto."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from spellchecker import SpellChecker

from ..domain.errors import ValidationError

MAX_TEXT = 2000
MAX_SUGGESTIONS = 3
MAX_RESULTS = 120

_WORD = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+")
_IGNORED_SPANS = (
    re.compile(r"https?://\S+", re.IGNORECASE),
    re.compile(r"\S+@\S+"),
    re.compile(r"\b[0-9a-fA-F]{8,}\b"),
    re.compile(r"\bC-\d{8}-[A-Z0-9]+-\d{4}(?:-R\d+)?\b"),
    re.compile(r"\b\d+(?:[.,]\d+)*\b"),
)
_ALLOWED = frozenset(
    {
        "antifraude",
        "antifraud",
        "deepfake",
        "gradcam",
        "grad",
        "cam",
        "heatmap",
        "phash",
        "sha",
        "siem",
        "webhook",
        "webhooks",
        "json",
        "api",
        "url",
        "http",
        "https",
        "smtp",
        "sqlite",
        "jwt",
        "csrf",
        "totp",
        "mfa",
        "otp",
        "score",
        "tau",
        "fake",
        "real",
        "pdf",
        "csv",
        "xlsx",
        "png",
        "jpg",
        "jpeg",
        "webp",
        "dicom",
        "ela",
        "exif",
        "gps",
        "sla",
        "kpi",
        "bi",
        "ok",
        "id",
        "ip",
        "ui",
        "ux",
        "email",
        "mail",
        "admin",
        "login",
        "logout",
        "token",
        "hash",
        "batch",
        "worker",
        "queue",
        "render",
        "docker",
        "uvicorn",
        "fastapi",
        "python",
        "sql",
    }
)


@dataclass(frozen=True, slots=True)
class SpellingSuggestion:
    """Palabra dudosa con sus reemplazos propuestos."""

    word: str
    start: int
    end: int
    suggestions: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "word": self.word,
            "start": self.start,
            "end": self.end,
            "suggestions": list(self.suggestions),
        }


class SpellingService:
    """Envoltorio del diccionario espanol de pyspellchecker."""

    def __init__(self) -> None:
        self._checker: SpellChecker | None = None
        self._lock = threading.Lock()

    def _instance(self) -> SpellChecker:
        if self._checker is None:
            with self._lock:
                if self._checker is None:
                    self._checker = SpellChecker(language="es")
        return self._checker

    def check(self, text: str) -> list[SpellingSuggestion]:
        """Devuelve sugerencias para las palabras desconocidas del texto."""
        value = text or ""
        if len(value) > MAX_TEXT:
            raise ValidationError(f"el texto supera {MAX_TEXT} caracteres")
        if not value.strip():
            return []

        checker = self._instance()
        ignored = _ignored_spans(value)
        tokens = [
            (match.group(), match.start(), match.end())
            for match in _WORD.finditer(value)
            if not _inside(match.start(), match.end(), ignored) and _checkable(match.group())
        ]
        if not tokens:
            return []

        unknown = checker.unknown({token.lower() for token, _, _ in tokens})
        results: list[SpellingSuggestion] = []
        for token, start, end in tokens:
            if token.lower() not in unknown:
                continue
            suggestions = _suggestions(checker, token)
            results.append(
                SpellingSuggestion(
                    word=token,
                    start=start,
                    end=end,
                    suggestions=suggestions,
                )
            )
            if len(results) >= MAX_RESULTS:
                break
        return results


def _suggestions(checker: SpellChecker, token: str) -> tuple[str, ...]:
    """Ordena hasta tres candidatos, primero el mas probable."""
    lower = token.lower()
    main = checker.correction(lower)
    candidates = {str(item) for item in (checker.candidates(lower) or set())}
    if main:
        candidates.discard(main)
    ordered = ([main] if main else []) + sorted(candidates)
    return tuple(_match_case(token, item) for item in ordered[:MAX_SUGGESTIONS])


def _match_case(original: str, suggestion: str) -> str:
    if original.isupper():
        return suggestion.upper()
    if original[:1].isupper():
        return suggestion[:1].upper() + suggestion[1:]
    return suggestion


def _checkable(token: str) -> bool:
    lower = token.lower()
    return len(token) >= 3 and lower not in _ALLOWED and not token.isupper()


def _ignored_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for pattern in _IGNORED_SPANS:
        spans.extend((match.start(), match.end()) for match in pattern.finditer(text))
    return spans


def _inside(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(start < span_end and end > span_start for span_start, span_end in spans)


__all__ = ["SpellingService", "SpellingSuggestion"]
