# ADR 0002: Models are LightGBM text or ONNX plus JSON, verified by SHA-256; never pickle

* Status: Accepted by the lead, 2026-12-10. The bundle format is a contract
  (`docs/bundle-format.md`); the loader and verifier belong to Member 3 and **do not exist yet**.
* Related rules: rules, section 5.2.

## Context
A model bundle is loaded by the API process. Python pickles (and joblib, and raw `torch.load`) execute
arbitrary code when loaded, so a tampered or user-supplied "model" would be remote code execution.
"Bring your own model" makes untrusted bundles a normal case, not an edge case.

## Decision
* Models are stored as **LightGBM text files** (or **ONNX**), with calibration and metadata as plain
  JSON. No pickle, joblib or raw `torch.load` for anything we did not just train ourselves.
* `manifest.json` lists the SHA-256 of every file (clean relative POSIX paths only; absolute paths,
  drive letters, backslashes and `..` are rejected when the manifest is parsed). **All hashes are
  verified before any file is parsed.** A flipped byte must make verification fail.
* The same posture applies elsewhere: YAML is read with a safe loader that refuses Python tags and
  duplicate keys, and formulas follow ADR 0001.

## Consequences
* Safe by construction for untrusted bundles; reproducible and diffable artifacts.
* A neural network needs an ONNX export (inference with onnxruntime on CPU), which is extra work for
  the optional second model family.
* The manifest model and path guard exist (`BundleManifest`); the verification and loading code does
  not (TODO(M3): `credpath.ml.verify_bundle`, handoff H2).

## Alternatives considered
* Pickle with a signature: still executes code from whoever holds the key; rejected.
* ONNX only: excludes LightGBM, our primary model; both text formats are allowed.
