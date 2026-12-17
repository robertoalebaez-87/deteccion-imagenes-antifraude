"""Importador de datasets externos Real/Fake (sin descargas)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS_DIR = _PROJECT_ROOT / "scripts"


def _load_import():
    """Carga scripts/import_dataset.py como módulo sin tocar sys.path."""
    name = "import_under_test"
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS_DIR / "import_dataset.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


import_dataset_module = _load_import()


def _write_image(path: Path, color: tuple[int, int, int], size: tuple[int, int] = (32, 32)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def _run(tmp_path: Path, **overrides):
    real = tmp_path / "src" / "real"
    fake = tmp_path / "src" / "fake"
    values = {
        "real_dirs": [real],
        "fake_dirs": [fake],
        "output_dir": tmp_path / "raw",
        "source": "demo",
        "license_note": "MIT",
        "manifest_path": tmp_path / "import.jsonl",
    }
    values.update(overrides)
    return import_dataset_module.import_dataset(**values)


def test_importa_valida_deduplica_y_registra(tmp_path: Path) -> None:
    # Arrange: dos reales idénticos, un fake, un archivo que no es imagen.
    real = tmp_path / "src" / "real"
    fake = tmp_path / "src" / "fake"
    _write_image(real / "foto uno.png", (1, 2, 3))
    _write_image(real / "copia.png", (1, 2, 3))
    _write_image(fake / "sintetica.jpg", (9, 8, 7), size=(40, 30))
    (real / "no-es-imagen.txt").write_text("hola", encoding="utf-8")

    # Act
    summary = _run(tmp_path)

    # Assert
    assert summary["imported"] == {"real": 1, "fake": 1}
    assert summary["duplicates"] == 1
    assert summary["invalid"] == 1
    stored = list((tmp_path / "raw" / "Real").iterdir()) + list(
        (tmp_path / "raw" / "Fake").iterdir()
    )
    assert len(stored) == 2
    assert all(" " not in path.name for path in stored)
    lines = (tmp_path / "import.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    record = json.loads(lines[0])
    assert record["source"] == "demo"
    assert record["license"] == "MIT"
    assert record["format"] == "PNG"
    assert record["width"] == 32
    assert len(record["sha256"]) == 64


def test_reimportar_no_duplica(tmp_path: Path) -> None:
    # Arrange
    real = tmp_path / "src" / "real"
    fake = tmp_path / "src" / "fake"
    _write_image(real / "a.png", (1, 2, 3))
    _write_image(fake / "b.png", (4, 5, 6))
    first = _run(tmp_path)

    # Act
    second = _run(tmp_path)

    # Assert
    assert first["imported"] == {"real": 1, "fake": 1}
    assert second["imported"] == {"real": 0, "fake": 0}
    assert second["duplicates"] == 2


def test_limite_por_clase_y_simulacion(tmp_path: Path) -> None:
    # Arrange
    real = tmp_path / "src" / "real"
    fake = tmp_path / "src" / "fake"
    for index in range(3):
        _write_image(real / f"r{index}.png", (index + 10, 0, 0))
        _write_image(fake / f"f{index}.png", (0, index + 10, 0))

    # Act
    summary = _run(tmp_path, limit=2, dry_run=True)

    # Assert
    assert summary["imported"] == {"real": 2, "fake": 2}
    assert summary["limited"] == 2
    assert summary["dry_run"] is True
    assert summary["manifest"] is None
    assert not (tmp_path / "raw").exists()
    assert not (tmp_path / "import.jsonl").exists()


def test_carpeta_inexistente_es_error(tmp_path: Path) -> None:
    # Act / Assert
    with pytest.raises(FileNotFoundError):
        import_dataset_module.discover([tmp_path / "no-existe"], "real")
