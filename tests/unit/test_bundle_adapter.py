"""RecourseAssets.from_bundle against a fake bundle shaped like Member 3's future VerifiedBundle."""

from __future__ import annotations

import ast
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pytest

from credpath.common.config import PolicyConfig
from credpath.common.errors import RecourseInputError
from credpath.common.models import Predictor, Provenance
from credpath.common.schema_models import FeatureSchema
from credpath.recourse import service as service_module
from credpath.recourse.service import (
    InMemoryRecourseCache,
    RecourseAssets,
    RecourseService,
    VerifiedBundleLike,
)
from tests.support.lgbm_stub import StubWorld

CACHE_ENTRIES = 5  # test-only value


@dataclass(frozen=True)
class FakeBundle:
    """A stand-in for ``credpath.ml.bundle.VerifiedBundle`` with the announced attribute names."""

    main_model: Predictor
    warranty_ensemble: tuple[Predictor, ...]
    background: pd.DataFrame
    schema: FeatureSchema
    policy: PolicyConfig
    provenance: Provenance


def fake_bundle(world: StubWorld) -> FakeBundle:
    return FakeBundle(
        main_model=world.predictor,
        warranty_ensemble=tuple(world.ensemble),
        background=world.population,
        schema=world.schema,
        policy=world.policy,
        provenance=world.provenance,
    )


def test_a_fake_bundle_satisfies_the_protocol() -> None:
    def accepts(bundle: VerifiedBundleLike) -> VerifiedBundleLike:  # a type-level check
        return bundle

    assert accepts is not None  # mypy checks `fake_bundle(...)` below against the Protocol


