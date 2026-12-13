# Death Strain: products and profit-test pricing

*Drafted by Claude on 13 Dec 2026 from Devon's 13 Dec idea (profit test as the main pricing tool). **Status: design only, no code yet. Devon answered the design questions on 13 Dec (§8); this version includes his answers.** This file replaces `spec.md` §4.1 and the "two pricing modes" part of §4.3.1 where they differ; the EPV, ratio-borrowing, gross-premium, percentile and lapse maths in `spec.md` §4.2–4.3.2 still stand. Numbers marked **[assumption]** are starting values to calibrate in play-testing.*

## 1. The idea in one paragraph

Real insurers don't price by solving one equation of value: they build a **profit-test model** for each product, project the cash flows of a model policy year by year, and pick the premium that earns enough on the capital it ties up. Death Strain works the same way. The equivalence-principle premium stays, but only as a **suggestion** that fills in a starting price. The decision tool is the **profit-test grid**: policy years down the side, cash flows across, every assumption editable and every formula visible. Seeing the profit test properly has to be **earned**: each product has a model level (0, 1, 2), and each level is bought with **actuarial projects** (`growth.md` §3). Without a model the player can still change every assumption, but sees only basic statistics. So a start-up with one actuary has to choose between building models and repricing, and a bigger actuarial team pays off. For the demo the grid is fixed in layout (assumptions change, structure doesn't), and the player can **download it as an .xlsx with live formulas** and check every number in Excel. An in-app spreadsheet comes later.

## 2. A product is data

A product is a small record of *what is paid when*. It never contains the basis or the price.

| Field | Meaning | Example values |
|---|---|---|
| `code`, `name`, `tier` | identity and unlock tier (`basic` / `intermediate` / `advanced`) | `"level_term"`, `"basic"` |
| `terms` | allowed terms $n$, or `"to_age"` with an end age $\omega$ | `(10, 15, 20)`; whole life `("to_age", 100)` |
| `entry_ages` | youngest entry age, oldest entry age, oldest age at expiry | `(18, 55, 65)` |
| `death_benefit` | rule for $b_t$, the death benefit in policy year $t$ as a multiple of the sum insured $S$ | `"level"` ($b_t = 1$), `"loan_balance"` |
| `survival_benefit` | rule for $s_t$, paid to lives alive at time $t$, as a multiple of $S$ | none; maturity ($s_n = 1$); annuity ($s_t = 1$ every year) |
| `premium_term` | years premiums are paid: `"full"` ($m = n$), a number $m < n$ (limited), or `1` (single) | `"full"` |
| `surrender` | does a lapse pay a surrender value $\max(0, (1-\pi)\,{}_tV)$ | `False` for term, `True` for endowment |
| `sum_insured` | how the buyer's $S$ is drawn (`spec.md` §4.1: multiple × income-band midpoint) and its min/max | funeral: R10k–R100k |

**From record to arrays.** One function, `schedules(product, n)`, turns the record into three plain arrays for one policy:

- $b_t$, $t = 1, \dots, n$: paid at the **end** of year $t$ if death occurs in year $t$ (`spec.md` §4.1 timing);
- $s_t$, $t = 1, \dots, n$: paid at time $t$ to lives in force then;
- $\pi_t \in \{0, 1\}$, $t = 0, \dots, n-1$: is a premium due at time $t$.

Everything downstream (EPVs, reserves, cash flows, the profit test, the calculation sheet, the .xlsx) reads only these arrays plus the basis. Adding a product type means adding a rule, not new maths.

**Decreasing term.** $b_t$ is the outstanding balance at the start of year $t$ of a repayment loan of $S$ over $n$ years at loan rate $j$, as a share of $S$:
$$
b_t = \frac{1 - v_j^{\,n-t+1}}{1 - v_j^{\,n}}, \qquad v_j = \frac{1}{1+j}
$$
with $j$ = the game prime rate (10.75%, `growth.md` §5) **[assumption]**, fixed per product. The rate is per R1,000 of *initial* sum insured.

### 2.1 The eight types in these terms

