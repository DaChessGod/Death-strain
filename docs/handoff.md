# Death Strain: project handoff

*Written 13 Dec 2026 (state at repo `main` 8972a72, PR 45; 301 tests pass). Purpose: reference file for a new claude.ai Project and launchpad for its first chat. Where this file and the repo disagree, the repo wins. Where the older notes in Claude's project memory disagree with the repo, this file follows the repo (one correction noted in §4).*

**How to set up the new Project:** attach as Project Knowledge (1) this file, (2) the GitHub repo `DaChessGod/Death-strain` (public, `main`), and (3) these files, which live **only** in the old project's shared folder `Death Strain/` and are NOT in the repo: `brief.md`, `spec.md`, `roadmap.md`, `ideas.md`, `sources.md`, `project-instructions.md`. `checklist.md`, `game-loop.md`, `growth.md` exist in both (identical; the repo copy in `docs/` is the one Devon ticks). Paste the §6 block into the Project's custom instructions.

---

# 1. Core Objective & Scope

**What it is.** Death Strain (working title) is a browser sandbox simulator of a South African life insurer, played through the actuarial control cycle: pick a market (Gauteng), design and price products, sell through channels against rival bots, live each quarter (people buy, lapse, die according to a hidden true mortality the player never sees), read results (reserves, death strain, A/E with confidence intervals, profit), update the basis with credibility, reprice, repeat. If capital runs out the insurer is ruined. The core lesson: you only see noisy data, and your own pricing and channel choices shape who you insure (anti-selection emerges from the simulation, it is not scripted).

**Owner:** Devon (UP actuarial science honours student, NPN 780 candidate, strong in R, new to Python and git, exam codes A212/A213/A311). GitHub `DaChessGod`. Windows laptop, repo at `C:\Users\devon\code\death-strain`, tooling Python 3.14 + `uv`, VS Code, PowerShell.

**Audience, in priority order:** (1) actuaries and recruiters viewing his personal site (portfolio piece); (2) prospective actuarial students; (3) A213 exam candidates (every number can be opened with "show me the maths", exam notation); (4) possibly an honours research instrument (bots replace the human, thousands of native runs), only if a UP lecturer approves it as NPN 780. **Realism and actuarial correctness beat fun when they clash**; an actuary spotting a wrong formula is the worst outcome.

