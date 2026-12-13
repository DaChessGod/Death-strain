# Death Strain: task checklist

*Started by Claude on 11 Dec 2026 · Every task to the lecturer demo, in build order. Tick a box by changing `[ ]` to `[x]` in the repo copy (`docs/checklist.md`); Claude keeps the project-files copy in sync. Claude ticks its own items and keeps this in step with `roadmap.md` (weeks) and `game-loop.md` (how a turn works).*

**Who:** **D** = Devon (engine code, tests, analysis, assumptions) · **C** = Claude (front end, data scripts, docs, git housekeeping) · **D+C** = Devon decides or writes, Claude supports.

Within a week, do tasks top to bottom: each one only needs things above it.

---

## Now

### Start here (updated Sat 12 Dec, afternoon)

- [x] **`tables.py` part 1 done** (PR 20) and **`state.py` done** (PR 22, about 200 tests green).
1. **`population.py` next**, in its own thread (one thread per engine module, Devon 12 Dec). Spec it, Claude can write it, you check the tests and understand every piece. Real Stats SA age/sex shares are in (12 Dec).
2. **Then `mortality.py`**, then policy records and the export.

> **Claude this week:** table loader (CSVs → numpy arrays); Stats SA Gauteng age/sex shares (ages 18+) and $e_0$ CSVs.

*Why this order:* population → deaths → policy records → export is the part Devon finds coolest, and it only needs survival probabilities and fractional ages from `tables.py`. Annuities, premiums and select tables aren't needed until pricing, so they move to the start of week 3.

---

## Week 1 · Fri 11 – Thu 17 Dec · *Foundations: survival, state, population*

**Set-up**
- [x] D+C · Python 3.14, uv, VS Code, pytest, git on the laptop; repo cloned
- [x] C · Repo scaffold, Pages deploy, smoke test
- [x] C · Mortality CSVs from SOA and UN (AM92, AF92, SA85-90 light/heavy/combined, WPP 2024 SA)
- [x] C · Pyodide benchmark page live; numbers recorded (500k = 158 ms/step)
- [x] D · Answer the open questions (turn length, starting position, events): see `game-loop.md` §6

**Data plumbing (Claude)**
- [x] C · AM92 ultimate at ages 17–18: added $q_{17} = 0.000600$, $q_{18} = 0.000594$ from *Formulae and Tables* (Devon typed them, 12 Dec); with them, $10{,}000 \prod (1-q)$ from 17 reproduces the printed $l_{20} = 9982.2006$; new radix test
- [ ] C · Table loader outside `engine/`: CSVs → numpy arrays, same code for tests and the browser worker
- [x] C · Stats SA P0302 (2026 mid-year, Table 10(a)): Gauteng population by 5-year age group and sex, ages 18 and over (incl. the open top group) → `data/population/gauteng_age_sex_2026.csv`; 18–19 is 2/5 of the published 15–19, the open 80+ group is spread over 80–100
- [x] C · Stats SA Gauteng $e_0$ by sex (2021–2026) → `data/population/gauteng_e0_by_sex.csv` (66.1 M / 71.4 F; read from chart labels, 2025 edition printed 65.3 / 71.2)

