# Death Strain: start from scratch and grow

*Drafted by Claude on 12 Dec 2026 from Devon's idea in the project chat. **Status: Devon answered the open questions on 12 Dec (§9); this version includes his answers.** Nothing here is built yet; numbers marked **[assumption]** are starting values to calibrate in play-testing.*

## 1. The idea in one paragraph

You always start an insurer **from scratch**: a set amount of capital, a tiny team in a small rented office, one or two basic products, direct sales only, and no claims experience of your own. The game is about **building and keeping** an insurer, not tidying up someone else's book. Every way to grow costs money, needs people or desks, and takes time. Because all of those costs flow through one **expense ledger**, you end up with real expense statistics, and you use them to set the expense assumptions $I, e, f$ in your prices. That is the A213 hook: **expenses stop being typed-in constants and become something you measure, allocate and get wrong.**

This replaces the "inherited book" start from 11 Dec (`game-loop.md` §6.3) for the player. The bot warm-up code is still needed, because the rivals are established incumbents (§2).

## 2. The starting position (default "start-up")

| Item | Default | Notes |
|---|---|---|
| Starting capital | R30m **[assumption]** | Calibrate so a sensible player survives the first 5 years and a careless one doesn't (spec §9 already says "calibrate") |
| Team | 1 actuary (valuation, the head of the actuarial function), 1 underwriter, 1 operations clerk | Plus head office (below). You can never let the last valuation actuary go: a licensed life insurer needs a head of the actuarial function |
| Head office | R1.5m a year, fixed **[assumption]** | CEO, compliance, audit, IT licences, regulator levies. Not hireable in the demo; it is the "you can't escape it" overhead |
| Office | Rented, 6 desks (head office uses 2) | So you're full after 1 or 2 hires |
| Products | 1 or 2 basic products (spec §4.1.1) | Unchanged |
| Channels | Direct only | Brokers are an unlock (§4.4) |
| Own experience | None | Credibility $Z = 0$: you price on a published table until your own data says otherwise |

**Game scale.** The simulated market is about 500,000 adults, roughly a twentieth of Gauteng, so an insurer writes hundreds of policies a quarter, not thousands. Salaries and capacities per person are realistic, so unit costs come out realistic. Head office and starting capital are scaled down to the game's market size, and the UI says so ("game-scale amounts").

**Rivals are a mix (Devon, 12 Dec).** A few **incumbents** start with books made by the existing warm-up (they run for $k$ years before you arrive), with teams and offices sized to those books. The rest are **start-up bots** that open on the same day as you, with the same starting position. Default: 4 incumbents + 8 start-ups = 12 rivals **[assumption]**, both counts configurable (up to about 20 in total, subject to the benchmark).

- Incumbents keep the niche finder and the market premium working from quarter 1, and bring the real tension of a start-up: lower unit costs (economies of scale), so you can't beat them on price everywhere.
- Start-ups make it a race. Small insurers each take a small share, so the market can hold more rivals, and some of them will go bust in the first few years (a shake-out the player can watch, and whose customers' behaviour shows in the industry statistics).
- **Check:** more insurers sharing $N$ lives means a smaller book each. The existing week-4 check ("is the player's book big enough for A/E to mean anything?") now matters more; raise $N$ or take-up if it fails.

## 3. The levers (what you decide each quarter)

| Lever | What it does | Cost |
|---|---|---|
| **Hire / let go** per role | Changes capacity (§4.1) from next quarter | Salary each quarter; recruitment fee on hire; severance on letting go |
| **Underwriting level** per channel | Full medical, simplified or none (§4.6) | Underwriter time and medical fees against anti-selection |
| **Marketing budget** (R per quarter) | Scales the direct channel's reach (§4.3) | The budget, spent whether or not anything sells |
| **Broker agreements** | Switches on the broker channel (§4.4) | One-off signing fee, then commission per policy |
| **Office** | Desk cap on headcount; rent or buy, move up a size (§4.2) | Moving cost, then rent per desk, or a purchase price |
| **Borrowing** | Mortgage on a building; subordinated loan that partly counts as capital (§4.7) | Interest |
| **Research** | Buys external statistics (§5) | Fee per report |
| **Actuarial projects** | Reprice, launch a product, change basis (§4.1) | Uses actuary time, not money |

Marketing (a fixed budget) and broker commission (a cost per policy sold) are deliberately the two ways to pay for sales. It answers "budget or per-policy cost?" with *both*, one per channel, and the difference between a fixed and a variable acquisition cost is itself A213 content.

## 4. Mechanics and numbers

### 4.1 Staff roles

| Role | Salary (cost to company, per year) | Capacity | When short |
|---|---|---|---|
| **Underwriter** | R550k | Assesses 300 fully underwritten applications a quarter (1,200 simplified; §4.6) | Applications above capacity are turned away and shown as **lost sales** in the report. Each assessed application also costs medical evidence (R600 full, R100 simplified), a variable initial cost |
| **Operations** (admin + claims) | R320k | Looks after 1,500 in-force policies | Policies above capacity are outsourced at R100 per policy per quarter (about twice the in-house cost) |
| **Actuary** (three teams, below) | R1.4m | 1 **actuarial project** per quarter | Projects wait in a queue |

All amounts **[assumption]**. With quarterly turns each salary is paid as one quarter of the annual figure ($\times\, dt$ in general, so `dt = 1` still works).

**Hiring** takes one quarter (the person arrives at the start of the next quarter) and costs a recruitment fee of 15% of annual salary. **Letting go** is immediate and costs one month's salary (simplified; SA law's minimum is a week per year of service, which we can model later). Hires need a free desk.