@pytest.mark.slow
def test_from_bundle_maps_every_field_and_drives_a_working_service(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    bundle: VerifiedBundleLike = fake_bundle(world)  # also a static check of the Protocol shape
    assets = RecourseAssets.from_bundle(bundle)
    assert assets.predictor is world.predictor
    assert list(assets.ensemble) == list(world.ensemble)
    assert assets.background is world.population
    assert assets.schema is world.schema
    assert assets.policy is world.policy
    assert assets.provenance == world.provenance

    service = RecourseService(assets, InMemoryRecourseCache(CACHE_ENTRIES))
    index = world.rejected_indices()[0]
    direct = RecourseService(
        RecourseAssets(
            schema=world.schema,
            policy=world.policy,
            predictor=world.predictor,
            ensemble=world.ensemble,
            background=world.population,
            provenance=world.provenance,
        ),
        InMemoryRecourseCache(CACHE_ENTRIES),
    )
    applicant = world.applicant(index)
    assert service.recourse(applicant) == direct.recourse(applicant)  # type: ignore[arg-type]


def test_from_bundle_rejects_a_bundle_with_missing_attributes(ensemble_world: StubWorld) -> None:
    class Partial:
        main_model = ensemble_world.predictor

    with pytest.raises(RecourseInputError, match="missing attributes") as info:
        RecourseAssets.from_bundle(Partial())  # type: ignore[arg-type]
    for name in ("warranty_ensemble", "background", "schema", "policy", "provenance"):
        assert name in str(info.value)


def test_from_bundle_rejects_bad_models_and_empty_inputs(ensemble_world: StubWorld) -> None:
    world = ensemble_world
    good = fake_bundle(world)
    with pytest.raises(RecourseInputError, match="main_model is not a Predictor"):
        RecourseAssets.from_bundle(
            FakeBundle(**{**good.__dict__, "main_model": object()})  # type: ignore[arg-type]
        )
    with pytest.raises(RecourseInputError, match="warranty_ensemble is empty"):
        RecourseAssets.from_bundle(FakeBundle(**{**good.__dict__, "warranty_ensemble": ()}))
    with pytest.raises(RecourseInputError, match=r"members \[1\] are not Predictors"):
        RecourseAssets.from_bundle(
            FakeBundle(**{**good.__dict__, "warranty_ensemble": (world.ensemble[0], "oops")})
        )
    with pytest.raises(RecourseInputError, match="background has no rows"):
        RecourseAssets.from_bundle(
            FakeBundle(**{**good.__dict__, "background": world.population.iloc[:0]})
        )


def test_recourse_does_not_import_credpath_ml() -> None:
    """The adapter is written against a Protocol; the module that does not exist yet is never
    imported (so this keeps working before and after Member 3's loader lands)."""
    source = Path(service_module.__file__).read_text(encoding="utf-8")
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert not any(name == "credpath.ml" or name.startswith("credpath.ml.") for name in imported)
    if importlib.util.find_spec("credpath.ml") is None:
        assert "credpath.ml" not in sys.modules


# ---- names confirmed by Member 3 (2026-12-11) and the stability-ensemble firewall ----

CONFIRMED_BY_M3 = (
    "main_model",
    "warranty_ensemble",
    "background",
    "schema",
    "policy",
    "provenance",
)
NEVER_READ = (
    "stability_ensemble",
    "evaluation_ensemble",
    "manifest",
    "bundle_hash",
    "reliability_meta",
)
# Names the static scan checks. ``bundle_hash`` is left out on purpose: ``provenance.bundle_hash``
# is the Provenance contract field that the cache key legitimately uses, a different thing from
# the loader's ``bundle.bundle_hash``; the runtime tripwire above still covers the latter.
STATIC_SCAN_NAMES = ("stability_ensemble", "evaluation_ensemble", "manifest", "reliability_meta")
# Benchmark code is not the serving path: it legitimately takes the evaluation ensemble (the
# separate models that grade recourse). It must still never name the stability ensemble.
EVALUATION_MODULES = {"benchmark.py", "evaluation.py", "baselines.py"}
RECOURSE_SOURCES = Path(service_module.__file__).resolve().parent


def _protocol_attributes() -> set[str]:
    return {
        name
        for name in vars(VerifiedBundleLike)
        if not name.startswith("_") and isinstance(vars(VerifiedBundleLike)[name], property)
    }


def test_protocol_and_adapter_use_exactly_the_names_member_3_confirmed() -> None:
    assert _protocol_attributes() == set(CONFIRMED_BY_M3)
    assert set(service_module._BUNDLE_ATTRIBUTES) == set(CONFIRMED_BY_M3)
    assert not set(NEVER_READ) & set(CONFIRMED_BY_M3)


@pytest.mark.parametrize("name", CONFIRMED_BY_M3)
def test_each_confirmed_attribute_is_required_by_name(ensemble_world: StubWorld, name: str) -> None:
    good = fake_bundle(ensemble_world).__dict__
    partial = type("Partial", (), {k: v for k, v in good.items() if k != name})()
    with pytest.raises(RecourseInputError, match="missing attributes") as info:
        RecourseAssets.from_bundle(partial)  # type: ignore[arg-type]
    assert f"'{name}'" in str(info.value)


@pytest.mark.parametrize(
    ("name", "asset_field"),
    [
        ("main_model", "predictor"),
        ("warranty_ensemble", "ensemble"),
        ("background", "background"),
        ("schema", "schema"),
        ("policy", "policy"),
        ("provenance", "provenance"),
    ],
)
def test_each_confirmed_attribute_lands_in_the_matching_asset(
    ensemble_world: StubWorld, name: str, asset_field: str
) -> None:
    """Swap one attribute for a distinguishable value and see it arrive in the right field."""
    world = ensemble_world
    good = fake_bundle(world).__dict__
    swapped = dict(good)
    if name == "main_model":
        swapped[name] = world.ensemble[0]
    elif name == "warranty_ensemble":
        swapped[name] = tuple(world.ensemble[:2])
    elif name == "background":
        swapped[name] = world.population.iloc[:50]
    elif name == "provenance":
        swapped[name] = world.provenance.model_copy(update={"model_version": "swapped"})
    else:  # schema, policy: same object is enough; identity is checked below
        pass
    assets = RecourseAssets.from_bundle(FakeBundle(**swapped))
    got = getattr(assets, asset_field)
    expected = swapped[name]
    if name == "warranty_ensemble":
        assert list(got) == list(expected)
    elif name == "provenance":
        assert got == expected
    else:
        assert got is expected


class _Tripwire:
    """A bundle like Member 3's real one: the six names plus extras that recourse must not touch."""

    def __init__(self, world: StubWorld) -> None:
        self._good = fake_bundle(world)

    def __getattr__(self, name: str) -> object:
        if name in CONFIRMED_BY_M3:
            return getattr(self._good, name)
        if name in NEVER_READ:
            raise AssertionError(f"recourse read bundle.{name}")
        raise AttributeError(name)

    def __dir__(self) -> list[str]:
        return [*CONFIRMED_BY_M3, *NEVER_READ]


def test_from_bundle_never_touches_the_extra_attributes(ensemble_world: StubWorld) -> None:
    assets = RecourseAssets.from_bundle(_Tripwire(ensemble_world))  # type: ignore[arg-type]
    assert assets.predictor is ensemble_world.predictor


@pytest.mark.slow
def test_a_full_recourse_run_never_reads_the_stability_ensemble(
    ensemble_world: StubWorld,
) -> None:
    world = ensemble_world
    assets = RecourseAssets.from_bundle(_Tripwire(world))  # type: ignore[arg-type]
    service = RecourseService(assets, InMemoryRecourseCache(CACHE_ENTRIES))
    applicant = world.applicant(world.rejected_indices()[0])
    first = service.recourse(applicant)  # type: ignore[arg-type]
    assert service.recourse(applicant) == first  # type: ignore[arg-type]  # cache path too
    plain = service.recourse(applicant, with_warranty=False)  # type: ignore[arg-type]
    assert all(path.warranty is None for path in plain.paths)


def _executable_names(tree: ast.AST) -> set[str]:
    """Attribute names, identifiers and string literals in code (no docstrings or comments)."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            names.add(node.value)
    return names


def test_no_recourse_code_names_the_stability_ensemble_or_other_extras() -> None:
    """Static firewall: reading ``bundle.stability_ensemble`` (or getattr with its name) in any
    recourse module fails this test. The benchmark module's own evaluation ensemble is a
    different attribute and is not in the list."""
    offenders: dict[str, set[str]] = {}
    for path in sorted(RECOURSE_SOURCES.glob("*.py")):
        banned = set(STATIC_SCAN_NAMES)
        if path.name in EVALUATION_MODULES:
            banned.discard("evaluation_ensemble")
        found = _executable_names(ast.parse(path.read_text(encoding="utf-8"))) & banned
        if found:
            offenders[path.name] = found
    assert not offenders, f"recourse code must not read these bundle attributes: {offenders}"


def test_the_firewall_scan_really_detects_a_read() -> None:
    """Prove the scan is not vacuous: it flags attribute access and getattr, ignores docstrings."""
    bad = "def f(b):\n    return b.stability_ensemble\n"
    sneaky = "def f(b):\n    return getattr(b, 'stability_ensemble')\n"
    fine = 'def f(b):\n    """Never reads stability_ensemble."""\n    return 1\n'
    assert "stability_ensemble" in _executable_names(ast.parse(bad))
    assert "stability_ensemble" in _executable_names(ast.parse(sneaky))
    assert "stability_ensemble" not in _executable_names(ast.parse(fine))


@pytest.mark.slow
def test_a_background_in_model_feature_order_with_derived_columns_gives_the_same_result(
    ensemble_world: StubWorld,
) -> None:
    """Member 3's background is in ``schema.model_features`` order and includes derived columns;
    our own test world supplies input columns only. Both must give identical recourse."""
    world = ensemble_world
    names = [f.name for f in world.schema.model_features]
    shaped = world.schema.compute_derived(world.population)[names]
    assert list(shaped.columns) != list(world.population.columns)  # really a different layout
    applicant = world.applicant(world.rejected_indices()[0])
    results = []
    for background in (world.population, shaped):
        bundle = FakeBundle(**{**fake_bundle(world).__dict__, "background": background})
        service = RecourseService(
            RecourseAssets.from_bundle(bundle), InMemoryRecourseCache(CACHE_ENTRIES)
        )
        results.append(service.recourse(applicant))  # type: ignore[arg-type]
    assert results[0] == results[1]
