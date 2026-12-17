"""Pruebas unitarias de calibracion de umbral y evaluacion congelada (US-06).

Verifica con datos simulados (sin conexion a Hugging Face):
- Que el umbral se calibra EXCLUSIVAMENTE sobre el split "val".
- Que reports/test_frozen.json tiene el esquema esperado (Recall, FPR y matriz).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS_DIR = _PROJECT_ROOT / "scripts"


def _load_evaluate():
    """Carga scripts/evaluate.py como modulo sin tocar sys.path."""
    name = "evaluate_under_test"
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS_DIR / "evaluate.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


evaluate_module = _load_evaluate()


# --- Datos simulados -------------------------------------------------------

# Split "val": 4 fake + 4 real. Con target_recall=0.70 y max_fpr=0.05 el umbral
# factible de maximo Recall es 0.55 (todos los fake >= 0.55, ningun real >= 0.55).
VAL_SAMPLES = [
    (1, "f0"),
    (1, "f1"),
    (1, "f2"),
    (1, "f3"),
    (0, "r0"),
    (0, "r1"),
    (0, "r2"),
    (0, "r3"),
]
VAL_SCORES = {
    "f0": 0.95,
    "f1": 0.80,
    "f2": 0.72,
    "f3": 0.55,
    "r0": 0.02,
    "r1": 0.04,
    "r2": 0.06,
    "r3": 0.10,
}

TEST_SAMPLES = [(1, "t0"), (1, "t1"), (0, "t2"), (0, "t3")]
TEST_SCORES = {"t0": 0.99, "t1": 0.40, "t2": 0.01, "t3": 0.30}


def _write_manifest(
    tmp_path: Path, val: list[tuple[int, str]], test: list[tuple[int, str]]
) -> Path:
    """Escribe un manifiesto con la estructura de data/splits_manifest.json."""
    samples: list[dict[str, object]] = []
    for class_id, sha in val:
        samples.append({"path": f"val/{sha}.jpg", "class": class_id, "split": "val", "sha256": sha})
    for class_id, sha in test:
        samples.append(
            {"path": f"test/{sha}.jpg", "class": class_id, "split": "test", "sha256": sha}
        )
    manifest = tmp_path / "splits_manifest.json"
    manifest.write_text(json.dumps({"total": len(samples), "samples": samples}), encoding="utf-8")
    return manifest


def _provider(scores: dict[str, float]):
    """Devuelve un proveedor que resuelve el score por sha256."""
    return lambda sample: scores[str(sample["sha256"])]


def _val_pairs() -> list[tuple[int, float]]:
    return [(class_id, VAL_SCORES[sha]) for class_id, sha in VAL_SAMPLES]


# --- config/threshold.yaml --------------------------------------------------


def test_config_inicial_existe_y_tiene_los_campos_documentados() -> None:
    # Arrange / Act
    config_path = _PROJECT_ROOT / "config" / "threshold.yaml"
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))

    # Assert
    assert set(data) == {"threshold", "calibrated_on", "target_recall", "max_fpr"}
    assert data["threshold"] == 0.50
    assert data["calibrated_on"] == "val"
    assert data["target_recall"] == 0.70
    assert data["max_fpr"] == 0.05


def test_load_threshold_config_lee_los_valores(tmp_path: Path) -> None:
    # Arrange
    config = tmp_path / "threshold.yaml"
    config.write_text("threshold: 0.4\ntarget_recall: 0.8\nmax_fpr: 0.03\n", encoding="utf-8")

    # Act
    data = evaluate_module.load_threshold_config(config)

    # Assert
    assert data["threshold"] == 0.4
    assert data["target_recall"] == 0.8
    assert data["max_fpr"] == 0.03


def test_load_threshold_config_archivo_inexistente_devuelve_vacio(tmp_path: Path) -> None:
    # Arrange / Act
    data = evaluate_module.load_threshold_config(tmp_path / "no-existe.yaml")

    # Assert
    assert data == {}


# --- load_manifest y separacion de splits -----------------------------------


def test_load_manifest_devuelve_las_muestras(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)

    # Act
    samples = evaluate_module.load_manifest(manifest)

    # Assert
    assert len(samples) == len(VAL_SAMPLES) + len(TEST_SAMPLES)


def test_load_manifest_levanta_error_sin_samples(tmp_path: Path) -> None:
    # Arrange
    manifest = tmp_path / "bad.json"
    manifest.write_text('{"total": 0}', encoding="utf-8")

    # Act / Assert
    with pytest.raises(ValueError):
        evaluate_module.load_manifest(manifest)


def test_samples_by_split_separa_val_y_test(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    samples = evaluate_module.load_manifest(manifest)

    # Act
    val = evaluate_module.samples_by_split(samples, "val")
    test = evaluate_module.samples_by_split(samples, "test")

    # Assert
    assert len(val) == len(VAL_SAMPLES)
    assert len(test) == len(TEST_SAMPLES)
    assert all(sample["split"] == "val" for sample in val)
    assert all(sample["split"] == "test" for sample in test)


# --- compute_metrics_at -----------------------------------------------------


def test_compute_metrics_at_matriz_de_confusion_conocida() -> None:
    # Arrange
    pairs = [(1, 0.9), (1, 0.3), (0, 0.8), (0, 0.1), (0, 0.2)]

    # Act
    metrics = evaluate_module.compute_metrics_at(pairs, threshold=0.5)

    # Assert
    assert metrics.total == 5
    assert metrics.true_positives == 1
    assert metrics.false_negatives == 1
    assert metrics.false_positives == 1
    assert metrics.true_negatives == 2
    assert metrics.recall == pytest.approx(0.5)
    assert metrics.fpr == pytest.approx(1 / 3)
    assert metrics.accuracy == pytest.approx(0.6)


def test_compute_metrics_at_sin_positivos_recall_cero() -> None:
    # Arrange
    pairs = [(0, 0.9), (0, 0.8)]

    # Act
    metrics = evaluate_module.compute_metrics_at(pairs, threshold=0.5)

    # Assert
    assert metrics.positives == 0
    assert metrics.recall == 0.0


def test_compute_metrics_at_sin_negativos_fpr_cero() -> None:
    # Arrange
    pairs = [(1, 0.9), (1, 0.8)]

    # Act
    metrics = evaluate_module.compute_metrics_at(pairs, threshold=0.5)

    # Assert
    assert metrics.negatives == 0
    assert metrics.fpr == 0.0


def test_compute_metrics_at_umbral_limite_incluye_score_igual() -> None:
    # Arrange
    pairs = [(1, 0.5)]

    # Act
    metrics = evaluate_module.compute_metrics_at(pairs, threshold=0.5)

    # Assert
    assert metrics.true_positives == 1


# --- calibrate_threshold ----------------------------------------------------


def test_calibrate_threshold_encuentra_umbral_factible() -> None:
    # Arrange
    pairs = _val_pairs()

    # Act
    result = evaluate_module.calibrate_threshold(pairs, target_recall=0.70, max_fpr=0.05)

    # Assert
    assert result.feasible is True
    assert result.threshold == pytest.approx(0.55)
    assert result.recall == pytest.approx(1.0)
    assert result.fpr == pytest.approx(0.0)


def test_calibrate_threshold_elige_maximo_recall_entre_factibles() -> None:
    # Arrange
    # Dos umbrales factibles: 0.3 (recall 1.0) y 0.7 (recall 0.5). Debe elegir 0.3.
    pairs = [(1, 0.9), (1, 0.4), (0, 0.2), (0, 0.1)]

    # Act
    result = evaluate_module.calibrate_threshold(pairs, target_recall=0.5, max_fpr=0.05)

    # Assert
    assert result.threshold == pytest.approx(0.4)


def test_calibrate_threshold_fallback_cuando_no_hay_factible() -> None:
    # Arrange
    # El fake tiene menor score que el real: ningun umbral separa las clases.
    pairs = [(1, 0.4), (0, 0.9)]

    # Act
    result = evaluate_module.calibrate_threshold(pairs, target_recall=0.70, max_fpr=0.05)

    # Assert
    assert result.feasible is False
    assert result.threshold == pytest.approx(0.5)


def test_calibrate_threshold_pairs_vacio_devuelve_default() -> None:
    # Arrange / Act
    result = evaluate_module.calibrate_threshold([], target_recall=0.70, max_fpr=0.05)

    # Assert
    assert result.threshold == pytest.approx(0.5)
    assert result.feasible is False


# --- No usar "test" para calibrar -------------------------------------------


def test_evaluate_umbral_es_el_de_calibrar_solo_val(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    scores = {**VAL_SCORES, **TEST_SCORES}

    # Act
    report = evaluate_module.evaluate(
        manifest,
        tmp_path / "config.yaml",
        tmp_path / "report.json",
        score_provider=_provider(scores),
    )

    # Assert
    expected = evaluate_module.calibrate_threshold(_val_pairs(), 0.70, 0.05).threshold
    assert report["threshold"] == pytest.approx(expected)


def test_evaluate_umbral_no_cambia_al_cambiar_los_scores_de_test(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    scores_a = {**VAL_SCORES, **TEST_SCORES}
    scores_b = {**VAL_SCORES, "t0": 0.01, "t1": 0.02, "t2": 0.99, "t3": 0.98}

    # Act
    report_a = evaluate_module.evaluate(
        manifest, tmp_path / "ca.yaml", tmp_path / "ra.json", score_provider=_provider(scores_a)
    )
    report_b = evaluate_module.evaluate(
        manifest, tmp_path / "cb.yaml", tmp_path / "rb.json", score_provider=_provider(scores_b)
    )

    # Assert
    assert report_a["threshold"] == pytest.approx(report_b["threshold"])


def test_proveedor_inyectable_recibe_val_antes_que_test(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    scores = {**VAL_SCORES, **TEST_SCORES}
    calls: list[str] = []

    def provider(sample):
        calls.append(str(sample["split"]))
        return scores[str(sample["sha256"])]

    # Act
    report = evaluate_module.evaluate(
        manifest,
        tmp_path / "config.yaml",
        tmp_path / "report.json",
        score_provider=provider,
    )

    # Assert
    assert calls[: len(VAL_SAMPLES)] == ["val"] * len(VAL_SAMPLES)
    assert calls[len(VAL_SAMPLES) :] == ["test"] * len(TEST_SAMPLES)
    assert report["threshold"] == pytest.approx(0.55)


# --- Esquema de reports/test_frozen.json ------------------------------------


def test_reporte_test_frozen_tiene_el_esquema_esperado(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    scores = {**VAL_SCORES, **TEST_SCORES}
    report_path = tmp_path / "reports" / "test_frozen.json"

    # Act
    evaluate_module.evaluate(
        manifest,
        tmp_path / "config.yaml",
        report_path,
        score_provider=_provider(scores),
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))

    # Assert
    assert set(report) == {
        "threshold",
        "calibrated_on",
        "target_recall",
        "max_fpr",
        "feasible",
        "test",
    }
    assert report["calibrated_on"] == "val"
    assert set(report["test"]) == {
        "total",
        "recall_fake",
        "fpr_real",
        "accuracy",
        "confusion_matrix",
        "positives",
        "negatives",
        "roc_auc",
        "pr_auc",
        "minimum_sample",
        "conclusive",
        "ci95",
    }
    assert report["test"]["conclusive"] is False
    assert set(report["test"]["ci95"]) == {"recall_fake", "fpr_real", "accuracy", "roc_auc"}
    assert set(report["test"]["confusion_matrix"]) == {
        "true_positive",
        "false_negative",
        "false_positive",
        "true_negative",
    }


def test_reporte_test_frozen_metricas_conocidas(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    scores = {**VAL_SCORES, **TEST_SCORES}
    report_path = tmp_path / "test_frozen.json"

    # Act
    evaluate_module.evaluate(
        manifest, tmp_path / "c.yaml", report_path, score_provider=_provider(scores)
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))

    # Assert (umbral 0.55 sobre test: t0 TP, t1 FN, t2/t3 TN)
    assert report["test"]["total"] == 4
    assert report["test"]["recall_fake"] == pytest.approx(0.5)
    assert report["test"]["fpr_real"] == pytest.approx(0.0)
    assert report["test"]["accuracy"] == pytest.approx(0.75)
    assert report["test"]["confusion_matrix"] == {
        "true_positive": 1,
        "false_negative": 1,
        "false_positive": 0,
        "true_negative": 2,
    }


def test_reporte_marca_no_factible_cuando_no_hay_umbral(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, [(1, "a"), (0, "b")], TEST_SAMPLES)
    scores = {"a": 0.4, "b": 0.9, **TEST_SCORES}
    report_path = tmp_path / "test_frozen.json"

    # Act
    evaluate_module.evaluate(
        manifest, tmp_path / "c.yaml", report_path, score_provider=_provider(scores)
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))

    # Assert
    assert report["feasible"] is False
    assert report["threshold"] == pytest.approx(0.5)


def test_evaluate_escribe_config_con_umbral_calibrado(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    scores = {**VAL_SCORES, **TEST_SCORES}
    config_path = tmp_path / "threshold.yaml"

    # Act
    evaluate_module.evaluate(
        manifest, config_path, tmp_path / "r.json", score_provider=_provider(scores)
    )
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))

    # Assert
    assert config["threshold"] == pytest.approx(0.55)
    assert config["calibrated_on"] == "val"
    assert config["target_recall"] == pytest.approx(0.70)
    assert config["max_fpr"] == pytest.approx(0.05)


# --- Proveedores de scores --------------------------------------------------


def test_load_scores_mapea_sha256_a_score(tmp_path: Path) -> None:
    # Arrange
    scores_file = tmp_path / "scores.json"
    scores_file.write_text('{"abc": 0.83, "def": 0.11}', encoding="utf-8")

    # Act
    scores = evaluate_module._load_scores(scores_file)

    # Assert
    assert scores == {"abc": 0.83, "def": 0.11}


def test_file_provider_levanta_error_si_falta_el_sha(tmp_path: Path) -> None:
    # Arrange
    provider = evaluate_module._file_provider({"otro": 0.5})

    # Act / Assert
    with pytest.raises(KeyError):
        provider({"sha256": "no-existe"})


def test_provider_por_defecto_rechaza_la_evaluacion(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)

    # Act / Assert
    with pytest.raises(RuntimeError):
        evaluate_module.evaluate(manifest, tmp_path / "c.yaml", tmp_path / "r.json")


# --- Errores del flujo ------------------------------------------------------


def test_evaluate_levanta_error_si_no_hay_val(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, [], TEST_SAMPLES)

    # Act / Assert
    with pytest.raises(ValueError):
        evaluate_module.evaluate(
            manifest,
            tmp_path / "c.yaml",
            tmp_path / "r.json",
            score_provider=_provider(TEST_SCORES),
        )


def test_evaluate_levanta_error_si_no_hay_test(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, [])

    # Act / Assert
    with pytest.raises(ValueError):
        evaluate_module.evaluate(
            manifest, tmp_path / "c.yaml", tmp_path / "r.json", score_provider=_provider(VAL_SCORES)
        )


def test_main_devuelve_2_si_falta_el_manifiesto(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Arrange / Act
    code = evaluate_module.main(
        [
            "--manifest",
            str(tmp_path / "no-existe.json"),
            "--config",
            str(tmp_path / "c.yaml"),
            "--report",
            str(tmp_path / "r.json"),
            "--scores",
            str(tmp_path / "s.json"),
        ]
    )

    # Assert
    assert code == 2
    assert capsys.readouterr().out == ""


def test_main_ejecuta_y_escribe_los_archivos(tmp_path: Path) -> None:
    # Arrange
    manifest = _write_manifest(tmp_path, VAL_SAMPLES, TEST_SAMPLES)
    scores_file = tmp_path / "scores.json"
    scores_file.write_text(json.dumps({**VAL_SCORES, **TEST_SCORES}), encoding="utf-8")
    config_path = tmp_path / "threshold.yaml"
    report_path = tmp_path / "test_frozen.json"

    # Act
    code = evaluate_module.main(
        [
            "--manifest",
            str(manifest),
            "--config",
            str(config_path),
            "--report",
            str(report_path),
            "--scores",
            str(scores_file),
        ]
    )

    # Assert
    assert code == 0
    assert config_path.is_file()
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["threshold"] == pytest.approx(0.55)


# --- AUC, PR-AUC, bootstrap y aviso de muestra ------------------------------
def test_auc_y_pr_auc_con_clasificador_perfecto() -> None:
    # Arrange
    pairs = [(1, 0.9), (1, 0.8), (0, 0.2), (0, 0.1)]

    # Act / Assert
    assert evaluate_module.roc_auc(pairs) == 1.0
    assert evaluate_module.average_precision(pairs) == 1.0


def test_auc_con_empates_es_medio() -> None:
    # Arrange / Act / Assert: sin separación, el AUC esperado es 0.5.
    assert evaluate_module.roc_auc([(1, 0.5), (0, 0.5)]) == 0.5


def test_auc_indefinida_sin_ambas_clases() -> None:
    # Arrange / Act / Assert
    assert evaluate_module.roc_auc([(1, 0.9)]) is None
    assert evaluate_module.average_precision([(0, 0.2)]) is None


def test_bootstrap_es_determinista_y_ordenado() -> None:
    # Arrange
    pairs = [(1, 0.9), (1, 0.6), (0, 0.4), (0, 0.2), (0, 0.5), (1, 0.7)]

    # Act
    first = evaluate_module.bootstrap_interval(pairs, evaluate_module.roc_auc, iterations=200)
    second = evaluate_module.bootstrap_interval(pairs, evaluate_module.roc_auc, iterations=200)

    # Assert
    assert first == second
    assert first is not None and 0.0 <= first[0] <= first[1] <= 1.0


def test_enrich_report_agrega_metricas_y_muestra_insuficiente() -> None:
    # Arrange
    pairs = [(1, 0.9), (1, 0.6), (0, 0.4), (0, 0.2)]
    metrics = evaluate_module.compute_metrics_at(pairs, 0.55)
    calibration = evaluate_module.CalibrationResult(0.55, True, 0.5, 0.0)
    report = evaluate_module.build_report(
        calibration,
        metrics,
        calibrated_on="val",
        target_recall=0.7,
        max_fpr=0.05,
    )

    # Act
    enriched = evaluate_module.enrich_report(report, pairs, threshold=0.55, iterations=200)

    # Assert
    test = enriched["test"]
    assert test["positives"] == 2
    assert test["negatives"] == 2
    assert test["roc_auc"] == 1.0
    assert test["pr_auc"] == 1.0
    assert test["minimum_sample"] == 30
    assert test["conclusive"] is False
    assert set(test["ci95"]) == {"recall_fake", "fpr_real", "accuracy", "roc_auc"}
    for interval in test["ci95"].values():
        if interval is not None:
            assert 0.0 <= interval[0] <= interval[1] <= 1.0


# --- Tracking opcional en MLflow -------------------------------------------
def test_record_run_sin_mlflow_avisa_sin_abortar(tmp_path: Path, monkeypatch, capsys) -> None:
    # Arrange: simula que mlflow no esta instalado.
    monkeypatch.setitem(sys.modules, "mlflow", None)
    pairs = [(1, 0.9), (0, 0.2)]
    metrics = evaluate_module.compute_metrics_at(pairs, 0.5)
    calibration = evaluate_module.CalibrationResult(0.5, True, 1.0, 0.0)

    # Act
    evaluate_module._record_run(
        manifest_path=tmp_path / "manifest.json",
        scores_path=None,
        config_path=tmp_path / "threshold.yaml",
        report_path=tmp_path / "report.json",
        calibration=calibration,
        metrics=metrics,
        calibrated_on="val",
        target_recall=0.7,
        max_fpr=0.05,
        tracking_uri=None,
        experiment_name="demo",
        run_name=None,
        author=None,
    )

    # Assert
    assert "MLflow no disponible" in capsys.readouterr().err


def test_parser_acepta_opciones_de_tracking() -> None:
    # Act
    args = evaluate_module.build_parser().parse_args(
        [
            "--track",
            "--tracking-uri",
            "http://localhost:5000",
            "--experiment-name",
            "exp",
            "--run-name",
            "run-1",
            "--author",
            "ana",
        ]
    )

    # Assert
    assert args.track is True
    assert args.tracking_uri == "http://localhost:5000"
    assert args.experiment_name == "exp"
    assert args.run_name == "run-1"
    assert args.author == "ana"
