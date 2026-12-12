# Model bundle format (contracts v0.1)

A bundle is one directory per dataset and version: `artifacts/<dataset_id>/<version>/`.
Producer: Member 3 (`ml/`). Consumers: Member 1 (recourse), Member 3 (xai), Member 4 (api).
The Pydantic shape of `manifest.json` is `credpath.common.models.BundleManifest`.

## Files

| File | Required | Contents |
|---|---|---|
| `model.txt` | yes | Main model as a LightGBM text file (`model_type: lightgbm`). For `model_type: onnx` this is `model.onnx` instead. |
| `ensemble/*.txt` | yes | Warranty-ensemble models (K from `policy.ensemble.warranty_size`) and the stability ensemble. Text files only. |
| `calibration.json` | yes | Calibration parameters, plain JSON. |
| `reliability_meta.json` | yes | Reliability meta-model parameters, plain JSON. |
| `schema.yaml` | yes | Copy of `configs/schemas/<dataset>.schema.yaml` used for training. |
| `policy.yaml` | yes | Copy of `configs/policy.yaml` used for training. |
| `background.parquet` | yes | Sample of real rows (model inputs, schema column order) for explanations and the recourse plausibility check. |
| `manifest.json` | yes | See below. It is never listed inside its own `files` map. |

The separate **evaluation ensemble** (E1) lives in the next bundle version
(`artifacts/<dataset_id>/v1/` for the Taiwan data, handoff H8) and must be trained with a
different seed list and produce different file hashes from the warranty ensemble.

## manifest.json

```json
{
  "format_version": 1,
  "dataset_id": "taiwan_default",
  "version": "v0",
  "model_type": "lightgbm",
  "files": { "model.txt": "<sha256>", "ensemble/m00.txt": "<sha256>", "calibration.json": "<sha256>" },
  "library_versions": { "lightgbm": "<exact version>", "numpy": "<exact version>" },
  "seeds": { "warranty_ensemble": [1, 2, 3], "evaluation_ensemble": [101, 102, 103] },
  "data_hash": "<sha256 of the training data>",
  "git_commit": "<short or full commit hash, optional>",
  "created_at": "<ISO-8601 timestamp, optional>"
}
```

* `files` maps a **clean relative POSIX path** to its lower-case hex SHA-256. Absolute paths,
  drive letters, backslashes, empty segments, `.` and `..` segments are rejected at parse time
  (path-traversal guard for bring-your-own-model uploads).
* `seeds` is a map of named seed lists. Recourse and the audit read it to prove the warranty and
  evaluation ensembles differ.
* **Bundle hash** = SHA-256 of the canonical JSON (`credpath.common.hashing.canonical_hash`) of the
  parsed manifest. Cached results and audit records carry it in `Provenance.bundle_hash`.

## Loading rules (security, non-negotiable)

1. Verify every file's SHA-256 against `manifest.json` **before** parsing anything.
2. Only LightGBM text and ONNX models are ever loaded. **No pickle, joblib or raw `torch.load`.**
3. Bring-your-own-model never accepts pickles. A tampered file must make verification FAIL.

## Predictor mapping

The loader exposes the main model and each ensemble member as a `credpath.common.models.Predictor`
(`predict_proba` required, `contributions` optional). `model_type` is the only thing that selects
the implementation; `recourse/` and `xai/` never branch on it.

## Warranty ensemble requirements (for the Recourse Warranty, `docs/warranty.md`)

Recourse (Member 1) scores every candidate path with each ensemble member, so members must obey the
same contract as the main model:

1. **Count**: `policy.ensemble.warranty_size` models (K) under `ensemble/*.txt`. Recourse uses
   however many it is given and reports that number as `Warranty.n_models`.
2. **Recipe**: each member is trained on a bootstrap resample of the training data with small
   hyperparameter jitter. Their seeds are listed in `manifest.json` under `seeds.warranty_ensemble`
   (K distinct integers).
3. **Same input**: a member accepts exactly the frame the main model accepts (schema
   `model_features` in schema order, same encoding of categorical and binary features).
4. **Calibrated output on the same scale as the main model.** `Predictor.predict_proba` of every
   member returns calibrated probability of the positive (adverse) label, lower is better. The
   approval bar `approval_threshold - margin` is applied to each member's output, so uncalibrated
   members make the warranty meaningless. State in `calibration.json` whether one calibrator applies
   to all members or each member has its own; the loader applies it, so recourse never sees raw
   scores.
5. **Loader**: returns the main model and the K members as `credpath.common.models.Predictor`
   objects, together with the `background` rows, the schema, the policy and the provenance (model
   version, bundle hash).
6. **Evaluation ensemble** (benchmarks only, task T6): a *separate* set in the next bundle version,
   retrained on train+validation, with a different seed list (`seeds.evaluation_ensemble`) and
   different file hashes. It is never used to compute a warranty.

