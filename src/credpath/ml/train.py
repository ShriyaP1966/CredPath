"""Training pipeline: main LightGBM model, validation calibration, warranty ensemble, bundle.

python -m credpath.ml.train --dataset taiwan_default --version v0
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import train_test_split

from credpath.common.config import PolicyConfig, load_policy
from credpath.common.errors import CredPathError
from credpath.common.hashing import canonical_hash
from credpath.common.models import BundleManifest
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from credpath.ml.bundle import load_bundle, write_bundle
from credpath.ml.calibrate import fit_calibrator
from credpath.ml.data import (
    DataError,
    DatasetConfig,
    DatasetSplits,
    extract_model_inputs,
    extract_target,
    load_dataset_config,
    load_splits,
    run_data_pipeline,
)
from credpath.ml.ensemble import (
    LightGBMPredictor,
    TrainedMember,
    prepare_model_matrix,
    train_bootstrap_ensemble,
    train_evaluation_ensemble,
    train_lightgbm_booster,
)
from credpath.xai.explain import compute_applicant_signals
from credpath.xai.reliability import fit_reliability_meta


@dataclass(frozen=True)
class TrainSummary:
    """Validation metrics and manifest produced by :func:`train_bundle`."""

    bundle_dir: Path
    manifest: BundleManifest
    bundle_hash: str
    val_auc: float
    val_brier_raw: float
    val_brier_calibrated: float


def sample_background(
    train_df: pd.DataFrame,
    schema: FeatureSchema,
    *,
    n_samples: int,
    seed: int,
) -> pd.DataFrame:
    """Draw a deterministic stratified background sample in ``schema.model_features`` order."""
    X_train = extract_model_inputs(train_df, schema)
    y_train = extract_target(train_df, schema)
    if len(X_train) <= n_samples:
        return X_train.reset_index(drop=True)
    _, bg_df = train_test_split(
        X_train,
        test_size=n_samples,
        stratify=y_train,
        random_state=seed,
    )
    if not isinstance(bg_df, pd.DataFrame):
        raise DataError("stratified background sampling did not return a DataFrame")
    return bg_df.reset_index(drop=True)


def _resolve_path(path: Path, root: Path | None) -> Path:
    if path.is_absolute() or root is None:
        return path
    return root / path


def _load_or_build_splits(
    config: DatasetConfig,
    config_path: Path,
    *,
    root: Path | None,
) -> DatasetSplits:
    splits_dir = _resolve_path(config.splits.output_dir, root)
    if (splits_dir / "train.parquet").exists():
        return load_splits(splits_dir)
    splits, _ = run_data_pipeline(config_path, root=root)
    return splits


def _fit_validation_reliability_meta(
    *,
    X_val: pd.DataFrame,
    y_val: np.ndarray,
    main_predictor: LightGBMPredictor,
    stability_predictors: list[LightGBMPredictor],
    schema: FeatureSchema,
    policy: PolicyConfig,
    background: pd.DataFrame,
    seed: int,
) -> dict[str, object]:
    """Train the Reliability Gate logistic regression meta-model on validation rows."""
    max_rows = min(len(X_val), policy.reliability.train_rows)
    if len(X_val) > max_rows:
        _, sub_idx = train_test_split(
            np.arange(len(X_val)),
            test_size=max_rows,
            stratify=y_val,
            random_state=seed,
        )
        chosen = np.sort(np.asarray(sub_idx, dtype=np.int64))
    else:
        chosen = np.arange(len(X_val), dtype=np.int64)

    X_sub = X_val.iloc[chosen].reset_index(drop=True)
    y_sub = y_val[chosen]
    risks = main_predictor.predict_proba(X_sub)
    is_error = ((risks > policy.decision.approval_threshold).astype(np.int64) != y_sub).astype(
        np.int64
    )

    signals = np.empty((len(X_sub), 5), dtype=np.float64)
    for i in range(len(X_sub)):
        _, _, breakdown, _ = compute_applicant_signals(
            predictor=main_predictor,
            X=X_sub.iloc[[i]],
            schema=schema,
            policy=policy,
            background=background,
            stability_ensemble=stability_predictors,
        )
        signals[i, 0] = breakdown.margin
        signals[i, 1] = breakdown.seed_stability
        signals[i, 2] = breakdown.method_agreement
        signals[i, 3] = breakdown.ensemble_disagreement
        signals[i, 4] = breakdown.ensemble_stability

    meta_model = fit_reliability_meta(
        signals,
        is_error,
        review_budget=policy.reliability.review_budget,
        seed=seed,
    )
    return meta_model.to_dict()


def train_from_splits(
    *,
    splits: DatasetSplits,
    config: DatasetConfig,
    schema: FeatureSchema,
    policy: PolicyConfig,
    schema_path: Path,
    policy_path: Path,
    bundle_dir: Path,
    version: str = "v0",
    include_eval_ensemble: bool = False,
) -> TrainSummary:
    """Train main model, calibration, and warranty ensemble from existing ``DatasetSplits``."""
    if config.training is None:
        raise DataError(f"dataset config {config.dataset_id!r} is missing 'training' section")

    train_cfg = config.training
    X_train = extract_model_inputs(splits.train, schema)
    y_train = extract_target(splits.train, schema)
    X_val = extract_model_inputs(splits.validation, schema)
    y_val = extract_target(splits.validation, schema)

    base_params = train_cfg.lgbm_params.model_dump(mode="python")
    n_rounds = int(base_params.pop("n_estimators"))
    main_seed = config.splits.seed

    main_booster = train_lightgbm_booster(
        X_train,
        y_train,
        schema,
        base_params,
        seed=main_seed,
        num_boost_round=n_rounds,
    )
    val_matrix = prepare_model_matrix(X_val, schema)
    raw_val_probs = np.asarray(main_booster.predict(val_matrix), dtype=np.float64)
    main_calibrator = fit_calibrator(
        raw_val_probs,
        y_val,
        method=train_cfg.calibration_method,
    )
    main_member = TrainedMember(
        name="model.txt",
        seed=main_seed,
        booster=main_booster,
        calibrator=main_calibrator,
    )

    warranty_seeds = [
        train_cfg.warranty_seed_base + i for i in range(policy.ensemble.warranty_size)
    ]
    warranty_members = train_bootstrap_ensemble(
        X_train,
        y_train,
        X_val,
        y_val,
        schema,
        train_cfg.lgbm_params,
        train_cfg.jitter,
        seeds=warranty_seeds,
        calibration_method=train_cfg.calibration_method,
        prefix="ensemble/m",
    )

    background = sample_background(
        splits.train,
        schema,
        n_samples=train_cfg.background_sample_size,
        seed=main_seed,
    )

    stability_seeds = [
        train_cfg.stability_seed_base + i for i in range(policy.ensemble.stability_size)
    ]
    stability_members = train_bootstrap_ensemble(
        X_train,
        y_train,
        X_val,
        y_val,
        schema,
        train_cfg.lgbm_params,
        train_cfg.jitter,
        seeds=stability_seeds,
        calibration_method=train_cfg.calibration_method,
        prefix="ensemble/s",
    )

    evaluation_members: list[TrainedMember] = []
    if include_eval_ensemble:
        eval_seeds = [
            train_cfg.evaluation_seed_base + i for i in range(policy.ensemble.evaluation_size)
        ]
        X_train_val = pd.concat([X_train, X_val], ignore_index=True)
        y_train_val = np.concatenate([y_train, y_val])
        evaluation_members = train_evaluation_ensemble(
            X_train_val,
            y_train_val,
            schema,
            train_cfg.lgbm_params,
            train_cfg.jitter,
            seeds=eval_seeds,
            calibration_method=train_cfg.calibration_method,
            prefix="ensemble/e",
        )

    predictor = LightGBMPredictor(main_booster, main_calibrator, schema)
    stability_predictors = [
        LightGBMPredictor(m.booster, m.calibrator, schema) for m in stability_members
    ]
    reliability_meta = _fit_validation_reliability_meta(
        X_val=X_val,
        y_val=y_val,
        main_predictor=predictor,
        stability_predictors=stability_predictors,
        schema=schema,
        policy=policy,
        background=background,
        seed=main_seed,
    )

    manifest = write_bundle(
        bundle_dir,
        dataset_id=config.dataset_id,
        version=version,
        data_hash=splits.data_hash,
        schema_path=schema_path,
        policy_path=policy_path,
        background=background,
        main_member=main_member,
        warranty_members=warranty_members,
        stability_members=stability_members,
        evaluation_members=evaluation_members,
        reliability_meta=reliability_meta,
    )
    bundle_hash = canonical_hash(manifest.model_dump(mode="json"))

    cal_val_probs = predictor.predict_proba(X_val)
    val_auc = float(roc_auc_score(y_val, cal_val_probs))
    val_brier_raw = float(brier_score_loss(y_val, raw_val_probs))
    val_brier_cal = float(brier_score_loss(y_val, cal_val_probs))

    return TrainSummary(
        bundle_dir=bundle_dir,
        manifest=manifest,
        bundle_hash=bundle_hash,
        val_auc=val_auc,
        val_brier_raw=val_brier_raw,
        val_brier_calibrated=val_brier_cal,
    )


def train_bundle(
    dataset_config_path: Path,
    policy_path: Path,
    *,
    version: str = "v0",
    include_eval_ensemble: bool | None = None,
    root: Path | None = None,
) -> TrainSummary:
    """Load dataset splits and configs, train models, and write a verified bundle."""
    config = load_dataset_config(dataset_config_path)
    schema_path = _resolve_path(config.schema_path, root)
    schema = load_schema(schema_path)
    policy = load_policy(policy_path)
    splits = _load_or_build_splits(config, dataset_config_path, root=root)
    bundle_dir = _resolve_path(Path("artifacts") / config.dataset_id / version, root)
    eval_flag = (version != "v0") if include_eval_ensemble is None else include_eval_ensemble
    return train_from_splits(
        splits=splits,
        config=config,
        schema=schema,
        policy=policy,
        schema_path=schema_path,
        policy_path=policy_path,
        bundle_dir=bundle_dir,
        version=version,
        include_eval_ensemble=eval_flag,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: ``python -m credpath.ml.train --dataset taiwan_default --version v0``."""
    parser = argparse.ArgumentParser(description="Train CredPath model and warranty ensemble.")
    parser.add_argument("--dataset", required=True, help="Dataset id under configs/datasets/")
    parser.add_argument("--version", default="v0", help="Bundle version directory (e.g. v0)")
    parser.add_argument(
        "--policy",
        type=Path,
        default=Path("configs/policy.yaml"),
        help="Path to configs/policy.yaml",
    )
    parser.add_argument(
        "--include-eval-ensemble",
        action="store_true",
        help="Train the separate evaluation ensemble (default: enabled whenever --version != v0)",
    )
    args = parser.parse_args(argv)

    root = Path.cwd()
    dataset_config_path = root / "configs" / "datasets" / f"{args.dataset}.yaml"
    policy_path = _resolve_path(args.policy, root)
    include_eval = True if args.include_eval_ensemble else None
    try:
        summary = train_bundle(
            dataset_config_path,
            policy_path,
            version=args.version,
            include_eval_ensemble=include_eval,
            root=root,
        )
        loaded = load_bundle(summary.bundle_dir)
    except CredPathError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(
        f"OK trained {summary.manifest.dataset_id}/{summary.manifest.version}: "
        f"warranty_models={len(loaded.warranty_ensemble)}, "
        f"stability_models={len(loaded.stability_ensemble)}, "
        f"evaluation_models={len(loaded.evaluation_ensemble)}, "
        f"background_rows={len(loaded.background)}"
    )
    print(f"  bundle_dir: {summary.bundle_dir}")
    print(f"  bundle_hash: {summary.bundle_hash}")
    print(
        f"  validation: AUC={summary.val_auc:.4f}, "
        f"Brier_raw={summary.val_brier_raw:.4f}, "
        f"Brier_calibrated={summary.val_brier_calibrated:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
