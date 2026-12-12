# Authorship

*Started by Claude on 11 Dec 2026; Devon owns this file and keeps it current.*

Death Strain is built by Devon with help from Claude (Anthropic). This file records who wrote what, for transparency and for any Generative AI declaration (for example UP NPN 780).

| Path | Author | Notes |
|---|---|---|
| `engine/` | Devon | Devon designs and owns all engine code. Since 11 Dec 2026 Claude may write scoped pieces when Devon asks (see below); otherwise Claude explains, hints and reviews. |
| `tests/` | Devon | Tests of actuarial values; Devon writes them or reviews any Claude drafts line by line. |
| `research/` | Devon | Research runners and analysis. |
| `data/` | Devon | Raw and processed tables, except the files below. |
| `scripts/build_tables.py`, `data/README.md`, `data/raw/`, `data/tables/` | Claude | Data-cleaning script and the mortality CSVs it builds from public sources (SOA, UN WPP). Values are copied from the sources, not computed. |
| `docs/` (brief, spec, roadmap, assumptions, ideas) | Devon | Drafted in conversation with Claude; decisions are Devon's. |
| `docs/game-loop.md`, `docs/checklist.md` | Claude | Plan and task list drafted by Claude from Devon's spec; Devon ticks tasks and makes the decisions. |
| `web/` | Claude | Front end, Pyodide worker, benchmark page. Every file starts with a "Claude-written" comment. |
| `scripts/build_site.py`, `scripts/bench_native.py` | Claude | Build and benchmark helpers. |
| `.github/workflows/` | Claude | GitHub Pages deployment. |
| `data/traits/`, `scripts/build_traits.py` | Claude | Gauteng adult trait tables (education, income, occupation, smoking, BMI, conditions, HIV, dependants, home loans) researched from public sources; methods, checks and assumed cells in `data/traits/traits-sources.md`. |
| `data/population/gauteng_age_sex_placeholder.csv` | Claude | Assumed placeholder age/sex shares until the Stats SA P0302 CSV lands. |
| `loaders/` | Claude | CSV-to-numpy loaders kept outside `engine/`. |

`web/mockup/` is a clickable gameplay mockup that Devon asked for on 11 Dec 2026 to see what he is aiming for. Every number in it is fake (toy curves and seeded random jitter); it contains no actuarial maths and no engine logic, and the real game will not reuse its simulation code.

`web/py/bench_step.py` is a placeholder workload for the week 1 benchmark. It has no actuarial content and is not part of the engine.

## AI-assisted engine code

Rule changed by Devon on 11 Dec 2026: Claude may write engine code in scoped pieces (a function, refactor or fix) that Devon has designed and asked for, never whole modules. Devon must understand every merged line. Each such piece is listed here and noted in its commit message (e.g. "Claude-assisted: …").

