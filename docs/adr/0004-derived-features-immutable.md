# ADR 0004: Derived features are immutable and recomputed, never searched

* Status: Accepted. **Lead decision, 2026-12-10.** Enforced by `contracts/feature_schema.json`.

## Context
Some features are computed from others (for example a ratio of balance to limit). Recourse must not
offer "reduce utilization" as an action independent of the inputs that define it, and a derived value
must never disagree with its formula.

## Decision
A feature with a `derived` block must have `mutability: immutable`. The search changes only the real
inputs; after every change the derived values are recomputed with the safe-expression engine
(`FeatureSchema.compute_derived`). Applicants cannot supply derived values: the reference endpoint in the golden examples rejects them
as unknown fields, and the real API (Member 4) must do the same.

## Consequences
* One way to change one quantity; no inconsistent states.
* The recourse property "immutable fields are unchanged" **excludes derived features**, which change
  legitimately. A separate check confirms that each derived value equals its formula applied to the
  path's inputs, by an independent route (row-by-row scalar evaluation against the vectorised
  recompute, and a literal `balance / limit` check on the sample schema).
* Recourse that conceptually targets a derived quantity must act through its inputs (reduce balance
  to lower utilization).
* A derived feature of another derived feature is supported (evaluated in dependency order; cycles are
  rejected).

## Alternatives considered
* Letting the search move derived features and solving back for inputs: ambiguous and brittle.
* Allowing mutable derived features: two sources of truth.
