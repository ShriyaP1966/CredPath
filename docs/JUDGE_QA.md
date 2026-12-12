# Judge Q&A sheet (draft, Member 1's areas plus the honest answers on everything else)

How to use it: answer in one breath first (the **Short answer**), then point at the **Evidence**
if pushed. Every answer below is limited to what the repository really shows today. Where a
number or a fact needs a teammate or real data, it says **TODO** and you say "we haven't measured
that yet", never a guess. Update this sheet when a TODO is resolved.

**Rules for every answer**
1. Warranty wording: *robustness under an assumed noise model*, an estimate with a confidence
   interval. Never "guarantee", never a bare percentage.
2. Every benchmark so far is on a **synthetic** model and synthetic data. The only real-data runs
   are smoke tests on the real bundle's background sample (Q24 to Q26): they show the machinery
   works, they are not evaluations. Say so before they ask.
3. Do not quote synthetic numbers on slides or in answers, and do not quote smoke-test numbers as results.
4. Claims allowed: "supports audit-readiness". Never: compliant, certified, bank-grade, RBI-approved.
5. If you do not know, say "we haven't measured that" and say what would measure it.

---

## About the Recourse Warranty

**Q1. What exactly is the Recourse Warranty?**
**Short answer:** For each path we offer, it is the share of retrained models and of noisy copies of
the applicant's inputs for which that exact path would still be approved, with a confidence interval.
It is the lower of the two shares ("robustness under an assumed noise model").
**Evidence:** `docs/warranty.md`, `src/credpath/recourse/warranty.py`, `docs/adr/0003-warranty-definition.md`.
**Never say:** "guaranteed", "will still work", or a percentage without its interval.

**Q2. Is it a guarantee?**
**Short answer:** No. It is an estimate under an assumed noise model, using a proxy for retraining.
The interval covers sampling uncertainty only, not whether our assumptions are right.
**Evidence:** `docs/warranty.md` ("Limits to state honestly"), `AGENTS.md` (honesty rules).

**Q3. What noise model, and why that one?**
**Short answer:** Gaussian noise per feature, scale taken from the schema: for a relative feature,
the declared fraction of the applicant's own value (not of the feature's range); for an absolute
feature, the declared amount. It is an assumption we state, not something we measured. If real
measurement error differs (heavy tails, correlated errors), real robustness differs.
**Evidence:** `docs/warranty.md` (worked example), `tests/unit/test_warranty.py`
(the relative-versus-range test), `contracts/feature_schema.json`.
**TODO(M3):** confirm the definition and whether declared noise values come from data or experts.

**Q4. How do you simulate "the model gets retrained"?**
**Short answer:** With an ensemble of models trained on bootstrap resamples with small
hyperparameter jitter. That is a proxy for the lender's real next model, not the real one. The
benchmark scores paths against a *separate* ensemble so we never grade our own homework.
**Evidence:** `docs/bundle-format.md` (ensemble requirements), `docs/warranty.md`,
`tests/unit/test_baselines.py` (the two ensembles share no model).
**TODO(M3):** the real ensemble does not exist yet.

**Q5. Why does widening the margin help, and why isn't each path judged against its own margin?**
**Short answer:** A path sitting exactly on the approval bar is approved by about half of any set
of retrained models. Searching with extra margin gives headroom; we then measure against the fixed
base bar, which is what turns headroom into robustness. We got this wrong first and found it
because a test failed.
**Evidence:** `docs/adr/0003-warranty-definition.md`, `src/credpath/recourse/robust.py`,
`tests/unit/test_robust.py` (`test_more_margin_means_higher_warranty_on_average`).

**Q6. What does the user see when no path is reliable enough?**
**Short answer:** A `low_warranty` status with a message that gives the target and the best warranty
reached, and the best paths found; or `no_feasible_path` with a reason. We never hide that the
warranty is low.
**Evidence:** `contracts/CHANGELOG.md` (v0.1.3), `tests/unit/test_robust.py`.

---

## About how it compares with other tools

**Q7. Isn't this just DiCE plus SHAP?**
**Short answer:** DiCE is one of our baselines. What we add: feasibility rules from a schema file
(direction, bounds, steps, allowed category changes, lead times), a plausibility check against real
data, the warranty, de-duplicated and diverse paths, keyed (translatable) output, and a benchmark
harness. Whether that wins in practice is exactly what the real benchmark is for.
**Evidence:** `docs/ARCHITECTURE.md`, `src/credpath/recourse/baselines.py`, `docs/adr/0005-dominance-filter-and-diversity.md`.

