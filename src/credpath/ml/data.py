"""Dataset loading, caching, and deterministic stratified splitting (Member 3, task T0).

All column names, target labels, split ratios, and seeds come from
``configs/datasets/<dataset>.yaml`` and ``configs/schemas/<dataset>.schema.yaml``.
Protected, id, and excluded columns are never included in model inputs.
"""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Self

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from pydantic import Field, ValidationError, model_validator
from sklearn.model_selection import train_test_split

from credpath.common.errors import ConfigError, CredPathError
from credpath.common.hashing import sha256_hex
from credpath.common.models import ContractModel, DatasetId, NonNegativeInt, Scalar
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from credpath.common.yaml_io import load_yaml_file

_SPLIT_SUM_TOLERANCE = 1e-6


class DataError(CredPathError):
    """Raised when dataset loading, validation, or splitting fails."""


class DatasetSourceConfig(ContractModel):
    """Where to fetch raw data and where to cache it locally."""

    kind: Literal["ucimlrepo", "csv", "parquet"]
    ucimlrepo_id: int | None = Field(default=None, ge=1)
    raw_path: Path | None = None
    cache_path: Path
    rename_columns: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_source_fields(self) -> Self:
        if self.kind == "ucimlrepo" and self.ucimlrepo_id is None:
            raise ValueError("source.ucimlrepo_id is required when source.kind == 'ucimlrepo'")
        if self.kind in {"csv", "parquet"} and self.raw_path is None:
            raise ValueError("source.raw_path is required when source.kind is 'csv' or 'parquet'")
        return self


class DatasetTargetConfig(ContractModel):
    """Target column and positive (adverse) label definition."""

    column: str = Field(min_length=1, max_length=128)
    positive_label: Scalar


class DatasetSplitsConfig(ContractModel):
    """Deterministic stratified train/validation/test split ratios and output location."""

    train: float = Field(gt=0.0, lt=1.0)
    validation: float = Field(gt=0.0, lt=1.0)
    test: float = Field(gt=0.0, lt=1.0)
    seed: NonNegativeInt
    output_dir: Path

    @model_validator(mode="after")
    def _ratios_sum_to_one(self) -> Self:
        total = self.train + self.validation + self.test
        if abs(total - 1.0) > _SPLIT_SUM_TOLERANCE:
            raise ValueError(f"split ratios must sum to 1.0 (got {total:.6f})")
        return self


class LgbmParamsConfig(ContractModel):
    """LightGBM hyperparameters read from dataset YAML (never hardcoded)."""

    objective: Literal["binary"] = "binary"
    n_estimators: int = Field(ge=10, le=5000)
    learning_rate: float = Field(gt=0.0, le=1.0)
    num_leaves: int = Field(ge=2, le=512)
    min_child_samples: int = Field(ge=1, le=1000)
    subsample: float = Field(gt=0.0, le=1.0)
    subsample_freq: int = Field(ge=0, le=50)
    colsample_bytree: float = Field(gt=0.0, le=1.0)


class EnsembleJitterConfig(ContractModel):
    """Hyperparameter jitter bounds for bootstrap ensemble members."""

    num_leaves_delta: tuple[int, int]
    learning_rate_scale: tuple[float, float]
    colsample_bytree_delta: tuple[float, float]
    min_child_samples_delta: tuple[int, int]


class DatasetTrainingConfig(ContractModel):
    """Training, calibration, and background sampling settings per dataset."""

    background_sample_size: int = Field(ge=50, le=20000)
    calibration_method: Literal["isotonic", "platt"]
    warranty_seed_base: NonNegativeInt
    evaluation_seed_base: NonNegativeInt
    stability_seed_base: NonNegativeInt
    lgbm_params: LgbmParamsConfig
    jitter: EnsembleJitterConfig


class DatasetConfig(ContractModel):
    """Validated ``configs/datasets/<dataset>.yaml`` configuration."""

    dataset_id: DatasetId
    source: DatasetSourceConfig
    target: DatasetTargetConfig
    splits: DatasetSplitsConfig
    schema_path: Path
    id_column: str | None = Field(default=None, min_length=1, max_length=128)
    synthesize_id: bool = False
    protected_columns: tuple[str, ...] = ()
    training: DatasetTrainingConfig | None = None


