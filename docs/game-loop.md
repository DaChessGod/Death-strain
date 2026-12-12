# Death Strain: game loop plan

*Drafted by Claude on 11 Dec 2026 for Devon · Companion files: `spec.md` (formulas), `checklist.md` (tasks in build order), `roadmap.md` (weeks)*

This file explains **how one game turn works**: what the game "is" at any moment (the state), and everything that happens when you press **Next year** (the step). The formulas live in `spec.md`; this file gives the order and the data. Where this file and `spec.md` disagree, `spec.md` wins until Devon updates it.

---

## 1. Your idea is the design: stats and time are separate

You described two systems: **stats** (what the company and world look like right now) and **time** (the button that moves everything forward). That's exactly how the spec is built:

| Your words | Engine name | What it is |
|---|---|---|
| "the stats" | `State` | One object holding everything about the world at the start of a year: every person, every insurer's balance sheet and policies, the history so far |
| "press a button" | `Decisions` | What each insurer (you or a bot) chooses this year: basis, prices, channels |
| "a looot of math" | `step(state, decisions)` | One pure function that turns this year's state into next year's state |
| "stats again" | `State` (year $t+1$) + `Report`s | The new state, plus a report per insurer of what it could observe |

```
new_game(config, seed) ──► State₀
                              │
          Decisions₀ ────────►│ step ──► State₁ + Reports₀
                                          │
                     Decisions₁ ─────────►│ step ──► State₂ + Reports₁ ... up to year 20
```

Why this split is good:

- **The stats never need redesigning per turn.** `step` only *updates* fields; it never invents new ones. Get the `State` schema right once and every module just reads and writes its own part of it.
- **Pure function = testable.** Same state + same decisions + same seed always gives the same next state. That's your determinism test, and it's what makes replays and research runs possible.
- **The engine doesn't know who's deciding.** The UI turns your clicks into a `Decisions` object; a bot computes one from its own reports. `step` can't tell the difference.

**One small spec fix to make:** project instructions say `step(state, decisions, rng)` but `spec.md` §13 says `step(state, decisions)`. Suggestion: keep the root seed and year in `State`, and inside `step` derive that year's streams with `SeedSequence(seed).spawn(...)` keyed on `(year, stream)`. Then the state holds only plain numbers and arrays (easy to save and pass to the browser), and you can replay from any year. Either way works; just pick one and update §13.

---

## 2. The State (full schema)

Think of it as nested dataclasses. Per-life data are numpy arrays of the same length (one slot per person), so every module works on whole columns at once, like an R data frame you never loop over.

### 2.1 `State` (top level)

| Field | Type | Notes |
|---|---|---|
| `config` | `GameConfig` | Fixed for the whole game: province, $N$, every assumption parameter with its `A-` ID, mortality tables as arrays |
| `seed` | `int` | Root seed, shown in the UI |
| `year` | `int` | $t = 0, 1, \dots, 19$ |
| `people` | `People` | The whole simulated population (§2.2) |
| `insurers` | `dict[str, Insurer]` | You plus the bots (§2.3) |
| `history` | `list[YearRecord]` | One entry per finished year: decisions and reports per insurer (§2.4) |
| `dot_sample` | `int32[N/50]` | Fixed indices of the lives shown in the dot grid |
| `game_over` | `bool` | True after year 20, or when every insurer is ruined |

### 2.2 `People` (one array per column, length = number of lives ever created)

*Update 11 Dec 2026:* policy columns (insurer, channel, start, entry age, term, sum insured, premium) move to a separate **`Policies`** table, one row per policy, with exit quarter and exit reason (death / lapse / expiry / in force). A person can lapse and buy again, so per-person columns would overwrite history the experience export needs. `People` keeps a pointer to the person's current policy. Durations are in quarters too.