**Q8. Do you beat DiCE?**
**Short answer:** We don't know yet. The comparison machinery exists and was only run on synthetic
data, which we do not quote. On real data we will report whatever it shows, including where we
are worse or no different. One thing we can say honestly: our first DiCE baseline was unfairly
strong (it was not given each applicant's feasibility rules, so it could make huge single-feature
moves) until we corrected it, which shows how easily such comparisons mislead.
**Evidence:** `docs/decisions-log.md` (the DiCE correction), `docs/templates/recourse_result_paragraph.md`.
**TODO(M3 + M1):** real numbers from `make bench-recourse-real`. **Never say:** "better than DiCE".

**Q9. Why a naive baseline too?**
**Short answer:** It is our own search at margin zero with no warranty filter: the cheapest way
across the boundary. It shows what the warranty and margin logic add or cost.
**Evidence:** `src/credpath/recourse/baselines.py`.

---

## About safety and gaming

**Q10. Can applicants game the recourse?**
**Short answer:** We limit it by design: immutable and protected features are never changed (enforced
by the schema), changes must be plausible against real data, time-gated features carry their lead
time, and outputs are rounded. Still open: rate limits and throttling on the API (Member 4), human
review of unstable decisions (Member 3), and no formal threat analysis of repeated queries yet.
**Evidence:** `contracts/feature_schema.json`, `src/credpath/recourse/plausibility.py`,
`docs/ARCHITECTURE.md` (security boundaries).
**TODO(M4/M3):** rate limits, extraction guard in the API, reliability gate.

**Q11. What stops someone from stealing the model through the recourse endpoint?**
**Short answer:** Rounded outputs are built in; per-key and per-IP rate limits and burst throttling
are the API's job and are not built yet. We say the risk exists.
**Evidence:** `docs/api-integration.md` ("Extraction guard"). **TODO(M4).**

**Q12. Why not pickle your models? Why a formula sandbox?**
**Short answer:** Pickle runs code on load, and schema files and model bundles can come from users, so
we use LightGBM text or ONNX plus JSON with checksum verification, and formulas are checked against
an allow-list before a sandboxed evaluator runs them.
**Evidence:** `docs/adr/0001-safe-expressions.md`, `docs/adr/0002-no-pickle.md`,
`tests/unit/test_safe_expr.py`. **TODO(M3):** the checksum loader is not built yet.

---

## About fairness and data

**Q13. What about fairness?**
**Short answer:** Protected attributes are excluded from model inputs and from recourse (the schema
makes them immutable), but excluding them does not make a model fair, so we plan to measure outcomes
instead of assuming: a Recourse Parity audit (does reaching approval cost some groups more effort?).
That audit is Member 3's and is **not built or measured yet**. It measures; it does not fix.
**Evidence:** `contracts/feature_schema.json`, `docs/COMMON_RULES.md` (section 3).
**TODO(M3):** fairness numbers. **Never say:** "our model is fair" or "unbiased".

**Q14. What data did you use?**
**Short answer:** Tests use synthetic data. The real model bundle (version v0, delivered by
Member 3) is trained on a public dataset, the UCI Taiwan credit-card default data. No real customer
data. We have run recourse on that bundle only as a smoke test (Q24 to Q26), not as an evaluation.
**Evidence:** `README.md` (status table), `docs/demo-cases.md`. **TODO(M3):** dataset card.

**Q15. How accurate is the model?**
**Short answer:** Accuracy is not our contribution; we sit next to the lender's own model. We will report
AUC and calibration honestly from the real pipeline. **TODO(M3):** numbers. One thing we saw on the
first real run: the model's risk over the bundle's background rows spans the whole range, from 0 to 1,
so whether the calibration clips at the ends is an **open question for M3**. We do not know yet.

---

## About the work itself

**Q16. Was this written by AI?**
**Short answer:** Yes, most of the code in this repository was written by an AI coding assistant
(Claude Code) working for the lead, who directed the work, made the design decisions recorded in the
decisions log, and ran the manual checks logged in the manual test log. A line-by-line human review
of every file is **in progress and not yet complete**; the review guide and log show where it stands.
Tests and deliberate-bug checks were used to try to catch errors, and found real ones (including a
bug in our own test data).
**Evidence:** `docs/REVIEW_GUIDE.md`, `docs/MUTATION_CHECKS.md`, `docs/manual-test-log.md`.
**TODO(lead):** update this answer when the review is finished. **Never say:** "no AI was used" or
"we wrote every line".

**Q17. How do you know your tests mean anything?**
**Short answer:** Property tests for the key properties (immutable fields untouched, rules obeyed,
the decision really flips, determinism); deliberate-bug checks recorded in a file; and a swap test on
a second, differently named schema to prove nothing is hard-coded. We also found and fixed a flaw in
our own synthetic test model because a human questioned a number.
**Evidence:** `tests/property/test_search_properties.py`, `tests/unit/test_second_schema_swap.py`,
`docs/MUTATION_CHECKS.md`.