@dataclass(frozen=True)
class DatasetSplits:
    """Deterministic train, validation, and test splits with a canonical data hash."""

    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame
    data_hash: str


def load_dataset_config(path: Path, *, max_bytes: int | None = None) -> DatasetConfig:
    """Load and validate a dataset YAML file.

    Args:
        path: Path to ``configs/datasets/<dataset>.yaml``.
        max_bytes: Optional file size cap.

    Returns:
        Validated immutable :class:`DatasetConfig`.

    Raises:
        ConfigError: If the file cannot be read or fails validation.
    """
    data = load_yaml_file(path, max_bytes=max_bytes)
    try:
        return DatasetConfig.model_validate(data)
    except ValidationError as exc:
        problems = [
            ".".join(str(part) for part in err["loc"]) + ": " + str(err["msg"])
            for err in exc.errors(include_url=False, include_input=False)
        ]
        listed = "\n".join(f"  - {p}" for p in problems)
        raise ConfigError(f"{path}: invalid dataset config:\n{listed}") from exc


def _resolve_path(path: Path, root: Path | None) -> Path:
    if path.is_absolute() or root is None:
        return path
    return root / path


def _fetch_from_ucimlrepo(ucimlrepo_id: int) -> pd.DataFrame:
    try:
        from ucimlrepo import fetch_ucirepo  # type: ignore[import-untyped]
    except ImportError as exc:
        raise DataError("ucimlrepo is required to fetch UCI datasets") from exc

    try:
        dataset = fetch_ucirepo(id=ucimlrepo_id)
    except Exception as exc:
        raise DataError(f"failed to fetch UCI dataset id={ucimlrepo_id}: {exc}") from exc

    original = getattr(dataset.data, "original", None)
    if isinstance(original, pd.DataFrame) and not original.empty:
        return original.copy()
    features = dataset.data.features
    targets = dataset.data.targets
    if isinstance(features, pd.DataFrame) and isinstance(targets, pd.DataFrame):
        return pd.concat([features, targets], axis=1)
    raise DataError(f"UCI dataset id={ucimlrepo_id} returned no usable DataFrame")


def fetch_raw_dataset(
    config: DatasetConfig,
    *,
    root: Path | None = None,
    force: bool = False,
) -> pd.DataFrame:
    """Load raw dataset from cache or fetch from configured source and cache to parquet.

    Args:
        config: Validated dataset configuration.
        root: Optional repository root for resolving relative paths.
        force: Re-fetch from source even if cache file already exists.

    Returns:
        Raw DataFrame with configured column renames applied.

    Raises:
        DataError: If fetching fails or renamed columns conflict.
    """
    cache_path = _resolve_path(config.source.cache_path, root)
    if cache_path.exists() and not force:
        return pd.read_parquet(cache_path)

    if config.source.kind == "ucimlrepo":
        if config.source.ucimlrepo_id is None:
            raise DataError("source.ucimlrepo_id is required for ucimlrepo source")
        frame = _fetch_from_ucimlrepo(config.source.ucimlrepo_id)
    elif config.source.kind == "csv":
        if config.source.raw_path is None:
            raise DataError("source.raw_path is required for csv source")
        raw_path = _resolve_path(config.source.raw_path, root)
        if not raw_path.exists():
            raise DataError(f"raw dataset file not found: {raw_path}")
        frame = pd.read_csv(raw_path)
    else:
        if config.source.raw_path is None:
            raise DataError("source.raw_path is required for parquet source")
        raw_path = _resolve_path(config.source.raw_path, root)
        if not raw_path.exists():
            raise DataError(f"raw dataset file not found: {raw_path}")
        frame = pd.read_parquet(raw_path)

    if config.source.rename_columns:
        frame = frame.rename(columns=config.source.rename_columns)
    if frame.columns.duplicated().any():
        dupes = frame.columns[frame.columns.duplicated()].tolist()
        raise DataError(f"duplicate columns after rename: {dupes}")

    if config.id_column and config.id_column not in frame.columns and config.synthesize_id:
        frame = frame.copy()
        frame.insert(0, config.id_column, np.arange(1, len(frame) + 1, dtype=np.int64))

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(cache_path, index=False)
    return frame


