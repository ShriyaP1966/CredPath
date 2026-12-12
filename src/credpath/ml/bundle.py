"""Model bundle creation, SHA-256 verification, and loading (Member 3, handoff H2).

Every bundle is verified against ``manifest.json`` **before** any model, calibration, schema,
policy, or parquet file is parsed. Pickle/joblib/raw PyTorch weights are strictly forbidden.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import lightgbm as lgb
import pandas as pd
from pydantic import ValidationError

from credpath.common.config import PolicyConfig, load_policy, policy_hash
from credpath.common.errors import CredPathError
from credpath.common.hashing import canonical_hash, sha256_hex
from credpath.common.models import BundleManifest, ModelType, Predictor, Provenance
from credpath.common.schema_loader import load_schema
from credpath.common.schema_models import FeatureSchema
from credpath.ml.calibrate import calibrator_from_dict
from credpath.ml.ensemble import LightGBMPredictor, TrainedMember

_FORBIDDEN_SUFFIXES = {".pkl", ".pickle", ".joblib", ".pt", ".pth"}
_TRACKED_PACKAGES = ("lightgbm", "numpy", "pandas", "pydantic", "scikit-learn", "pyarrow")
# calibration.json is per-model: every member carries its own calibrator fitted on data that
# member did not train on (main: validation split, bootstrap members: the validation split too).
_CALIBRATION_SCOPE = "per_model"


class BundleVerificationError(CredPathError):
    """Raised when a bundle fails manifest validation, file existence, or SHA-256 checks."""


@dataclass(frozen=True)
class VerifiedBundle:
    """Loaded, SHA-256-verified model bundle ready for ``recourse/``, ``xai/``, and ``api/``."""

    manifest: BundleManifest
    bundle_hash: str
    provenance: Provenance
    schema: FeatureSchema
    policy: PolicyConfig
    background: pd.DataFrame
    main_model: Predictor
    warranty_ensemble: tuple[Predictor, ...]
    stability_ensemble: tuple[Predictor, ...]
    evaluation_ensemble: tuple[Predictor, ...]
    reliability_meta: dict[str, Any]


def _sha256_file(path: Path) -> str:
    return sha256_hex(path.read_bytes())


def _installed_library_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for name in _TRACKED_PACKAGES:
        try:
            versions[name] = pkg_version(name)
        except PackageNotFoundError:
            continue
    return versions


def verify_bundle(bundle_dir: Path) -> BundleManifest:
    """Verify every file in ``bundle_dir`` against ``manifest.json`` before loading anything.

    Args:
        bundle_dir: Path to ``artifacts/<dataset>/<version>/``.

    Returns:
        Validated :class:`BundleManifest`.

    Raises:
        BundleVerificationError: On missing files, forbidden pickle extensions, unlisted files,
            or any SHA-256 mismatch.
    """
    if not bundle_dir.is_dir():
        raise BundleVerificationError(f"bundle directory does not exist: {bundle_dir}")

    manifest_path = bundle_dir / "manifest.json"
    if not manifest_path.is_file():
        raise BundleVerificationError(f"missing manifest.json in {bundle_dir}")

    for path in bundle_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in _FORBIDDEN_SUFFIXES:
            raise BundleVerificationError(f"forbidden serialised file in bundle: {path.name}")

    try:
        manifest = BundleManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise BundleVerificationError(f"invalid manifest.json in {bundle_dir}: {exc}") from exc

    resolved_root = bundle_dir.resolve()
    actual_rel_files = {
        p.relative_to(bundle_dir).as_posix()
        for p in bundle_dir.rglob("*")
        if p.is_file() and p.name != "manifest.json"
    }
    expected_rel_files = set(manifest.files.keys())

    missing = sorted(expected_rel_files - actual_rel_files)
    if missing:
        raise BundleVerificationError(f"bundle missing listed files: {missing}")

    extra = sorted(actual_rel_files - expected_rel_files)
    if extra:
        raise BundleVerificationError(f"bundle contains unlisted files: {extra}")

    for rel_path, expected_hash in sorted(manifest.files.items()):
        target = (bundle_dir / rel_path).resolve()
        if resolved_root not in target.parents:
            raise BundleVerificationError(f"bundle path escapes directory: {rel_path}")
        actual_hash = _sha256_file(target)
        if actual_hash != expected_hash:
            raise BundleVerificationError(
                f"SHA-256 mismatch for {rel_path}: expected {expected_hash}, got {actual_hash}"
            )

    return manifest


def load_bundle(bundle_dir: Path) -> VerifiedBundle:
    """Verify and load a model bundle into ``Predictor`` objects and metadata.

    Import path for teammates (M1 recourse, M4 API, M3 XAI)::

        from credpath.ml.bundle import load_bundle

        bundle = load_bundle(Path("artifacts/taiwan_default/v0"))
        bundle.main_model            # Predictor: the served model
        bundle.warranty_ensemble     # tuple[Predictor, ...]: K bootstrap models
        bundle.stability_ensemble    # tuple[Predictor, ...]: explanation-stability models
        bundle.background            # DataFrame: real rows, schema.model_features order
        bundle.schema                # FeatureSchema
        bundle.policy                # PolicyConfig (the copy used at train time)
        bundle.provenance            # Provenance (model_version, bundle_hash, config_hash)
        bundle.manifest, bundle.bundle_hash, bundle.reliability_meta

    Args:
        bundle_dir: Path to ``artifacts/<dataset>/<version>/``.

    Returns:
        The verified bundle with every model already calibrated.

    Raises:
        BundleVerificationError: On any manifest, hash, calibration or path problem.
    """
    manifest = verify_bundle(bundle_dir)
    if manifest.model_type is not ModelType.LIGHTGBM:
        raise BundleVerificationError(
            f"model_type {manifest.model_type.value!r} loader is not enabled in this build"
        )

    schema = load_schema(bundle_dir / "schema.yaml")
    policy = load_policy(bundle_dir / "policy.yaml")
    background = pd.read_parquet(bundle_dir / "background.parquet")

    cal_payload = json.loads((bundle_dir / "calibration.json").read_text(encoding="utf-8"))
    if cal_payload.get("scope") != _CALIBRATION_SCOPE:
        raise BundleVerificationError(
            f"calibration.json scope must be {_CALIBRATION_SCOPE!r}, "
            f"got {cal_payload.get('scope')!r}"
        )
    reliability_meta = json.loads(
        (bundle_dir / "reliability_meta.json").read_text(encoding="utf-8")
    )

    main_cal = calibrator_from_dict(cal_payload["main"])
    main_booster = lgb.Booster(model_file=str(bundle_dir / "model.txt"))
    main_model: Predictor = LightGBMPredictor(main_booster, main_cal, schema)

    warranty_cal_map: dict[str, Any] = cal_payload.get("warranty_ensemble", {})
    warranty_models: list[Predictor] = []
    for rel_path in sorted(warranty_cal_map.keys()):
        if rel_path not in manifest.files:
            raise BundleVerificationError(f"warranty member missing from manifest: {rel_path}")
        booster = lgb.Booster(model_file=str(bundle_dir / rel_path))
        calibrator = calibrator_from_dict(warranty_cal_map[rel_path])
        warranty_models.append(LightGBMPredictor(booster, calibrator, schema))
    if not warranty_models:
        raise BundleVerificationError("calibration.json lists no warranty ensemble members")

    stability_cal_map: dict[str, Any] = cal_payload.get("stability_ensemble", {})
    stability_models: list[Predictor] = []
    for rel_path in sorted(stability_cal_map.keys()):
        if rel_path not in manifest.files:
            raise BundleVerificationError(f"stability member missing from manifest: {rel_path}")
        booster = lgb.Booster(model_file=str(bundle_dir / rel_path))
        calibrator = calibrator_from_dict(stability_cal_map[rel_path])
        stability_models.append(LightGBMPredictor(booster, calibrator, schema))

    eval_cal_map: dict[str, Any] = cal_payload.get("evaluation_ensemble", {})
    eval_models: list[Predictor] = []
    for rel_path in sorted(eval_cal_map.keys()):
        if rel_path not in manifest.files:
            raise BundleVerificationError(f"evaluation member missing from manifest: {rel_path}")
        booster = lgb.Booster(model_file=str(bundle_dir / rel_path))
        calibrator = calibrator_from_dict(eval_cal_map[rel_path])
        eval_models.append(LightGBMPredictor(booster, calibrator, schema))

    bundle_hash = canonical_hash(manifest.model_dump(mode="json"))
    config_hash = policy_hash(policy)
    if manifest.created_at is None:
        # Third-party bundles may omit it; the file mtime is then the only available timestamp.
        created_at = datetime.fromtimestamp((bundle_dir / "manifest.json").stat().st_mtime, tz=UTC)
    elif manifest.created_at.tzinfo is None:
        raise BundleVerificationError("manifest.json created_at must be timezone-aware (UTC)")
    else:
        created_at = manifest.created_at.astimezone(UTC)
    provenance = Provenance(
        model_version=manifest.version,
        bundle_hash=bundle_hash,
        config_hash=config_hash,
        created_at=created_at,
    )

    return VerifiedBundle(
        manifest=manifest,
        bundle_hash=bundle_hash,
        provenance=provenance,
        schema=schema,
        policy=policy,
        background=background,
        main_model=main_model,
        warranty_ensemble=tuple(warranty_models),
        stability_ensemble=tuple(stability_models),
        evaluation_ensemble=tuple(eval_models),
        reliability_meta=reliability_meta,
    )


def write_bundle(
    bundle_dir: Path,
    *,
    dataset_id: str,
    version: str,
    data_hash: str,
    schema_path: Path,
    policy_path: Path,
    background: pd.DataFrame,
    main_member: TrainedMember,
    warranty_members: Sequence[TrainedMember],
    stability_members: Sequence[TrainedMember] = (),
    evaluation_members: Sequence[TrainedMember] = (),
    reliability_meta: dict[str, Any] | None = None,
    git_commit: str | None = None,
    created_at: datetime | None = None,
) -> BundleManifest:
    """Write all bundle artifacts deterministically and emit a verified ``manifest.json``."""
    if bundle_dir.exists():
        shutil.rmtree(bundle_dir)
    ensemble_dir = bundle_dir / "ensemble"
    ensemble_dir.mkdir(parents=True, exist_ok=True)

    main_member.booster.save_model(str(bundle_dir / "model.txt"))

    warranty_cal_map: dict[str, Any] = {}
    for member in warranty_members:
        target = bundle_dir / member.name
        target.parent.mkdir(parents=True, exist_ok=True)
        member.booster.save_model(str(target))
        warranty_cal_map[member.name] = member.calibrator.to_dict()

    stability_cal_map: dict[str, Any] = {}
    for member in stability_members:
        target = bundle_dir / member.name
        target.parent.mkdir(parents=True, exist_ok=True)
        member.booster.save_model(str(target))
        stability_cal_map[member.name] = member.calibrator.to_dict()

    eval_cal_map: dict[str, Any] = {}
    for member in evaluation_members:
        target = bundle_dir / member.name
        target.parent.mkdir(parents=True, exist_ok=True)
        member.booster.save_model(str(target))
        eval_cal_map[member.name] = member.calibrator.to_dict()

    calibration_payload: dict[str, Any] = {
        "format_version": 1,
        "scope": _CALIBRATION_SCOPE,
        "main": main_member.calibrator.to_dict(),
        "warranty_ensemble": warranty_cal_map,
    }
    if stability_cal_map:
        calibration_payload["stability_ensemble"] = stability_cal_map
    if eval_cal_map:
        calibration_payload["evaluation_ensemble"] = eval_cal_map

    (bundle_dir / "calibration.json").write_text(
        json.dumps(calibration_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    meta_payload = reliability_meta or {
        "fitted": False,
        "method": "deterministic_top_k_agreement",
        "doc": "docs/xai.md",
    }
    (bundle_dir / "reliability_meta.json").write_text(
        json.dumps(meta_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    shutil.copyfile(schema_path, bundle_dir / "schema.yaml")
    shutil.copyfile(policy_path, bundle_dir / "policy.yaml")
    background.to_parquet(bundle_dir / "background.parquet", index=False)

    files_hashes: dict[str, str] = {}
    for path in sorted(bundle_dir.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            rel = path.relative_to(bundle_dir).as_posix()
            files_hashes[rel] = _sha256_file(path)

    seeds: dict[str, list[int]] = {
        "main": [main_member.seed],
        "warranty_ensemble": [m.seed for m in warranty_members],
    }
    if stability_members:
        seeds["stability_ensemble"] = [m.seed for m in stability_members]
    if evaluation_members:
        seeds["evaluation_ensemble"] = [m.seed for m in evaluation_members]

    manifest = BundleManifest(
        format_version=1,
        dataset_id=dataset_id,
        version=version,
        model_type=ModelType.LIGHTGBM,
        files=files_hashes,
        library_versions=_installed_library_versions(),
        seeds=seeds,
        data_hash=data_hash,
        git_commit=git_commit,
        created_at=created_at or datetime.now(UTC).replace(microsecond=0),
    )
    (bundle_dir / "manifest.json").write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return verify_bundle(bundle_dir)
