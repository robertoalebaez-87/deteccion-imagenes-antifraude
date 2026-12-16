"""Invariantes de maquetación del reporte PDF.

El PDF se dibuja con posiciones manuales: una llamada ``multi_cell`` deja la
pluma en el margen derecho por defecto. Estos dobles verifican que cada bloque
vuelva al margen izquierdo y que la etiqueta del umbral quede centrada.
"""

from __future__ import annotations

from deteccion_imagenes_antifraude.report import (
    CONTENT_WIDTH,
    MARGIN,
    _bullets,
    _factor,
    _history_block,
    _score_scale,
    _stamp,
)


class _Recorder:
    """Doble mínimo de FPDF que registra posiciones y simula multi_cell."""

    def __init__(self) -> None:
        self.x = 0.0
        self.y = 0.0
        self.calls: list[tuple[str, float, str]] = []

    def set_x(self, value: float) -> None:
        self.x = value

    def set_y(self, value: float) -> None:
        self.y = value

    def set_xy(self, x: float, y: float) -> None:
        self.x, self.y = x, y

    def get_y(self) -> float:
        return self.y

    def ln(self, height: float = 1.0) -> None:
        self.y += height
        self.x = MARGIN

    def get_string_width(self, text: str) -> float:
        return len(text) * 1.2

    def set_font(self, *args: object) -> None:
        pass

    def set_text_color(self, *args: object) -> None:
        pass

    def set_fill_color(self, *args: object) -> None:
        pass

    def set_draw_color(self, *args: object) -> None:
        pass

    def set_line_width(self, *args: object) -> None:
        pass

    def rect(self, *args: object) -> None:
        pass

    def line(self, *args: object) -> None:
        pass

    def cell(self, width: float, height: float, text: str = "", **kwargs: object) -> None:
        self.calls.append(("cell", round(self.x, 2), text))
        if kwargs.get("new_x") == "LMARGIN":
            self.x = MARGIN
        else:
            self.x += width
        self.y += height

    def multi_cell(self, width: float, height: float, text: str = "", **kwargs: object) -> float:
        self.calls.append(("multi_cell", round(self.x, 2), text))
        if kwargs.get("new_x") == "LMARGIN":
            self.x = MARGIN
        else:
            self.x = MARGIN + CONTENT_WIDTH
        self.y += height
        return height

    def cell_positions(self) -> list[tuple[float, str]]:
        return [(x, text) for kind, x, text in self.calls if kind == "cell"]


def test_factor_vuelve_al_margen_entre_factores() -> None:
    # Arrange
    recorder = _Recorder()

    # Act
    _factor(recorder, "Margen frente al umbral", "-43.9 pts", "Detalle")
    _factor(recorder, "Confianza del modelo", "93.9%", "Detalle")

    # Assert: cada etiqueta arranca en el margen, no donde quedó multi_cell.
    labels = [x for x, text in recorder.cell_positions() if text.startswith("Margen")]
    labels += [x for x, text in recorder.cell_positions() if text.startswith("Confianza")]
    assert labels == [MARGIN, MARGIN]


def test_history_vuelve_al_margen_en_cada_evento() -> None:
    # Arrange
    recorder = _Recorder()
    events = [
        {"created_at": "2026-12-11T10:00:00", "action": "caso creado", "actor": "admin"},
        {"created_at": "2026-12-11T11:00:00", "action": "caso cerrado", "actor": "admin"},
    ]

    # Act
    _history_block(recorder, events)

    # Assert: las dos marcas de tiempo empiezan en el margen izquierdo.
    stamps = [x for x, text in recorder.cell_positions() if text.startswith("2026-12")]
    assert stamps == [MARGIN, MARGIN]


def test_bullets_vuelven_al_margen() -> None:
    # Arrange
    recorder = _Recorder()

    # Act
    _bullets(recorder, ["primera", "segunda"])

    # Assert
    starts = [x for kind, x, _ in recorder.calls if kind == "multi_cell"]
    assert starts == [MARGIN, MARGIN]


def test_etiqueta_tau_centrada_en_la_marca() -> None:
    # Arrange
    recorder = _Recorder()
    score, threshold = 0.4, 0.5

    # Act
    _score_scale(recorder, {"score": score, "threshold": threshold})

    # Assert: la etiqueta queda centrada en la marca del umbral.
    marker = MARGIN + CONTENT_WIDTH * threshold
    tau = next(text for _, text in recorder.cell_positions() if text.startswith("tau"))
    tau_width = recorder.get_string_width(tau) + 1.0
    tau_x = next(x for x, text in recorder.cell_positions() if text.startswith("tau"))
    assert abs(tau_x - (marker - tau_width / 2)) < 0.01


def test_stamp_normaliza_fechas_iso() -> None:
    # Arrange / Act / Assert
    assert _stamp("2026-12-14T18:35:00Z") == "2026-12-14 18:35 UTC"
    # La zona se convierte a UTC antes de mostrarse.
    assert _stamp("2026-12-14T13:35:00-05:00") == "2026-12-14 18:35 UTC"
    assert _stamp(None) == "-"
    assert _stamp("sin fecha") == "sin fecha"