def frame_sha256(frame: pd.DataFrame) -> str:
    """Compute a deterministic SHA-256 digest of a DataFrame's columns and values."""
    buf = io.BytesIO()
    frame.to_csv(buf, index=False, lineterminator="\n")
    return sha256_hex(buf.getvalue())


def _validate_config_against_schema(config: DatasetConfig, schema: FeatureSchema) -> None:
    if config.dataset_id != schema.dataset_id:
        raise DataError(
            f"dataset_id mismatch: config has {config.dataset_id!r}, "
            f"schema has {schema.dataset_id!r}"
        )
    if config.target.column != schema.target.column:
        raise DataError(
            f"target column mismatch: config has {config.target.column!r}, "
            f"schema has {schema.target.column!r}"
        )
    if config.target.positive_label != schema.target.positive_label:
        raise DataError(
            f"target positive_label mismatch: config has {config.target.positive_label!r}, "
            f"schema has {schema.target.positive_label!r}"
        )
    if config.protected_columns:
        schema_protected = {f.name for f in schema.protected_features}
        if set(config.protected_columns) != schema_protected:
            raise DataError(
                f"protected_columns mismatch: config has {sorted(config.protected_columns)}, "
                f"schema has {sorted(schema_protected)}"
            )


def prepare_splits(
    raw_df: pd.DataFrame,
    config: DatasetConfig,
    schema: FeatureSchema,
) -> DatasetSplits:
    """Validate raw data against schema and produce deterministic stratified splits.

    Args:
        raw_df: Raw DataFrame with dataset column names.
        config: Dataset config (split ratios, seed, target, id).
        schema: Validated feature schema.

    Returns:
        :class:`DatasetSplits` with derived features computed and deterministic ``data_hash``.

    Raises:
        DataError: If required columns are missing, target lacks two classes, or splits overlap.
    """
    _validate_config_against_schema(config, schema)

    required_cols = [f.name for f in schema.features if not f.is_derived] + [schema.target.column]
    missing = [col for col in required_cols if col not in raw_df.columns]
    if missing:
        raise DataError(f"raw dataset missing schema columns: {missing}")

    ordered_input_cols = [f.name for f in schema.features if not f.is_derived]
    working = raw_df[[*ordered_input_cols, schema.target.column]].copy()

    # Recompute derived features from input features using the schema's safe expressions.
    derived_frame = schema.compute_derived(working)
    for f in schema.derived_features:
        working[f.name] = derived_frame[f.name]

    # Order columns strictly as: all schema features in schema order, then target column.
    all_cols = [f.name for f in schema.features] + [schema.target.column]
    working = working[all_cols]

    y = (working[schema.target.column] == schema.target.positive_label).astype(np.int64)
    if y.nunique() < 2:
        raise DataError("target column must contain both positive and negative classes")

    seed = config.splits.seed
    train_ratio = config.splits.train
    val_ratio = config.splits.validation
    test_ratio = config.splits.test

    train_df, temp_df, _, temp_y = train_test_split(
        working,
        y,
        train_size=train_ratio,
        stratify=y,
        random_state=seed,
    )
    relative_val = val_ratio / (val_ratio + test_ratio)
    val_df, test_df = train_test_split(
        temp_df,
        train_size=relative_val,
        stratify=temp_y,
        random_state=seed + 1,
    )

    train_clean = train_df.reset_index(drop=True)
    val_clean = val_df.reset_index(drop=True)
    test_clean = test_df.reset_index(drop=True)

    if config.id_column and config.id_column in working.columns:
        tr_ids = set(train_clean[config.id_column].tolist())
        va_ids = set(val_clean[config.id_column].tolist())
        te_ids = set(test_clean[config.id_column].tolist())
        if (tr_ids & va_ids) or (tr_ids & te_ids) or (va_ids & te_ids):
            raise DataError("data split produced overlapping IDs across partitions")

    split_digest = sha256_hex(
        (
            frame_sha256(train_clean)
            + ":"
            + frame_sha256(val_clean)
            + ":"
            + frame_sha256(test_clean)
        ).encode("utf-8")
    )
    return DatasetSplits(
        train=train_clean,
        validation=val_clean,
        test=test_clean,
        data_hash=split_digest,
    )


