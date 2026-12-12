"""Recourse on Member 3's real bundle (artifacts/taiwan_default/v0). Skipped if it is not present.

REAL public-data bundle: these tests check wiring, not model quality. Background rows are not a
test split.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from credpath.common.models import Predictor, RecourseResult
from credpath.recourse.service import InMemoryRecourseCache, RecourseAssets, RecourseService
from tests.support.dev_real_bundle import (
    EXPECTED_ATTRIBUTES,
    RECOURSE_MAY_READ,
    RecordingBundle,
    applicant_from_row,
)

bundle_module = pytest.importorskip(  # the whole file is skipped where M3's package is absent
    "credpath.ml.bundle", reason="Member 3's ml package is not in this checkout"
)
load_bundle = bundle_module.load_bundle
verify_bundle = bundle_module.verify_bundle

BUNDLE_DIR = Path(__file__).resolve().parents[2] / "artifacts" / "taiwan_default" / "v0"
CACHE_ENTRIES = 4  # test-only value

pytestmark = pytest.mark.skipif(not BUNDLE_DIR.is_dir(), reason="real bundle not in the repo")


@pytest.fixture(scope="module")
def bundle():  # type: ignore[no-untyped-def]
    return load_bundle(BUNDLE_DIR)


def test_the_bundle_verifies_and_exposes_every_agreed_attribute(bundle) -> None:  # type: ignore[no-untyped-def]
    assert verify_bundle(BUNDLE_DIR).dataset_id == bundle.manifest.dataset_id
    for name in EXPECTED_ATTRIBUTES:
        assert hasattr(bundle, name), name
    policy = bundle.policy
    assert len(bundle.warranty_ensemble) == policy.ensemble.warranty_size
    assert len(bundle.stability_ensemble) == policy.ensemble.stability_size
    assert all(isinstance(m, Predictor) for m in (bundle.main_model, *bundle.warranty_ensemble))
    assert list(bundle.background.columns) == [f.name for f in bundle.schema.model_features]
    assert bundle.provenance.config_hash
    assert bundle.provenance.bundle_hash == bundle.bundle_hash


def test_the_warranty_ensemble_is_disjoint_from_the_other_ensembles(bundle) -> None:  # type: ignore[no-untyped-def]
    warranty = {id(m) for m in bundle.warranty_ensemble}
    others = {id(m) for m in (*bundle.stability_ensemble, *bundle.evaluation_ensemble)}
    assert not warranty & others
    seeds = bundle.manifest.seeds
    assert not set(seeds["warranty_ensemble"]) & set(seeds.get("stability_ensemble", []))
    assert not set(seeds["warranty_ensemble"]) & set(seeds.get("evaluation_ensemble", []))


def test_recourse_reads_only_the_six_agreed_attributes(bundle) -> None:  # type: ignore[no-untyped-def]
    recorder = RecordingBundle(bundle)
    assets = RecourseAssets.from_bundle(recorder)  # type: ignore[arg-type]
    assert set(recorder.read) <= RECOURSE_MAY_READ  # type: ignore[attr-defined]
    service = RecourseService(assets, InMemoryRecourseCache(CACHE_ENTRIES))
    risks = bundle.main_model.predict_proba(bundle.background)
    rejected = np.flatnonzero(risks > bundle.policy.decision.approval_threshold)
    assert len(rejected) > 0
    applicant = applicant_from_row(bundle.schema, bundle.background.iloc[int(rejected[0])])
    result = service.recourse(applicant)
    assert isinstance(result, RecourseResult)
    assert result.provenance == bundle.provenance
    assert set(recorder.read) <= RECOURSE_MAY_READ  # type: ignore[attr-defined]
