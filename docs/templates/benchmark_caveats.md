* The Recourse Warranty is **robustness under an assumed noise model** (Gaussian noise with the
  schema's declared scale; `docs/warranty.md`). It is an estimate, not a guarantee, and this
  benchmark does not test the noise assumption.
* "Still valid after update" is measured against a **separate evaluation ensemble**
  (models retrained on updated data), never the ensemble that produced the warranty. It is a proxy
  for the lender's real next model.
* Every method is scored by the same code: the same cost model, plausibility check and constraint
  check. Constraint violations are measured, not assumed.
* Intervals: proportions use the Wilson interval; other estimates use a cluster bootstrap over
  applicants. Overlapping intervals mean the data do not separate the methods on that metric.
* Results describe this data, this model and this sample only.
