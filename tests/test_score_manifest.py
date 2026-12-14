"""Pruebas unitarias de la generacion de scores desde el manifiesto.

Verifica la cadena previa a la evaluacion congelada
(``splits_manifest.json`` -> ``scores.json``) sin cargar TensorFlow:

- Solo se puntuan las muestras pendientes y se reutilizan las existentes.
- El SHA-256 del archivo debe coincidir con el manifiesto.
- Un score fuera de [0, 1] se rechaza.
- ``--skip-errors`` continua ante una imagen que falla.
- ``--limit`` acota el trabajo y la salida queda ordenada.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS_DIR = _PROJECT_ROOT / "scripts"


def _load_score_manifest():
    """Carga scripts/score_manifest.py como modulo sin tocar sys.path."""
    name = "score_manifest_under_test"
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS_DIR / "score_manifest.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


score_module = _load_score_manifest()


def _write_image(directory: Path, name: str, payload: bytes) -> tuple[Path, str]:
    """Escribe una imagen simulada y devuelve (ruta, sha256)."""
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path, hashlib.sha256(payload).hexdigest()


def _manifest(tmp_path: Path, samples: list[dict[str, object]]) -> Path:
    path = tmp_path / "splits_manifest.json"
    path.write_text(json.dumps({"total": len(samples), "samples": samples}), encoding="utf-8")
    return path


def test_score_samples_puntua_pendientes_y_reutiliza_existentes(tmp_path: Path) -> None:
    # Arrange
    first_path, first_sha = _write_image(tmp_path, "val/uno.jpg", b"uno")
    _, second_sha = _write_image(tmp_path, "test/dos.jpg", b"dos")
    samples = [
        {"path": "val/uno.jpg", "class": 1, "split": "val", "sha256": first_sha},
        {"path": "test/dos.jpg", "class": 0, "split": "test", "sha256": second_sha},
    ]
    calls: list[str] = []

    def provider(path: Path) -> float:
        calls.append(path.name)
        return 0.9 if path == first_path else 0.1

    # Act
    scores = score_module.score_samples(
        samples,
        base_dir=tmp_path,
        provider=provider,
        existing={first_sha: 0.8},
    )

    # Assert
    assert calls == ["dos.jpg"]
    assert scores == {first_sha: 0.8, second_sha: 0.1}


def test_score_samples_rechaza_hash_que_no_coincide(tmp_path: Path) -> None:
    # Arrange
    _, digest = _write_image(tmp_path, "val/uno.jpg", b"contenido real")
    samples = [{"path": "val/uno.jpg", "class": 1, "split": "val", "sha256": "0" * 64}]

    # Act / Assert
    try:
        score_module.score_samples(samples, base_dir=tmp_path, provider=lambda _: 0.5)
    except ValueError as exc:
        assert "SHA-256" in str(exc)
        assert digest != "0" * 64
    else:  # pragma: no cover - el test debe fallar si no se valida
        raise AssertionError("se esperaba ValueError por hash distinto")


def test_score_samples_rechaza_score_fuera_de_rango(tmp_path: Path) -> None:
    # Arrange
    _, digest = _write_image(tmp_path, "val/uno.jpg", b"uno")
    samples = [{"path": "val/uno.jpg", "class": 1, "split": "val", "sha256": digest}]

    # Act / Assert
    try:
        score_module.score_samples(samples, base_dir=tmp_path, provider=lambda _: 1.5)
    except ValueError as exc:
        assert "fuera de [0, 1]" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("se esperaba ValueError por score invalido")


def test_score_samples_con_skip_errors_continua(tmp_path: Path) -> None:
    # Arrange
    _, first_sha = _write_image(tmp_path, "val/uno.jpg", b"uno")
    _, second_sha = _write_image(tmp_path, "val/dos.jpg", b"dos")
    samples = [
        {"path": "val/uno.jpg", "class": 1, "split": "val", "sha256": first_sha},
        {"path": "val/dos.jpg", "class": 1, "split": "val", "sha256": second_sha},
    ]

    def provider(path: Path) -> float:
        if path.name == "uno.jpg":
            raise RuntimeError("imagen corrupta")
        return 0.7

    # Act
    scores = score_module.score_samples(
        samples,
        base_dir=tmp_path,
        provider=provider,
        skip_errors=True,
    )

    # Assert
    assert scores == {second_sha: 0.7}


def test_score_samples_respeta_limit(tmp_path: Path) -> None:
    # Arrange
    samples = []
    for index in range(3):
        _, digest = _write_image(tmp_path, f"val/{index}.jpg", f"img{index}".encode())
        samples.append({"path": f"val/{index}.jpg", "class": 1, "split": "val", "sha256": digest})

    # Act
    scores = score_module.score_samples(
        samples,
        base_dir=tmp_path,
        provider=lambda _: 0.5,
        limit=2,
    )

    # Assert
    assert len(scores) == 2


def test_write_scores_ordena_y_reemplaza(tmp_path: Path) -> None:
    # Arrange
    output = tmp_path / "nested" / "scores.json"
    output.parent.mkdir()
    output.write_text('{"viejo": 0.1}', encoding="utf-8")

    # Act
    score_module.write_scores(output, {"b": 0.2, "a": 0.9})

    # Assert
    assert json.loads(output.read_text(encoding="utf-8")) == {"a": 0.9, "b": 0.2}
    assert not output.with_suffix(".json.tmp").exists()


def test_load_existing_lee_scores_previos(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "scores.json"
    path.write_text('{"abc": 0.25}', encoding="utf-8")

    # Act
    scores = score_module.load_existing(path)

    # Assert
    assert scores == {"abc": 0.25}


def test_load_existing_sin_archivo_devuelve_vacio(tmp_path: Path) -> None:
    # Act
    scores = score_module.load_existing(tmp_path / "no-existe.json")

    # Assert
    assert scores == {}


def test_main_falla_si_el_manifiesto_no_existe(tmp_path: Path) -> None:
    # Act
    code = score_module.main(
        [
            "--manifest",
            str(tmp_path / "splits_manifest.json"),
            "--output",
            str(tmp_path / "scores.json"),
        ]
    )

    # Assert
    assert code == 2
    assert not (tmp_path / "scores.json").exists()


def test_load_manifest_exige_lista_de_muestras(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "splits_manifest.json"
    path.write_text('{"total": 0}', encoding="utf-8")

    # Act / Assert
    try:
        score_module.load_manifest(path)
    except ValueError as exc:
        assert "samples" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("se esperaba ValueError por manifiesto invalido")
