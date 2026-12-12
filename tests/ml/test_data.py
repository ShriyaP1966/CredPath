"""Unit tests for M3-T0: Taiwan dataset config, schema YAML, and deterministic splitting."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from credpath.common.errors import ConfigError
from credpath.common.schema_loader import load_schema
from credpath.ml.data import (
    DataError,
    extract_model_inputs,
    extract_target,
    fetch_raw_dataset,
    load_dataset_config,
    load_splits,
    prepare_splits,
    run_data_pipeline,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _synthetic_frame(schema_path: Path, n_rows: int = 100) -> pd.DataFrame:
    schema = load_schema(schema_path)
    rng = np.random.default_rng(42)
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
            low = max(feat.bounds.min, 1.0) if feat.name == "LIMIT_BAL" else feat.bounds.min
            data[feat.name] = rng.uniform(low, feat.bounds.max, size=n_rows).round(2)
    # 30% positive rate so stratification has plenty of both classes.
    y = np.zeros(n_rows, dtype=np.int64)
    y[: n_rows // 3] = 1
    rng.shuffle(y)
    data[schema.target.column] = y
    return pd.DataFrame(data)


def test_taiwan_config_and_schema_validate() -> None:
    cfg = load_dataset_config(REPO_ROOT / "configs/datasets/taiwan_default.yaml")
    schema = load_schema(REPO_ROOT / cfg.schema_path)
    assert cfg.dataset_id == "taiwan_default"
    assert schema.dataset_id == "taiwan_default"
    protected_names = {f.name for f in schema.protected_features}
    model_names = {f.name for f in schema.model_features}
    assert protected_names == set(cfg.protected_columns)
    assert protected_names.isdisjoint(model_names)
    assert cfg.id_column not in model_names
    assert schema.target.column not in model_names


def test_prepare_splits_is_deterministic_stratified_and_disjoint() -> None:
    cfg = load_dataset_config(REPO_ROOT / "configs/datasets/taiwan_default.yaml")
    schema = load_schema(REPO_ROOT / cfg.schema_path)
    raw = _synthetic_frame(REPO_ROOT / cfg.schema_path, n_rows=120)

    splits_a = prepare_splits(raw, cfg, schema)
    splits_b = prepare_splits(raw, cfg, schema)

    assert splits_a.data_hash == splits_b.data_hash
    assert len(splits_a.train) == 72
    assert len(splits_a.validation) == 24
    assert len(splits_a.test) == 24

    # Check IDs are completely disjoint across splits.
    assert cfg.id_column is not None
    tr_ids = set(splits_a.train[cfg.id_column])
    va_ids = set(splits_a.validation[cfg.id_column])
    te_ids = set(splits_a.test[cfg.id_column])
    assert tr_ids.isdisjoint(va_ids)
    assert tr_ids.isdisjoint(te_ids)
    assert va_ids.isdisjoint(te_ids)

    # Check derived feature was computed and protected/id/target are excluded from model inputs.
    X_train = extract_model_inputs(splits_a.train, schema)
    y_train = extract_target(splits_a.train, schema)
    assert list(X_train.columns) == [f.name for f in schema.model_features]
    assert "utilization" in X_train.columns
    for col in (*cfg.protected_columns, cfg.id_column, cfg.target.column):
        assert col not in X_train.columns
    assert len(y_train) == len(X_train)


def test_csv_source_rename_cache_and_roundtrip_splits(tmp_path: Path) -> None:
    raw_csv = tmp_path / "sample.csv"
    df = pd.DataFrame(
        {
            "col_a": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0],
            "col_p": [1, 2, 1, 2, 1, 2, 1, 2, 1, 2],
            "y": [0, 1, 0, 1, 0, 0, 1, 0, 1, 0],
        }
    )
    df.to_csv(raw_csv, index=False)

    schema_path = tmp_path / "mini.schema.yaml"
    schema_path.write_text(
        """
dataset_id: mini_ds
target: {column: outcome, positive_label: 1}
features:
  - name: row_id
    label_key: feature.row_id.label
    type: numeric
    role: id
    mutability: immutable
    bounds: {min: 1, max: 100}
  - name: group_code
    label_key: feature.group_code.label
    type: categorical
    role: protected
    mutability: immutable
    categories: [1, 2]
  - name: amount
    label_key: feature.amount.label
    type: numeric
    role: feature
    mutability: mutable
    direction: decrease_only
    bounds: {min: 0, max: 500}
    step: 5
    cost_weight: 1.0
    measurement_noise: {kind: absolute, value: 1.0}
""",
        encoding="utf-8",
    )

    cfg_path = tmp_path / "mini.yaml"
    cfg_path.write_text(
        f"""
dataset_id: mini_ds
source:
  kind: csv
  raw_path: {raw_csv.as_posix()}
  cache_path: {(tmp_path / "cache.parquet").as_posix()}
  rename_columns:
    col_a: amount
    col_p: group_code
    y: outcome
target:
  column: outcome
  positive_label: 1
splits:
  train: 0.6
  validation: 0.2
  test: 0.2
  seed: 7
  output_dir: {(tmp_path / "splits").as_posix()}
schema_path: {schema_path.as_posix()}
id_column: row_id
synthesize_id: true
protected_columns: [group_code]
""",
        encoding="utf-8",
    )

    splits, saved = run_data_pipeline(cfg_path)
    assert saved["train"].exists()
    reloaded = load_splits(tmp_path / "splits")
    assert reloaded.data_hash == splits.data_hash

    # Cached parquet is used when source CSV is removed.
    raw_csv.unlink()
    cached = fetch_raw_dataset(load_dataset_config(cfg_path))
    assert "row_id" in cached.columns
    assert len(cached) == 10


def test_invalid_configs_and_missing_columns_raise(tmp_path: Path) -> None:
    bad_cfg = tmp_path / "bad.yaml"
    bad_cfg.write_text(
        """
dataset_id: bad_ds
source:
  kind: csv
  cache_path: cache.parquet
target: {column: y, positive_label: 1}
splits: {train: 0.5, validation: 0.2, test: 0.2, seed: 1, output_dir: out}
schema_path: mini.schema.yaml
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_dataset_config(bad_cfg)

    cfg = load_dataset_config(REPO_ROOT / "configs/datasets/taiwan_default.yaml")
    schema = load_schema(REPO_ROOT / cfg.schema_path)
    raw = _synthetic_frame(REPO_ROOT / cfg.schema_path, n_rows=20).drop(columns=["PAY_0"])
    with pytest.raises(DataError, match="missing schema columns"):
        prepare_splits(raw, cfg, schema)