**Q18. Does it work with other models or datasets?**
**Short answer:** The engine only calls a `Predictor` interface (calibrated risk in), so any model
family can plug in; and it ran unchanged on a second synthetic schema with different features and rules.
A real second dataset (German credit) and a neural-network model are Member 3's and not done.
**Evidence:** `src/credpath/common/models.py`, `tests/unit/test_second_schema_swap.py`.
**TODO(M3).**

**Q19. How fast is it?**
**Short answer:** On our synthetic test model one full recourse computation took about one to two
seconds on a laptop, inside our 8-second budget; we don't quote that as a result. On the real bundle's
background rows the lead's own timing run was also well inside the budget (cold 95th percentile under
a second on a laptop, process memory far below our limit). That timing is for the recourse engine
alone, not the whole API. Real end-to-end numbers: **TODO(M4)**.
**Evidence:** `make bench-latency` (synthetic), `docs/ARCHITECTURE.md` (performance table).

---

## Limits and regulation

**Q20. What are the main limitations?**
**Short answer:** (1) All evidence so far is synthetic. (2) The warranty rests on an assumed noise
model and a proxy ensemble. (3) Returned paths can be similar when one feature dominates the model.
(4) We explain the lender's own model; we don't make it fair. (5) Public/synthetic data only;
regulatory fit needs legal review.
**Evidence:** `README.md` ("Honest limitations").

**Q21. Is this compliant with RBI guidance?**
**Short answer:** We say it supports audit-readiness and is designed around the principles in the
RBI FREE-AI report (understandable, auditable decisions). It is a prototype, not certified, and
needs legal review. **Never say:** compliant, certified, approved.
**Evidence:** `README.md`, `docs/COMMON_RULES.md` (section 3).

**Q22. What happens when the model changes?**
**Short answer:** Every result carries the bundle hash and config hash, and results are cached by
input plus bundle plus config, so a new model or policy never reuses old answers. We would re-verify
the warranty after retraining. **Evidence:** `src/credpath/recourse/robust.py` (cache key),
`docs/api-integration.md`.

**Q23. Which numbers on your slides are real?**
**Short answer:** Only numbers generated into `reports/metrics.json` from the real pipeline.
Anything from the synthetic model is labelled SYNTHETIC and stays off the slides.
**Evidence:** `docs/COMMON_RULES.md` (no fake results), `docs/templates/benchmark_caveats.md`.
**TODO(M3):** the real report.


---

## About the first real-data run (a smoke test, not an evaluation)

These answers use the first 20 rejected rows of the real bundle's background sample (public UCI
Taiwan credit-card default dataset, bundle v0). That sample is not a test split. The run shows the
machinery works on real data; it is not an accuracy or benchmark result, and it stays off the slides.
Reproduce it with `scripts/demo_real.py`.

**Q24. Why do so few applicants get a feasible path?**
**Short answer:** In those 20 rejected rows, 7 got a feasible path, 12 got no feasible path and 1 got a
low-warranty path. The main reason we know of: the schema lets recourse change only three of the
model's features (PAY_0, BILL_AMT1 and PAY_AMT1); every other feature is treated as fixed history
or fixed by rule. When those three cannot bring the risk under the approval bar, there is nothing
honest to offer. We have not measured how this changes with different rules, and 20 rows is a small
sample, so we do not claim a rate.
**Evidence:** `docs/demo-cases.md`, `scripts/demo_real.py`, `tests/integration/test_real_bundle.py`.
**TODO(M3):** confirm the changeable features with the dataset owner and measure on a proper sample.

**Q25. Why do you say "no" instead of inventing a path?**
**Short answer:** A path that needs a change the applicant is not allowed or not able to make is not
a path. Inventing one would give false hope. When the search finds nothing that meets the target
under the schema's rules, the result is `no_feasible_path` with the search statistics, and the case
can go to a human. When a path exists but is fragile we return `low_warranty` and say so, rather than
hiding it. Property tests check that every returned path obeys the rules and really flips the
decision.
**Evidence:** `tests/property/test_search_properties.py`, `docs/demo-cases.md`.

**Q26. What does the warranty mean, and what does it not mean?**
**Short answer:** It means: for that exact path, the lower of two shares (the share of alternative
models, and the share of noisy copies of the applicant's inputs, that would still approve), with a
confidence interval. We call it robustness under an assumed noise model. It does not mean: a promise
that a lender will approve; the probability that the lender's real future model approves; protection
against anything outside the assumed noise (a policy change, different data, a very different
model). The interval covers sampling uncertainty only, not whether the assumptions are right. Always
quote it with its interval.
**Evidence:** `docs/warranty.md`, `docs/demo-cases.md`.
