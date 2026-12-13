# Research and projects: design for sign-off (13 Dec 2026)

Devon's steers (13 Dec): every report must give **useful information and say why it is useful for a decision**; the own mortality study depends on data volume and takes time, with **external data you can buy and pool, credibility-weighted**; the lapse study is data dependent; broker survey and economic scenarios need a clear use; smoker pricing becomes a **Cox proportional hazards** project that generalises to other attributes; **make reinsurance worth using**. Everything else approved.

Standing rules applied throughout: bots get the same options; the info for a decision sits on the page where you make it; each new feature gets a short unlock tour (bold, "try this"); existing colours only (navy, cyan/teal data, magenta/red actions).

## 1. What I found in the engine (why some of this is needed)

- **Reinsurance does not lower the SCR.** `sim.py` computes the SCR on the gross book, so a treaty only costs money. The player also types the treaty's rate and commission freely: there is no reinsurer pricing it. Bots buy none. This is the main reason reinsurance feels empty.
- **Rival rate cards are already free** (every Report carries them), so "competitor price lists" as written adds nothing. I reshape it below.
- **Broker commission does not affect broker sales.** The broker survey needs that link first.
- **The mortality study is paid for but delivers nothing yet**, and the lapse study has no screen.
- **Only level term is live in the sim**; decreasing term and endowment exist in the profit test only.
- Hidden traits already exist and drive true mortality (smoker, BMI, conditions, income, HIV, occupation), and full underwriting already "sees" most of them. So a Cox model has real signal to find.

## 2. The rule every report and study follows

Each purchase opens a **findings card** with three parts:
1. **What we found**: the numbers, with intervals and how much data sits behind them.
2. **What it means for you**: one or two sentences computed from your own position, e.g. "Your smokers are priced 40% too cheap; they make up 18% of your sales."
3. **Use it**: a button that pre-fills the related decision (it never applies by itself), plus a pin on that decision so the finding shows beside it later.

Reports age: each shows "as at Q3 2027" and fades after a year. Bots read the same findings and act on them by rule.

## 3. Research (money, no staff time)

| # | Report | What you get | The decision it feeds | Fee (assumption) |
|---|---|---|---|---|
| R1 | **Competitor intelligence** (reshaped item 1) | Where each rival actually sells (sales by age band and channel), their underwriting menu, decline/rating rules, broker commission, and their risk-factor loadings once anyone prices by factor (only the standard rate is public) | Niche choice, price per band, UW menu | R120k |
| R2 | **External mortality data** (pool for item 2) | Anonymised exposure and deaths you can add to your own study. Three sources: industry pooled study (large, two years old, broad mix); reinsurer data (free if you hold a treaty with them, close to your mix); a rival block via a consultant (smaller, current) | Your mortality multiplier and Cox model | R150k to R400k |
| R3 | **Industry lapse study** (exists; gets a screen) | Lapse rates by channel and duration across the market | Lapse assumption in the profit test | R150k |
| R4 | **Broker survey** | How brokers rank insurers and why: commission, price, underwriting speed, decline rate. The estimated sales gain per +10% commission, and the rival commission range | Commission level, UW speed vs cost | R100k |
| R5 | **Economic scenario report** | Five named stress paths (rates fall 3%, inflation spike, stagflation, etc.) run through **your own** book: profit, reserves, cover ratio in each | Reserving interest, ALM study, capital buffer, reviewable premiums | R150k |
| R6 | **Price-sensitivity study** (new idea) | Estimated elasticity of your sales to price by age band (fitted from market data, with intervals) | Price per band; the impact preview uses it instead of "rivals hold still" | R200k |
| R7 | **Reinsurance market survey** (new idea) | What each reinsurer would quote you for each treaty type, and what "fair" means against your expected claims | Which treaty to buy | R50k, free with a broker relationship |

**Usefulness for R4 and R5.** R4 needs one engine change: broker-channel shoppers' choice gains a term for commission relative to market (beta_C) and for underwriting hassle. The survey then estimates beta_C with noise, so "raise commission 10%" has a priced, uncertain payoff. Commission stays under a regulatory cap (SA caps risk-policy commission under the Long-term Insurance Act regulations; exact figures to verify). R5 is useful because it is run on your book, not a generic forecast: it tells you which shock ruins you and by how much, and its "Use it" buttons point at the reserving rate, the ALM project and the capital buffer.

## 4. Studies of your own data (staff time, data dependent)

