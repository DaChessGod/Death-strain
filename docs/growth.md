# Death Strain: start from scratch and grow

*Drafted by Claude on 12 Dec 2026 from Devon's idea in the project chat. **Status: proposal, waiting for Devon's answers to §9.** Nothing here is built yet; numbers marked **[assumption]** are starting values to calibrate in play-testing.*

## 1. The idea in one paragraph

You always start an insurer **from scratch**: a set amount of capital, a tiny team in a small rented office, one or two basic products, direct sales only, and no claims experience of your own. The game is about **building and keeping** an insurer, not tidying up someone else's book. Every way to grow costs money, needs people or desks, and takes time. Because all of those costs flow through one **expense ledger**, you end up with real expense statistics, and you use them to set the expense assumptions $I, e, f$ in your prices. That is the A213 hook: **expenses stop being typed-in constants and become something you measure, allocate and get wrong.**

This replaces the "inherited book" start from 11 Dec (`game-loop.md` §6.3) for the player. The bot warm-up code is still needed, because the rivals are established incumbents (§2).

## 2. The starting position (default "start-up")

| Item | Default | Notes |
|---|---|---|
| Starting capital | R30m **[assumption]** | Calibrate so a sensible player survives the first 5 years and a careless one doesn't (spec §9 already says "calibrate") |
| Team | 1 actuary, 1 underwriter, 1 operations clerk | Plus head office (below). You can never fire the last actuary: a licensed life insurer needs a head of the actuarial function |
| Head office | R1.5m a year, fixed **[assumption]** | CEO, compliance, audit, IT licences, regulator levies. Not hireable in the demo; it is the "you can't escape it" overhead |
| Office | Rented, 6 desks (head office uses 2) | So you're full after 1 or 2 hires |
| Products | 1 or 2 basic products (spec §4.1.1) | Unchanged |
| Channels | Direct only | Brokers are an unlock (§4.4) |
| Own experience | None | Credibility $Z = 0$: you price on a published table until your own data says otherwise |

**Game scale.** The simulated market is about 500,000 adults, roughly a twentieth of Gauteng, so an insurer writes hundreds of policies a quarter, not thousands. Salaries and capacities per person are realistic, so unit costs come out realistic. Head office and starting capital are scaled down to the game's market size, and the UI says so ("game-scale amounts").

**Rivals are incumbents.** The ten bots start with books made by the existing warm-up (they run for $k$ years before you arrive), with teams and offices sized to those books. That keeps the niche finder working, gives a market price from quarter 1, and creates the real tension of a start-up: incumbents have lower unit costs (economies of scale), so you can't beat them on price everywhere and must find a niche.

## 3. The levers (what you decide each quarter)

| Lever | What it does | Cost |
|---|---|---|
| **Hire / let go** per role | Changes capacity (§4.1) from next quarter | Salary each quarter; recruitment fee on hire; severance on letting go |
| **Marketing budget** (R per quarter) | Scales the direct channel's reach (§4.3) | The budget, spent whether or not anything sells |
| **Broker agreements** | Switches on the broker channel (§4.4) | One-off signing fee, then commission per policy |
| **Office** | Desk cap on headcount; move up a size (§4.2) | Moving cost, then rent per desk |
| **Research** | Buys external statistics (§5) | Fee per report |
| **Actuarial projects** | Reprice, launch a product, change basis (§4.1) | Uses actuary time, not money |

Marketing (a fixed budget) and broker commission (a cost per policy sold) are deliberately the two ways to pay for sales. It answers "budget or per-policy cost?" with *both*, one per channel, and the difference between a fixed and a variable acquisition cost is itself A213 content.

## 4. Mechanics and numbers

### 4.1 Staff roles

| Role | Salary (cost to company, per year) | Capacity | When short |
|---|---|---|---|
| **Underwriter** | R550k | Assesses 300 applications a quarter | Applications above capacity are declined and shown as **lost sales** in the report. Each assessed application also costs R600 of medical evidence (a variable initial cost) |
| **Operations** (admin + claims) | R320k | Looks after 1,500 in-force policies | Policies above capacity are outsourced at R100 per policy per quarter (about twice the in-house cost) |
| **Actuary** | R1.4m | 1 **actuarial project** per quarter | Projects wait in a queue |

All amounts **[assumption]**. With quarterly turns each salary is paid as one quarter of the annual figure ($\times\, dt$ in general, so `dt = 1` still works).

**Hiring** takes one quarter (the person arrives at the start of the next quarter) and costs a recruitment fee of 15% of annual salary. **Letting go** is immediate and costs one month's salary (simplified; SA law's minimum is a week per year of service, which we can model later). Hires need a free desk.

**Actuarial projects** tie actuaries to the products page. Each costs one actuary-quarter:
- reprice a product (change basis, $m$, loadings or manual rates),
- adopt a new basis (switch table or use an uploaded graduated table),
- launch a new product (2 projects, on top of the launch cost and countdown in spec §4.1.1).

