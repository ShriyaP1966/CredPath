# Architecture decision records (ADRs)

One short file per decision that is hard to reverse or that a reviewer would otherwise have to
rediscover. Format: context, decision, consequences, alternatives considered. Decisions that touch a
contract (`contracts/`, `common/models.py`, `common/config.py`) also need the producer's and every
consumer's approval and a `contracts/CHANGELOG.md` entry (rules, section 10); the status line says
where each stands.

| # | Decision | Status |
|---|---|---|
| [0001](0001-safe-expressions.md) | Derived-feature formulas run in a two-layer sandbox, never `eval` | Accepted (lead) |
| [0002](0002-no-pickle.md) | Models are LightGBM text or ONNX plus JSON, verified by SHA-256; never pickle | Accepted (lead); loader is Member 3's, not yet built |
| [0003](0003-warranty-definition.md) | What the Recourse Warranty is, how it is measured, how it is worded | Accepted (lead); noise model awaiting Member 3's confirmation |
| [0004](0004-derived-features-immutable.md) | Derived features are immutable and recomputed, never searched | Accepted (lead decision, 2026-12-10) |
| [0005](0005-dominance-filter-and-diversity.md) | Dominated paths are dropped and the search looks for different feature sets | Accepted (lead) |

Template for new ADRs: copy any file here; keep it under about one page.