| Date | File / function | What Claude wrote | Devon's part |
|---|---|---|---|
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `Life_table.name` | Added the `name: str` field (one line) | Designed the class and asked for the field |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `Life_table.__post_init__` and `Life_table.qx` | Input checks: missing fields, 1-D, equal sizes, whole-number ages, sort ages with their qx, ages consecutive; range and whole-number checks in `qx()` | Specified each check; `qx()` lookup logic was Devon's |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `LifeTable.__post_init__` | Check that every qx is between 0 and 1 (NaN included), with an error naming the bad ages | Specified the check |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `LifeTable.__post_init__` | Made `ages` and `qx_table` read-only (`setflags(write=False)`) | Asked for the arrays to be unchangeable |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `kpx`, `LifeTable.age_index`, `LifeTable.qx` | Rewrote `kpx` to work on arrays of ages (whole-table survival curve, l(x+k)/l(x) ratios); checks for open tables, bad `k` and bad ages; moved the age checks from `qx` into `age_index` so both use them | Designed `kpx` (cumprod approach, slice and concat fixes) and `age_index`; asked for the fix and the age errors |
| 12 Dec 2026 | `tests/test_tables.py` (all except the F&T oracle tests) | Validation tests for `LifeTable` and `qx`; property and identity tests for `kpx`, `frac_q` and `e_complete` (skipped until written), against interfaces proposed in the engine thread | Specified the checks and the interface; reviews each test; writes the AM92 oracle tests with values from his own F&T |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `close_table`, `LogitFit`; `LifeTable.__post_init__`, `kpx`; `tests/test_tables.py` | `close_table`: extends an open table to a closed reference with a relational logit model on q_x (Brass-type), least squares over the last 20 ages; `LogitFit` records alpha, beta and the extrapolated ages. Removed the one-age q = 1 auto-close; `kpx` refuses open tables again. close_table tests and updated open-table tests | Chose the relational approach with a reference table (AM92) and asked for Brass logit |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `LifeTable.__post_init__`; `tests/test_tables.py` | Reject q = 1 at any age except the last, with an error naming the ages; two rejection test cases | Asked for the check |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `hqu`, `_l_at`; `tests/test_tables.py` | `hqu(table, u, h, method)`: h_q_u for exact age u and any h >= 0 under UDD and constant force, splitting survival at each birthday via l at fractional ages; checks on u, h and the method; open tables refused only past their last age + 1; CFM in the last year of a closed table gives q = 1. Rewrote the old frac_q tests and added birthday-crossing, kpx-consistency, end-of-table and rejection tests | Specified the function, methods and formulas (corrected in review); chose table + exact age input, "udd"/"cfm" names, array inputs, any h >= 0, the open-table and CFM last-year rules, and the name hqu |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `kpx`; `tests/test_tables.py` | `kpx` follows the same open-table rule as `hqu` (allowed while x + k <= last age + 1, refused past it); replaced the open-table refusal test with an allowed-range test and a past-the-end test | Asked for one consistent, sensible rule for both |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `e_complete`; `tests/test_tables.py` | `e_complete(table, method)`: e̊_x for every age by backward recursion e̊_x = a_x + p_x e̊_(x+1) (a_x = 1 - q/2 under UDD, q/mu under CFM); refuses open tables. Added the method argument to the existing e_complete tests and added UDD, last-age, hand-worked, WPP and rejection tests | Asked for e̊_x computed recursively |
| 12 Dec 2026 | `tests/test_tables.py`, F&T oracle section | Scaffolding only: `FT_AM92_L` / `FT_AM92_E` dictionaries, skip-until-filled helper, and the kpx-ratio and e̊ tests that read them | Types every expected value from his printed *Formulae and Tables*; chooses the e̊ method that matches |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `close_table`, `LogitFit`; `tests/test_tables.py` | Anchor fix: keep the least-squares beta, reset alpha so the curve passes through the last published q (stops q falling at the join); `LogitFit.alpha_fitted` keeps the unanchored value; tests for passing through the last point and for a table that bends at the end | Chose the anchoring option (over blending or weighting) |
| 12 Dec 2026 | `engine/deathstrain/state.py`, `tests/test_state.py` | Built in five parts, each on Devon's request: (1) `GameConfig` with validation and `steps_per_year` / `n_steps`; (2) `assumption()` / `assumptions()` for A- tagged fields; (3) `People` column arrays (`PEOPLE_DTYPES`, `EMPTY_VALUES`, `HIDDEN_COLUMNS`, `UNDERWRITING_COLUMNS`, `CONDITION_FLAGS`, `check`, `empty`, `nbytes`, `age`, `append`); (4) `Person` snapshot and `People.person(i)`; (5) `STREAMS` and `rng_for(seed, step, stream)` on `SeedSequence` spawn keys. Then `People.validate_values(t)`: value-range rules for set-up rows (codes, frailty, propensity, age 18+, policy_id, blank rows not alive), all failures reported together. All tests in `test_state.py` (structural: dtypes, 27 B/life, validation, stream replay and independence) | Designed the module part by part in the thread: column arrays over a Person class, which columns to store (incl. dependants, home loan, propensity and the underwriting traits), dependants as a count, the seed-stream scheme and the step signature; chose which tests to have |
| 12 Dec 2026 | `scripts/build_tables.py`, `data/tables/am92_ultimate.csv`, `tests/test_tables.py` | Added AM92 ultimate q₁₇, q₁₈ (`FT_EXTRA_ULTIMATE`), rebuilt the CSV; updated the AM92 age-range tests (start 17, 104 ages; below-range age now 16; UDD e̊ test uses the table's own start); new test: l_y from F&T's radix l₁₇ = 10,000 | Typed q₁₇ = 0.000600 and q₁₈ = 0.000594 from his printed *Formulae and Tables* |
| 12 Dec 2026 | `engine/deathstrain/population.py` (`AgeSexShares`, `TraitTables`, `PopulationAssumptions`, `draw_category`, `draw_population`); `tests/test_population.py` | The code and tests: table checks, categorical draw by running totals, one child generator per trait, the 11 steps, Gamma frailty, propensity with corr(eta, Z) = kappa | Designed the draw order, the conditioning of each trait, frailty as a pure hidden residual and keeping propensity; asked for the step-by-step build |
| 12 Dec 2026 | `engine/deathstrain/state.py`, `GameConfig.start_date`, `date_at`, `birth_date`; `tests/test_state.py` | A calendar start date (checked to be a plain date) and two helpers that turn `birth_time` into a calendar date, to the nearest day (365.25-day years); date tests | Asked to store each person's exact birthday; chose derive-from-`birth_time` over a second stored column, and the start date plus `birth_date(person)` helper |
| 12 Dec 2026 | `engine/deathstrain/population.py`, `entrants_per_year`, `new_entrants`, `_draw_traits`, `_set_birth_times`; `tests/test_population.py` | New 18-year-old cohorts (Poisson count, flat rate, ages uniform in [18, 18+dt) at t+dt), the shared trait-drawing helper, and a float32 guard so nobody reads as 17.99999; 15 tests | Designed the entrant rules: flat entrants, Poisson count, only deaths and 18th birthdays change the population |

Conversations with Claude are kept in the Death Strain Claude Project and exported from time to time.
