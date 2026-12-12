"""Unit & integration tests for M3-T1: training, calibration, bundle verify/load, recourse."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from credpath.common.config import load_policy
from credpath.common.models import checked_predict_proba
from credpath.common.schema_loader import load_schema
from credpath.ml.bundle import BundleVerificationError, load_bundle, verify_bundle
from credpath.ml.data import extract_model_inputs, load_dataset_config, prepare_splits
from credpath.ml.ensemble import LightGBMPredictor
from credpath.ml.train import train_from_splits
from credpath.ml.verify_bundle import main as verify_cli_main
from credpath.recourse.robust import find_robust_paths

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_synthetic_dataset(schema_path: Path, n_rows: int = 300) -> pd.DataFrame:
    schema = load_schema(schema_path)
    rng = np.random.default_rng(123)
    data: dict[str, object] = {}
    for feat in schema.features:
        if feat.is_derived:
            continue
        if feat.role.value == "id":
            data[feat.name] = np.arange(1, n_rows + 1, dtype=np.int64)
        elif feat.categories is not None:
            data[feat.name] = rng.choice(list(feat.categories), size=n_rows)
        elif feat.type.value == "binary":
            data[feat.name] = rng.integers(0, 2, size=n_rows)
        else:
            assert feat.bounds is not None
            if feat.name == "LIMIT_BAL":
                data[feat.name] = rng.integers(20000, 300000, size=n_rows)
            elif feat.name == "PAY_0":
                data[feat.name] = rng.integers(-1, 5, size=n_rows)
            elif feat.name == "BILL_AMT1":
                data[feat.name] = rng.integers(0, 150000, size=n_rows)
            elif feat.name == "PAY_AMT1":
                data[feat.name] = rng.integers(0, 20000, size=n_rows)
            else:
                low = max(feat.bounds.min, 0.0)
                high = min(feat.bounds.max, 100000.0)
                data[feat.name] = rng.uniform(low, high, size=n_rows).round(2)

    df = pd.DataFrame(data)
    # Signal correlated with PAY_0 and BILL_AMT1 so LightGBM learns a real boundary.
    logit = (
        0.9 * df["PAY_0"].astype(float)
        + (df["BILL_AMT1"].astype(float) / df["LIMIT_BAL"].astype(float))
        - 1.2
    )
    prob = 1.0 / (1.0 + np.exp(-logit))
    df[schema.target.column] = (rng.uniform(0.0, 1.0, size=n_rows) < prob).astype(np.int64)
    return df


def test_training_determinism_tamper_detection_and_shap_additivity(tmp_path: Path) -> None:
    cfg_path = REPO_ROOT / "configs/datasets/taiwan_default.yaml"
    policy_path = REPO_ROOT / "configs/policy.yaml"
    cfg = load_dataset_config(cfg_path)
    schema_path = REPO_ROOT / cfg.schema_path
    schema = load_schema(schema_path)
    policy = load_policy(policy_path)

    raw = _make_synthetic_dataset(schema_path, n_rows=320)
    splits = prepare_splits(raw, cfg, schema)

    bundle_a = tmp_path / "bundle_a"
    bundle_b = tmp_path / "bundle_b"

    sum_a = train_from_splits(
        splits=splits,
        config=cfg,
        schema=schema,
        policy=policy,
        schema_path=schema_path,
        policy_path=policy_path,
        bundle_dir=bundle_a,
        version="v0",
    )
    sum_b = train_from_splits(
        splits=splits,
        config=cfg,
        schema=schema,
        policy=policy,
        schema_path=schema_path,
        policy_path=policy_path,
        bundle_dir=bundle_b,
        version="v0",
    )

    # Same seed + same splits => identical files, seeds and data hash. `created_at` is wall-clock
    # metadata and is documented to differ between runs, so the manifest bytes are not compared.
    assert sum_a.manifest.files == sum_b.manifest.files
    assert sum_a.manifest.seeds == sum_b.manifest.seeds
    assert sum_a.manifest.data_hash == sum_b.manifest.data_hash
    for summary in (sum_a, sum_b):
        assert summary.manifest.created_at is not None
        assert summary.manifest.created_at.tzinfo is not None
    assert len(sum_a.manifest.seeds["warranty_ensemble"]) == policy.ensemble.warranty_size
    assert len(sum_a.manifest.seeds["stability_ensemble"]) == policy.ensemble.stability_size
    assert verify_cli_main([str(bundle_a)]) == 0

    loaded = load_bundle(bundle_a)
    assert len(loaded.warranty_ensemble) == policy.ensemble.warranty_size
    assert len(loaded.stability_ensemble) == policy.ensemble.stability_size
    assert list(loaded.background.columns) == [f.name for f in schema.model_features]

    # Calibrated Predictor contract + SHAP additivity on LightGBMPredictor.
    X_test = extract_model_inputs(splits.test, schema).iloc[:10]
    p_main = checked_predict_proba(loaded.main_model, X_test)
    assert p_main.shape == (10,)
    for member in loaded.warranty_ensemble[:3]:
        p_mem = checked_predict_proba(member, X_test)
        assert p_mem.shape == (10,)

    assert isinstance(loaded.main_model, LightGBMPredictor)
    contrib, base = loaded.main_model.contributions_with_base(X_test)
    margins = loaded.main_model.raw_margins(X_test)
    np.testing.assert_allclose(contrib.sum(axis=1) + base, margins, atol=1e-5)

    # Tampering a single byte in model.txt must fail verification.
    model_file = bundle_a / "model.txt"
    original = model_file.read_bytes()
    tampered = bytearray(original)
    tampered[-1] = ord("0") if tampered[-1] != ord("0") else ord("1")
    model_file.write_bytes(bytes(tampered))
    with pytest.raises(BundleVerificationError, match="SHA-256 mismatch"):
        verify_bundle(bundle_a)
    assert verify_cli_main([str(bundle_a)]) == 1

    # Restore model.txt, then place a forbidden pickle file -> must reject.
    model_file.write_bytes(original)
    (bundle_a / "bad.pkl").write_bytes(b"not allowed")
    with pytest.raises(BundleVerificationError, match="forbidden"):
        verify_bundle(bundle_a)


def test_verified_bundle_works_with_recourse_warranty(tmp_path: Path) -> None:
    cfg_path = REPO_ROOT / "configs/datasets/taiwan_default.yaml"
    policy_path = REPO_ROOT / "configs/policy.yaml"
    cfg = load_dataset_config(cfg_path)
    schema_path = REPO_ROOT / cfg.schema_path
    schema = load_schema(schema_path)
    policy = load_policy(policy_path)

    raw = _make_synthetic_dataset(schema_path, n_rows=320)
    splits = prepare_splits(raw, cfg, schema)
    bundle_dir = tmp_path / "bundle_recourse"
    train_from_splits(
        splits=splits,
        config=cfg,
        schema=schema,
        policy=policy,
        schema_path=schema_path,
        policy_path=policy_path,
        bundle_dir=bundle_dir,
        version="v0",
    )

    loaded = load_bundle(bundle_dir)
    # Pick a rejected row from test split.
    X_test = extract_model_inputs(splits.test, schema)
    risks = checked_predict_proba(loaded.main_model, X_test)
    rejected_indices = np.where(risks > policy.decision.approval_threshold)[0]
    assert len(rejected_indices) > 0
    row = splits.test.iloc[int(rejected_indices[0])]
    applicant = {
        f.name: row[f.name].item() if hasattr(row[f.name], "item") else row[f.name]
        for f in schema.input_features
    }

    res = find_robust_paths(
        applicant,
        predictor=loaded.main_model,
        ensemble=loaded.warranty_ensemble,
        schema=schema,
        policy=policy,
        background=loaded.background,
        provenance=loaded.provenance,
    )
    assert res.status.value in {"feasible", "low_warranty", "no_feasible_path"}
    if res.paths:
        assert res.paths[0].warranty is not None
        assert res.paths[0].warranty.n_models == len(loaded.warranty_ensemble)


def test_v1_bundle_has_separate_evaluation_ensemble(tmp_path: Path) -> None:
    cfg_path = REPO_ROOT / "configs/datasets/taiwan_default.yaml"
    policy_path = REPO_ROOT / "configs/policy.yaml"
    cfg = load_dataset_config(cfg_path)
    schema_path = REPO_ROOT / cfg.schema_path
    schema = load_schema(schema_path)
    policy = load_policy(policy_path)

    raw = _make_synthetic_dataset(schema_path, n_rows=320)
    splits = prepare_splits(raw, cfg, schema)
    bundle_dir = tmp_path / "bundle_v1"
    summary = train_from_splits(
        splits=splits,
        config=cfg,
        schema=schema,
        policy=policy,
        schema_path=schema_path,
        policy_path=policy_path,
        bundle_dir=bundle_dir,
        version="v1",
        include_eval_ensemble=True,
    )

    loaded = load_bundle(bundle_dir)
    assert len(loaded.warranty_ensemble) == policy.ensemble.warranty_size
    assert len(loaded.evaluation_ensemble) == policy.ensemble.evaluation_size
    w_seeds = set(summary.manifest.seeds["warranty_ensemble"])
    e_seeds = set(summary.manifest.seeds["evaluation_ensemble"])
    assert w_seeds.isdisjoint(e_seeds)
    w_hashes = {
        h for name, h in summary.manifest.files.items() if name.startswith("ensemble/m")
    }
    e_hashes = {
        h for name, h in summary.manifest.files.items() if name.startswith("ensemble/e")
    }
    assert w_hashes.isdisjoint(e_hashes)
