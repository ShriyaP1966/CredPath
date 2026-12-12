# Review rota (draft; names are TODO until the team fills them in)

Rules this implements (`docs/COMMON_RULES.md`, sections 6, 11 and 13): every pull request is
reviewed by someone **other than its author**, within about 30 minutes, with the checklist below;
a human reviews all AI-generated code ("the agent wrote it" is never a defence); `main` stays green.

## 1. Who reviews whom

Roles come from the team plan (M1 lead and recourse, M2 frontend, M3 ML and explanations, M4 backend,
security and CI). Fill in real names at kickoff.

| Author (area) | Name | Primary reviewer | Backup | Notes |
|---|---|---|---|---|
| M1: `common/`, `recourse/`, `contracts/` | TODO(name) | TODO(M4 name) | TODO(M3 name) | contract changes also need every consumer's approval |
| M2: `apps/web/` | TODO(name) | TODO(M3 name) | TODO(M4 name) | accessibility checklist applies |
| M3: `ml/`, `xai/`, `artifacts/`, `reports/` | TODO(name) | TODO(M1 name) | TODO(M2 name) | bundle format changes touch a contract |
| M4: `api/`, `.github/`, `scripts/` | TODO(name) | TODO(M1 name) | TODO(M2 name) | security-sensitive code gets a second reader |

Suggested pairing logic (adjust freely): M1 and M4 review each other, M2 and M3 review each other,
so each pair can cover the other's area while they are the ones awake. The shift plan in the shared
PDF (Part 1, section 14) says who is awake when:

| Slot (B+h) | Awake | Review pairs to use |
|---|---|---|
| 10 to 15 | M1, M4 | M1 reviews M4, M4 reviews M1 |
| 15 to 20 | M2, M3 | M2 reviews M3, M3 reviews M2 |
| 20 | everyone (gate G2) | any |
| 22 to 26 | M1, M2 | M1 reviews M2, M2 reviews M1 |
| 26 to 29 | M3, M4 | M3 reviews M4, M4 reviews M3 |
| 30 | everyone (gate G3) | any |

TODO(lead): replace this with the real clock and the real shifts decided at kickoff. A change to a
frozen contract always needs the producer **and** every consumer, whoever is awake.

## 2. Reviewer checklist (tick all, from the pull request template)

- [ ] Tests present and meaningful (would they fail if the code were wrong?)
- [ ] I searched the diff for literals: no threshold, margin, feature name, URL, colour or user text
      typed where config, schema, env, locale or design tokens belong
- [ ] Errors handled with typed exceptions; no silent `except: pass`
- [ ] No secrets; inputs validated; logs hold hashes, not applicant data
- [ ] UI strings in locales; accessibility checked (UI changes)
- [ ] Manual check done by someone other than the author and logged in `docs/manual-test-log.md`
- [ ] Docs updated; contracts unchanged, or version bumped with consumer sign-off
- [ ] Claims honest: warranty worded as *robustness under an assumed noise model*; synthetic numbers
      labelled SYNTHETIC and not in pitch material

### Extra for AI-written code (all of it, whichever tool wrote it)

- [ ] I can explain every function I approved, or I asked and got an answer I understand
- [ ] Package names, function signatures and any statistic were checked against docs or by running code
- [ ] No test was changed just to make it pass without a reason I understand
- [ ] I tried to break the change (a deliberate bug or an odd input) and a test noticed

## 3. The lead's own review of the existing code

The existing library code was written by an AI assistant and has had **no line-by-line human review
yet**. `docs/REVIEW_GUIDE.md` is the map (what each module does, its tests, what to be able to
explain) and holds the review log.

| Step | What | Rough effort | Who | When |
|---|---|---|---|---|
| 1 | Review `common/` (8 modules), starting with `safe_expr.py` | about 2.5 hours | TODO(lead) | TODO(slot) |
| 2 | Review `recourse/` search path: `candidates`, `plausibility`, `core`, `search` | about 2 hours | TODO(lead) | TODO(slot) |
| 3 | Review `warranty`, `robust`, `output`, `service` | about 1.5 hours | TODO(lead) | TODO(slot) |
| 4 | Review `evaluation`, `baselines`, `benchmark`, `demo` | about 1.5 hours | TODO(lead) | TODO(slot) |
| 5 | A second person reads `safe_expr.py`, `warranty.py`, `robust.py` (the riskiest three) | about 1 hour | TODO(second reader) | TODO(slot) |

The efforts are estimates from module sizes, not measurements. If time is short, do the riskiest
files first: `common/safe_expr.py`, `recourse/robust.py`, `recourse/warranty.py`,
`recourse/service.py`, `common/models.py`.

## 4. Rhythm

* Stand-ups at B+0 and every four waking hours: done / next / blocked, written in the team chat.
* A teammate blocked more than 30 minutes says so in chat; the lead decides: a temporary fixture
  (tests and dev only) or re-order work.
* Before sleeping: a three-line handoff (what is done, half-done, what to watch).
