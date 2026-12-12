"""Pruebas del colorizado del mapa de saliencia.

El mapa de calor debe separar zonas por intensidad y por tono, resistir picos
extremos y dejar transparente el ruido de fondo; son las condiciones para que
el analista distinga los detalles sobre la evidencia original.
"""

from __future__ import annotations

import numpy as np

from deteccion_imagenes_antifraude.heatmap import (
    PALETTE,
    colorize_saliency,
    summarize_activation,
)


def test_sin_senal_devuelve_transparencia() -> None:
    rgba = colorize_saliency(np.zeros((8, 6), dtype=np.float32))

    assert rgba.shape == (8, 6, 4)
    assert rgba.dtype == np.uint8
    assert int(rgba[..., 3].max()) == 0


def test_ignora_valores_no_finitos() -> None:
    heat = np.array([[np.nan, np.inf], [-np.inf, 0.0]], dtype=np.float32)

    rgba = colorize_saliency(heat)

    assert int(rgba[..., 3].max()) == 0


def test_zonas_calidas_son_opacas_y_claras() -> None:
    heat = np.zeros((20, 20), dtype=np.float32)
    heat[8:12, 8:12] = 1.0

    rgba = colorize_saliency(heat)

    assert int(rgba[10, 10, 3]) >= 200
    assert int(rgba[10, 10, 0]) >= 235
    assert int(rgba[0, 0, 3]) == 0


def test_el_detalle_usa_varios_tonos() -> None:
    ramp = np.tile(np.linspace(0.0, 1.0, 64, dtype=np.float32), (6, 1))

    rgba = colorize_saliency(ramp)
    tones = {tuple(int(value) for value in rgba[0, x]) for x in range(64)}

    assert len(tones) >= 8


def test_un_pico_aislado_no_apaga_el_resto() -> None:
    heat = np.full((40, 40), 0.25, dtype=np.float32)
    heat[0, 0] = 500.0

    rgba = colorize_saliency(heat)

    assert int(rgba[20, 20, 3]) >= 90


def test_la_opacidad_crece_con_el_peso() -> None:
    heat = np.array([[0.0, 0.3], [0.6, 1.0]], dtype=np.float32)

    alpha = colorize_saliency(heat)[..., 3]

    assert int(alpha[0, 0]) < int(alpha[0, 1]) < int(alpha[1, 0]) < int(alpha[1, 1])


def test_la_paleta_termina_en_marfil_opaco() -> None:
    position, color = PALETTE[-1]

    assert position == 1.0
    assert color[3] >= 220
    assert color[0] >= 240 and color[1] >= 230 and color[2] >= 200


def test_resumen_de_activacion_identifica_region_y_concentracion() -> None:
    heat = np.zeros((30, 30), dtype=np.float32)
    heat[2:10, 2:10] = 1.0  # esquina superior izquierda

    summary = summarize_activation(colorize_saliency(heat))

    assert summary["available"] is True
    assert summary["regions"][0]["position"] == "superior izquierda"
    assert summary["regions"][0]["share"] > 0.5
    assert 0 < summary["concentration"] <= 1
    assert 0 < summary["active_area"] < 1


def test_resumen_de_activacion_sin_senal() -> None:
    summary = summarize_activation(np.zeros((4, 4, 4), dtype=np.uint8))

    assert summary == {"available": False}