| Tier | Product | $b_t$ | $s_t$ | Premiums | Surrender | Target |
|---|---|---|---|---|---|---|
| Basic | Level term | 1 | 0 | full | no | **demo** |
| Basic | Decreasing term | loan balance | 0 | full | no | **demo** |
| Basic | Funeral (member only) | 1, to age 100 | 0 | to age 100 **[assumption]** | no | demo stretch |
| Intermediate | Endowment assurance | 1 | $s_n = 1$ | full | yes | **demo** |
| Intermediate | Whole life | 1, to age 100 | 0 | to age 65 or 100 **[assumption]** | yes | demo stretch |
| Advanced | Life annuity | 0 | 1 every year | single | no | v1.1 |
| Advanced | Unit-linked | needs a fund account | | | | v1.1 (extra machinery) |
| Advanced | Critical illness | needs a second decrement | | | | v2 (extra machinery) |

The annuity fits the arrays already (it's a survival benefit every year); what it really needs is old-age mortality with improvement. Unit-linked and CI don't fit and stay out of the generic layer.

## 3. The generic maths

Basis = mortality $q_{x+t}$ (table × $m$, by sex, select where available), interest $i$, optional assumed lapses $w_t$ (`spec.md` §4.3.2), expenses $I, e, f$, commission $c_0, c_r$. Write $p = 1 - q$ and ${}_tp_x$ for the in-force probability (with lapses on, ${}_t(ap)_x$ replaces it everywhere).

**EPVs** (one function for every product):
$$
\text{EPV benefits} = S\sum_{t=1}^{n} v^{t}\,{}_{t-1}p_x\, q_{x+t-1}\, b_t \;+\; S\sum_{t=1}^{n} v^{t}\,{}_tp_x\, s_t,
\qquad
\text{EPV premiums} = G \sum_{t=0}^{n-1} v^{t}\,{}_tp_x\, \pi_t
$$
Level term gives $S A^1_{x:\overline{n}|}$ and $G\ddot a_{x:\overline{n}|}$; endowment adds $S\,{}_nE_x$.

**Net premium reserve** (one backward recursion on the player's **reserving basis**, without lapses, `valuation.py`). The reserving basis (table, $m$, $i$) is separate from the pricing basis; it starts equal to it, and changing it is a Valuation project (`growth.md` §3):
$$
({}_{t}V + P\,\pi_t)(1+i) = q_{x+t}\, S\, b_{t+1} + p_{x+t}\,(S\, s_{t+1} + {}_{t+1}V), \qquad {}_nV = 0 \text{ after any maturity payment}
$$
with $P$ the net premium on the reserving basis. Negative reserves are set to 0 **[assumption: prudent]**.

## 4. The profit test

### 4.1 One model point, one grid

A **model point** is (product, sex, entry age $x$, term $n$, sum insured $S$, premium $G$). For each policy year $t = 1, \dots, n$, per policy in force at the start of the year:

| Column | Formula |
|---|---|
| Premium | $G\,\pi_{t-1}$ |
| Commission | $c_0 G$ in year 1, $c_r G\,\pi_{t-1}$ after |
| Expenses | $I$ in year 1, $e$ after (no inflation in the demo) |
| Interest | $i_A \times ({}_{t-1}V + \text{premium} - \text{commission} - \text{expenses})$, at the earned rate $i_A$ (§5.2); a toggle shows it at $i$ instead, i.e. without the investment spread |
| Death claims | $q_{x+t-1}\,(S\, b_t + f)$ |
| Survival / maturity | $p_{x+t-1}\, S\, s_t$ |
| Surrenders | $p_{x+t-1}\, w_t\, \text{SV}_t$ (0 if no surrender value) |
| Reserve carried forward | $p_{x+t-1}\,(1 - w_t)\, {}_tV$ |
| **Profit** $\text{PR}_t$ | ${}_{t-1}V$ + premium − commission − expenses + interest − claims − survival − surrenders − reserve carried forward |
| **Profit signature** $\Pi_t$ | ${}_{t-1}(ap)_x\, \text{PR}_t$ |

Below the grid: **NPV** $= \sum_t \Pi_t\, (1+r)^{-t}$ at the risk discount rate $r$; **profit margin** = NPV ÷ EPV of premiums at $r$; **IRR** (bisection; "none" if the signature never changes sign); **discounted payback year**. After tax is a week-4 add-on (`growth.md` §7).

The profit test uses the player's **own** assumptions (their basis, their assumed lapses, their assumed $I, e, f$), never the hidden truth. The reserves in the grid come from the same `valuation.py` recursion the game uses (one engine, `game-loop.md` §8).

**Profit criterion: the player's choice** (Devon, 13 Dec). One of: target profit margin, target NPV, target IRR, or discounted payback within $k$ years. The player also sets $r$. Defaults: target margin 5% at $r$ = 12% **[assumption]** (the hurdle rate, checklist "cost of capital").

### 4.2 Solving for the premium

Profit is linear in $G$ (premium and commission are; net premium reserves don't depend on $G$), so $\text{NPV}(G) = a + bG$ and EPV premiums at $r$ $= cG$. The premium that hits a target margin $\mu$ is exact, no iteration:
$$
G^* = \frac{-a}{b - \mu c}
$$
and a target NPV $T$ gives $G^* = (T - a)/b$. Show this derivation in the "Show me the maths" panel. A target IRR or payback period needs bisection instead (IRR and payback are monotone in $G$ for these products; the test checks it). With zeroisation on (Level 2), profit is no longer linear in $G$, so bisection is used there too.

### 4.3 Across all ages (Level 2)

The grid shows one model point. Beside it, a **strip** shows the profit margin for every entry age and both sexes at the current price list, so cross-subsidies (cheap for young males, dear for old females, …) are visible at a glance.

### 4.4 Where the equivalence premium fits

The price list (rate per R1,000 by sex × entry age × term) is always **what the player sets**. "Formula mode" and "manual mode" (`spec.md` §4.3.1) merge into one price list with **suggestion buttons** that fill it, which the player can then edit row by row:

1. **Equivalence premium** (`spec.md` §4.3, $E[L_0] = 0$ on the pricing basis, with margin $\lambda$). Always available: it's the quick price before any model exists.
2. **Portfolio percentile premium** (`spec.md` §4.3.1, A213). Needs a Level 2 model (§5).
3. **Profit-test premium**: $G^*$ for the player's profit criterion (§4.2). Needs a Level 1 model (§5).
4. **Market premium** (week 4).

**The link between them (a test):** with the profit-test basis equal to the pricing basis, earned rate $i_A = r = i$, no lapses and $\lambda = 0$, the NPV at the equivalence premium is exactly 0, whatever the reserves (reserves only move profit between years; at $r = i$ that has no value). Any gap is a bug.

## 5. Model levels: earning the profit test (Devon, 13 Dec)

Each product has a **model level**. Assumptions are always editable at every level; what the level buys is how much **useful information** the player gets back.

| Level | Cost | What the player sees and can do |
|---|---|---|
| **0 · No model** | free | The premium breakdown bar (claims, commission, expenses, margin), the equivalence premium suggestion, expected claims ÷ premiums, expected profit per policy as one **undiscounted** total. Nothing by policy year, no discounting at $r$ |
| **1 · Profit-test model** | 1 Pricing project | The full §4.1 grid by policy year, profit signature, NPV, margin, IRR, payback; the profit criterion and **solve for premium** (§4.2); the **.xlsx download** (§6) |
| **2 · Advanced model** | 2 more Pricing projects **[assumption]** | **Stress tests** (mortality, lapses, expenses, interest: see NPV and premium move); the **margin strip** across all ages (§4.3); **zeroisation** of negative future profits (demo stretch, a second recursion); the **portfolio percentile premium** and the process-vs-parameter chart (`spec.md` §4.3.1); **capital strain** (reserves + SCR set up per policy) and return on capital |

- Launching a new product (2 Product-development projects, `growth.md` §3) delivers it at Level 0; the levels above are bought separately. **[assumption]**
- A model, once built, stays. Repricing is still a separate Pricing project.
- **Why a bigger actuarial team pays off:** more actuaries climb the levels faster and on several products at once, and still have projects free for repricing, basis changes and the Q4 valuation. A one-actuary start-up must choose.
- **Zeroisation (Level 2):** working backwards from the last year, any negative profit $\text{PR}_t$ is removed by holding an extra reserve at $t-1$ funded from the year before; the NPV at $r > i$ falls, because capital is tied up earlier. Toggle on/off to see the cost. Gross premium reserves stay v3 (`spec.md` §7.3).
- This **replaces** "views are never locked" in `growth.md` §3 for the profit test. Other views (A/E, reports, analyst mode) are unaffected.
- **Super-insurer sandbox start** (Devon, 13 Dec; demo stretch, recommended for the lecturer): start as a large established insurer with every product launched and every model at Level 2, to see all the functionality in ten minutes.

### 5.1 Other costs per product

- **Marketing split:** the marketing budget $M$ (`growth.md`) is divided across products by the player; each product's reach uses its own share.
- **Consumer research:** a one-off purchase per product (research shop, `growth.md`) that shows **estimated** demand and price sensitivity by segment (age band × income band), with noise, from observable behaviour only. It feeds straight into pricing: how many sales the price list is likely to buy. **[assumption: cost and noise level]**

### 5.2 Why advanced products pay more (Devon, 13 Dec)

Endowments and whole life bring in bigger premiums but tie up much more capital (reserves + SCR), cost more up front, carry surrender risk and pay 30% trustee tax on investment return (`growth.md` §7). Left alone, their return on capital could be *lower* than level term's. Two realistic levers make the extra effort pay:

1. **Less competition.** Only a few rivals launch intermediate or advanced products (bot product mixes are per bot, `game-loop.md` §10; default: at most 3 of the 10 bots sell an endowment, none sells whole life at the start) **[assumption]**. Fewer competing rate cards let the player charge a higher margin; the niche finder shows it.
2. **Investment spread.** Assets earn a yield $i_A$ above the prudent reserving and pricing rate $i$ (default $i$ = 4%, `spec.md` §4.2). Demo: $i_A$ fixed at 8.5% on all assets **[assumption: about a long SA government bond yield; to verify]**; v1.1 lets it move with rates and the asset mix. The spread $(i_A - i)\,{}_tV$ is earned every year on each policy's reserve, so reserve-heavy products earn most. In the profit test this is just "interest at $i_A$" in the Interest column, with reserves still on $i$; the grid shows the investment profit separately.

The player can still price on a higher $i$ to undercut: that's a real choice, giving away the spread for volume. The reserving rate is capped at $i_A - 1.5\%$ **[assumption]** so the reserves keep a margin.

**Balance check (play-testing):** at default settings, an endowment priced at the market premium should earn a higher NPV per policy *and* a return on capital at least as high as level term's; tune $i_A$ and the bots' product mix until it does.

## 6. The .xlsx download (live formulas)

Written by the engine with `openpyxl` (pure Python, so it works in Pyodide too) for one model point, from **observable data only**.

| Sheet | Contents |
|---|---|
| Read me | Model point, units, timing (premiums and expenses at the start of the year, claims at the end, lapses at the end), basis name, game date |
| Assumptions | Every input in one yellow cell with a name: $i$, $r$, $m$, $I, e, f, c_0, c_r$, $S$, $G$, $j$; a column of $q_x$ by age (table × $m$); a column of $w_t$ by duration |
| Reserves | Net premium and the backward recursion, as formulas |
| Profit test | The §4.1 grid, every cell a formula pointing at Assumptions and Reserves; NPV, margin, IRR below |
| Check | The engine's own values pasted as numbers next to the formula results, and the difference (0 until the player edits something) |

Formulas use only functions that work the same in Excel, LibreOffice and Google Sheets (`SUMPRODUCT`, `INDEX`, `IRR`); NPV is an explicit discount column, not `NPV()`, whose timing trips people up.

**Test:** recalculate the file with LibreOffice headless in CI and check every formula cell equals the engine to 1e-9.

## 7. What changes in the code plan

- `products.py`: the `Product` record and `schedules()`; the eight records (demo: level term, decreasing term, endowment); price list per product; `Decisions` validation; suggestion functions (equivalence, percentile).
- Generic EPV in `products.py`, built on `tables.py` survival arrays; reserve recursion in `valuation.py` taking the arrays.
- `profit_test.py`: grid for a model point, NPV / margin / IRR / payback, $G^*$ for each criterion, Level 2 extras (stresses, margin strip, zeroisation, capital strain); `export_xlsx.py`: the workbook.
- `Insurer` keeps a model level per product and a reserving basis; `Decisions` carries the profit criterion, $r$, the marketing split and research purchases.
- Pricing age: **age last birthday** (Devon dropped mixed age definitions on 13 Dec), so the old "age nearest birthday" checklist line is replaced.

## 8. Devon's answers (13 Dec 2026)

1. **Visibility is earned:** model levels 0/1/2 (§5); assumptions stay editable without a model. Super-insurer sandbox start "eventually"; demo stretch.
2. **One price list with suggestion buttons** (§4.4); a bigger actuarial team must still pay off (§5).
3. **Profit criterion is the player's choice** (§4.1).
4. **Separate reserving basis**; zeroisation at Level 2 (§3, §5).
5. Decreasing term = loan balance at the start of the year of death, loan rate = game prime (§2).
6. Building a model costs Pricing projects; marketing split and consumer research per product (§5.1).
8. **Advanced products should make more money:** less competition plus an investment spread (§5.2).
7. The .xlsx layout and LibreOffice check (§6).