**`tables.py` part 1** (only what the world needs; the first vectorisation exercise)
- [x] D · ${}_kp_x$ from a $q_x$ vector with `np.cumprod`
- [x] D · Fractional ages: ${}_hq_{x+u}$ for a time step $h$ under UDD and under constant force (the hidden truth uses constant force; pick the player's basis assumption later and log it)
- [x] D · Complete expectation of life $\mathring e_x$ under constant force within each year of age (needed for the province calibration)
- [x] D · Tests: AM92 ${}_kp_x$ and $\mathring e_x$ against *Formulae and Tables* at a few ages
- [x] D · Tests: four quarterly steps multiply back to the annual $p_x$ (both UDD and constant force); $h = 1$ gives $q_x$; $q = 1$ at the end of the table
- [x] D · Test: a flat force $\mu$ gives $\mathring e_0 \approx 1/\mu$ (long table)
- [x] D · `LifeTable` (read-only arrays, open vs closed tables), `close_table` by relational logit on AM92, `hqu` for continuous ages (splits at birthdays), `e_complete`; F&T prints curtate $e_x$, matched via $\mathring e_x - \tfrac12$ under UDD

**`state.py`** (minimal now; `Insurer`, `Decisions`, `Report` grow later)
- [x] D · `GameConfig` dataclass: province, $N$, `dt` (1 or ¼), horizon, every assumption parameter with its `A-` ID, tables as arrays
- [x] D · Continuous ages (Devon, 12 Dec): store each person's `birth_time` (`float32`, births uniform over the year); exact age $= t - \text{birth\_time}$. Policy durations stay in quarters (`uint16`), since policies start on turn boundaries
- [x] D · `People` arrays with compact dtypes (`game-loop.md` §2.2)
- [x] D · Seed handling: `SeedSequence` streams per (year, stream); fix `spec.md` §13 signature
- [x] D · Test: memory per life under 100 B at $N = 500{,}000$
- [x] D · Also built: `assumption()` A- tags, `Person` snapshot, `People.validate_values`, extra columns (dependants, home loan, underwriting traits, propensity); 27 B/life
- [ ] D · Give `A-` IDs to the table-closing assumptions (`close_table` reference AM92, last 20 ages) when the config grows

**`population.py`**
- [x] D · Draw $N$ lives aged 18+ by Gauteng age/sex shares, uniform continuous age within group; top group spread over 80–100 (spec §2, changed 11 Dec for whole life, funeral, annuities). Done in PR 26; real P0302 2026 shares since the follow-up PR
- [x] D · Traits in dependency order: education → income → occupation; smoker, BMI, conditions, HIV, dependants, home loan; all prevalences in a `PopulationAssumptions` dataclass with A- IDs (placeholders labelled)
- [x] D · Propensity $\eta = \kappa\,\text{std}(\ln Z) + \sqrt{1-\kappa^2}\,\varepsilon$ (self-knowledge drives anti-selection)
- [x] D · Gamma frailty, mean 1, variance $\sigma^2$ (and $\sigma^2 = 0$ means everyone is exactly 1)
- [x] D · `new_entrants`: each step about $N\pi_{18}\,dt$ people aged uniformly in $[18, 18+dt)$; no ageing code needed (age $= t -$ birth time). Devon 12 Dec: flat entrants all game (growth parked for v1.1), Poisson count; entrants are valid at $t+dt$ (`new_entrants(t, dt, n_start, pa, rng)`); only deaths and 18th birthdays change the population size
- [x] D · Tests: shares match inputs within sampling error; frailty mean ≈ 1, variance ≈ $\sigma^2$; same seed → same people; dtypes as planned

**Friday demo:** survival and fractional-age tests green; a synthetic Gauteng population you can histogram. Update the roadmap's current-phase line.

---

## Week 2 · Fri 18 – Wed 23 Dec · *Deaths and the insurer's experience data*

**`mortality.py`**
- [x] D · $\mu^{\text{pop}}$ from the UN table; $q = 1 - e^{-\mu}$
- [x] D · Trait multipliers (income, smoker, BMI, conditions, HIV, occupation), each normalised to average 1 by age band and sex so the UN calibration holds; frailty stays a separate hidden residual (Devon, 12 Dec)
- [x] D · Province multiplier by bisection on $\mathring e_0$
- [ ] D · Channel selection factor $M_{\text{sel}}(c, d)$
- [x] D · Death draws from the deaths stream: $q_{\text{base}}$ = `tables.hqu(table, exact_ages, dt, "cfm")` (already splits at birthdays), then each life's $q_i = 1 - (1 - q_{\text{base}})^{M_i}$ with $M_i$ its combined multiplier (exact under constant force). No precomputed lookup (Devon, 12 Dec); about 25–30 ms native at 500k. Tests: $M = 1$ gives `hqu`; four quarters from age $x+u$ multiply to ${}_1p_{x+u}$
- [x] D · Tests: $e_0$ calibration within 0.1 years; mean deaths ≈ $\sum q$ across seeds; dead stay dead; changing another stream's seed doesn't change who dies

**Policy records** (new, for the export; observable only)
- [x] D · A person can hold **several policies at once** (e.g. level term plus funeral; Devon, 12 Dec), so `Policies.person` is the source of truth. Drop `People.policy_id` from `state.py` (or keep only a derived count of in-force policies); tests: two policies on one life both pay out when that life dies, and each gets its own exposure record
- [x] D · `Policies` table, one row per policy (not per person, because a person can lapse and buy again): person id, insurer, channel, entry quarter, exact age at entry, sex, term, sum insured, exit quarter, exit reason (death / lapse / expiry / in force)
- [x] D · Stub book: each quarter a fixed share of eligible uninsured people buy (no pricing yet), a flat lapse rate $1-(1-w)^{dt}$, expiry at term. Replaced by `market.py` and `lapses.py` in week 4
- [x] D · Export function: returns the insurer's policy records as plain columns (no file I/O in the engine), from an allow-list of observable fields only
- [x] D · Tests: exported columns equal the allow-list (no frailty, no true $q$); in force at end = entries − deaths − lapses − expiries; exported deaths match the simulated deaths of policyholders; entry ≤ exit for every row

**`exposure.py`** (what the player does with the export; the engine needs it too, to run the in-app graduation tests)
- [x] D · Pick an age definition and rate interval (e.g. age last birthday, life year) and write it down
- [x] D · Central exposure $E^c_x$ from entry and exit quarters (left-truncated entries, right-censored lapses, expiries and the valuation date)
- [x] D · Initial exposure $E_x$; decide where a death sits inside its quarter, and why the discrete-quarter engine makes that choice matter
- [x] D · Crude $\hat q_x = A_x / E_x$ and $\hat\mu_{x+½} = A_x / E^c_x$
- [x] D · Tests: $\sum E^c$ equals the census sum (in-force count × ¼ over all quarters); a big book with frailty and all multipliers switched off recovers the UN $q_x$ within its confidence band
- [ ] D · R cross-check of exposures for a 5-policy toy book worked by hand
- [ ] D · Play the player: export a stub book, graduate it yourself in R (your write-up becomes the example on the methodology page)

**Front end (Claude)**
- [ ] C · Static dot grid on Canvas (1 dot = 50 lives) fed by a fake array
- [ ] C · JSON mock of `Report` matching Devon's dataclass, for building screens before the engine is ready

**Friday demo (Tue 23 Dec):** a Gauteng population dying at the right rate, a stub insurer's policy records exported, and crude rates by age plotted against the UN table.

---

## 24 Dec – 1 Jan · Break

- [ ] D · Rest. (At most, reread A213 reserves notes.)

---

## Week 3 · Fri 2 – Thu 8 Jan · *One insurer, 20 years*

**`tables.py` part 2** (moved from week 1; needed before pricing)
- [x] D · Select version: 2D array (entry age × duration) for $q_{[x]}, q_{[x]+1}, \dots$ then ultimate
- [x] D · $A^1_{x:\overline{n}|}$ and $\ddot a_{x:\overline{n}|}$ for all entry ages at once
- [x] D · $^2A^1_{x:\overline{n}|}$ (same function at rate $(1+i)^2-1$), for the variance of the loss
- [x] D · Net premium $P = S A^1 / \ddot a$
- [x] D · Basis multiplier: $q^b = \min(1, m\, q^{\text{tab}})$
- [x] D · A basis can come from any (age, $q_x$) array, so an uploaded table plugs in exactly like SA85-90
- [x] D · Upload validation: $0 \le q_x \le 1$, the game's age range covered, warning if far from the data; tests for each rejection; if an uploaded table is open, close it with `close_table`, chart the join, and warn if $q_x$ falls after it
- [x] D · $\ddot a^{(4)}_{x:\overline{n}|}$ and the quarterly-premium net premium
- [ ] D · Tests (built, F&T A and ä at 4 select ages + ultimate typed by Devon 13 Dec): AM92 at 4% matches *Formulae and Tables* ($\ddot a_{[x]}$, $A_{[x]}$ at a few ages); edge cases ($n = 1$, $m = 0$); $\ddot a^{(4)} \approx \ddot a - \tfrac{3}{8}(1 - v^n\,{}_np_x)$
- [ ] D · Plot AM92 vs SA85-90 light/heavy vs UN SA on one log chart
- [ ] D+C · Review of `tables.py`; merge to main

**Ratio borrowing** (`spec.md` §4.2.1, general $p_x$ case since SA85-90 is unisex)
- [ ] D · Decide $p_x$ (female share in 1985–90 SA data) and log it as an assumption
- [x] D · Female and male SA85-90 light/heavy from the AF92/AM92 ratio (`ratio_borrow_table`; p_x = 0.25 default, A-TAB-PFEM, awaiting Devon)
- [x] D · Test: weighted average reproduces SA85-90 at every age

**`state.py` part 2**
- [x] D · `Insurer`, `Decisions`, `Report`, `DebugReport`, `State` dataclasses (in `game_state.py`, to avoid a circular import with `policies.py`; includes `Operations`, `ProductLine`, `BasisChoice`; tests in `tests/test_game_state.py`)

**`experience.py`** (A/E on the insurer's basis)
- [x] D · A/E by count and by amount, by channel, annual and cumulative
- [x] D · Poisson 95% interval with Wilson–Hilferty
- [x] D · Limited-fluctuation credibility $Z$ and suggested $m$
- [x] D · Tests: interval covers the truth in ≈95% of 2,000 seeds; $A = 0$ edge case
- [x] D · Premium sensitivity (spec §4.3.1): $G$ at $m_{\text{low}}$, $\widehat{AE}$, $m_{\text{high}}$ and the credibility $m$, via the pricing function; tests: $G(m_{\text{low}}) \le G(\widehat{AE}) \le G(m_{\text{high}})$, width shrinks as deaths grow, $A = 0$ handled
- [x] D · Process vs parameter risk series: sd of loss per policy against $N$, premium-range width against deaths observed

**`products.py`** (design: `docs/products.md`, 13 Dec; read it first)
- [ ] D · Read the commission Annexure (GN 1015, 2018) and log the cap as `A-COM-01`
- [ ] D · Gross premium formula with $I, e, f, c_0, c_r, \lambda$, annual or quarterly premiums (now the **equivalence suggestion**, `products.md` §4.4)
- [ ] D · One price list per product, rate per R1,000 by sex × entry age × term, always set by the player; suggestion buttons fill it (equivalence, percentile, profit-test premium, market from week 4)
- [ ] D · Validate `Decisions` (cap, term, ages)
- [ ] D · Premium breakdown (claims, commission, expenses, margin) for the UI bar
- [ ] D · EPV breakdown for the Workbench: PV benefits, PV premiums, PV expenses, PV commission, and each step of the gross premium derivation
- [ ] D · Pricing is a pure function of (basis, product), so the Workbench can call it on nudged assumptions without touching the game
- [ ] D · For any price the player types: return the implied margin $\lambda$ and break-even $m$ on their basis (formula and manual modes merged into one price list)
- [ ] D · `Decisions` basis switch: allow for lapses in pricing (on/off) with the assumed $w(d)$ table
- [x] D · $E[L_0]$ and $\text{Var}(L_0)$ for the gross loss at issue, two ways: with $^2A^1$ (`tables.py`) and by summing over the outcomes of $K_x$
- [ ] D · Portfolio percentile premium: smallest $G$ with $P(\sum L_0 < 0) \ge 95\%$ for $N$ policies (normal approximation, bisection); optional profit-target version
- [ ] D · Tests: the two $\text{Var}(L_0)$ methods agree; percentile premium → equivalence premium as $N \to \infty$; it is above it for small $N$; simulated portfolios of $N$ policies make a loss in about 5% of seeds; R cross-check of one case
- [ ] D · Tests: $G$ reduces to $P$ when expenses, commission and margin are 0; R cross-check of a few premiums

**Generic product layer** (spec §4.1.1; design this before any single product)
- [x] D · `Product` record (`products.md` §2): code, tier, terms, entry ages, death-benefit rule $b_t$, survival-benefit rule $s_t$, premium term, surrender flag, sum-insured rule
- [x] D · `schedules(product, n)` → arrays $b_t$, $s_t$, $\pi_t$; everything downstream reads only these
- [ ] D · One EPV function, one reserve recursion and one cash-flow builder for every such product; Workbench, reports, profit test and calc sheet all read from it
- [ ] D · Tests: the generic EPV reproduces your hand-written term $A^1$ and $\ddot a$ exactly; a pure endowment plus a term assurance equals an endowment assurance
- [ ] D · Multiple decrements (spec §4.3.2): optional assumed lapses $w(d)$; in-force survival $(ap) = (1-q)(1-w)$ replaces $p$; quarterly scaling $1-(1-w)^{dt}$
- [ ] D · Tests: $w = 0$ reproduces the mortality-only results exactly; $(aq)^d + (aq)^w + (ap) = 1$; R cross-check of one lapse-supported premium

**Product line-up: tiers, start choice and unlocks** (demo core = level term, decreasing term, endowment; stretch = whole life, member-only funeral)
- [ ] D · Pricing age convention: age last birthday (Devon, 13 Dec: one age definition everywhere)
- [ ] D · Each insurer keeps its launched products, a price list and a **model level** (0/1/2) per product
- [ ] D · Start choice: the player picks 1–2 basic products; validation refuses intermediate or advanced at the start
- [x] D · Decreasing term (bond cover): $b_t$ = loan balance at the start of year $t$ at loan rate $j$ = game prime (`products.md` §2); rate per R1,000 of initial cover
- [ ] D · Endowment EPVs and gross premium: $A_{x:\overline{n}|} = A^1_{x:\overline{n}|} + {}_nE_x$, reusing the term functions
- [ ] D · Launch decision: launch cost, SCR add-on while it beds in, $k$-quarter delay; tier prerequisites; refuse if free assets are too low; a launched product starts at model level 0
- [ ] D · Model levels (`products.md` §5): Level 1 = 1 Pricing project, Level 2 = 2 more; tests: a level takes the right number of projects; Level 0 output has no by-year or discounted fields
- [ ] D · Marketing budget split across products; consumer research purchase per product (estimated demand and price sensitivity by segment, noisy, observable only)
- [ ] D · Tests: decreasing term with a flat schedule equals level term; endowment premium > term premium for the same $(x, n, S)$; ${}_nE_x$ against F&T at 4%; a launch takes exactly $k$ quarters; a refused launch changes nothing

**`valuation.py`**
- [ ] D · Net premium reserve ${}_tV$ for every in-force policy at any quarter (vectorised), on the player's **reserving basis** (separate from pricing; changing it = a Valuation project); generic recursion on $b_t, s_t, \pi_t$; negative reserves set to 0
- [ ] D · DSAR, EDS, ADS, mortality profit by channel
- [ ] D · Decide: revalue old policies when $m$ changes? (`game-loop.md` §5)
- [x] D · `explain_policy`: every intermediate value for one policy in one quarter (q, v, PVs, reserve before/after, DSAR), for the calculation sheet
- [ ] D · Tests: ${}_0V = 0$, ${}_nV = 0$, recursion at every quarter and every year, prospective = retrospective, profit = EDS − ADS; `dt = 1` reproduces the annual results
- [ ] D · Decreasing-term and endowment reserves: same recursion with $S_t$, and ${}_{n}V = S$ at endowment maturity; maturity payments in the cash flows; test: prospective = retrospective at every duration
- [ ] D · Surrender values for endowment (and later whole life): $\max(0, (1-\pi)\,{}_tV)$, penalty $\pi$ an assumption; in cash flows and EPVs; test: $\pi = 1$ gives no surrender payments

**`capital.py`**
- [x] D · Cash flows per step: premiums, commission, per-policy expenses, **fixed overhead**, interest at the earned rate $(1+i_A)^{dt}$ (`products.md` §5.2), claims (in week 4 the expenses become the operations ledger, `growth.md` §6.1)
- [ ] D · SCR proxy, free assets, status (active / supervision / ruined)
- [ ] D · Starting capital default (calibrate later in play-testing)
- [ ] D · Tests: asset roll-forward by hand for a 3-policy toy book

**`profit_test.py`** (the main pricing tool, `products.md` §4; net premium reserves on the reserving basis)
- [x] D · Grid for one model point: per policy year premium, commission, expenses, interest, death claims, survival/maturity, surrenders, reserve carried forward, profit $\text{PR}_t$, signature $\Pi_t$ (with the player's assumed lapses)
- [x] D · NPV at the player's RDR, profit margin, IRR (bisection, "none" if no sign change), discounted payback year
- [x] D · Profit criterion chosen by the player (target margin / NPV / IRR / payback); solve for $G^*$: closed form for margin and NPV, bisection for IRR and payback
- [x] D · Level 0 summary: breakdown bar, claims ÷ premiums, undiscounted expected profit per policy
- [ ] D · Tests: at the equivalence premium with all bases equal, $i_A$ = RDR = $i$, no lapses and $\lambda = 0$, NPV = 0; $G^*$ hits its target; R cross-check of one profit signature
- [x] D · `export_xlsx.py` (openpyxl): Read me, Assumptions, Reserves, Profit test, Check sheets, all live formulas, observable data only (`products.md` §6)
- [x] D · Test: recalculate the .xlsx with LibreOffice headless in CI; every formula cell equals the engine to 1e-9 (IRR cell to 1e-6: the spreadsheet IRR iterates; everything else 1e-9)
- [x] D · Interest column at the earned rate $i_A$ (8.5% fixed in the demo, assumption) with reserves on $i$; show investment profit separately (`products.md` §5.2)
- [ ] D · Play-test balance check: at default settings an endowment at the market premium beats level term on NPV per policy and return on capital; tune $i_A$ and the bots' product mix
- [x] D · Level 2: stress tests (mortality, lapses, expenses, interest), margin strip by entry age and sex, capital strain and return on capital (done in `profit_test.py`: stresses, margin strip, SCR capital view, zeroisation; extra reserve method in products.md §5; after-tax signature added 13 Dec)
- [ ] D · Level 2 (demo stretch): zeroisation of negative future profits; test: no change when all $\text{PR}_t \ge 0$, NPV falls when $r > i$

- [ ] D · Profit test works per product (endowment adds the maturity cash flow); test: endowment profit signature cross-checked in R

**`sim.py`** (single insurer)
- [x] D · `new_game(config, seed)` (`game-loop.md` §3)
- [x] D · `step` in the order of `game-loop.md` §4 (one step = `dt` years), with new business stubbed (fixed number of buyers)
- [x] D · Lapse, shopping and interest rates scaled to the step: $1-(1-w)^{dt}$ etc.
- [x] D · Full run over the configured horizon (default 20 years = 80 quarters) to completion or ruin
- [x] D · Tests: determinism (same seed + decisions → identical reports); reports contain no hidden fields

**Front end (Claude)**
- [ ] C · **Actuarial Workbench** (the product lab): basis picker, term, expenses, commission (capped), margin; live premium bar
- [ ] C · Workbench: PV of benefits, premiums and expenses, and the gross premium derivation with the user's numbers
- [ ] C · Workbench: Level 0 basic view; Level 1 profit-test grid (click a cell to see its formula with numbers), criterion picker, "solve for premium", .xlsx download; Level 2 stress panel and margin strip; locked parts show what buying the level would add
- [ ] C · Workbench: one editable price list with suggestion buttons (equivalence; profit-test premium at Level 1; 95% portfolio percentile at Level 2; market premium from week 4) and "use this"; process-vs-parameter risk note
- [ ] C · Workbench: premium with and without lapses side by side; lapse-sensitivity slider (actual ÷ assumed) showing the profit-test NPV move
- [ ] C · Year-end report screen (against the mock): in force, cash flows, reserves, death strain, A/E
- [ ] C · Balance sheet panel: assets, reserves, SCR, free assets, status
- [ ] C · "Next quarter" and "Next year" buttons; quarter/year counter; quarterly report pop-up, full report every Q4 (layout in `web/mockup/`)
- [ ] D · Quarterly `Report` fields (game-loop.md §2.5): new business by channel and age band, quarterly A/E, cash flows, reserve movement, cover ratio, notable claims
- [ ] C · "Since last turn" ticker and quarter-by-quarter table in the year-end report

**Friday demo:** one insurer survives (or doesn't) for 20 years natively.

---

## Week 4 · Fri 9 – Thu 15 Jan · *Market and rivals*

**`market.py`**
- [x] D · Who shops (probability $s$)
- [x] D · Channel reach by income band and age
- [x] D · Logit choice with reference price and self-knowledge $\kappa$; one uniform per shopper
- [x] D · Write new policies (sum insured draw, price lookup)
- [x] D · Tests: choice shares match logit probabilities across seeds; $\kappa = 0$ means no anti-selection

**`lapses.py`**
- [x] D · Lapse rates by duration and channel; lapsed people rejoin the uninsured pool
- [x] D · Tests: lapse counts ≈ rates across seeds

**`bots.py`**
- [x] D · Naive bot ($m = 1$, SA85-90 light, 10% margin)
- [x] D · Credibility bot (limited-fluctuation update)
- [x] D · Test: bots read only their own `Report`
- [x] D · Market premium (spec §4.3.1): mean and median of rivals' published rates by sex, entry age and term, from the last `Report`; tests: equals a hand average for 3 rivals, excludes the player and ruined insurers, "no market yet" when there are none
- [x] D · Configurable number of rivals, **default 10** (Devon, 11 Dec): config lists each insurer, its strategy and its product mix; every one uses the same `Insurer` state and `step`
- [x] D · Ten distinct rivals from a few strategies with different parameters (margin, channel mix, target segment, product mix), so the market has gaps to find
- [x] D · Test: a game with 10 bots runs, and a bot's decisions are identical whether it's the only rival or one of ten (given the same reports)
- [ ] D · Check: with 11 insurers sharing $N$, is the player's book big enough for A/E to mean anything within 20 years? If not, raise insurance take-up or $N$ (log the choice)
- [ ] C · Re-run the Pyodide benchmark with 11 insurers × 3 products (expect a small cost: logit choice is only over shoppers, and valuation is vectorised over all policies whoever holds them)

**`graduation.py`** (A212 tests of an uploaded table against the player's own $A_x$ and $E^c_x$; decided 11 Dec: export + upload + tests in the demo, fitting stays v2)
- [x] D · Chi-square (Wilson–Hilferty tail), individual standardised deviations, signs test, cumulative deviations, grouping of signs, serial correlation
- [x] D · Plain-English verdict per test ("too smooth", "biased at ages 30–40")
- [x] D · Tests: data simulated from the table itself fails each test in about 5% of seeds; a table scaled by 1.3 fails the chi-square and signs tests; R cross-check (`pchisq`, `pnorm`, `binom.test`) on one worked example (textbook critical values and a hand binomial are tested; the R run is still to do)

**Start from scratch and operations** (Devon, 12 Dec; demo version of `growth.md` §8 with his decisions in §9)
- [ ] D · Rivals: `new_game` runs the incumbent bots for $k$ warm-up years (books, teams, offices); start-up bots and the player start from scratch (`growth.md` §2). Default 4 incumbents + 8 start-ups. The inherited book for the player is dropped
- [x] D · `operations.py`: staff by role (underwriter, operations, actuary) with salary and capacity; hires arrive next quarter with a recruitment fee; letting go costs a month's salary; never below 1 actuary
- [x] D · Offices: 4 rented sizes, desk cap on headcount, move takes a quarter
- [x] D · Marketing budget scales direct reach by $1 - e^{-M/M_0}$; broker agreements (signing fee, live next quarter)
- [x] D · Underwriting levels per channel (full, simplified, none): what the insurer sees, declines above the threshold, underwriter time and fees; capacity cap with lost sales; operations overflow outsourced
- [ ] D · A/E by underwriting level and by duration (first 2 years vs later); early-claims headline
- [x] D · Actuarial teams (valuation, pricing, product): 1 project per actuary per quarter; valuation actuaries are generalists in Q1–Q3 and do the year-end valuation in Q4; launch = 2 product projects
- [x] D · Offices: buy instead of rent (50% counts towards free assets, maintenance, sell later)
- [x] D · Mortgage (70% of building, 10 years) and subordinated loan (up to 50% of SCR, 5-year bullet, counts as capital); free assets and ruin test updated (`growth.md` §4.7)
- [x] D · Loans worth taking (`growth.md` §4.7.1): spread by cover ratio and refused under supervision, covenant at cover 1.2; standby credit facility (commitment fee, auto-draw); property growth 5% a year; return on capital in the report
- [ ] C · Workbench: product IRR next to the current borrowing rate
- [ ] D · Tax (`growth.md` §4.8): 27% of year-end taxable profit (interest deductible), assessed loss carried forward with set-off capped at max(R1m, 80% of profit); test: a loss year then a profit year by hand
- [ ] D · Profit test after tax (after-tax RDR, IRR); endowment priced on $i(1-0.30)$ when the endowment ships
- [ ] D · Stretch: strain financing (reinsurer funds 80% of a cohort's acquisition costs, repaid from its future premiums)
- [ ] D · Research menu (fees, industry statistics, expense survey and lapse study done; the mortality study findings are still to build): industry statistics, industry mortality study, lapse study, expense survey (observable aggregates only)
- [x] D · Expense ledger, fixed allocation keys, unit costs $\hat I, \hat e, \hat f$ over the trailing year, expense result; `capital.py` pays the ledger, not $I, e, f$
- [x] D · Launch gate: cover ratio ≥ 1.5
- [x] D · Bots: staffing rule (hire to forecast volume + 10%, move office when full, fixed marketing budget)
- [ ] D · Tests: ledger sums to the cash paid; unit costs by hand for a toy quarter; capacity caps hold; no underwriting accepts everyone and full underwriting declines the threshold cases; loans keep assets = liabilities + capital; reports have no hidden fields
- [x] D · `market_overview(state)`: observable-only aggregates after the warm-up (who sells what, rate cards, insured share and average price by age band × income band × product); test: no hidden fields, shares sum correctly
- [x] D · Test: same seed gives the same rival books after the warm-up

**`sim.py`** (multi-insurer)
- [ ] D · Replace the stub with `market.py`; you + 2 bots in one step
- [ ] D · **Validation check:** broker book A/E lands between SA85-90 light and heavy (if not, fix income multipliers before anything else)

**Front end (Claude)**
- [ ] C · Build script zips the real engine; worker runs `new_game` and `step`
- [ ] C · Table loader wired into the worker
- [ ] C · Market screen: shares by insurer and channel
- [ ] C · A/E band chart over time; credibility meter
- [ ] C · Live dot grid (insurer colours, deaths, new sales)
- [ ] C · "Export my experience" button: download the policy records as CSV, with a data dictionary
- [ ] C · Upload a table (CSV): preview, validation messages, choose it as pricing and/or reserving basis, optional scale $m$
- [ ] C · Graduation tests screen: the six A212 tests with verdicts and a deviations-by-age chart
- [ ] C · Workbench sensitivity panel: nudge mortality, interest or expenses and see premium, profit margin and market rank (against the bots' current prices) move
- [ ] C · Workbench: "premiums consistent with your data" range from the A/E interval, and the process-vs-parameter risk chart
- [ ] C · Start screen: starting capital, horizon slider (20–40 years), time step, number of rivals and their strategies
- [ ] C · Operations screen: team and capacity use, office and desks, marketing budget, brokers, research shop, actuarial project queue (fake-data version in the mockup)
- [ ] C · Expense analysis panel in the report; Workbench "use my expense analysis" button with assumed vs actual unit costs
- [ ] C · Products screen: tiers, launched and locked products, launch cost, capital hit and countdown; per-product tabs in the report and Workbench
- [ ] C · Niche finder on the start screen (spec §4.1.2): rival product and channel map, rate cards, segment heatmap with under-served segments highlighted

**Friday demo:** the full game playable in the browser, ugly but correct.

---

## Week 5 · Fri 16 – Thu 22 Jan · *Play-test and polish*

- [ ] D · Play-test 5+ full games; log bugs
- [ ] D · Fix bugs (Claude reviews each fix)
- [ ] D · Calibrate starting capital: naive survives an average run but not a bad one
- [ ] D · `assumptions.md` complete, every `A-` ID with source or "assumption"
- [ ] D · Native batch script: 1,000 bot runs; one research plot
- [ ] C · Every assumption visible in the UI ("Assumptions" drawer)
- [ ] C · "Show me the maths" with KaTeX for premiums, reserves, death strain, A/E
- [ ] C · Analyst mode toggle: formulas and working sit inline next to every number
- [ ] C · Methodology page: assumptions, sources and tests, like a mini actuarial report (built from `assumptions.md`)
- [ ] C · Download a calculation sheet (CSV) for any quarter: one sample policy worked by hand via `explain_policy`, plus book totals
- [ ] C · Loading screen with progress; "about the maths" page while Pyodide boots
- [ ] C · Dot-grid flash and fade
- [ ] C · Seed shown; replay from seed + decision log
- [ ] C · "Not SAM or IFRS 17: a teaching proxy" label

**Friday demo:** a shareable URL.

---

## Week 6 · Fri 23 – Sun 25 Jan · *Demo*

- [ ] D · One-page concept note for the lecturer
- [ ] D · 5-minute demo script; rehearse once
- [ ] C · About page; AI and authorship note (`AUTHORSHIP.md` up to date)
- [ ] D+C · Final check against the demo checklist in `roadmap.md`

**Lecturer demo ready.**

---

## Stretch (pull forward if ahead of schedule)

- [ ] D · Overreactor bot
- [ ] D+C · Super-insurer sandbox start: large established insurer, all products launched, every model at Level 2 (`products.md` §5; recommended for the lecturer)
- [ ] C · In-app editable profit-test spreadsheet (v1.1 if not reached)
- [ ] D · Bühlmann credibility option
- [ ] D · All nine provinces (Claude does the Stats SA data)
- [ ] C · Post-mortem screen on ruin
- [ ] D · Exam mode questions (Devon writes them); C builds the screen
- [ ] D+C · Native vs Pyodide determinism test
- [ ] D · Economies-of-scale study: unit costs against book size for the bots and the player, many seeds (native batch)

---

## After the demo · *Interest rates, investments, stress tests and events* (v1.1, details in `ideas.md`)

- [ ] D · `rates.py`: short-rate model (CIR recommended over Vasicek, since it can't go negative); calibrate to public SA rates
- [ ] D · Rates drive asset returns; optional market-consistent valuation rate
- [ ] D · `events.py`: event stream with a log; each event is a shock to one hook in the state
- [ ] D · War / crisis: jump in the short rate, then mean reversion pulls it back
- [ ] D · Heatwave: temporary mortality multiplier for some ages, sexes or income bands
- [ ] D · Scandal at an insurer: brand $B_j$ drops for a few quarters (fewer sales, more lapses)
- [ ] D · Tests: rate mean and variance match the model's formulas across seeds; event-off runs identical to v1
**Rates and ALM**
- [ ] D · Asset-liability matching: the player picks an asset mix (cash, short / medium / long bonds); bond values move with the CIR rate, so a duration mismatch hits the balance sheet
- [ ] D · Interest-rate SCR stress from the same mismatch (rates up and down, take the worse)
- [ ] D · Option: discount reserves at market rates (SAM-style best estimate), so a rate drop inflates liabilities
- [ ] D · Inflation process; quarterly SARB MPC repo decision driven by it ("Repo +25bp, inflation sticky"); inflation also escalates expenses $e$ and overhead
- [ ] D · Tests: matched durations → small balance-sheet move under a rate shock; mismatched → large; `rates off` reproduces v1 results

**Shareholders and capital** (equity is permanent capital: unhappy shareholders sell, which drops the share price; they don't take money back)
- [x] D · Share price driven by profit, embedded value and solvency (`shareholders.py`, 13 Dec 2026)
- [x] D · Capital raise by issuing shares; dilution is worse when the price is low (`shareholders.py`, 13 Dec 2026)
- [ ] D · Subordinated debt: partly counts as capital, pays interest, hurts the rating if overused
- [x] D · Dividends: too little and the price sags, too much and solvency suffers (`shareholders.py`, 13 Dec 2026)
- [ ] D · Cost of capital: capital held for reserves and SCR must earn a hurdle rate (about 10–12%); in the demo this is already the profit test's RDR
- [x] D · The board fires you after a falling share price plus supervision (a game-over) (`shareholders.py`, 13 Dec 2026)
- [x] D · Tests: dividends and raises keep assets = liabilities + equity; dilution maths by hand for one raise (`shareholders.py`, 13 Dec 2026)
- [ ] C · Shareholder panel: share price chart, raise / borrow / dividend controls, board mood

**Growing the insurer** (after the demo; `growth.md` §7)
- [ ] D · Rating loadings at underwriting; waiting periods on guaranteed-issue cover; experience team of actuaries; moving property values
- [ ] D · Salary level, staff turnover and ramp-up; claims delays hit brand and lapses
- [ ] D · Sales force / tied agents channel; research analyst role; more research reports
- [ ] D · Reinsurance quota share with reinsurance commission
- [ ] D · Player-set allocation keys

**More products to unlock** (v1.1–v2 unless pulled into the demo; spec §4.1.1)
- [ ] D · Funeral, member only (basic; demo stretch via the generic layer). Extended-family cover v2 (needs family lives)
- [ ] D · Whole life (intermediate; demo stretch via the generic layer)
- [ ] D · Life annuity (advanced; v1.1, after the mortality-improvement trend)
- [ ] D · Unit-linked (advanced; v1.1, after the ALM asset mix)
- [ ] D · Critical illness / disability (advanced; v2, every morbidity rate an assumption)

**Forecasting lab** (Devon, 11 Dec 2026; v1.1, pieces can slip to v2)
- [ ] D · Mortality improvement in the hidden truth: a time trend on $\mu$ (by age band, hidden rate), plus the heatwave shocks above. Without it there is nothing to forecast. Test: improvement off reproduces v1
- [ ] D · Published "national statistics" each year: crude population death rates by age and sex from the whole simulated population (observable, like a Stats SA release), so there's enough data to fit a trend
- [ ] D · Rates: fit Vasicek / CIR to the observed rate history (least squares on the discretised SDE, or MLE); fitted $a, b, \sigma$, half-life, forecast fan chart; true parameters revealed at game end
- [ ] D · Mortality: A/E trend by calendar year on the insurer's own data, and a simple Lee–Carter-style drift on $\log m_{x,t}$ fitted to the national statistics; forecast fan
- [ ] D · Optional: apply a forecast to the pricing / reserving basis (improvement factors on the chosen table)
- [ ] D · Tests: fitting a long simulated CIR path recovers $a, b, \sigma$ within tolerance; fitting data with a known drift recovers the drift; R cross-check of one fit
- [ ] C · Forecasting lab page: rate and mortality fan charts, fitted parameters, "reveal the truth" at game end

- [ ] D · Stress tests and scenarios on the capital screen: mortality +x%, rate shock, mass lapse; SCR and free assets before and after
- [ ] C · Stress-test panel and scenario picker on the capital screen
- [ ] D · **Reinforcement-learning bot** (after the demo): observes its own A/E, market share and capital; acts on premium change and channel mix; rewarded on profit and survival
- [ ] D · Train natively over thousands of seeded batch runs (`research/`); start with tabular Q-learning in numpy, move to a small network only if needed
- [ ] D · Ship the learned policy as a small table or weights file that runs in Pyodide with numpy only; `bots.py` loads it like any other strategy
- [ ] D · Research run: does the learned pricer beat the credibility rule under anti-selection?
- [ ] C · Bot picker shows the RL bot; "how this bot was trained" page
- [ ] C · Rate chart with mean-reversion strength (half-life $\ln 2 / a$); event news ticker; event log in the report
- [ ] C · Asset-mix picker with asset and liability durations; MPC announcement in the quarterly report