**Item 2, own mortality investigation.** A valuation-team project (one actuary, one quarter) run at a year end. Output: A/E by age band, sex, channel, underwriting level and policy year (select period), each with a 95% interval and credibility Z = min(1, sqrt(expected deaths / 1,082)), the standard already in the game. The headline is a suggested multiplier:

  m = Z x own A/E + (1 - Z) x complement

The complement is the pooled external data (R2) **adjusted for mix**. The hidden part Devon asked for: external data has its own mix (income, UW level) that differs from yours, so its A/E is biased for your book by an amount the player never sees directly. The card shows a "relevance" grade (reinsurer data high, industry medium, rival block depends on the rival) and widens the complement's interval accordingly. Buying more and better data moves the suggestion towards the truth; buying badly matched data can mislead. Early on the study is thin ("Z = 4%: mostly the industry's view") and the card says when you will reach Z = 50% at your current sales. That is what makes it slow, by data rather than by an artificial timer.

**Item 3, own lapse investigation.** Pricing-team project. Lapse rates by duration and channel, and the price-gap effect: lapses bucketed by how far your rate sits above the cheapest rival, giving a fitted sensitivity with an interval. Credibility-blended with R3. "Use it" sets the profit test's lapse assumption, and warns when your pricing relies on lapses (lapse-supported) more than your data supports.