**Actuarial teams and projects** (Devon, 12 Dec: actuaries limit what you can change, organised in teams). Each actuary sits in one team and gives one **project** a quarter of that team's kind:

| Team | Projects | Notes |
|---|---|---|
| **Valuation** | Year-end valuation (takes the team's Q4 project), change the reserving basis | At least 1, always (head of the actuarial function). A valuation actuary is a **generalist**: in Q1–Q3 their project can be any kind below |
| **Pricing** | Reprice a product (basis, $m$, loadings, manual rates); adopt a new pricing basis or uploaded table | |
| **Product development** | Launch a new product (2 projects, on top of the launch cost and countdown in spec §4.1.1) | |

So a start-up's single actuary does everything, slowly, and can't reprice in Q4 because the valuation comes first. A bigger insurer hires specialists. After the demo an **experience team** can join (own lapse and expense investigations, deeper A/E cuts), and specialists could get a speed bonus over generalists. **Views are never locked, except the profit test** (changed 13 Dec, `products.md` §5): reports, analyst mode and your own A/E are always visible. The profit test is earned per product through model levels 0/1/2, bought with Pricing projects; without a model you still edit every assumption but see only basic statistics. The super-insurer sandbox start (demo stretch) opens everything for a lecturer playing for ten minutes.

### 4.2 Offices

Headcount (including head office's 2 desks) can't exceed desks. Moving up a size takes one quarter and costs a one-off fit-out and moving fee; bigger offices are cheaper per desk.

| Size | Desks | Moving cost | Rent per desk per month |
|---|---|---|---|
| Small (start) | 6 | — | R3,000 |
| Medium | 15 | R0.6m | R2,800 |
| Large | 40 | R1.5m | R2,500 |
| Head office building | 100 | R4m | R2,200 |

All **[assumption]**.

**Buying instead of renting (in the demo, Devon 12 Dec).** Each size above the small office can be bought instead of rented:

| Size | Purchase price | Maintenance |
|---|---|---|
| Medium | R5m | 1.5% of value a year |
| Large | R12m | 1.5% |
| Head office building | R28m | 1.5% |

All **[assumption]** (about R250k–R330k a desk). An owned building saves rent but ties up money: it is an asset at its value, but only **50% of it counts** towards free assets (property is illiquid, so solvency rules discount it) **[assumption]**. You can sell it later for its value less 5% costs, taking a quarter. Pay cash or take a mortgage (§4.7).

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

Launching a product needs a cover ratio $(\text{assets} - V)/\text{SCR} \ge 1.5$ **[assumption]**, on top of the existing tier rules. Supervision and ruin stay as in spec §9, with the borrowing changes in §4.7.

### 4.6 Underwriting levels (Devon, 12 Dec: the player decides, including no underwriting)

Set per channel. The population already carries the traits an underwriter can see (`state.py` `UNDERWRITING_COLUMNS`: BMI band, conditions, HIV, occupation, education) plus smoker status; how much of that the insurer sees depends on the level.

| Level | Underwriter time | Cost per application | What the insurer sees | Who gets declined |
|---|---|---|---|---|
| **Full medical** | 1 (300 a quarter per underwriter) | R600 | Smoker, BMI, conditions, HIV, occupation | Anyone whose visible-trait mortality multiplier is above a decline threshold (default 3×) |
| **Simplified** (questionnaire) | ¼ (1,200 a quarter) | R100 | Smoker and declared conditions only (no HIV test, no BMI) | Declared conditions above the threshold |
| **None** (guaranteed issue) | 0 | R0 | Nothing | Nobody |

All **[assumption]**. Rating loadings instead of declines come after the demo.

**How the punishment arrives, and why it isn't 20 years late.** Two effects, both early:
1. **Who you keep.** Full underwriting turns away the people with the worst conditions *today* (heart disease, HIV, very high BMI). Those people are still shopping, so they end up at whoever doesn't check: the guaranteed-issue insurer collects the market's declines. Their extra mortality is current, not future, so it shows in the first one or two years.
2. **Who chooses to buy.** The demand model's self-knowledge term $\kappa$ (spec §5.3) already pulls in people who know they're high-risk; underwriting is the filter on that. With no filter the whole effect lands.

The existing small selection factor $M_{\text{sel}}$ (spec §3) stays as an extra early-duration effect; it shouldn't do the main work, or it's counted twice.

**Making it visible quickly:** the report splits A/E by underwriting level and by policy duration (first two years vs later), and the "notable claims" list already shows the earliest claims by duration. A headline fires when early-duration claims run well above expected ("9 claims from policies under 2 years old against 3.1 expected"). On a small book the count is noisy, so the money is visible before the statistics are significant, which is a realistic lesson in itself.

**Real-world safety valve (after the demo):** guaranteed-issue products use a **waiting period**, for example natural deaths in the first 12 months refund premiums only. That's a product option the player could switch on.

### 4.7 Borrowing (in the demo, Devon 12 Dec)

**Why a plain loan doesn't help.** In our balance sheet a loan gives you cash and an equal debt, so free assets $= \text{assets} - V - \text{debt} - \text{SCR}$ don't move at all. Borrowing only makes sense for two reasons, so those are the two loans:

| Loan | What it's for | Terms **[assumption]** | Solvency treatment |
|---|---|---|---|
| **Mortgage** | Buying a building (§4.2) | Up to 70% of the building's value; prime + 1.5%; repaid quarterly over 10 years | A normal liability: deducted in full |
| **Subordinated loan** | Capital to grow | Up to 50% of the current SCR; prime + 5%; repaid in one go after 5 years | Ranks **behind policyholders**, so it counts as capital: it's not deducted in the supervision test (up to 50% of SCR), and it's ignored in the ruin test |

Game prime rate: 10.75%, fixed in the demo (SA prime after the November 2026 MPC: repo 7.25% + 3.5%). In v1.1 it moves with the repo rate. The SARB is consulting on retiring prime as a reference rate, so the engine should store it as "repo + 3.5%", not as a named prime.

So with borrowing, spec §9 becomes:
$$
\text{free assets} = \text{assets} - 50\%\cdot\text{building} - V - \text{mortgage} - \max(0,\ \text{sub loan} - 0.5\,\text{SCR}) - \text{SCR}
$$
Supervision if free assets < 0; ruin if $\text{assets} - \text{mortgage} < V$. Interest on both loans goes in the expense ledger as overhead. The trade-off the player faces: the sub loan buys growth now at about 15% a year, and has to be repaid in five years whether or not the growth came; buying a building swaps rent for interest and a 50% capital haircut. The full v1.1 shareholders and debt plan (share issues, dividends, ratings) builds on this.

#### 4.7.1 Making loans worth taking (Devon, 12 Dec: "think of ways to make loans more useful")

A loan is useful when it does something the player can't do with their own money, or does it more cheaply. Proposed set, with Claude's recommendation on what goes in the demo:

| # | Idea | Why it's useful | Target |
|---|---|---|---|
| A | **Subordinated loan counts as capital** (above) | Lifts free assets: get out of supervision, or pass the cover-ratio gate for a product launch (§4.5) without waiting years for profits | **demo** |
| B | **Price depends on your health.** Spread over prime = 3% + 2% for each step the cover ratio falls (≥2: +3%, 1.5–2: +5%, 1–1.5: +7%); refused under supervision. A **covenant**: if the cover ratio drops below 1.2 while the loan is out, the spread rises by 3% | "Borrow before you need it": healthy insurers borrow cheaply, desperate ones can't. Makes the timing a real decision | **demo** |
| C | **Standby credit facility.** Arrange it while healthy for a commitment fee of 0.5% a year on the limit; if free assets go negative at a quarter end it's drawn automatically as subordinated debt (up to its limit), so one bad claims quarter doesn't stop new business | Insurance for the insurer: contingent capital, which real insurers buy | **demo** |
| D | **Leverage shown in the numbers.** The annual report shows *return on capital* (profit after interest ÷ your own capital), and the Workbench profit test shows the product's IRR next to your current borrowing rate: "IRR 18% vs loan 15.5%: borrowing to write this business adds value" | Debt pays when business earns more than it costs. Ties the profit test (A213) to a business decision. No score is needed (the game stays a sandbox, brief §4): it's a number the player can judge themselves by | **demo** |
| E | **Property values grow** about 5% a year **[assumption]**. With rent at about 10% of a building's price, owning returns about 15% a year against a 12% mortgage, but costs a 50% capital haircut up front | Makes buying with a mortgage a sensible long-run choice instead of a strictly worse one | **demo** |
| F | **Strain financing ("financing reinsurance").** A reinsurer pays you, up front, a share (say 80%) of a cohort's first-year acquisition costs, and is repaid with interest out of that cohort's future premiums. If the cohort lapses or dies faster, repayments shrink and the reinsurer loses: a loan that carries risk | The real SA answer to new business strain. Very A213: it's the profit signature, financed. Needs per-cohort cash flows (the profit test already builds them) | demo stretch |
| G | **Cash vs invested assets.** Split assets into cash and bonds; one-offs (offices, launches, a big claim) must be paid from cash, and selling bonds early loses money when rates have risen. A short-term overdraft covers the gap | A liquidity reason to borrow; fits the v1.1 asset mix and CIR rates | v1.1 |
| H | **Interest is tax-deductible** (§4.8), dividends aren't | The classic reason firms prefer debt: at 27% tax, a 15% loan really costs about 11% | **demo** (Devon, 12 Dec: "we need to account for tax") |

Bots follow a simple rule for A–C (take a sub loan when the cover ratio is under 1.3 and the price allows it), so the industry statistics show who is leveraged and who goes bust from it.

### 4.8 Tax (in the demo, Devon 12 Dec)

**How SA really does it.** Long-term insurers are taxed under section 29A of the Income Tax Act with separate funds: the *individual policyholder fund* (savings policies such as endowments, taxed on investment return at 30% under the "trustee principle"), the *company policyholder fund* and *untaxed policyholder fund* (policies owned by companies and retirement funds), the *risk policy fund* (pure risk business such as term assurance, taxed like a company on its profit at 27%) and the *corporate fund* (shareholders' money, 27%). **[check the details against s29A before building]**

**Game version (demo):**
- **Risk business and the company** (level and decreasing term, shareholder funds): **27% of each year's taxable profit**, paid at year end. Taxable profit = premiums + investment income − claims − commission − expenses (including loan interest, so H above works) − increase in reserves.
- **Losses carry forward** as an assessed loss. In a profitable year the set-off is capped at the larger of R1m and 80% of that year's profit (the rule for companies since 2023). So a start-up's early new business strain shields later profits from tax, but not completely: that's real and good to show.
- **Endowments** (the intermediate unlock): investment return on endowment reserves taxed at 30% (trustee principle), so endowments should be priced and reserved on a **net-of-tax interest rate** $i(1 - 0.30)$. Good A213 content; it comes with the endowment.
- **Pricing and the profit test:** the profit signature is shown before and after tax, NPV at an after-tax risk discount rate, and the Workbench IRR (§4.7.1 D) is after tax. The expense analysis leaves tax out (it's not an expense).
- **Not in the demo:** deferred tax, the loss-absorbing effect of tax in the SCR, capital gains, and dividends withholding tax (a shareholder matter). Inflation of the R1m threshold comes with v1.1 inflation.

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

- **Rating loadings** at underwriting instead of only declines; **waiting periods** on guaranteed-issue cover.
- **Experience team** of actuaries; speed bonus for specialists.
- **Property values** that move (and a property crash event in v1.1).
- **Salary level** slider (80–130% of market): hiring speed, staff turnover, and underwriting quality.
- **Claims delays** when operations is short: brand $B_j$ falls and lapses rise.
- **Sales force / tied agents** as a third channel (salaries plus commission).
- **Research analyst** role and more reports (§5).
- **Reinsurance:** quota share with reinsurance commission to relieve new business strain and cut the SCR, at the cost of profit.
- **Inflation** (v1.1) escalates salaries, rent and head office.
- **Player-set allocation keys** (activity-based costing) in the expense analysis.
- **New provinces** (needs the other provinces' populations; v2).

## 8. Demo version vs after the demo

The demo (25 Jan) already has a lot in it, so the light version keeps to one new engine module and one new screen.

| In the demo (light) | After the demo |
|---|---|
| From-scratch start; inherited book dropped for the player; rivals = incumbents + start-up bots | Other start scenarios (e.g. "take over a failing insurer") |
| Underwriters, operations, and actuaries in 3 teams (valuation, pricing, product) | Experience team, salary level, turnover, ramp-up, sales force, research analyst |
| Underwriting level per channel: full, simplified, none | Rating loadings, waiting periods |
| Offices: 4 sizes, desk cap, rent or buy | Moving property values |
| Mortgage and subordinated loan; health-based pricing and covenant; standby facility; return on capital and IRR vs loan rate; property growth | Strain financing (stretch), cash vs bonds (v1.1), shares, dividends, ratings (v1.1) |
| Tax: 27% on profit with assessed losses (capped set-off); 30% trustee tax on endowment investment return; after-tax profit test | Deferred tax, tax in the SCR, capital gains |
| Marketing budget on the direct channel; broker signing fee | Brand building, more channels |
| Research: 4 one-off reports | Research via wages, more reports |
| Expense ledger, fixed allocation keys, unit costs, "use my expense analysis", expense result | Player-set keys, inflation |
| Product launch gate on cover ratio | Licence approval delays, reinsurance |
| Bots: simple staffing rule (hire to cover forecast volume + 10%, move office when full) | Smarter bot operations |

**Engine work (Devon's):** a new `operations.py` (staff, teams, offices, capacity, ledger, expense analysis, research, loans), plus changes in `state.py` (`Insurer` and `Decisions` fields), `market.py` (marketing on reach, underwriting levels and declines, capacity cap), `capital.py` (pay the ledger, not $I, e$; free assets and ruin with buildings and loans; year-end tax with assessed losses), `experience.py` (A/E by underwriting level and duration), `bots.py` (staffing rule, start-up bots) and `sim.py` (step order).

The demo scope grew with the 12 Dec answers (underwriting levels, teams, buying and borrowing). Each piece is small, but together they're roughly a week of engine work; if week 4 slips, the order to drop is: standby facility → health-based loan pricing → sub loan → buying offices → simplified underwriting level. **Front end (Claude's):** an Operations screen (team, office, budgets, research) and the expense analysis panel in the report and Workbench. A fake-data version is in the mockup.

## 9. Decisions (Devon, 12 Dec 2026)

1. **Rivals:** a mix, with a few established incumbents; start-up bots allow more rivals (§2).
2. **Underwriting:** the player decides, including no underwriting, as long as it's punished promptly (§4.6).
3. **Actuaries:** limit what you can change, in teams such as product and pricing (§4.1).
4. **Borrowing and buying offices:** in the demo (§4.2, §4.7). Devon asked for ways to make loans more useful: §4.7.1 (A–E proposed for the demo, F as stretch); Devon approved them. Tax (H) moved into the demo: §4.8.
5. **Allocation keys:** fixed and visible in the demo (confirmed by Devon after Claude explained them in the thread).
6. **Numbers:** placeholders until play-testing.
