"""Unit tests for M3-T6: E1-E5 evaluation suite and fairness/Recourse Parity."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from credpath.common.config import load_policy
from credpath.common.schema_loader import load_schema
from credpath.ml.data import load_dataset_config, prepare_splits
from credpath.ml.train import train_from_splits
from credpath.xai.benchmarks import run_full_evaluation

REPO_ROOT = Path(__file__).resolve().parents[2]


def _synthetic_taiwan_df(schema_path: Path, n_rows: int = 260) -> pd.DataFrame:
    schema = load_schema(schema_path)
    rng = np.random.default_rng(77)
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
                data[feat.name] = rng.integers(30000, 250000, size=n_rows)
            elif feat.name == "PAY_0":
                data[feat.name] = rng.integers(-1, 5, size=n_rows)
            elif feat.name == "BILL_AMT1":
                data[feat.name] = rng.integers(0, 120000, size=n_rows)
            elif feat.name == "PAY_AMT1":
                data[feat.name] = rng.integers(0, 20000, size=n_rows)
            else:
                low = max(feat.bounds.min, 0.0)
                high = min(feat.bounds.max, 80000.0)
                data[feat.name] = rng.uniform(low, high, size=n_rows).round(2)

    df = pd.DataFrame(data)
    logit = (
        0.9 * df["PAY_0"].astype(float)
        + (df["BILL_AMT1"].astype(float) / df["LIMIT_BAL"].astype(float))
        - 1.1
    )
    prob = 1.0 / (1.0 + np.exp(-logit))
    df[schema.target.column] = (rng.uniform(0.0, 1.0, size=n_rows) < prob).astype(np.int64)
    return df


def test_run_full_evaluation_e1_to_e5(tmp_path: Path) -> None:
    cfg = load_dataset_config(REPO_ROOT / "configs/datasets/taiwan_default.yaml")
    schema_path = REPO_ROOT / cfg.schema_path
    policy_path = REPO_ROOT / "configs/policy.yaml"
    schema = load_schema(schema_path)
    policy = load_policy(policy_path)

    # Keep test runtime fast by shrinking ensemble sizes & n_noise on a copied PolicyConfig.
    fast_policy = policy.model_copy(
        update={
            "ensemble": policy.ensemble.model_copy(
                update={"warranty_size": 4, "evaluation_size": 4, "stability_size": 2}
            ),
            "warranty": policy.warranty.model_copy(update={"n_noise": 20}),
            "xai": policy.xai.model_copy(update={"lime_num_samples": 120}),
        }
    )

    raw = _synthetic_taiwan_df(schema_path, n_rows=260)
    splits = prepare_splits(raw, cfg, schema)
    test_path = tmp_path / "test.parquet"
    splits.test.to_parquet(test_path, index=False)

    bundle_dir = tmp_path / "v1"
    train_from_splits(
        splits=splits,
        config=cfg,
        schema=schema,
        policy=fast_policy,
        schema_path=schema_path,
        policy_path=policy_path,
        bundle_dir=bundle_dir,
        version="v1",
        include_eval_ensemble=True,
    )

    reports_dir = tmp_path / "reports"
    metrics = run_full_evaluation(
        bundle_dir=bundle_dir,
        test_split_path=test_path,
        reports_dir=reports_dir,
        e1_applicants=5,
        e2_rows=16,
        e3_rows=10,
        e4_fast_rows=4,
        e4_slow_rows=3,
        e5_per_group=2,
        seed=42,
    )

    assert (reports_dir / "metrics.json").exists()
    assert (reports_dir / "report.md").exists()
    for fig in (
        "e1_validity_after_update.json",
        "e2_risk_coverage.json",
        "e3_faithfulness.json",
        "e4_latency_memory.json",
        "e5_fairness_recourse_parity.json",
    ):
        assert (reports_dir / "figures" / fig).exists()

    parsed = json.loads((reports_dir / "metrics.json").read_text(encoding="utf-8"))
    assert parsed["bundle_version"] == "v1"
    assert parsed["E1_validity_after_update"]["n_evaluation_models"] == 4
    assert set(parsed["E5_fairness_recourse_parity"]["protected_attributes"]) == {
        f.name for f in schema.protected_features
    }
    assert parsed == metrics