**Done / success criteria.**
- Milestone: **lecturer demo about 25 Jan 2027**, a shareable URL (GitHub Pages, https://dachessgod.github.io/Death-strain/), full game playable in the browser. Friday-demo rule: every week ends with something that runs.
- The demo checklist (roadmap.md): Gauteng, 500k lives aged 18+ (slider to 1M), dot grid 1 dot = 50 lives; generic product layer, 1-2 basic products at start, endowment unlock; bases SA85-90 light (default) / heavy / AM92 / uploaded; hidden mortality with frailty + trait multipliers + province calibration; broker + direct channels, logit demand, mild anti-selection slider; 10 rival bots (naive + credibility strategies) and a niche finder; simple lapses; reserves, DSAR, EDS, ADS, mortality profit; A/E with confidence band, limited-fluctuation credibility, premium sensitivity to the A/E interval; manual pricing and suggested premiums; experience export, table upload, A212 graduation tests; capital, SCR proxy, supervision and ruin; quarterly turns, horizon 20 years (up to 40), seed shown, replayable; Actuarial Workbench (PVs, premium derivation, profit test, sensitivities, process vs parameter risk), analyst mode, methodology page, downloadable calculation sheet; start-from-scratch growth mechanics (staff, offices, marketing, brokers, underwriting levels, borrowing, tax, expense ledger); one research plot from a native batch run; `assumptions.md` complete (every assumption visible in the UI).
- Cut order if a week overruns: dot-grid polish, then second channel, then second bot, never the tests (Devon later said he dislikes heavy testing, see §6).

**Hard constraints.**
- Engine = pure Python 3.12+ (project pins 3.14) + numpy only inside `engine/`. No pandas/scipy/file I/O/printing in the engine. Deterministic (seeded streams), vectorised (never loop over people), compact dtypes (27 bytes/life now, budget 100), pure `step`, engine never knows if a human or bot decides, must run in Pyodide 314.0.8 (Python 3.14.2, numpy 2.4.6) in a Web Worker. Same code native and in browser.
- Public data only; every unsupported assumption labelled with an `A-` ID and shown in the UI. Not SAM/IFRS 17: UI must say "a teaching proxy".
- Hidden truth never shares relativities with any basis the player can pick (otherwise experience analysis could never reveal anything).
- No backend server, no user accounts, static site only.
- AI authorship integrity (NPN 780 Generative AI declaration): see §6.

**Explicitly out of scope** (brief §3.4): SAM/IFRS 17, investment strategy beyond the simple v1.1 asset mix, real-time multiplayer, leaderboards/scoring, sound, accounts/backend, non-public data. **Parked in ideas.md**, not demo: whole-population simulation (memory), children in the population (family funeral, v2), couples/joint-life (v3), RL bot, IBNR/claims-delay triangles, policyholder tales/news/public image, Cox/Poisson GLM lab, KM/Nelson-Aalen lab, wealth/affordability, Roblox multiplayer port (needs a Luau port of the engine; after the project). **Version map:** demo (25 Jan) / v1.1 (CIR rates + ALM + SARB MPC/inflation, shareholders + cost of capital + sub debt, events: war rate jumps, heatwaves, scandals, Forecasting lab needing a hidden mortality-improvement trend, annuities, unit-linked, RL bot, stress tests) / v2 (all nine provinces, underwriting upgrades beyond the demo set, bancassurance + funeral channels, CI/disability, fortress and volume-chaser bots, selective lapses, smoker rating, in-game graduation fitting, extended-family funeral) / v3 (couples, joint-life, gross premium reserves with zeroisation, pandemic shocks).

---

# 2. Architecture, Logic & Key Decisions

## 2.1 Repository layout (`DaChessGod/Death-strain`, public, no licence = all rights reserved, revisit after demo)

```
engine/deathstrain/   tables.py state.py population.py mortality.py progression.py  (numpy only)
loaders/              CSV -> numpy loaders, outside the engine (Claude-written)
data/                 tables/ (mortality CSVs), traits/ (Gauteng trait CSVs), population/ (age/sex shares, e0), raw/ (SOA, WPP)
scripts/              build_tables.py build_traits.py build_age_sex_shares.py build_site.py bench_native.py
                      drift_check.py explore_population.py playground.py playground_web.py(+.html)
tests/                test_tables test_state test_population test_mortality test_progression test_smoke
web/                  front end: index.html, bench.html, worker.js, lib/ (config.js, py-worker.js), mockup/ (fake-data gameplay mockup), py/bench_step.py
docs/                 AUTHORSHIP.md checklist.md game-loop.md growth.md handoff.md   (brief/spec/roadmap/ideas/sources are NOT in the repo)
.github/workflows/    tests.yml (pytest on push/PR, uv sync --locked), pages.yml (deploy to Pages, gated on tests)
pyproject.toml        requires-python >=3.14, numpy>=2.5.5, dev: pytest>=9.2.0; pytest pythonpath = ["engine", "."]
```

## 2.2 Decisions and why (do not re-litigate)

| Decision | Why / what was rejected |
|---|---|
| Sandbox, not a scored game | Audience is experts exploring "what if"; score rewards gaming the model. Year-end report gives closure. |
| Pyodide from day one, no Streamlit | Visitors play on a static site; Streamlit needs a server. Cost = load time (6-17 s worker start), handled by Web Worker + loading screen + caching. Benchmark (Devon's laptop, 11 Dec): 500k = 158 ms/step, 1M = 343 ms, 56 B/life; Pyodide about 2-3x native. |
| One engine, no simplified gameplay model | The maths is the selling point; the Workbench always shows the engine's own working. Only true mortality is hidden. |
| 500k lives, one simulation per life, 1 dot = 50 lives | At 10k lives A/E is meaningless (about 8 deaths/yr); at 500k credibility arrives mid-game. Weights/cell counts rejected (wrong randomness). |
| Default basis SA85-90 light; AM92 for tests/exam mode | Hidden truth is SA, so AM92 default would make naive players lose in year 1. AM92 is the oracle (*Formulae and Tables* values). |
| SA85-90 is unisex | Female/male versions via ratio borrowing from AF92/AM92 (general p_x case), constrained so the weighted average reproduces SA85-90 (spec §4.2.1). |
| Quarterly turns via `dt` | `GameConfig.dt` in {1, 0.25}; `dt=1` must reproduce F&T annual values exactly (test oracle). Fallback to yearly if week 3 slips. Policy durations in quarters (uint16). Horizon configurable 1-40 years, default 20. "Next year" plays 4 quarters. |
| Mortality: q_i = 1-(1-q_base)^M_i | Exact under constant force, so multipliers can never push q above 1; no lookup tables. q_base = `tables.hqu(table, exact_age, dt, "cfm")` (splits at birthdays). |
| Hidden traits as separate normalised multipliers; frailty a pure hidden residual | Each trait factor normalised so the COMBINED product averages 1 by age band x sex on the population; underwriting reveals traits, never frailty Z. Gamma frailty mean 1, variance 0.1. |
| Births uniform; store `birth_time` (float32), age = t - birth_time | Avoids drift from repeated `+= dt`. Calendar dates derived from `GameConfig.start_date` (default 1 Jan 2026); nothing stored. |
| One random number per slot for all alive, in one go | Entrants appended later never change earlier draws. Separate streams so changing lapses can't change who dies. |
| Randomness | `rng_for(seed, step, stream)` = `SeedSequence(seed, spawn_key=(step, STREAMS[stream]))`. `STREAMS = {population:0, deaths:1, lapses:2, demand:3, progression:4}`. Never renumber; add at the end. `step` takes no rng argument. |
| Population closed, flat entrants | Only deaths and 18th birthdays change population size; entrants Poisson(entrants_per_year x dt), flat all game. Population ageing/growth without migration is fine (Devon). |
| Trait progression + yearly renormalisation | Frozen traits made mortality drift down (A/E about 0.72-0.75 by yr 40). Fix: `progression.py` (condition incidence, HIV 0.5%/yr under 50, BMI net-flow drift) AND `MortalityModel.renormalised(people, t)` once per game year on the WHOLE population (never one company's book). e18 stays within about 0.6 y of target over 40 y (`scripts/drift_check.py`). |
| Open life tables stay open | `close_table(table, reference=AM92)`: relational logit on q_x (Brass-type), fitted on last 20 ages, anchored at the last published q; `kpx` refuses open tables. |
| A person can hold several policies | `Policies` table (one row per policy; people lapse and rebuy); `People.policy_id` goes. |
| Start from scratch and grow (12 Dec, `growth.md`) | Player always starts a tiny insurer; incumbents exist only as rivals (mix of incumbents + start-up bots, default 4 + 8). Replaces the 11 Dec inherited-book start for the player. |
| Products as data | Generic product layer: death benefit by duration, maturity benefit, premium pattern, term. One EPV function, one reserve recursion, one cash-flow builder. 8 types in 3 tiers; demo core = level term, decreasing term, endowment unlock; whole life + member-only funeral stretch. |
| Profit test as THE pricing tool (13 Dec) | Equation-of-value premium stays only as a quick suggestion. An actuarial project "builds the model" for a product and unlocks its profit-test grid (policy years x cash flows, editable assumptions, visible formulas); demo = fixed grid + .xlsx download with live formulas; later an in-app spreadsheet. **Redesign this BEFORE building `products.py`.** |
| Graduation | A212 (survival analysis), NOT A214 (financial engineering). Pricing/reserves = A213. Demo: per-policy export, table upload, in-app graduation tests; player graduates offline; in-game fitting v2. |
| Mild anti-selection default | kappa = 0.3 (slider 0-1); M_sel (channel selection) kept small to avoid double counting with the demand model. |
| Public repo | Helps portfolio; check with supervisor if it becomes NPN 780. |

## 2.3 Core maths and schemas (as built / as specced)

**Mortality (spec §3, built).** q_i = 1 - (1 - q_base,s(x))^{M_i}; M_i = trait_multiplier x M_prov,s x Z_i (x M_sel(c,d) when built). Trait factor f -> 1 + taper(age) x (f - 1); taper = 1 to exact age 60, linear down to floor 0.4 at 85 (`A-MORT-TAPERFROM/TO/TAPER`); smoker factor exempt from taper. Normalisation: combined trait product averages 1 by (norm age cell x sex), cells `NORM_AGE_STARTS = [18,25,35,45,55,65,75,80,85,90,95]`. M_prov (ages 18+ only) bisected so e̊0 hits the Gauteng 2026 target 67.1 M / 72.2 F (an earlier target of 66.1 M / 71.4 F, the 2021-26 averages, gave 0.777 M / 0.867 F; the 2026 target = national 2026 + Gauteng 2021-26 average minus national mean 2022-26; Devon chose that window). Base = WPP 2024 SA single-age tables extended to 120 with `close_table` against AM92/AF92.

**`MortalityAssumptions` defaults (all Devon-accepted drafts, A-MORT-*):** income bands 1-5 = (1.4, 1.15, 1.0, 0.8, 0.65); smoker ratio R_x by 7 age bands = (1.8, 1.9, 1.9, 1.8, 1.65, 1.5, 1.4), hidden gap delta 1.2 (smoker M = 1 + delta(R_x - 1)); BMI (<18.5, 18.5-25, 25-30, 30-35, 35+) = (1.4, 1.0, 0.95, 1.15, 1.5); conditions (diabetes, hypertension, heart disease, cancer history) = (1.8, 1.3, 2.2, 1.6), multiplicative; HIV 2.5; occupation 1-4 = (0.9, 1.0, 1.1, 1.3).

**Population (built).** Gauteng 18+; age/sex shares from Stats SA P0302 (2026) Table 10(a) (`data/population/gauteng_age_sex_2026.csv`; only 18-19 derived as 2/5 of the published 15-19); trait tables per age band x sex in `data/traits/` (education, income, occupation, smoking, BMI, conditions, HIV, dependants, bond), built by `scripts/build_traits.py`, methods + assumed cells in `data/traits/traits-sources.md`. Income bands are fixed rand ranges (<R1k, 1-5k, 5-12k, 12-30k, 30k+; 47/23/14/10/6%), realistic shares, no richer tilt; HIV depends on income band too. Frailty Gamma(mean 1, var 0.1); propensity correlated with frailty at kappa 0.15 (hidden). Fully assumed cells: dependants, occupation x education cross-tab (only the Gauteng marginal is anchored), heart-disease age curve. Top open age group follows the survival curve (80+), not flat.

**`People` columns (dtype):** birth_time f32; sex u8 (0 M, 1 F); income_band u8 1-5; smoker bool; dependants u8; home_loan bool; bmi_band u8 1-5; conditions u8 bit flags (diabetes 1, hypertension 2, heart disease 4, cancer history 8); hiv bool; occupation_class u8 1-4; education u8 1-4; frailty f32 (HIDDEN); propensity f32 (HIDDEN); alive bool; policy_id i32 (-1 none; TO BE REMOVED). `HIDDEN_COLUMNS = (frailty, propensity)`; `UNDERWRITING_COLUMNS = (bmi_band, conditions, hiv, occupation_class, education)` (known to an insurer only for lives it underwrites). Dead stay in arrays so dot-grid indices never move.

**Naming/ID conventions.** Assumptions: `assumption(default, "A-XXX", "description")` dataclass fields; `assumptions(config)` lists them. IDs seen: A-POP-AGESEX/TRAITS/FRAILTY/OLDAGE/KAPPA, A-MORT-INC/SMK/SMKGAP/BMI/COND/HIV/OCC/TAPER*, A-PROG-HIV/HIVAGE/SCALE, trait tables A-POP-EDU/INC/OCC/SMK/BMI/COND/HIV/DEP/BOND, A-LIT-FRAILTY/KAPPA. Data IDs D-01..D-11 in sources.md (D-03 WPP, D-04 SA85-90 SOA 993, D-05 AM92 SOA 2360). SOA table ids: AM92 2360, AF92 2361, SA85-90 light 993, heavy 994, combined 995. Notation: A213/CM1 (A¹ₓ:n̄|, ä, ₜV, ₖpₓ, e̊ₓ); LaTeX in files, plain Unicode in chat.

**Planned State/step (game-loop.md, spec §13).** `new_game(config, seed) -> State`; `step(state, decisions: dict[str, Decisions]) -> (state, reports: dict[str, Report])`. State: config, seed, year/step, people, insurers dict, history, dot_sample (N/50 fixed indices), game_over; reserved hooks `short_rate`, `brand[insurer]`, `mortality_shock`, `event_log`. Insurer: identity, last decisions, price list `premium_table[sex, entry_age]`, balance sheet (assets, reserves, scr, free_assets), status (active/supervision/ruined), experience totals, credibility Z and suggested m, operations state (growth.md). Decisions: basis (table/uploaded, multiplier m, interest i), products launched, per-product pricing (formula or manual; term in {10,15,20}, expenses I/e/f, commission c0/cr, margin), lapses-in-pricing on/off, channels, operations levers. Report: observable only (in force, new business by channel and entry-age band, deaths, expected, A/E count + amount with 95% interval, lapses, premiums, claims, expenses ledger, reserves, EDS, ADS, mortality profit, Z, assets, SCR, cover ratio, notable claims, market share, rivals' published premiums). DebugReport: true q, true A/E, frailty mix (tests/research only). Step order (game-loop §4): set-up, money in, deaths, exits, valuation and results, clock. Between steps outside engine: bot decisions, UI.

**Planned maths (specs).**
- Net premium reserve, DSAR S - ₜ₊₁V, EDS/ADS, mortality profit = EDS - ADS.
- A/E by count and amount, Poisson 95% interval (Wilson-Hilferty), limited-fluctuation credibility.
- SCR proxy ≈ 2.576 √(Σ qᵢ(1-qᵢ) DSARᵢ²); free assets = assets - V - SCR; free assets < 0 = supervision (no new business), assets < V = ruin; asset roll-forward uses the actual expense ledger.
- Demand: multinomial logit U_ij = β0 - βP ln(G_ij/Ḡ_i) + βB B_j + κ ln(q_true,i / q_pop) + ε; defaults β0 = -1, βP = 3, κ = 0.3; "in market" probability s = 8%/yr; reach: broker 2% (band 1) to 60% (band 5), direct 15-35% scaled by marketing 1-e^(-M/R250k). Existing policyholders don't switch.
- M_sel(c,d) = 1 + a_c e^(-d/τ), broker a = 0.10, direct a = 0.30, τ = 2 (OPEN, see §4).
- Lapses: durations d=0,1,≥2: broker 0.15/0.10/0.06, direct 0.25/0.15/0.08; engine uses 1-(1-w)^dt. To be redesigned like mortality (duration curve x price gap, income, frailty, channel); selective lapses v2.
- Pricing suggestions: equivalence principle, 95% portfolio percentile (normal approx), market average/median; premium sensitivity to the A/E interval; process vs parameter risk chart; price changes affect new business only (level premium locked at purchase).
- Growth numbers (growth.md, placeholders): R30m start capital; team 1 valuation actuary + 1 underwriter + 1 ops clerk; head office R1.5m/yr fixed; 4 office sizes (6/15/40/100 desks), rent or buy, property growth 5%/yr; UW capacity 300 full-medical applications/qtr; ops 1,500 policies/person; underwriting level per channel (full/simplified/none) with prompt punishment (declined lives flow to non-underwriters, A/E by duration); sub loan counts partly as capital (cover ratio + covenant), standby facility; tax 27% with assessed-loss set-off capped max(R1m, 80%), interest deductible, 30% trustee tax on endowment investment return (price on i(1-0.3)), after-tax profit test; game prime 10.75% stored as repo + 3.5% (repo 7.25% Nov 2026); actuaries in teams (valuation generalist, pricing, product) limit what can change; allocation keys fixed and visible; engine pays the actual ledger, I/e/f are pricing assumptions only; research = paid statistics.
- Bots: all submit `Decisions`; naive (m=1, SA85-90 light, cost-plus 10% margin) and credibility bots demo; overreactor stretch; fortress/volume-chaser v2; RL bot (tabular Q-learning, trained natively in `research/`, weights shipped to Pyodide) after demo. Rivals 10 default in spec, 4 incumbents + 8 start-ups per growth.md (configurable, up to about 20 subject to benchmark).

## 2.4 Core workflow

One module per thread, Devon designs (formula, interface, oracle test values), Claude implements in scoped pieces, Devon reviews and understands every line; PRs batched, merged once per batch; work always pulled to Devon's laptop (`git pull` into `C:\Users\devon\code\death-strain`) even before merge because the laptop is where he reviews; AI help logged in `docs/AUTHORSHIP.md` and commit messages (`Claude-assisted: ...`).

---

# 3. Current State of Deliverables (Source of Truth)

**Important:** the repo is public and about 5,000 lines of Python plus data; pasting every file here would be unusable and stale within a day. The **full current code is the GitHub repo**, attached as Project Knowledge (see top). This section is the exact inventory with public interfaces. The short critical rule texts (project instructions) are reproduced in full in §3.4 and §6.

## 3.1 Engine (`engine/deathstrain/`, all merged, 301 tests pass)

**`tables.py` (359 lines; Devon design, Claude-assisted parts logged)**
- `LifeTable(qx_table, ages, name)` frozen dataclass; validates (name non-empty, 1-D, equal sizes, whole consecutive ages, 0<=q<=1, read-only arrays). Members: `qx(age)`, `age_index(age)`, `is_closed`, `starting_age`, `last_age`, `number_of_ages`.
- `kpx(table, age, k)` (array of ages, cumprod; refuses open tables and bad k); `hqu(table, u, h, method)` probability of death in [u, u+h] at fractional age, `method` in {"udd","cfm"}, splits at birthdays; `e_complete(table, method)` e̊ₓ array; `LogitFit` dataclass; `close_table(table, reference, fit_years=20) -> (LifeTable, LogitFit|None)`.
- Verified: AM92 at 4% reproduces F&T (ä[40] = 20.005); only 8 external oracle values (5 l_x, 3 e_x) in tests. AM92 starts at 19 in SOA, F&T at 17: Devon typed q17 = 0.000600, q18 = 0.000594 (added via `FT_EXTRA_ULTIMATE` in `build_tables.py`).
- NOT BUILT (tables part 2): select tables (entry age x duration), A¹ₓ:n̄|, ä for all entry ages, ²A, net premium P = S A¹/ä, basis multiplier q^b = min(1, m q^tab), uploaded-table plug-in + validation, ä⁽⁴⁾, ratio borrowing, F&T tests of those.

**`state.py` (391 lines)**
- `GameConfig(province="Gauteng", n_lives=500_000, dt=0.25, horizon_years=20, start_date=date(2026,1,1), tables={})` frozen, validated; `.steps_per_year`, `.n_steps`; `ALLOWED_DT=(1.0,0.25)`, `MAX_HORIZON_YEARS=40`.
- `assumption(default, a_id, description)`, `assumptions(config)`.
- `PEOPLE_DTYPES`, `HIDDEN_COLUMNS`, `UNDERWRITING_COLUMNS`, `CONDITION_FLAGS`; `People` (`empty(n)`, `__len__`, `nbytes`, `age(t)`, `append(other)`, `validate_values(t)`, `person(i) -> Person`); `Person` (frozen view; `age(t)`, `has_condition(name)`); `DAYS_PER_YEAR=365.25`, `date_at(t, start_date)`, `birth_date(person, start_date)`; `STREAMS`; `rng_for(seed, step, stream)`.
- NOT BUILT (state part 2): `Insurer`, `Decisions`, `Report`, `DebugReport`, `State`, `Policies`.

**`population.py` (378 lines)**
- Constants `TRAIT_AGE_BAND_STARTS=[18,25,35,45,55,65,75]`, `ENTRY_AGE=18`, `N_SEXES=2`, `N_EDUCATION=4`, `N_INCOME=5`, `N_OCCUPATION=4`, `N_BMI=5`, `N_DEPENDANTS=6`, `CONDITION_ORDER=("diabetes","hypertension","heart_disease","cancer_history")`; `trait_age_band(age)`.
- Dataclasses `AgeSexShares`, `TraitTables`, `PopulationAssumptions(age_sex, traits, frailty_variance=0.1 [A-POP-FRAILTY], old_age_weights=None [A-POP-OLDAGE], propensity_kappa=0.15 [A-POP-KAPPA])`.
- `draw_category(rng, probs)`; `draw_population(n, pa, rng, t=0.0) -> People` (use `rng_for(seed,0,"population")`; each trait has its own child generator via `DRAW_ORDER`); `entrants_per_year(pa, n_start)`; `new_entrants(t, dt, n_start, pa, rng) -> People` (Poisson count, ages uniform in [18, 18+dt) at t+dt).
- Still to do: drop unused `not-employed` and `diagnosed_share` table columns when needed; remove `People.policy_id`.

**`mortality.py` (347 lines)**
- `MortalityAssumptions` (A-MORT-* defaults above, validated); `NORM_AGE_STARTS`, `N_NORM_BANDS`, `norm_age_band`, `taper(age, ma)`, `raw_multiplier(people, t, ma)`, `normalisation(people, t, ma)`, `trait_multiplier(people, t, ma, norm)`, `scaled_table(table, multiplier, from_age=18)`, `calibrate_province(table, e0_target)` (bisection), `death_probabilities(people, t, dt, tables, province, ma, norm, selection=None)`, `draw_deaths(..., rng, ...) -> (died, expected)` (marks dead), `MortalityModel(tables, province, ma, norm)` with `.probabilities`, `.draw_deaths`, `.renormalised(people, t)`, `build_mortality_model(start_people, tables, e0_targets, ma=None, t=0.0)`. `tables` and `province` are `(male, female)` tuples. About 0.12 s for all alive at 500k.

**`progression.py` (158 lines)**
- `PROGRESSION_ORDER`, `ProgressionAssumptions(hiv_incidence=0.005 [A-PROG-HIV], hiv_max_age=50 [A-PROG-HIVAGE], incidence_scale=1.0 [A-PROG-SCALE])`, `ProgressionRates(condition[c,band,sex,bmi], bmi_up, bmi_down)`, `build_progression_rates(tt, pa=None)` (incidence from prevalence steps floored at 0), `progress_traits(people, t, dt, rng, rates, pa=None) -> dict of counts` (`rng_for(seed, step, "progression")`).

**NOT YET WRITTEN modules (spec §13 list):** `policies.py` (records + export), `exposure.py`, `products.py`, `valuation.py`, `profit_test.py`, `experience.py`, `graduation.py`, `capital.py`, `market.py`, `lapses.py`, `bots.py`, `sim.py`.

## 3.2 Loaders and data

- `loaders/mortality.py`: `load_wpp_table(sex, folder, extend=True) -> LifeTable`, `load_old_age_survival(first_age=80, last_age=110)`, `load_gauteng_e0(period="2021-2026")`, `load_gauteng_e0_2026()`; `SEXES=("male","female")`, `REFERENCE_FILES` (AM92/AF92 ultimate for closing).
- `loaders/traits.py`: `load_trait_tables(folder)`, `load_age_sex_shares(path)`, `load_population_assumptions(**overrides)`; `AGE_BANDS=("18-24","25-34","35-44","45-54","55-64","65-74","75+")`, `BMI_BANDS`.
- Data: `data/tables/` (am92/af92/sa8590 light|heavy|combined select+ultimate, wpp2024_za_male/female); `data/raw/soa/*.xml`, `data/raw/wpp/*.csv`; `data/traits/*.csv` + `traits-sources.md` + `scripts/build_traits.py`; `data/population/gauteng_age_sex_2026.csv`, `gauteng_e0_by_sex.csv` (period rows 2001-06 ... 2021-26, plus 2026 national). Data quirks: SA85-90 heavy select > ultimate at entry 51-52 duration 1, and young-age select rows partly repeat combined values; AM92/AF92 SOA rows by attained age, SA85-90 by entry age (script converts all to entry age); WPP SA 2023 e0 62.6 M / 69.6 F. Cloud sandbox could not reach mort.soa.org or population.un.org; data was fetched through the built-in browser on Devon's computer.

## 3.3 Scripts, front end, CI

- `scripts/`: `build_tables.py`, `build_traits.py`, `build_age_sex_shares.py`, `build_site.py` (copies web/ to `_site/`, zips engine), `bench_native.py`, `drift_check.py n years progress renorm`, `explore_population.py` (static HTML explorer), `playground.py` (text menu) and `playground_web.py` + `playground_web.html` (local site, port 8765, `uv run python scripts/playground_web.py`).
- `web/` (Claude-written, files start with a "Claude-written" comment): scaffold + Pyodide worker (`worker.js`, `lib/py-worker.js`, pin in `lib/config.js`), `bench.html`, and `web/mockup/` (clickable gameplay mockup; ALL numbers fake; layout may be reused, sim code never). Mockup covers start presets, product lab, market, year-end report, experience lab, dot grid, Operations tab, events teaser, ruin/reveal. Real engine is not yet wired to the browser (planned week 4).
- CI: `tests.yml` (pytest, `uv sync --locked`) and Pages deploy gated on tests. Pages setting changes only Devon can do (done).

## 3.4 Docs and prompts (where the text lives)

| File | Where | Content |
|---|---|---|
| `brief.md` | project folder only | Source of truth for what/why/decisions/roles/conventions/glossary |
| `spec.md` | project folder only | Mechanics and formulas §0-§15 (population, mortality, products and pricing, channels/demand, lapses, valuation, experience analysis, graduation §8.4, capital, bots, research mode, A213 map, engine interface, browser, testing) |
| `roadmap.md` | project folder only | Current-phase line (update Fridays), week plan, benchmark, demo checklist, risks, open questions, decided table. **Its phase line is stale** (still says Week 1; real state is §3.5) |
| `ideas.md`, `sources.md` | project folder only | Parked ideas; data and literature sources |
| `checklist.md`, `game-loop.md`, `growth.md` | repo `docs/` + project folder | Task list by week (D/C owners), turn mechanics and State schema, from-scratch growth/operations/expense-ledger/loans/tax design |
| `AUTHORSHIP.md` | repo `docs/` | Authorship table + log of AI-assisted engine code (Devon owns, keep current) |
| `project-instructions.md` | project folder | Reproduced in full below |

**Project instructions text (the old Project's `project-instructions.md`, verbatim):**

> You're helping Devon build **Death Strain**, a browser sandbox where the user runs a South African life insurer through the actuarial control cycle: price level term with the equivalence principle, sell through channels against rival bots, and infer each simulated person's *hidden* true mortality from A/E and credibility analysis. Main audience: actuaries/recruiters; also prospective students and A213 candidates. Realism and actuarial correctness beat fun. Public data only; every unsupported assumption is labelled.
>
> The knowledge files are the source of truth: `brief.md` (what, why, decisions, roles), `spec.md` (mechanics and formulas), `roadmap.md` (week plan, scope, current phase, open questions), `ideas.md` (parked ideas), `sources.md` (data and literature). Check them before answering design or engine questions, and say so if a request contradicts them.
>
> **Roles (updated 11 Dec 2026 by Devon).** Devon owns the engine (`engine/`) and research analysis in pure Python + numpy. He's strong in R and learning Python. A big goal of the project is learning to use AI well for coding, so Claude **may write engine code when Devon asks**, under these guardrails:
> - scoped pieces, not whole modules: a function, a refactor or a fix Devon has specified, never "write the whole product layer"
> - Devon designs it first (the formula, the interface, the tests), and Claude implements against that
> - Devon must understand every line that's merged; explain the code, use R comparisons, and flag anything clever or risky
> - prefer to have Devon write the tests, or at least review them; tests guard against slop
> - push back if a request is so broad that it would make the code AI slop or hollow out his learning, and suggest a smaller slice
> - if he wants to learn a piece, give a hint first instead of the answer
> - record AI-assisted engine work for the NPN 780 Generative AI declaration (e.g. note it in the commit message and `docs/AUTHORSHIP.md`)
>
> You may write the front end, website, build scripts and data-cleaning scripts. Mark those files as Claude-written.
>
> **Engine rules.** Deterministic (seeded numpy `Generator`), vectorised (no loops over people), no I/O, a pure `step(state, decisions, rng)`, never knows whether a human or a bot is deciding, must run in Pyodide.
>
> **Scope.** Holiday build toward a lecturer demo by about 25 Jan 2027. If an idea isn't in the roadmap, say so and suggest parking it in `ideas.md`.
>
> **Integrity.** This may become his UP honours project (NPN 780), which needs a Generative AI declaration. Keep authorship clear.
>
> **Style.** LaTeX for maths, A213 notation, plain English with minimal jargon, casual and direct. Push back when he's wrong.

(Later Devon rulings in §6 override two lines of it: "never whole modules" is relaxed, and chat maths should be plain Unicode, not LaTeX, because that chat UI does not render LaTeX. Also `step(state, decisions)` no longer takes an rng: it derives streams from `rng_for`.)

**Old Project custom instructions (Devon, 12 Dec 2026) also in force:** model split (coding on Sonnet, planning/design/research/reviews on Opus) and token efficiency (batch work into bigger PRs, ask Devon to merge once per batch, ask several questions in one message, fresh threads instead of long ones, short relayed updates, Opus only where real design or review judgement is needed). These were Claude Code settings; in a claude.ai Project the useful parts are the batching and short-message rules.

## 3.5 Build status (13 Dec 2026)

Everything merged through PR 45; no open PRs; 301 tests pass; laptop `main` is current. Order built: PR 1 mortality tables, 2-3 game-loop plan, 4 mockup, 6-7/11-13/16 spec additions, 20 tables part 1, 22 state.py, 24 pytest CI, 26/28 population.py, 30-37 mortality.py, 38-42 drift fixes (progression, taper, income, M_prov retarget, oldest ages), 43 growth design + Operations mockup tab, 44 `explore_population.py`, 45 mockup cache-bust. Real Stats SA age/sex shares are now in (the coordinator note that said "placeholder" is out of date; the `*_placeholder.csv` file was replaced).

**Tutoring files** (old project folder `tutoring/`: `tables-test-plan.md`, `test_tables.py`) and `reviews/mortality-2026-12-12/` (analysis scripts + 5 PNGs from the drift review) are historical; the tests and fixes they led to are in the repo.

---

# 4. Open Issues, Bugs & Edge Cases

1. **`M_sel` (channel selection factor)** still open; needs Devon's answers on channels, size and fade. Belongs with the Policies thread. Validation still to do: a broker-style book (top two income bands) must have A/E between SA85-90 light and heavy (earlier check: male income 4-5 HIV-negative was 0.87 of light after the income softening; before it was 0.71 and failed "between").
2. **Policy records design:** remove `People.policy_id`; `Policies` table (person id, insurer, channel, entry quarter, exact age at entry, sex, term, sum insured, exit quarter, exit reason death/lapse/expiry/in force); several policies per person; observable-only export from an allow-list; stub book (fixed share of eligible uninsured buy each quarter, flat lapse 1-(1-w)^dt, expiry at term) until `market.py`/`lapses.py`.
3. **`exposure.py`:** pick the age definition and rate interval, central and initial exposure, where a death sits inside its quarter, crude q̂ₓ = Aₓ/Eₓ and μ̂ = Aₓ/Eᶜₓ; census check ΣEᶜ = in-force count x ¼ over all quarters.
4. **Game loop must call `model.renormalised(people, t)` once per game year** (whole population). Must be on the checklist.
5. **Products redesign before `products.py`** (13 Dec): profit test as main pricing tool, "build a model" actuarial project unlocks the sheet, .xlsx download (live formulas), later in-app spreadsheet; define how this changes spec §4.3 and checklist week 3.
6. **Lapses** to be designed like mortality (duration curve x price gap, income, frailty, channel); current spec §6 is a simple duration table.
7. **Insurer-scale sanity:** more insurers sharing 500k lives means small books; check that A/E means something (raise N or take-up if not). With R30m start capital and net premium reserves a mispriced book leaks slowly and ruin may be rare: ideas.md "Punishing bad decisions" (deficiency reserve, tougher SCR, consequence cascade, end-of-game valuation) awaits Devon's decision on what enters the demo.
8. **Data gaps:** AM92 ultimate starts at 19 in the SOA data (F&T 17), patched with Devon's typed q17/q18 (verify it reaches every code path); SA85-90 heavy select anomalies; female/male SA85-90 need ratio borrowing and p_x (female share in 1985-90 data) as a logged assumption; fully assumed trait cells (dependants, occupation x education, heart-disease curve); unused trait table columns.
9. **Assumptions to calibrate in play-testing:** R30m capital, head office R1.5m, desk/UW/ops capacities, marketing scale R250k, shop rate 8%, reach curves, logit β's, lapse rates, kappa (anti-selection 0.3 recommended, not formally confirmed), income bands vs spec §3 ("0.5-1.5" there is outdated; code uses 0.65-1.4).
10. **Docs drift:** `roadmap.md` current-phase line stale; spec §3 income text and §13 `step(..., rng)` partially superseded; brief/spec/roadmap/ideas/sources not in the repo (Devon did not approve moving docs into the repo; revisit). `docs/AUTHORSHIP.md` summary rows say engine/tests = Devon though large parts are Claude-assisted (the detailed log is accurate for tables.py; make sure the later modules are logged too).
11. **Exam/oracle coverage thin:** only 8 external F&T values; Devon does not want more tests for their own sake (see §6), but part 2 of tables needs F&T checks of ä and A.
12. **Browser:** engine not yet wired to Pyodide; Pyodide worker start is 6-17 s; confirm determinism native vs Pyodide (stretch); Devon's usage limits are tight, so expect gaps in his availability.
13. **Open questions list (roadmap):** A311 fixed date in January (affects polish week); anti-selection default; exam mode in or out; lecturer identity and NPN 780 departmental document (ask in January: length, proposal deadline, whether simulation studies and a public repo are fine); keep the name "Death Strain".
14. **Tax, loans, offices etc.** specified in growth.md with placeholder numbers; SARB is consulting on retiring prime, hence repo + 3.5% representation.
15. **Calendar:** 24 Dec - 1 Jan is a protected break; demo 25 Jan.

---

# 5. Immediate Next Steps

1. **First task for the new chat:** read this file, then `docs/checklist.md` (Week 2 section) and `docs/game-loop.md` §2.2/§2.3, then start the **Policy records + exposure thread**: one fresh, short chat for `policies.py` + `exposure.py`, batched into one PR. Ask Devon, in ONE message, the grouped design questions: (a) which channels exist for the stub book and the size/fade of M_sel (broker 0.10, direct 0.30, τ=2 as starting values); (b) age definition (age last birthday vs exact) and rate interval for exposure; (c) where a death sits in its quarter; (d) stub-book buy share and flat lapse w; (e) whether a person's policy count is derived or stored; (f) confirm the Policies column list in §4.2.
2. Build `Policies` (one row per policy), remove `People.policy_id`, stub book, observable-only export (allow-list), then `exposure.py` (central/initial exposure, crude q̂ and μ̂). Log AI help in `AUTHORSHIP.md` and the commit message. Devon writes or reviews the tests (identities: in force at end = entries - deaths - lapses - expiries; exported deaths = simulated deaths of policyholders; ΣEᶜ = census; with frailty and traits off, crude rates recover the WPP q within its CI). Give him the branch on his laptop immediately.
3. Add `M_sel` to the mortality model via the existing `selection` argument; run the broker-book A/E check against SA85-90 light/heavy.
4. **Products redesign** (Opus-level design chat, before any `products.py` code): profit-test-centred pricing; "build a model" actuarial project unlocks the sheet; .xlsx download with live formulas; how equivalence-premium suggestions fit; generic product data structure (death benefit by duration, maturity benefit, premium pattern, term); update spec §4 and checklist week 3.
5. `tables.py` part 2 (select tables, A¹, ä, ²A, net premium, basis multiplier, uploaded tables, ä⁽⁴⁾, F&T tests), ratio borrowing and `p_x` assumption; then `state.py` part 2 (`Insurer`, `Decisions`, `Report`, `DebugReport`, `State`).
6. Game loop: `sim.py` with `new_game` / `step`, including yearly `renormalised`, progression and entrants each step; single-insurer 20-year run before the break or in the week of 2 Jan.
7. Week 3: valuation, capital, profit_test, experience (A/E, Poisson CI, credibility, premium sensitivity), explain_policy; Week 4: market, lapses, bots, graduation, market overview, niche finder, worker ↔ engine wiring (this is when the front end first meets the engine); Week 5 polish; Week 6 demo prep (concept note for the lecturer + 5-minute script). Details and tick boxes in `docs/checklist.md`.
8. Housekeeping: update the roadmap current-phase line (Fridays); decide whether to move brief/spec/roadmap/ideas/sources into `docs/`; update `AUTHORSHIP.md` rows; ask the lecturer about NPN 780 in January.
9. After the demo: v1.1 items; ideas.md post-demo list (Cox/Poisson GLM lab, KM lab, IBNR triangles, policyholder tales/news/public image, RL bot); revisit licence and monetising.

---

# 6. Standing Rules & Working Style

**Paste-ready block for the new Project's instructions:**

> You are helping Devon (UP actuarial honours student, NPN 780, strong in R, new to Python and git) build **Death Strain**, a browser sandbox of a South African life insurer. Read `handoff.md` and the repo first; the repo is the source of truth. Realism and actuarial correctness beat fun. Public data only; label every unsupported assumption with an `A-` ID.
>
> **Style.** Casual, direct, plain English, minimal jargon; define an actuarial or git/Python term briefly the first time. Push back when Devon is wrong or when a request breaks the spec. Lead with the answer or the decision needed. Short messages; ask several questions in one message, never one at a time. No progress chatter. Maths: A213/CM1 notation. **In chat use plain Unicode (ä(x:n), A¹(x:n), ₖpₓ, e̊ₓ), not LaTeX (the chat does not render it); LaTeX only inside files.**
>
> **Roles.** Devon owns design, specs, oracle test values and decisions, and must be able to explain every merged line. Claude may write engine code to Devon's spec in scoped pieces; his priority is a high-quality project and learning to use AI well, not hand-writing Python, so don't nag him to hand-write modules, but do push back on broad slop-prone asks. Don't build a module ahead of him: he goes through each part and asks for specific pieces. Log AI-assisted engine work in `docs/AUTHORSHIP.md` and commit messages ("Claude-assisted: ..."), for the NPN 780 declaration. Claude owns the front end (`web/`, files marked "Claude-written"), build/data scripts and git housekeeping.
>
> **Engine rules.** `engine/` is pure Python + numpy only: no I/O, no pandas/scipy, deterministic (`rng_for(seed, step, stream)`), vectorised (never loop over people), compact dtypes, pure `step`, engine never knows whether a human or bot decides, runs in Pyodide. Hidden columns (frailty, propensity, true q) never reach reports or exports. Truth and pricing bases never share relativities.
>
> **Workflow.** One thread/chat per engine module, short and fresh. Batch work into bigger PRs; ask Devon to merge once per batch, not per piece. Don't hand Devon chores: do merges, pulls, settings and setup yourself; only engine code, its tests and things only he can do go to him. **Always bring work onto his laptop (pull or check out PR branches into `C:\Users\devon\code\death-strain`), even before merge; that's where he reviews.** Explain git and Python simply. Keep testing light: test what matters (oracle values, identities), not everything; "some things feel silly to test". Yes to pytest CI. Re-run only failing tests while fixing.
>
> **Scope.** Demo about 25 Jan 2027. If an idea is not in the roadmap, say so and suggest parking it in `ideas.md`; he keeps the expanded scope and expects to work faster than plans. Protect 24 Dec - 1 Jan. Update the roadmap's current-phase line on Fridays.
>
> **Design preferences.** Gameplay utility over realism where income/affordability are concerned; RimWorld-style emergent simulation and flavour; "show the maths" everywhere; profit test is the main pricing tool. Auto mode or tool permissions: merge only when Devon says "merge" for that PR (old rule; in a claude.ai Project this simply means ask before merging).

**Extra working notes.**
- Devon's usage limit is tight (about a third of the weekly limit in one day on 12 Dec): expect gaps; keep chats short, prefer cheaper models for coding and Opus for design/review only.
- Devon uses a normal claude.ai Project for late-night brainstorming and pastes the keepers into the coding workflow; keep new ideas to short, pasteable notes that go into `ideas.md`.
- Auto-formatting: repo files use CRLF on his laptop; re-pull before editing because several sessions may touch the same file (e.g. `tables.py`).
- Cloud tooling limits seen: no access to mort.soa.org or population.un.org from the sandbox (use the browser); cannot change GitHub Pages settings; jsDelivr blocked in the sandbox; WebFetch can read only the first about 100k characters of a PDF.
- Keep every Death Strain chat (NPN 780 declaration); export the new Project's chats now and then.