| Column | dtype | Hidden? | Notes |
|---|---|---|---|
| `birth_time` | `float32` | no | Exact birth time in years relative to the game start (negative for people alive at start). Births are uniform over the year (Devon, 12 Dec 2026), so exact age $= t - \text{birth\_time}$ is continuous; store the birth time rather than an age so nothing drifts from repeated `+= dt`. Ages 18+ |
| `sex` | `uint8` | no | 0 = M, 1 = F |
| `income_band` | `uint8` | no | 1 to 5 |
| `smoker` | `bool` | no | Observable, but not a rating factor in the demo |
| `dependants` | `uint8` | no | Number of people relying on their income; drives demand (Devon, 12 Dec 2026) |
| `home_loan` | `bool` | no | Has a bond; drives bond cover (decreasing term) demand |
| `bmi_band` | `uint8` | underwriting | 1 underweight, 2 normal, 3 overweight, 4 obese, 5 severely obese |
| `conditions` | `uint8` | underwriting | Bit flags: diabetes 1, hypertension 2, heart disease 4, cancer history 8 (bits 16–128 free) |
| `hiv` | `bool` | underwriting | |
| `occupation_class` | `uint8` | underwriting | 1 (office) to 4 (hazardous) |
| `education` | `uint8` | underwriting | 1 none/primary, 2 some secondary, 3 matric, 4 diploma/degree |
| `frailty` | `float32` | **yes** | $Z_i$, fixed for life. Pure hidden residual, Gamma with mean 1 and variance $\sigma^2$. Trait effects (smoking, income, BMI, conditions, HIV, occupation) are separate multipliers in `mortality.py`, each normalised to average 1 (Devon, 12 Dec 2026); underwriting reveals traits, never $Z_i$ |
| `propensity` | `float32` | **yes** | $\eta_i$, personal appetite for insurance in the mixed-logit demand model, fixed for life |
| `alive` | `bool` | no | Dead people stay in the arrays (so dot-grid indices never move) |
| `policy_id` | `int32` | no | **To change (12 Dec):** a person can hold several policies at once, so `Policies.person` is the source of truth and this column goes (or becomes a derived count of in-force policies) |

"Underwriting" columns are known to an insurer only for people it underwrites (`UNDERWRITING_COLUMNS` in `state.py`); hidden columns are never shown or exported (`HIDDEN_COLUMNS`). Coded columns use 0 for "not set yet". `q_true` is not stored on `People`: it is recomputed each step and kept in the debug report.

Memory check: 27 bytes per life (built 12 Dec 2026 in `state.py`, tested), well inside the 100 B/life budget the benchmark confirmed.

**Growth:** each year about $N \cdot \pi_{18}$ new 18-year-olds are appended. Over 20 years that's roughly +30–40% rows. Uninsured people over 65 are simply ignored by the market (masked out), not deleted.

### 2.3 `Insurer`

| Group | Fields |
|---|---|
| Identity | `name`, `kind` (human / naive bot / credibility bot): stored for the UI only, `step` never reads it |
| Current decisions | the last `Decisions` applied (basis, product, channels) |
| Price list | `premium_table[sex, entry_age]` for the current term: $G$ computed once per year from the basis, so buyers just look up their price |
| Balance sheet | `assets`, `reserves` $V_t$, `scr`, `free_assets` $= \text{assets} - V_t - \text{SCR}_t$ |
| Status | `active` / `supervision` (no new business next year) / `ruined` (out of the game) |
| Experience totals | cumulative and last-year $A$ and $E$, by count and by amount, by channel |
| Credibility | `Z`, suggested $m_{t+1}$ |
| Operations (`growth.md`) | staff by role and hires arriving next quarter, office size and any move in progress, broker agreement status, research owned, actuarial project queue, expense ledger (last 4 quarters) |

"Equity" in your words is the free assets (or capital = assets − reserves); "liabilities" are the reserves. So the equity/liabilities split you imagined is already the balance sheet in `spec.md` §9.

### 2.4 `Decisions` (one per insurer per year)

