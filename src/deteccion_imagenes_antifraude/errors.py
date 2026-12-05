"""Errores de dominio y codigos de salida de la CLI."""

from __future__ import annotations

EXIT_OK = 0
EXIT_INVALID_INPUT = 2
EXIT_SOURCES_UNAVAILABLE = 3
EXIT_CONFIG_ERROR = 4


class EvaluationError(Exception):
    """Error base de evaluacion con codigo de salida asociado."""

    exit_code = 1


class InvalidInputError(EvaluationError):
    """Entrada invalida: archivo inexistente, ilegible o formato no soportado."""

    exit_code = EXIT_INVALID_INPUT


class SourcesUnavailableError(EvaluationError):
    """Ninguna fuente de inferencia disponible."""

    exit_code = EXIT_SOURCES_UNAVAILABLE


class ConfigurationError(EvaluationError):
    """Configuracion invalida o ruta no escribible."""

    exit_code = EXIT_CONFIG_ERROR