So with one actuary you can make one pricing change a quarter. **Views are never locked:** the Workbench, profit test, sensitivity panel, analyst mode and your own A/E are always visible, so the maths is always on show (and a lecturer playing for ten minutes sees all of it). Actuaries limit what you can *change*, not what you can *see*.

### 4.2 Offices

Headcount (including head office's 2 desks) can't exceed desks. Moving up a size takes one quarter and costs a one-off fit-out and moving fee; bigger offices are cheaper per desk.

| Size | Desks | Moving cost | Rent per desk per month |
|---|---|---|---|
| Small (start) | 6 | — | R3,000 |
| Medium | 15 | R0.6m | R2,800 |
| Large | 40 | R1.5m | R2,500 |
| Head office building | 100 | R4m | R2,200 |

All **[assumption]**. In the demo offices are rented only. After the demo you can **buy** a building instead (a big one-off cost that becomes an asset with a haircut in free assets), which is the natural reason to **borrow** (§7).

### 4.3 Marketing and the direct channel

Spec §5.1 gives direct reach $r_{\text{direct}}(b, x)$. Marketing scales it with diminishing returns:

$$
r^{*}_{\text{direct}}(b, x) = r_{\text{direct}}(b, x)\,\bigl(1 - e^{-M/M_0}\bigr)
$$

where $M$ is the quarterly marketing budget and $M_0 = $ R250k **[assumption]**. So R250k buys 63% of the full reach, R500k 86%, R1m 98%. Spending nothing means no direct sales. Bots set $M$ too, so marketing is competitive.

The report shows **marketing cost per direct policy sold** $= M / \text{new direct policies}$, which is the player's measured acquisition cost.

### 4.4 Brokers

Broker agreements cost a R0.5m signing fee **[assumption]** and switch the broker channel on one quarter later. After that you pay commission $c_0 G$ and $c_r G$ (spec §4.3) per policy, so broker sales cost nothing until they happen. Brokers reach richer, healthier people (spec §5.1 and the channel selection factor), but each policy costs more up front: new business strain.

### 4.5 Regulator gate

Launching a product needs a cover ratio $(\text{assets} - V)/\text{SCR} \ge 1.5$ **[assumption]**, on top of the existing tier rules. Supervision and ruin stay as in spec §9.

## 5. Research: paying for statistics

**Your own data is always free:** your reports, A/E, credibility and the policy export. Research buys **external** statistics, the kind a real insurer gets from ASISA, consultants or reinsurers. Demo version: buy a report from a menu; each purchase gives the latest edition, refreshed yearly.

| Report | Fee | What you get | Why it matters |
|---|---|---|---|
| **Industry statistics** | R150k a year | Insured share and average price by age band × income band × product | The detailed niche-finder heatmap. Rival rate cards stay free (they're public) |
| **Industry mortality study** | R300k | Pooled A/E of the whole market against SA85-90, by age band and channel, with intervals | A credible starting point before your own data: use it as the complement in $m = Z\cdot\text{own} + (1-Z)\cdot\text{industry}$ (spec §8.3) |
| **Industry lapse study** | R150k | Lapse rates by channel and duration across the market | For lapse-supported pricing (spec §4.3.2) |
| **Industry expense survey** | R100k | Average unit costs ($I$, $e$, $f$) of the incumbents, by size | Shows economies of scale and gives you a sensible first-quarter expense basis |

All fees **[assumption]**. Everything in these reports is built from observable facts (deaths, exposures, lapses, costs) aggregated over insurers; no hidden trait is ever revealed.

After the demo, research can also be **funded through wages**: hire a research analyst (R600k a year) who produces one report a quarter for free, and add more reports (population health survey, rival intelligence, the national statistics for the Forecasting lab).

## 6. The expense ledger and expense analysis (the A213 payoff)

### 6.1 What the engine pays

**Important engine change.** At the moment `game-loop.md` §4 step 12 pays expenses of exactly $I$ per new policy and $e$ per renewal, the same numbers used in pricing, so there's no expense risk. Under this design `capital.py` pays the **actual** costs from the ledger, and $I, e, f$ in `Decisions` become **pricing assumptions only**. Getting them wrong now costs money, just as getting $m$ wrong does.

Each quarter's ledger lines: salaries by role, medical evidence, outsourcing, rent, head office, marketing, commission (initial and renewal), research, and one-offs (recruitment, severance, office moves, product launches, broker signing).

### 6.2 Expense analysis (shown every quarter, trailing 4 quarters)

Each line is split into the classic types with fixed, visible **allocation keys** (demo; player-editable after the demo):

| Ledger line | Initial | Renewal | Claim | Overhead | One-off |
|---|---|---|---|---|---|
| Underwriter salaries, medical evidence, marketing | 100% | | | | |
| Operations salaries, outsourcing | | 95% | 5% | | |
| Actuarial salaries, head office, research | | | | 100% | |
| Rent | follows each role's desks | | | | |
| Recruitment, severance, moves, launches, broker signing | | | | | 100% |
| Commission | shown separately as $c_0$, $c_r$ (already a % of premium) | | | | |

Then the **unit costs**:

$$
\hat I = \frac{\text{initial costs}}{\text{new policies}}, \qquad
\hat e = \frac{\text{renewal costs}}{\text{average policies in force}} \text{ per year}, \qquad
\hat f = \frac{\text{claim costs}}{\text{claims}}
$$

and **overhead per policy** $= \text{overhead} / \text{average in force}$. Overhead is the interesting one: you choose a **planned volume** to spread it over. Spread it over today's small book and you're too expensive to sell anything; spread it over the volume you hope to reach and you under-charge if growth doesn't come. That trade-off, and economies of scale, are what real pricing actuaries argue about.

### 6.3 Using it in pricing

- **Workbench: "Use my expense analysis"** fills $I, e, f$ from the trailing year (with overhead loaded onto $e$ over your planned volume), showing your assumptions next to the actuals.
- **Expense result** in the report, like the mortality profit:
  $$
  \text{expense result} = (I - \hat I)\,N_{\text{new}} + (e - \hat e)\,\bar N_{\text{IF}}\,dt + (f - \hat f)\,N_{\text{claims}} - \text{unallocated overhead and one-offs}
  $$
  so the player sees "Expense overrun: R0.8m, mostly initial costs (R2,400 actual vs R1,500 assumed per policy)".
- The **profit test** uses the assumed $I, e, f$; the sensitivity panel already lets you nudge expenses, so you can see how much an overrun hurts the NPV.

## 7. After the demo

- **Buy vs rent offices**, property on the balance sheet with a haircut, and a **bank loan / mortgage** to pay for it (ties into the v1.1 subordinated debt and shareholders).
- **Underwriting depth:** full medical vs simplified underwriting (cost per case against a heavier selection factor), and "fast-track" overflow instead of declining it. Links to the open $M_{\text{sel}}$ question.
- **Salary level** slider (80–130% of market): hiring speed, staff turnover, and underwriting quality.
- **Claims delays** when operations is short: brand $B_j$ falls and lapses rise.
- **Sales force / tied agents** as a third channel (salaries plus commission).
- **Research analyst** role and more reports (§5).
- **Reinsurance:** quota share with reinsurance commission to relieve new business strain and cut the SCR, at the cost of profit.
- **Valuation season:** the year-end statutory valuation takes one actuary's Q4 project.
- **Inflation** (v1.1) escalates salaries, rent and head office.
- **Player-set allocation keys** (activity-based costing) in the expense analysis.
- **New provinces** (needs the other provinces' populations; v2).

## 8. Demo version vs after the demo

The demo (25 Jan) already has a lot in it, so the light version keeps to one new engine module and one new screen.

| In the demo (light) | After the demo |
|---|---|
| From-scratch start; inherited book dropped for the player | Other start scenarios (e.g. "take over a failing insurer") |
| 3 roles as headcounts with one capacity each (underwriter, operations, actuary) | Salary level, turnover, ramp-up, sales force, research analyst |
| Rented offices, 4 sizes, desk cap | Buy a building, loans |
| Marketing budget on the direct channel; broker signing fee | Brand building, more channels |
| Actuarial projects: 1 per actuary per quarter | Valuation season |
| Research: 4 one-off reports | Research via wages, more reports |
| Expense ledger, fixed allocation keys, unit costs, "use my expense analysis", expense result | Player-set keys, inflation |
| Product launch gate on cover ratio | Licence approval delays, reinsurance |
| Bots: simple staffing rule (hire to cover forecast volume + 10%, move office when full) | Smarter bot operations |

**Engine work (Devon's):** a new `operations.py` (staff, offices, capacity, ledger, expense analysis, research), plus changes in `state.py` (`Insurer` and `Decisions` fields), `market.py` (marketing on reach, underwriting cap), `capital.py` (pay the ledger, not $I, e$), `bots.py` (staffing rule) and `sim.py` (step order). **Front end (Claude's):** an Operations screen (team, office, budgets, research) and the expense analysis panel in the report and Workbench. A fake-data version is in the mockup.

## 9. Open questions for Devon

1. **Rivals:** incumbents with existing books (recommended) or everyone starts from scratch at once?
2. **Underwriting overflow:** decline it as lost sales in the demo (recommended), or accept it unassessed with heavier anti-selection?
3. **Actuaries:** limit *changes* through projects per quarter, with every view always visible (recommended), or lock tools and screens behind actuary count?
4. **Borrowing:** after the demo with buying a building (recommended), or a simple loan already in the demo?
5. **Allocation keys:** fixed and visible in the demo (recommended), or player-set from the start?
6. **Numbers:** happy for the amounts in §2–§5 to stand as placeholders until play-testing?
