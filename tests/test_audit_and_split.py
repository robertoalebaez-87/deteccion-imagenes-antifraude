"""Pruebas de auditoria y division del dataset (US-05).

Cubre:
- Division exacta 50/50 val/test con semilla fija (seed=42).
- Interseccion de hashes SHA-256 vacia entre splits (0 duplicados).
- Determinismo del manifiesto entre ejecuciones.
- Eliminacion de metadatos EXIF con Pillow.
- Gobernanza: existencia de CONSTITUTION.md y docs/inventario_licencias.md y que el
  frontend no importe torch ni transformers directamente.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS_DIR = _PROJECT_ROOT / "scripts"
_WEB_DIR = _PROJECT_ROOT / "src" / "deteccion_imagenes_antifraude" / "web"


def _load_split_dataset():
    """Carga scripts/split_dataset.py como modulo sin tocar sys.path."""
    name = "split_dataset_under_test"
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS_DIR / "split_dataset.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


split_dataset = _load_split_dataset()

_JS_FILES = sorted(path.relative_to(_PROJECT_ROOT).as_posix() for path in _WEB_DIR.rglob("*.js"))


# --- Helpers ---------------------------------------------------------------


def _save_with_exif(
    path: Path,
    fmt: str = "JPEG",
    size: tuple[int, int] = (32, 32),
    color: tuple[int, int, int] = (10, 120, 200),
) -> Path:
    """Guarda una imagen sintetica con un tag EXIF (Make)."""
    image = Image.new("RGB", size, color=color)
    exif = Image.Exif()
    exif[0x010F] = "TestMaker"
    image.save(path, format=fmt, exif=exif)
    return path


def _make_dataset(root: Path, real: int, fake: int) -> Path:
    """Crea `root/Real` y `root/Fake` con imagenes JPEG unicas que incluyen EXIF."""
    counter = 0
    for folder, count in (("Real", real), ("Fake", fake)):
        directory = root / folder
        directory.mkdir(parents=True, exist_ok=True)
        for index in range(count):
            counter += 1
            color = (counter % 251, (counter * 7) % 251, (counter * 13) % 251)
            _save_with_exif(
                directory / f"{folder.lower()}-{index:03d}.jpg",
                size=(48 + counter, 40 + counter),
                color=color,
            )
    return root


def _samples(total: int) -> list:
    """Construye `total//2` muestras por clase con hashes SHA-256 unicos."""
    half = total // 2
    samples = []
    for index in range(half):
        samples.append(
            split_dataset.Sample(
                path=f"Real/real-{index:04d}.jpg", class_id=0, sha256=f"{index:064x}", split=""
            )
        )
    for index in range(half):
        samples.append(
            split_dataset.Sample(
                path=f"Fake/fake-{index:04d}.jpg",
                class_id=1,
                sha256=f"{index + half:064x}",
                split="",
            )
        )
    return samples


def _source(path: Path, class_id: int = 0) -> split_dataset.SourceImage:
    return split_dataset.SourceImage(path=path, class_id=class_id, relative=path.name)


def _run_main(input_dir: Path, output_dir: Path, manifest: Path) -> int:
    return split_dataset.main(
        [
            "--input",
            str(input_dir),
            "--output-dir",
            str(output_dir),
            "--manifest",
            str(manifest),
        ]
    )


# --- Division 50/50 (US-05) ------------------------------------------------


@pytest.mark.parametrize("total", [4, 8, 12, 20, 40, 100, 200, 400, 800])
def test_split_divide_exactamente_50_50_con_seed_42(total: int) -> None:
    # Arrange
    samples = _samples(total)

    # Act
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Assert
    assert len(val) == total // 2
    assert len(test) == total // 2
    assert len(val) == len(test)


@pytest.mark.parametrize("total", [4, 8, 12, 20, 40, 100, 200, 400, 800])
def test_split_interseccion_de_hashes_es_vacia(total: int) -> None:
    # Arrange
    samples = _samples(total)

    # Act
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Assert
    val_hashes = {sample.sha256 for sample in val}
    test_hashes = {sample.sha256 for sample in test}
    assert val_hashes.isdisjoint(test_hashes)
    assert len(val_hashes) == len(val)
    assert len(test_hashes) == len(test)


@pytest.mark.parametrize("total", [4, 20, 100])
def test_split_es_determinista_con_misma_semilla(total: int) -> None:
    # Arrange
    samples = _samples(total)

    # Act
    val_a, test_a = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)
    val_b, test_b = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Assert
    assert [sample.sha256 for sample in val_a] == [sample.sha256 for sample in val_b]
    assert [sample.sha256 for sample in test_a] == [sample.sha256 for sample in test_b]


@pytest.mark.parametrize("total", [4, 8, 20, 100])
def test_split_preserva_balance_por_clase(total: int) -> None:
    # Arrange
    samples = _samples(total)

    # Act
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Assert
    val_counts = {0: sum(s.class_id == 0 for s in val), 1: sum(s.class_id == 1 for s in val)}
    test_counts = {0: sum(s.class_id == 0 for s in test), 1: sum(s.class_id == 1 for s in test)}
    assert val_counts == test_counts
    assert val_counts[0] == val_counts[1]


@pytest.mark.parametrize("seed", [0, 1, 7, 42, 43, 100, 999])
def test_split_cubre_todas_las_muestras_sin_perdida(seed: int) -> None:
    # Arrange
    samples = _samples(40)

    # Act
    val, test = split_dataset.split_stratified(samples, seed=seed, val_ratio=0.5)

    # Assert
    expected = {sample.sha256 for sample in samples}
    obtained = {sample.sha256 for sample in val} | {sample.sha256 for sample in test}
    assert obtained == expected
    assert len(val) == len(test) == 20


def test_split_con_lote_impar_por_clase_levanta_error() -> None:
    # Arrange
    samples = _samples(6)  # 3 Real + 3 Fake: no se puede dividir 50/50 por clase

    # Act / Assert
    with pytest.raises(ValueError):
        split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)


def test_split_respeta_el_val_ratio_medio() -> None:
    # Arrange
    samples = _samples(40)

    # Act
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Assert
    assert len(val) / len(samples) == pytest.approx(0.5)
    assert len(test) / len(samples) == pytest.approx(0.5)


# --- Determinismo del manifiesto (ejecuciones completas) --------------------


def test_main_dos_ejecuciones_generan_el_mismo_manifiesto(tmp_path: Path) -> None:
    # Arrange
    dataset = _make_dataset(tmp_path / "raw", 4, 4)
    output_dir = tmp_path / "processed"
    manifest = tmp_path / "splits_manifest.json"

    # Act
    first_code = _run_main(dataset, output_dir, manifest)
    first = manifest.read_text(encoding="utf-8")
    second_code = _run_main(dataset, output_dir, manifest)
    second = manifest.read_text(encoding="utf-8")

    # Assert
    assert first_code == 0
    assert second_code == 0
    assert first == second


def test_main_es_determinista_con_seed_por_defecto(tmp_path: Path) -> None:
    # Arrange
    dataset = _make_dataset(tmp_path / "raw", 4, 4)
    manifest_a = tmp_path / "a.json"
    manifest_b = tmp_path / "b.json"
    output_dir = tmp_path / "processed"

    # Act
    split_dataset.main(
        ["--input", str(dataset), "--output-dir", str(output_dir), "--manifest", str(manifest_a)]
    )
    split_dataset.main(
        ["--input", str(dataset), "--output-dir", str(output_dir), "--manifest", str(manifest_b)]
    )

    # Assert
    a = json.loads(manifest_a.read_text(encoding="utf-8"))
    b = json.loads(manifest_b.read_text(encoding="utf-8"))
    assert a["samples"] == b["samples"]


# --- Eliminacion de EXIF ----------------------------------------------------


@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_strip_metadata_elimina_exif(fmt: str, tmp_path: Path) -> None:
    # Arrange
    source = _save_with_exif(tmp_path / f"in.{fmt.lower()}", fmt=fmt)
    with Image.open(source) as opened:
        assert bool(opened.getexif())  # la imagen de entrada si tiene EXIF

        # Act
        cleaned = split_dataset._strip_metadata(opened)

    # Assert
    assert not cleaned.getexif()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_standardize_elimina_exif_de_la_salida(fmt: str, tmp_path: Path) -> None:
    # Arrange
    source = _save_with_exif(tmp_path / f"in.{fmt.lower()}", fmt=fmt)
    output_dir = tmp_path / "out"

    # Act
    destination = split_dataset.standardize(_source(source), output_dir, 512, 95)

    # Assert
    with Image.open(destination) as cleaned:
        assert not cleaned.getexif()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "BMP"])
def test_standardize_unifica_formato_a_jpeg(fmt: str, tmp_path: Path) -> None:
    # Arrange
    source = tmp_path / f"in.{fmt.lower()}"
    Image.new("RGB", (64, 64), color=(1, 2, 3)).save(source, format=fmt)
    output_dir = tmp_path / "out"

    # Act
    destination = split_dataset.standardize(_source(source), output_dir, 512, 95)

    # Assert
    assert destination.suffix == ".jpg"
    with Image.open(destination) as image:
        assert image.format == "JPEG"


@pytest.mark.parametrize("size", [128, 256, 512])
@pytest.mark.parametrize("dims", [(1000, 800), (400, 900), (1024, 1024), (300, 300)])
def test_standardize_reescala_a_tamano_maximo(
    size: int, dims: tuple[int, int], tmp_path: Path
) -> None:
    # Arrange
    source = tmp_path / "big.jpg"
    Image.new("RGB", dims, color=(1, 2, 3)).save(source, format="JPEG")
    output_dir = tmp_path / "out"

    # Act
    destination = split_dataset.standardize(_source(source), output_dir, size, 95)

    # Assert
    with Image.open(destination) as image:
        assert max(image.size) <= size


def test_standardize_no_amplia_imagenes_pequenas(tmp_path: Path) -> None:
    # Arrange
    source = tmp_path / "small.jpg"
    Image.new("RGB", (32, 32), color=(1, 2, 3)).save(source, format="JPEG")
    output_dir = tmp_path / "out"

    # Act
    destination = split_dataset.standardize(_source(source), output_dir, 512, 95)

    # Assert
    with Image.open(destination) as image:
        assert image.size == (32, 32)


@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_standardize_convierte_a_rgb(fmt: str, tmp_path: Path) -> None:
    # Arrange
    source = tmp_path / f"in.{fmt.lower()}"
    Image.new("L", (64, 64), color=128).save(source, format=fmt)
    output_dir = tmp_path / "out"

    # Act
    destination = split_dataset.standardize(_source(source), output_dir, 512, 95)

    # Assert
    with Image.open(destination) as image:
        assert image.mode == "RGB"


# --- Hash SHA-256 -----------------------------------------------------------


def test_sha256_file_coincide_con_hashlib(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "a.bin"
    path.write_bytes(b"contenido de prueba")

    # Act
    digest = split_dataset.sha256_file(path)

    # Assert
    assert digest == hashlib.sha256(b"contenido de prueba").hexdigest()


def test_sha256_file_es_64_caracteres_hexadecimales(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "a.bin"
    path.write_bytes(b"x")

    # Act
    digest = split_dataset.sha256_file(path)

    # Assert
    assert len(digest) == 64
    assert all(character in "0123456789abcdef" for character in digest)


def test_sha256_file_es_determinista(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "a.bin"
    path.write_bytes(b"abc")

    # Act
    first = split_dataset.sha256_file(path)
    second = split_dataset.sha256_file(path)

    # Assert
    assert first == second


def test_sha256_file_distingue_contenidos_distintos(tmp_path: Path) -> None:
    # Arrange
    a = tmp_path / "a.bin"
    b = tmp_path / "b.bin"
    a.write_bytes(b"abc")
    b.write_bytes(b"abd")

    # Act
    digest_a = split_dataset.sha256_file(a)
    digest_b = split_dataset.sha256_file(b)

    # Assert
    assert digest_a != digest_b


def test_sha256_file_de_archivo_vacio(tmp_path: Path) -> None:
    # Arrange
    path = tmp_path / "empty.bin"
    path.write_bytes(b"")

    # Act
    digest = split_dataset.sha256_file(path)

    # Assert
    assert digest == hashlib.sha256(b"").hexdigest()


# --- Descubrimiento de imagenes ---------------------------------------------


def test_discover_encuentra_todas_las_imagenes(tmp_path: Path) -> None:
    # Arrange
    _make_dataset(tmp_path, 5, 5)

    # Act
    found = split_dataset.discover_images(tmp_path)

    # Assert
    assert len(found) == 10


def test_discover_mapea_real_a_0_y_fake_a_1(tmp_path: Path) -> None:
    # Arrange
    _make_dataset(tmp_path, 2, 3)

    # Act
    found = split_dataset.discover_images(tmp_path)

    # Assert
    real = [sample for sample in found if sample.class_id == 0]
    fake = [sample for sample in found if sample.class_id == 1]
    assert len(real) == 2
    assert len(fake) == 3
    assert all(sample.path.parent.name.lower() == "real" for sample in real)
    assert all(sample.path.parent.name.lower() == "fake" for sample in fake)


@pytest.mark.parametrize("folder", ["real", "REAL", "Real"])
def test_discover_acepta_variantes_de_mayusculas(folder: str, tmp_path: Path) -> None:
    # Arrange
    directory = tmp_path / folder
    directory.mkdir()
    Image.new("RGB", (16, 16), color=(1, 2, 3)).save(directory / "a.jpg")

    # Act
    found = split_dataset.discover_images(tmp_path)

    # Assert
    assert len(found) == 1
    assert found[0].class_id == 0


def test_discover_ignora_archivos_que_no_son_imagen(tmp_path: Path) -> None:
    # Arrange
    _make_dataset(tmp_path, 1, 1)
    (tmp_path / "Real" / "nota.txt").write_text("no es imagen", encoding="utf-8")

    # Act
    found = split_dataset.discover_images(tmp_path)

    # Assert
    assert len(found) == 2


def test_discover_ignora_extensiones_no_soportadas(tmp_path: Path) -> None:
    # Arrange
    directory = tmp_path / "Real"
    directory.mkdir()
    Image.new("RGB", (16, 16), color=(1, 2, 3)).save(directory / "a.jpg")
    (directory / "b.gif").write_bytes(b"GIF89a")

    # Act
    found = split_dataset.discover_images(tmp_path)

    # Assert
    assert len(found) == 1


def test_discover_recorre_subcarpetas_anidadas(tmp_path: Path) -> None:
    # Arrange
    nested = tmp_path / "Real" / "sub"
    nested.mkdir(parents=True)
    Image.new("RGB", (16, 16), color=(1, 2, 3)).save(nested / "a.jpg")

    # Act
    found = split_dataset.discover_images(tmp_path)

    # Assert
    assert len(found) == 1
    assert "sub" in found[0].relative


def test_discover_ignora_carpetas_que_no_son_de_clase(tmp_path: Path) -> None:
    # Arrange
    (tmp_path / "Otros").mkdir()
    Image.new("RGB", (16, 16), color=(1, 2, 3)).save(tmp_path / "Otros" / "a.jpg")
    _make_dataset(tmp_path, 1, 1)

    # Act
    found = split_dataset.discover_images(tmp_path)

    # Assert
    assert len(found) == 2


def test_discover_levanta_error_si_no_hay_imagenes(tmp_path: Path) -> None:
    # Arrange
    (tmp_path / "Real").mkdir()
    (tmp_path / "Fake").mkdir()

    # Act / Assert
    with pytest.raises(ValueError):
        split_dataset.discover_images(tmp_path)


def test_discover_levanta_error_si_no_existe_la_carpeta(tmp_path: Path) -> None:
    # Arrange / Act / Assert
    with pytest.raises(FileNotFoundError):
        split_dataset.discover_images(tmp_path / "no-existe")


# --- Construccion del manifiesto --------------------------------------------


def test_build_manifest_tiene_la_estructura_esperada() -> None:
    # Arrange
    samples = _samples(4)
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Act
    manifest = split_dataset.build_manifest(val + test, seed=42, val_ratio=0.5)

    # Assert
    assert manifest["seed"] == 42
    assert manifest["val_ratio"] == 0.5
    assert manifest["total"] == 4
    assert manifest["val"] == 2
    assert manifest["test"] == 2
    assert set(manifest["per_class"]) == {"0", "1"}


def test_build_manifest_muestras_tienen_campos_requeridos() -> None:
    # Arrange
    samples = _samples(4)
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Act
    manifest = split_dataset.build_manifest(val + test, seed=42, val_ratio=0.5)

    # Assert
    for sample in manifest["samples"]:
        assert set(sample) == {"path", "class", "split", "sha256"}
        assert sample["class"] in (0, 1)
        assert sample["split"] in ("val", "test")
        assert len(sample["sha256"]) == 64


def test_build_manifest_muestras_ordenadas_por_ruta() -> None:
    # Arrange
    samples = _samples(4)
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Act
    manifest = split_dataset.build_manifest(val + test, seed=42, val_ratio=0.5)

    # Assert
    paths = [sample["path"] for sample in manifest["samples"]]
    assert paths == sorted(paths)


def test_build_manifest_suma_val_y_test_igual_a_total() -> None:
    # Arrange
    samples = _samples(20)
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Act
    manifest = split_dataset.build_manifest(val + test, seed=42, val_ratio=0.5)

    # Assert
    assert manifest["val"] + manifest["test"] == manifest["total"]


def test_build_manifest_per_class_suma_consistente() -> None:
    # Arrange
    samples = _samples(20)
    val, test = split_dataset.split_stratified(samples, seed=42, val_ratio=0.5)

    # Act
    manifest = split_dataset.build_manifest(val + test, seed=42, val_ratio=0.5)

    # Assert
    for label in ("0", "1"):
        assert manifest["per_class"][label]["val"] + manifest["per_class"][label]["test"] == 10


# --- Parser de CLI ----------------------------------------------------------


def test_parser_aplica_defaults() -> None:
    # Arrange / Act
    args = split_dataset.build_parser().parse_args(["--input", "entrada"])

    # Assert
    assert args.seed == 42
    assert args.size == 512
    assert args.quality == 95
    assert args.output_dir == split_dataset.DEFAULT_OUTPUT_DIR
    assert args.manifest == split_dataset.DEFAULT_MANIFEST


def test_parser_requiere_el_argumento_input() -> None:
    # Arrange / Act / Assert
    with pytest.raises(SystemExit):
        split_dataset.build_parser().parse_args([])


def test_parser_acepta_sobreescrituras() -> None:
    # Arrange / Act
    args = split_dataset.build_parser().parse_args(
        ["--input", "e", "--seed", "7", "--size", "256", "--quality", "80"]
    )

    # Assert
    assert args.seed == 7
    assert args.size == 256
    assert args.quality == 80


# --- Ejecucion completa (main) ----------------------------------------------


def test_main_genera_manifiesto_50_50(tmp_path: Path) -> None:
    # Arrange
    dataset = _make_dataset(tmp_path / "raw", 4, 4)
    manifest = tmp_path / "splits_manifest.json"

    # Act
    code = _run_main(dataset, tmp_path / "processed", manifest)

    # Assert
    assert code == 0
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["total"] == 8
    assert data["val"] == 4
    assert data["test"] == 4


def test_main_manifiesto_sin_hashes_compartidos(tmp_path: Path) -> None:
    # Arrange
    dataset = _make_dataset(tmp_path / "raw", 6, 6)
    manifest = tmp_path / "splits_manifest.json"

    # Act
    code = _run_main(dataset, tmp_path / "processed", manifest)

    # Assert
    assert code == 0
    data = json.loads(manifest.read_text(encoding="utf-8"))
    val_hashes = {sample["sha256"] for sample in data["samples"] if sample["split"] == "val"}
    test_hashes = {sample["sha256"] for sample in data["samples"] if sample["split"] == "test"}
    assert val_hashes.isdisjoint(test_hashes)


def test_main_escribe_rutas_relativas_en_el_manifiesto(tmp_path: Path) -> None:
    # Arrange
    dataset = _make_dataset(tmp_path / "raw", 2, 2)
    manifest = tmp_path / "splits_manifest.json"

    # Act
    code = _run_main(dataset, tmp_path / "processed", manifest)

    # Assert
    assert code == 0
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for sample in data["samples"]:
        assert sample["path"].startswith("processed/")
        assert "/" in sample["path"]


def test_main_devuelve_2_si_no_existe_la_carpeta(tmp_path: Path) -> None:
    # Arrange / Act
    code = _run_main(tmp_path / "no-existe", tmp_path / "processed", tmp_path / "manifest.json")

    # Assert
    assert code == 2


def test_main_salida_sin_exif(tmp_path: Path) -> None:
    # Arrange
    dataset = _make_dataset(tmp_path / "raw", 2, 2)

    # Act
    code = _run_main(dataset, tmp_path / "processed", tmp_path / "splits_manifest.json")

    # Assert
    assert code == 0
    for image_path in (tmp_path / "processed").rglob("*.jpg"):
        with Image.open(image_path) as image:
            assert not image.getexif()


# --- Gobernanza (CONSTITUTION, licencias, frontend) -------------------------


def test_existe_CONSTITUTION() -> None:
    # Arrange / Act
    exists = (_PROJECT_ROOT / "CONSTITUTION.md").is_file()

    # Assert
    assert exists


def test_existe_inventario_de_licencias() -> None:
    # Arrange / Act
    exists = (_PROJECT_ROOT / "docs" / "inventario_licencias.md").is_file()

    # Assert
    assert exists


def test_constitucion_es_no_vacio() -> None:
    # Arrange / Act
    content = (_PROJECT_ROOT / "CONSTITUTION.md").read_text(encoding="utf-8")

    # Assert
    assert content.strip() != ""


def test_inventario_de_licencias_menciona_el_modelo() -> None:
    # Arrange / Act
    content = (_PROJECT_ROOT / "docs" / "inventario_licencias.md").read_text(encoding="utf-8")

    # Assert
    assert "kingloo1/deepfake-model" in content
    assert "Apache-2.0" in content


@pytest.mark.parametrize("relative", _JS_FILES)
def test_frontend_js_no_importa_torch_ni_transformers(relative: str) -> None:
    # Arrange
    content = (_PROJECT_ROOT / relative).read_text(encoding="utf-8").lower()

    # Act
    mentions_torch = "torch" in content
    mentions_transformers = "transformers" in content

    # Assert
    assert not mentions_torch
    assert not mentions_transformers


def test_frontend_html_no_referencia_torch() -> None:
    # Arrange / Act
    content = (_WEB_DIR / "index.html").read_text(encoding="utf-8").lower()

    # Assert
    assert "torch" not in content
    assert "transformers" not in content


def test_frontend_css_no_referencia_torch() -> None:
    # Arrange / Act
    content = (_WEB_DIR / "styles.css").read_text(encoding="utf-8").lower()

    # Assert
    assert "torch" not in content
    assert "transformers" not in content


def test_frontend_js_solo_importa_modulos_locales() -> None:
    # Arrange / Act
    for relative in _JS_FILES:
        content = (_PROJECT_ROOT / relative).read_text(encoding="utf-8")
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("import"):
                # Assert (dentro del bucle: cualquier import remoto invalida la prueba)
                assert not stripped.startswith(("import torch", "import transformers"))
                assert 'from "torch' not in stripped
                assert 'from "transformers' not in stripped