def save_splits(splits: DatasetSplits, output_dir: Path) -> dict[str, Path]:
    """Persist train, validation, and test parquet files and return their paths."""
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "train": output_dir / "train.parquet",
        "validation": output_dir / "validation.parquet",
        "test": output_dir / "test.parquet",
    }
    splits.train.to_parquet(paths["train"], index=False)
    splits.validation.to_parquet(paths["validation"], index=False)
    splits.test.to_parquet(paths["test"], index=False)
    return paths


def load_splits(output_dir: Path) -> DatasetSplits:
    """Load previously saved splits and recompute their canonical ``data_hash``."""
    train_path = output_dir / "train.parquet"
    val_path = output_dir / "validation.parquet"
    test_path = output_dir / "test.parquet"
    for p in (train_path, val_path, test_path):
        if not p.exists():
            raise DataError(f"split parquet file not found: {p}")
    train_df = pd.read_parquet(train_path)
    val_df = pd.read_parquet(val_path)
    test_df = pd.read_parquet(test_path)
    split_digest = sha256_hex(
        (frame_sha256(train_df) + ":" + frame_sha256(val_df) + ":" + frame_sha256(test_df)).encode(
            "utf-8"
        )
    )
    return DatasetSplits(train=train_df, validation=val_df, test=test_df, data_hash=split_digest)


def extract_model_inputs(frame: pd.DataFrame, schema: FeatureSchema) -> pd.DataFrame:
    """Extract only ``schema.model_features`` in exact schema order.

    Protected, id, excluded, and target columns are strictly excluded.
    """
    cols = [f.name for f in schema.model_features]
    missing = [col for col in cols if col not in frame.columns]
    if missing:
        raise DataError(f"frame missing required model feature columns: {missing}")
    return frame[cols].copy()


def extract_target(frame: pd.DataFrame, schema: FeatureSchema) -> NDArray[np.int64]:
    """Extract binary integer target (1 = positive/adverse label, 0 = otherwise)."""
    col = schema.target.column
    if col not in frame.columns:
        raise DataError(f"frame missing target column {col!r}")
    return np.asarray(frame[col] == schema.target.positive_label, dtype=np.int64)


def run_data_pipeline(
    dataset_config_path: Path,
    *,
    root: Path | None = None,
    force_fetch: bool = False,
) -> tuple[DatasetSplits, dict[str, Path]]:
    """Load config + schema, fetch raw data, compute deterministic splits, and save parquets."""
    config = load_dataset_config(dataset_config_path)
    schema = load_schema(_resolve_path(config.schema_path, root))
    raw_df = fetch_raw_dataset(config, root=root, force=force_fetch)
    splits = prepare_splits(raw_df, config, schema)
    saved = save_splits(splits, _resolve_path(config.splits.output_dir, root))
    return splits, saved


def _split_summary(name: str, df: pd.DataFrame, schema: FeatureSchema) -> dict[str, Any]:
    y = extract_target(df, schema)
    return {
        "split": name,
        "rows": len(df),
        "positive_rate": round(float(y.mean()), 4),
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: ``python -m credpath.ml.data --dataset taiwan_default``."""
    parser = argparse.ArgumentParser(description="Fetch dataset and build deterministic splits.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dataset", help="Dataset id under configs/datasets/<dataset>.yaml")
    group.add_argument("--config", type=Path, help="Explicit path to dataset config YAML")
    parser.add_argument("--force", action="store_true", help="Re-fetch raw data ignoring cache")
    args = parser.parse_args(argv)

    root = Path.cwd()
    config_path = (
        args.config if args.config else root / "configs" / "datasets" / f"{args.dataset}.yaml"
    )
    try:
        config = load_dataset_config(config_path)
        schema = load_schema(_resolve_path(config.schema_path, root))
        splits, saved = run_data_pipeline(config_path, root=root, force_fetch=args.force)
    except CredPathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summaries = [
        _split_summary("train", splits.train, schema),
        _split_summary("validation", splits.validation, schema),
        _split_summary("test", splits.test, schema),
    ]
    print(f"OK {config.dataset_id}: data_hash={splits.data_hash[:16]}...")
    for item in summaries:
        print(f"  {item['split']}: rows={item['rows']}, positive_rate={item['positive_rate']}")
    print(f"  saved to: {saved['train'].parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