**Item 7, Cox proportional hazards pricing model.** A two-stage pricing project:
- Stage 1, **build the model** (2 actuary-quarters): fits a Cox model on your policies plus any pooled R2 data, with age as the time scale (entry age as left truncation) and the covariates the player ticks from those their underwriting collects: smoker, BMI band, each declared condition, income band, occupation. Output: hazard ratio, 95% interval and p-value per factor. Fitted by Newton-Raphson on the partial likelihood in numpy, so it is a real Cox fit on the simulated data and converges to the hidden truth as data grows.
- Stage 2, **price by factor** (1 actuary-quarter per product): the price list becomes a standard-life rate card times a loading per factor level. Suggested loading = fitted HR, credibility-shrunk towards 1 (or towards the reinsurer's loading if you have R2 reinsurer data). Each refit after more data is a further one-quarter project.
- Why it matters in play: pricing smokers higher sends them to rivals that do not, so rivals' A/E rises (real anti-selection across companies). Fewer factors collected = lower UW cost but nothing to price on, which ties the Cox model to the underwriting menu. Only the standard rate is public, so rivals need R1 to see your loadings.
- **Item 8, income-band pricing, folds in here**: income becomes one more covariate (declared on the application form, needs a small engine change to store it on the policy). Income targeting in marketing comes with it.

## 5. Projects (staff time, sometimes money)

| # | Project | Team, time | Effect | Grounding |
|---|---|---|---|---|
| P6 | **New products**: decreasing term (bond cover), endowment, then funeral | Product + valuation, 2-3 quarters each, plus the launch gate (cover 1.5) | Each product adds its own market: decreasing term sells to people with a home loan (a trait we already have), endowments to higher incomes, funeral to low incomes with small sums, no medicals and a waiting period. Fewer bots sell the advanced ones, plus the investment spread already designed | Funeral cover is the largest SA life product by policy count |
| P9 | **Automated underwriting** | Operations + R2m build | Simplified-level applications need no underwriter time; full UW needs 30% less. Running cost R300k a year | Rules-engine UW is standard at SA and UK insurers |
| P10 | **Experience-rated treaty renegotiation** | Pricing, 1 quarter, needs a mortality study done | Reinsurer reprices your treaty from your credible A/E: good experience lowers the rate, bad raises it | See §6 |
| P11 | **Asset-liability matching study** | Valuation, 1 quarter, then a choice | Unlocks a "matched" asset strategy: assets track reserve duration, so a rate fall moves both. Lowers the interest-rate part of the SCR (added as a small second SCR term), at a lower yield | SAM has an interest-rate risk module |
| P12 | **Brand campaign** | Money (R1m to R5m), 1 quarter | One-off awareness jump that decays like today's awareness | |
| P13 | **Retention programme** (new idea) | Operations, R400k a year | Cuts lapses at durations 1-2 by about 15%, and mostly among healthy lives, so it also reduces lapse anti-selection | Persistency teams are standard |
| P14 | **Claims management** (new idea) | Operations, R600k a year | Investigates early-duration claims: recovers a few % of claims from non-disclosure, at a small reputation cost (brokers dislike repudiations, feeds R4) | Non-disclosure repudiations are real and controversial |
| P15 | **Digital direct platform** (new idea) | Product + R3m build | Lowers direct acquisition cost and raises direct reach in ages 18-39 | |

## 6. Making reinsurance worth using (item 10)

1. **Reinsurance reduces the SCR.** The SCR is computed on the net-of-reinsurance book (proportional treaties scale each policy's DSAR, surplus caps it at the retention, per-risk XL caps it at retention + limit), plus a small counterparty charge. This is how SAM treats it. A quota share then frees capital: the player can grow faster than their capital alone allows.
2. **Reinsurers quote, the player chooses.** Two or three named fictional reinsurers each quote a rate and commission from **their own** estimate of your mortality (industry data, then your A/E as it becomes credible) plus their margin. No more typing your own rate.
3. **Financing quota share.** A high first-year commission that covers new-business strain, repaid through later ceded profit. The real "capital relief" use of reinsurance for a young insurer.
4. **Retention limit on big lives.** Sums insured above a retention (set from capital, e.g. R3m at start) need surplus or XL cover, so the R5m+ applicants that brokers bring are only accepted with reinsurance.
5. **Reinsurer support.** A treaty brings the reinsurer's pooled data (R2) free and cheaper automated underwriting rules (P9), as real reinsurers do.
6. **Experience rating** (P10) rewards good underwriting with a cheaper renewal.
7. Bots buy treaties by rule (start-ups take a quota share for capital, incumbents an XL for big lives).

## 7. Build order (small PRs, Sonnet threads)

1. **Findings framework + reinsurance net SCR**: findings card component (found / means / use-it / pin), net-of-reinsurance SCR, reinsurer quotes replacing typed rates, bots buy treaties. Tour.
2. **Own mortality study + external data pool (R2)** with mix-adjusted credibility blend. Tour.
3. **Lapse screen (R3) + own lapse study + retention programme (P13).**
4. **Cox model** (fit in numpy, tests against known hazard ratios), then **factor pricing** with income stored on policies (items 7 and 8). Bots: credibility bots adopt it.
5. **Broker commission in the market + broker survey (R4) + competitor intelligence (R1) + price-sensitivity study (R6).**
6. **Decreasing term live in the sim**, then endowment, then funeral (one PR each).
7. **Economic scenarios (R5) + ALM study (P11).**
8. **Operations projects**: automated UW (P9), claims management (P14), digital platform (P15), brand campaign (P12), experience-rated renegotiation (P10), reinsurance market survey (R7).

Stages 1, 2 and 4 carry most of the actuarial value; with the demo around 25 Jan I would treat 1 to 4 and decreasing term as the demo target and the rest as after-demo unless time allows.

## 8. Devon's answers (13 Dec, 22:04): 1 yes, reinsurance lowers the SCR as it does in real life (SAM: net of reinsurance plus counterparty default charge); 2 Cox; 3 build everything as soon as possible, stages in order.

### Original questions

1. Is it right that reinsurance should lower the SCR (stage 1)? It changes the capital balance: players will be able to grow faster.
2. For the Cox model, age as the time scale with left truncation (the textbook survival-analysis set-up) or a Poisson GLM with the table as offset (simpler, closer to how A/E is shown)? I recommend Cox as you asked; the GLM can sit behind it as a check.
3. Demo scope: stages 1 to 4 plus decreasing term before 25 Jan, the rest after?

## 9. Keeping research a decision all game (approved by Devon, 13 Dec 22:46: all four gates)

Problem: with R50m, a R150k report is pocket change, so a player could buy everything in quarter 1. Money alone can't fix that without making fees absurd. Real insurers are limited by **people and data**, not report fees, so the gates should be those.

1. **Team time is the main gate.** Every report needs an analyst or actuary to digest it (one team-quarter) before its findings card opens, and every "Use it" that changes a basis is a project. The research desk competes with repricing, valuation and launches for the same people. A small team can run one or two pieces of research at a time; to research more you must hire, which costs salary every quarter.
2. **Findings go stale.** Market reports (competitor intelligence, price sensitivity, broker survey, reinsurance survey) are good for 4 quarters, then the card greys out and the "Use it" button goes. Scenario and lapse reports last a year. You keep buying the ones you rely on, so research is a running choice.
3. **Data and prerequisite gates.** Own studies need a minimum number of expected deaths or lapses to run, and they improve as data grows, so a refit is worth doing again later. A tree: mortality study before Cox; Cox before factor pricing; mortality study before treaty renegotiation; scenario report before the ALM study; one product launch before the next.
4. **Costs that scale and recur.** Fees scale with book size (consultants price by scope: base fee plus a share of annual premium). Operations projects carry yearly running costs (automated underwriting, retention, claims management, digital platform). Every rand spent shows in the expense ratio and the share price.

Bots face the same gates.
