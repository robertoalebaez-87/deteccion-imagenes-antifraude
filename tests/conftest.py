"""Fixtures compartidos: generacion de imagenes sinteticas para pruebas."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image

MakeImage = Callable[..., Path]


@pytest.fixture
def make_image() -> MakeImage:
    """Devuelve una fabrica que crea imagenes sinteticas en disco."""

    def _make(
        path: Path,
        image_format: str = "PNG",
        size: tuple[int, int] = (32, 32),
        color: tuple[int, int, int] = (120, 40, 200),
    ) -> Path:
        Image.new("RGB", size, color=color).save(path, format=image_format)
        return path

    return _make