- **Basis:** table (SA85-90 light / heavy / AM92), multiplier $m$, interest $i$
- **Product:** term $n \in \{10, 15, 20\}$, expenses $I, e, f$, commission $c_0, c_r$ (capped), margin $\lambda$
- **Products:** 1–2 basic products chosen at the start; later, launch a locked product (tier prerequisites, launch cost, $k$-quarter countdown); see `spec.md` §4.1.1
- **Lapses in pricing:** on (lapse-supported, with an assumed $w(d)$) or off; see `spec.md` §4.3.2
- **Pricing mode:** formula (from basis + loadings) or manual (the player's own rates by sex and entry age); see `spec.md` §4.3.1
- **Channels:** broker on/off, direct on/off
- **Operations** (`growth.md` §3): hires and lets go per role and actuarial team, underwriting level per channel, marketing budget $M$, rent or buy offices, mortgage and subordinated loan, sign broker agreements, move office, buy research; product changes use actuarial projects. $I, e, f$ above are now pricing *assumptions*; the engine pays the actual ledger

### 2.5 `Report` (one per insurer per year, observable only) and `DebugReport`

Report: in force (start, new, deaths, lapses, expiries, end), premiums, claims, expenses, commission, reserves, EDS, ADS, mortality profit, A/E with 95% interval (count and amount, by channel, annual and cumulative), credibility $Z$, assets, SCR, free assets, status.
DebugReport (tests and research only): true average $q$, true A/E, frailty mix of the book.

**Quarterly report (added 11 Dec 2026, after Devon tried the mockup).** With `dt = 1/4` the engine returns a `Report` every step, not only at year end, so "Next quarter" always shows something worth reading. Each quarterly `Report` holds, for that quarter only:

- new business by channel **and by entry-age band** (18–29, 30–39, 40–49, 50–64)
- deaths, expected deaths on the insurer's basis and quarterly A/E (count and amount), lapses and expiries by channel
- cash flows: premiums, claims paid, commission, expenses, overhead, investment income
- **expenses** (`growth.md` §6): the ledger by line, the expense analysis (initial, renewal, claim, overhead, one-off), unit costs $\hat I, \hat e, \hat f$ over the trailing 4 quarters, marketing cost per direct policy, the expense result, capacity use by role and lost sales (applications declined for lack of underwriters)
- reserves at the start and end of the quarter, free assets before and after, and a cover ratio $(\text{assets} - V)/\text{SCR}$
- **notable claims:** the few largest death claims, plus the earliest by policy duration (sum insured, age, sex, channel, duration). These are observable facts about real simulated lives, not hidden traits
- new-business market share and each rival's published premium

The year-end `Report` adds the yearly items (EDS, ADS, mortality profit, cumulative A/E and interval, credibility $Z$) and the four quarterly reports. Headlines ("Largest claim: R2.7m…", "Sales down 14%") and the "since last turn" ticker are written by the UI from these fields; the engine only supplies numbers. See the mockup at `web/mockup/` for the layout.

---

## 3. Before year 1: `new_game(config, seed)`

1. Split the seed into streams: population, deaths, lapses, demand (and later others).
2. Build the population: draw $N$ lives by Gauteng age/sex shares, attach income band, smoker flag, frailty (`spec.md` §2).
3. Solve the Gauteng multiplier $M_{g,s}$ by bisection so synthetic $e_0$ matches Stats SA (§3). Done once per game, stored in `config`/state.
4. Create insurers. The player starts from scratch: `assets = starting capital`, no policies, the starting team and small office (`growth.md` §2), status `active`. Incumbent rivals: run the bot warm-up for $k$ years so they have books, teams and offices. Start-up rivals start like the player.
5. Pick the dot-grid sample.
6. Year = 0. Nothing has happened yet; the first `Decisions` come from the product lab.

---

## 4. Everything that happens in one step (press "Next year")

The spec's six-step order (§0) is the skeleton. Below it is expanded into every sub-step, in the exact order the code should run. Each line names the module that owns it.

### A. Set-up for the year

1. **Derive this year's random streams** from (seed, year). `sim.py`
2. **Validate decisions**: commission under the cap, term allowed, ruined insurers' decisions ignored. `products.py`
3. **Build each insurer's basis tables**: $q^b = \min(1, m \cdot q^{\text{tab}})$ by sex, select and ultimate. `tables.py`
4. **Build each insurer's price list** $G[\text{sex}, \text{entry age}]$ from the gross premium formula (§4.3). `products.py`
5. **Compute everyone's true mortality** $\mu_i$ and $q^{\text{true}}_i$ for this year (needs channel and duration for the selection factor). `mortality.py`

### B. Start of year: money in (spec step 1–2)

6. **Who shops**: each uninsured, alive person aged 18 to $65-n$ is in the market with probability $s$. `market.py`
7. **Who reaches them**: for each active, non-supervised insurer and each switched-on channel, reach draw $r_c(b, x)$. `market.py`
8. **Choice**: logit utilities (price relative to reference price, self-knowledge $\kappa$), one uniform per shopper, pick an insurer or no cover. `market.py`
8a. **Underwriting capacity** (`growth.md` §4.1): if an insurer has more applications than its underwriters can assess, turn the excess away at random and count it as lost sales; apply each channel's underwriting level (decline applicants whose visible traits are above the threshold, `growth.md` §4.6); charge medical evidence per assessed application. Direct reach in step 7 is scaled by the marketing budget (§4.3 there). `operations.py`
9. **Write new policies**: set `insurer`, `channel`, `start_year`, `entry_age`, `term`, draw `sum_insured`, look up `gross_premium`. `market.py` / `products.py`
10. **Collect premiums** from all in-force policies (new and renewing), in advance. `capital.py`
11. **Pay commission**: $c_0 G$ on new business, $c_r G$ on renewals. `capital.py`
12. **Pay expenses**: the actual ledger (salaries, rent, head office, marketing, medical evidence, outsourcing, research, one-offs), not the pricing assumptions $I, e$ (changed by `growth.md` §6.1). `operations.py` / `capital.py`
13. **Roll assets forward with interest**: $(\text{assets} + \text{premiums} - \text{expenses} - \text{commission})(1 + i)$. `capital.py`

### C. During the year: deaths (spec step 3)

14. **Draw deaths for everyone alive** (insured and not): `rng.random(n) < q_true`. Uninsured deaths matter too: they shape who's left to buy later. `mortality.py`
15. **Pay claims** at year end: $S$ for each insured death (claim handling costs are in the operations ledger; $f$ is only a pricing assumption, `growth.md` §6). `capital.py`
16. **Death strain per insurer**: DSAR $= S - {}_{t+1}V$; EDS over policies in force at the start (including new business); ADS over those who died; mortality profit $= \text{EDS} - \text{ADS}$. `valuation.py`
17. **Experience counts**: add this year's $A$ and $E$ (count and amount, by channel) to the running totals. $E$ uses the insurer's basis $q$, not the truth. `experience.py`

### D. End of year: exits (spec step 4)

18. **Expiries**: policies whose term ends this year leave the book (no payout; reserve is 0 anyway). `products.py`
19. **Lapses** among surviving policyholders, rate by duration and channel. Reserve released, no surrender value. `lapses.py`
20. Lapsed and expired people return to the uninsured pool (they can buy again in later years). `lapses.py`

### E. End of year: valuation and results (spec step 5)

21. **Reserves** ${}_{t+1}V$ for every in-force policy on the valuation basis; total $V_{t+1}$. `valuation.py`
22. **SCR proxy**: $2.576\sqrt{\sum q(1-q)\,\text{DSAR}^2}$. `capital.py`
22a. **Tax** (year end only): 27% of taxable profit after the assessed-loss set-off (`growth.md` §4.8). `capital.py`
23. **Free assets and status**: free assets < 0 → supervision; assets < reserves → ruined. `capital.py`
24. **A/E and 95% interval** (Wilson–Hilferty), annual and cumulative, by channel. `experience.py`
25. **Credibility** $Z$ and suggested $m_{t+1}$. `experience.py`
25a. **Expense analysis**: allocate the ledger, unit costs, expense result; apply hires, office moves and broker agreements that arrive next quarter. `operations.py`
26. **Build reports**: one observable `Report` per insurer, one `DebugReport`, dot-grid arrays (insurer, alive, just died, just bought). `sim.py`
27. **Append to history**: this year's decisions + reports. `sim.py`

### F. Move the clock (spec step 6)

28. **Everyone alive ages by 1.** `population.py`
29. **New cohort of 18-year-olds** with fresh traits and frailty from the population stream. `population.py`
30. **Year += 1.** If year = 20 or everyone is ruined, `game_over = True` and the UI shows the annual report.

### G. Between steps (outside the engine)

31. The UI shows the reports; you change decisions in the product lab (or apply the suggested $m$).
32. Each bot reads **only its own reports** and produces its `Decisions`. `bots.py`
33. Press **Next year** → back to A.

---

## 5. Things the spec leaves open (decide when we reach them)

- **Valuation basis when $m$ changes.** In a net premium valuation, $P$ is recomputed on the *valuation* basis at the original entry age, not the premium actually charged. If you update $m$, do old policies get revalued on the new basis (reserves jump) or stay on their issue basis? Recommendation: revalue (that's what a real valuation actuary does, and the reserve jump is a nice teaching moment).
- **Where tables come from.** The engine can't read files. Proposal: Claude adds a tiny loader outside `engine/` that reads `data/tables/*.csv` into arrays, used by tests natively and by the browser worker, so both feed `GameConfig` identically.
- **Price changes and existing policies.** Locked at purchase (level premium). A new price only affects new business. Worth a sentence in the UI.
- **Interest on expenses paid at year end** (claim expense $f$): treat like claims, paid at year end, no interest.

---

## 6. Decisions (Devon, 11 Dec 2026)

### 6.1 Time step: quarterly, built so yearly still works

The engine takes a time step `dt` in `GameConfig`: 1 (yearly) or ¼ (quarterly, the default if it's ready). Write the maths once for a general step $h$ and both clocks fall out. What changes:

| Piece | Yearly | Quarterly ($h = \tfrac14$) |
|---|---|---|
| Death probability per step (a birthday inside the step is handled by `tables.hqu`, which splits there; per-life multipliers via $1-(1-q)^{M}$) | ${}_1q_x$ | ${}_hq_{x+u}$ from the annual table with a fractional-age assumption: UDD ${}_hq_{x+u} = \frac{h\,q_x}{1 - u\,q_x}$ or constant force ${}_hq_{x+u} = 1 - (1-q_x)^h$ **[assumption: pick one]**. The hidden truth already uses constant force |
| Premiums | annual in advance, $\ddot a_{x:\overline{n}\vert}$ | quarterly in advance, $\ddot a^{(4)}_{x:\overline{n}\vert}$ |
| Reserves | integer durations | every quarter; recursion $({}_tV + P/4)(1+i)^{1/4} = {}_{1/4}q\,S + {}_{1/4}p\;{}_{t+1/4}V$ |
| Lapses, shopping, interest | annual rates | $1-(1-w)^{h}$, $1-(1-s)^h$, $(1+i)^h$ |
| Ages, durations | years | exact ages are continuous (from `birth_time`); policy durations in quarters (`uint16`), since policies start on turn boundaries |
| Reports | yearly | short report each quarter; full year-end report (A/E, credibility, SCR) every Q4 |

Death claims are still paid at the end of the step (now end of the quarter). Bots reprice once a year. The test oracle stays *Formulae and Tables*: run with `dt = 1` and the annual values must come out exactly.

**Risk:** this adds roughly a week to weeks 1–3. If week 3 slips, the demo ships with `dt = 1`; nothing is thrown away.

### 6.2 Game length and policy terms

20 turns was the length of the *game*, not of a policy. Now: **horizon is a config value, default 20 years (80 quarters), slider up to 40.** "Next year" plays four quarters at once so long games aren't 160 clicks. Terms stay $\{10, 15, 20\}$ for the demo (cover must end by 65); 25 and 30-year terms are a one-line change if you want them. Whole life and endowments stay v2.

### 6.3 Start from scratch and grow (Devon, 12 Dec 2026; proposal, details in `growth.md`)

*Replaces the 11 Dec "custom start" with an optional inherited book.* You always start an insurer from scratch: set capital, a tiny team (1 actuary, 1 underwriter, 1 operations clerk) and head office in a small rented office, 1–2 basic products, direct sales only, no experience of your own. You grow by hiring (each role is a capacity), moving to bigger offices (desks cap headcount), spending on marketing (direct reach), signing brokers, and buying research (external statistics). Every outflow goes through one **expense ledger**, so the player measures unit costs and uses them as the expense assumptions $I, e, f$ in pricing; the engine pays actual costs, not the assumptions. Rivals are a mix (Devon, 12 Dec): a few incumbents built by the bot warm-up (so the niche finder and market premium work from quarter 1) plus start-up bots that open with you. Also in the demo: underwriting level per channel (full, simplified, none), actuaries in valuation / pricing / product teams, buying offices, a mortgage and a subordinated loan. Demo vs after-demo split and Devon's decisions: `growth.md` §8–§9.

*11 Dec version, kept for the record:* starting capital, fixed overhead per year, an optional inherited book from $k$ bot warm-up years, presets start-up / mid-size / big incumbent.

### 6.4 Interest rates and events: after the demo (v1.1)

Planned, not parked. Details in `ideas.md`. To keep the door open, `State` reserves these hooks from the start (unused in the demo): `short_rate`, `brand[insurer]`, `mortality_shock` (multiplier by age/sex/band), and `event_log`.

- **Short rate:** CIR rather than Vasicek, because CIR can't go negative. Mean-reversion speed $a$ shown as a half-life $\ln 2 / a$.
- **War / crisis:** a jump in the rate, then reversion pulls it back.
- **Heatwave:** temporary mortality multiplier, worst for the old and the poor.
- **Scandal:** an insurer's brand $B_j$ drops for a few quarters (the logit demand already has $B_j$).
- **Also v1.1:** an investment portfolio whose returns come from the CIR rate, and stress tests and scenarios on the capital screen.

### 6.5 Competitors: any number, same rules

Every rival has the same `Insurer` state and goes through the same `step` as you; a bot is just a function from its own reports to a `Decisions` object. So the number of competitors is a config value (you + 10 bots by default, decided 11 Dec 2026, strategies and product mixes chosen per bot). The demo ships naive and credibility bots; overreactor is stretch; fortress and volume chaser are v2.

**Reinforcement-learning bot (after the demo).** It observes its own A/E, market share and capital each quarter, picks a premium change and channel mix, and is rewarded on profit and survival. Train natively over seeded batch runs in `research/`, then ship the learned policy as a small table or weights file that runs in Pyodide. Research angle: does a learned pricer beat the credibility rule under anti-selection? It's Devon's code (bots and research).

### 6.6 Show the maths: the Actuarial Workbench (demo)

Death Strain is a simulator, an actuarial engine and an analytics dashboard at once. The maths is the selling point, so it's on show, not hidden. Only the *true* mortality stays hidden, because inferring it is the actuarial problem.

- **Actuarial Workbench:** the product lab becomes a workbench showing PV of benefits, PV of premiums and expenses, the gross premium derivation, a profit test (cash flows per policy year, profit signature, NPV at a risk discount rate), and a sensitivity panel (nudge mortality, interest or expenses; see premium, profit margin and market rank move).
- **Analyst mode:** a toggle that puts formulas and working inline next to every number, instead of in pop-ups.
- **Methodology page:** assumptions, sources and tests, like a mini actuarial report.
- **Calculation sheet:** download any quarter's working for a sample policy, so a sceptical actuary can check a reserve by hand.

**Principle: one engine only.** There is no separate "simplified" model for gameplay. Every number in a maths view, the Workbench, or a calculation sheet comes from the same engine functions the game runs. If the game and its explanation could ever disagree, an actuary would spot it, and that's the worst outcome. Engine parts (EPV breakdown, `profit_test.py`, `explain_policy`) are Devon's; the screens are Claude's.
