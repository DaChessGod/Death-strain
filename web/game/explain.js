// Claude-written. Click-to-explain for the important metrics: what it measures, how it is calculated (with the live numbers),
// why it matters, and what happens when it gets worse. Extends the old "show me the maths" drawer.
import { $, F2, N, P, R, Rm, place } from "./ui.js";

const sum = (a) => (a ?? []).reduce((s, v) => s + v, 0);
const f2 = (x) => (x == null || !isFinite(x) ? "not defined yet" : x.toFixed(2));

/** Each entry returns {title, measures, how: [lines with live values], why, worse}. c = {s: summary, rows, a: last log row, r: last report, sh: r.shares, v: setup_view}. */
const E = {
  market_cap: (c) => ({ title: "Market cap", measures: "What the market says your company is worth: share price × shares in issue. It is the headline score of the game.",
    how: ["Embedded value (EV) is your free assets plus the value of the policies already on the books.", "Each quarter the price moves halfway to a fair price: fair value = spare capital + business embedded value × P/EV, times a solvency factor, divided by shares.",
      c.sh ? `Now: price ${F2(c.sh.price)} × ${N(c.sh.shares)} shares = ${R(c.sh.market_cap)}. Spare capital ${R(c.sh.spare_capital)}, business EV ${R(c.sh.business_ev)}, P/EV ${F2(c.sh.p_ev)} (starts at 1.0 and moves slowly within 0.7 to 1.4 as your returns build a record), solvency factor ${F2(c.sh.solvency_factor)}.` : "Live numbers appear after your first quarter."],
    why: "Ranking is by shareholder value (market cap + dividends paid − capital raised), against the other start-ups for your first three years and against everyone after that.",
    worse: "Lower embedded value, a return on EV below the 12% cost of equity (P/EV drifts down towards 0.7), or SCR cover below 1.5 (the solvency factor falls from 1 to 0.8, and to 0.5 under supervision). A ruined insurer is worth zero." }),
  value_created: (c) => ({ title: "Shareholder value and rank", measures: "What your company is worth to its owners, counting cash they have received and putting aside cash they have put in.",
    how: ["Shareholder value = market cap + dividends paid − capital raised.", "For your first three years the main rank is against the start-ups that opened with you. From year 4 it is against every insurer still trading. You need a first sale to be ranked.",
      c.a ? (c.a.rank == null ? `Now ${Rm(c.a.score)}. Not ranked until your first sale.` : `Now ${Rm(c.a.score)}. Among start-ups: ${place(c.a, "startup")}. Whole market: ${place(c.a, "full")}.`) : ""],
    why: "Paying a dividend never costs you a place, and issuing shares never buys one.", worse: "Losses lower it, and so does a falling share price." }),
  ev: (c) => ({ title: "Embedded value (EV)", measures: "Net worth today plus the present value of future profits on the policies already in force, less the cost of holding capital.",
    how: ["EV = net worth + VIF. Net worth = assets − reserves − mortgage − sub loan. VIF = (1 − tax) × (reserves held − best-estimate value of the book) − cost of reserves − cost of capital.",
      c.sh ? `Now: net worth ${R(c.sh.net_worth)} + VIF ${R(c.sh.vif)} = EV ${R(c.sh.ev)}. Cost of capital ${R(c.sh.cost_of_capital)}.` : ""],
    why: "It separates the money you hold from the value of the business you have written. The method is the one JSE life insurers publish as embedded value.", worse: "Deaths above your table (A/E over 1) raise the best-estimate value and cut VIF; under-priced policies destroy value; more capital locked up raises the cost of capital." }),
  policies: (c) => { const r = c.r; return ({ title: "Policies in force", measures: "How many policies you currently hold.",
    how: ["In force at the end = in force at the start + new business − deaths − lapses − expiries (each counted over both channels).",
      r ? `This quarter: ${N(sum(r.in_force_start))} + ${N(sum(r.new_business))} − ${N(sum(r.deaths))} − ${N(sum(r.lapses))} − ${N(sum(r.expiries))} = ${N(sum(r.in_force_end))}.` : ""],
    why: "Policies are the base of future premium and future profit; they also drive the SCR and your reserves.", worse: "Falls when sales stall (price too high, no marketing, no underwriter capacity) or when lapses are high. Rising too fast without capital pushes cover down." }); },
  premium: (c) => ({ title: "Premium this quarter", measures: "Premium income received in the quarter.",
    how: ["Σ over policies in force of annual premium × (length of a quarter in years). A policy's premium is fixed when it is written, from the rate card at that time.", c.r ? `This quarter: ${R(c.r.premiums)}.` : ""],
    why: "It pays claims, expenses and commission, and the rest is margin. Changing your price only affects new policies.", worse: "Falls if the book shrinks or if you price below your rivals to win business." }),
  profit: (c) => ({ title: "Profit this quarter", measures: "Operating profit before tax, after setting up reserves.",
    how: ["Premiums + investment income − claims − commission (less what brokers refund on early lapses) − expenses − overhead ± reinsurance − the increase in reserves.",
      c.r ? `This quarter: premiums ${R(c.r.premiums)} + investment ${R(c.r.investment_income)} − claims ${R(c.r.claims_paid)} − commission ${R(c.r.commission)} + refunds ${R(c.r.commission_refund)} − expenses ${R(c.r.expenses)} − overhead ${R(c.r.overhead)} − reserve increase ${R(c.r.reserves_end - c.r.reserves_start)} = ${R(c.a?.profit)}.` : ""],
    why: "New policies cost money up front: reserves and commission arrive before the profit does (new business strain), so a growing insurer often shows a loss while creating value.", worse: "Lost by heavy claims, fixed costs spread over too few policies, or growing faster than you can fund." }),
  ae: (c) => ({ title: "Actual over expected deaths (A/E)", measures: "Whether deaths are running above or below what your pricing basis expected.",
    how: ["A/E = actual deaths ÷ expected deaths, expected from your pricing table × multiplier.",
      c.r ? `This quarter: actual ${N(sum(c.r.deaths))}, expected ${f2(sum(c.r.expected_deaths))}, so A/E = ${f2(c.r.ae_count)} by count and ${f2(c.r.ae_amount)} by amount.` : "",
      c.r?.year_end ? `Cumulative ${f2(c.r.year_end.ae_count_cum)}, interval ${f2(c.r.year_end.ae_count_interval?.[0])} to ${f2(c.r.year_end.ae_count_interval?.[1])}; credibility Z = ${f2(c.r.year_end.credibility)}; suggested multiplier ${f2(c.r.year_end.suggested_m)}.` : "The confidence interval and credibility are worked out at each year end."],
    why: "It is how you learn whether your prices are right. A small book has few deaths, so one quarter's A/E swings widely: credibility says how far to trust it.", worse: "Above 1 means you are paying more claims than priced for, so margin disappears; persistently above 1 with high credibility means re-price." }),
  scr_cover: (c) => ({ title: "SCR cover ratio", measures: "How many times your spare capital covers the capital the regulator would require.",
    how: ["Cover = (assets − reserves) ÷ SCR. The SCR combines claims risk (random bad luck, deaths running high and a pandemic), interest-rate, expense and operational risk, and never drops below R15m or a quarter of yearly expenses. The Decisions page shows what makes up yours.",
      c.r ? `Now: assets ${R(c.r.assets)} − reserves ${R(c.r.reserves_end)}, SCR ${R(c.r.scr)}, so cover = ${f2(c.r.cover_ratio)}.` : ""],
    why: "It is your safety margin. With a small book the requirement sits at its minimum, so cover is set by your capital and falls as losses and growth use it up. The target is 1.5: below it you are not comfortable, and at or above it you may pay dividends and launch products.", worse: "Below 1.5: sub loans cost more, launches and dividends are blocked, and the share price is cut. Below 1, or free assets under zero: supervision. Assets under reserves: ruin, which is final." }),
  scr: (c) => ({ title: "Solvency capital requirement (SCR)", measures: "Capital needed to survive a bad year of claims with 99.5% confidence.",
    how: ["Claims risk (a 99.5% bad year, a lasting 15% rise in deaths over five years, and a pandemic), interest-rate and expense risk are combined as √(sum of squares), then operational risk is added. DSAR is sum insured − reserve. The minimum is the larger of R15m and a quarter of yearly expenses.", c.r ? `Now ${R(c.r.scr)}.` : ""],
    why: "It grows with the book and with the sums at risk, so growth needs capital.", worse: "Rises with big sums insured and thin reserves; reinsurance lowers it." }),
  free_assets: (c) => ({ title: "Free assets", measures: "What is left after everything you owe and the required capital.",
    how: ["Free assets = assets − half an owned building's value − reserves − mortgage − the part of the sub loan above half of SCR − SCR.", c.r ? `Now ${R(c.r.free_assets_end)}.` : ""],
    why: "It is what you can spend, pay out or lose before the regulator steps in.", worse: "Below zero means supervision." }),
  reserves: (c) => ({ title: "Reserves", measures: "Money set aside for policies' future claims and costs.",
    how: ["Gross premium reserve on your reserving basis: expected present value of future claims, expenses and renewal commission, less future premiums actually charged, per policy, not below zero.", c.r ? `Start of quarter ${R(c.r.reserves_start)}; end ${R(c.r.reserves_end)}.` : ""],
    why: "Prudent reserves protect you; heavier ones lower profit today and raise it later.", worse: "Too light, and a bad year can take assets below reserves, which is ruin." }),
  strain: (c) => ({ title: "Death strain", measures: "The cost of a death beyond the reserve you already hold.",
    how: ["DSAR = sum insured − reserve (never below 0). Expected death strain = Σ q × DSAR; actual = Σ DSAR of those who died.", c.r ? `This quarter expected ${R(c.r.eds)}, actual ${R(c.r.ads)}; mortality profit ${R(c.r.eds - c.r.ads)}.` : ""],
    why: "It is the money at risk from mortality, and the source of your SCR.", worse: "Actual above expected is mortality loss." }),
  market_share: (c) => ({ title: "Market share", measures: "Your share of all policies in force among the insurers.",
    how: ["Your policies in force ÷ all insurers' policies in force.", c.a ? `Now ${P(c.a.market_share)}; industry average ${P(c.a.industry_share)}, top rival ${P(c.a.top_rival_share)}.` : ""],
    why: "Scale spreads fixed costs and builds the book that creates value, if the business is profitable.", worse: "Falls if rivals price lower or sell through channels you do not use." }),
  lost_sales: (c) => ({ title: "Lost sales and declined", measures: "Applicants you could not serve.",
    how: ["Lost sales happen when underwriters have no time to assess an application; declined applicants failed underwriting.", c.r ? `This quarter: ${N(c.r.lost_sales)} lost, ${N(c.r.declined)} declined.` : ""],
    why: "Lost sales are growth you paid for and did not keep.", worse: "Hire underwriters (and desks) or use simplified underwriting." }),
  margin: (c) => ({ title: "Margin (loading)", measures: "The profit loading in your premium over the pure cost of cover.",
    how: ["The equivalence premium solves: premium × (annuity × (1 − margin) − commission) = claims + expenses, so a higher margin means a higher rate.", c.v ? `Your margin now ${c.v.products.level_term.assumptions.margin}.` : ""],
    why: "It is your main price lever: more profit per policy against fewer sales.", worse: "Too high and rivals win the business; too low and the policy loses money. Check the NPV in the impact preview." }),
  marketing: (c) => ({ title: "Marketing budget", measures: "Rand per quarter spent reaching shoppers on the direct channel.",
    how: ["Reach rises with spend, with diminishing returns, and only for the direct channel.", c.v ? `Now ${R(c.v.marketing_budget)} a quarter.` : ""],
    why: "Without it, nobody hears about you.", worse: "Spending beyond what your underwriters can process turns buyers away." }),
  share_of_sales: () => ({ title: "Share of new sales (preview)", measures: "Your expected share of new policies among shoppers, at your proposed rates.",
    how: ["The market's own choice model (a multinomial logit on price against the reference rate and the shopper's risk) applied to a sample of uninsured adults, rivals holding their current rates."],
    why: "It shows how the market reacts before you commit to a price.", worse: "It ignores channel reach and underwriting capacity, and rivals will move." }),
  inflow: () => ({ title: "Expected money in this quarter", measures: "Cash you expect to receive in the coming quarter: premiums on policies already on your book, premiums on new sales, and investment income.",
    how: ["Book premiums: every in-force policy's yearly premium divided by four (before lapses, which the preview does not guess).", "New sales: last quarter's new premiums scaled by your expected share of sales (price changes) and your direct reach (marketing and brand), and set to zero for a channel you switch off.", "Investment income: your assets times the current asset yield for a quarter."],
    why: "It shows what your decisions do to the money coming in, which is not the same as profit: claims, commission and costs still go out.", worse: "Rivals' moves and random lapses change it, and a price change only affects new sales, so in-force premiums stay as they are." }),
  npv: (c) => ({ title: "NPV of a policy", measures: "What one policy is worth today: the present value of its expected after-tax profit.",
    how: [`Σ over policy years of (probability in force × profit) discounted at your risk discount rate${c.v ? ` (${P(c.v.products.level_term.criterion.rdr)})` : ""}.`],
    why: "A policy can look profitable undiscounted and still destroy value.", worse: "Falls with heavier mortality, higher expenses, lower interest or a lower price." }),
  irr: () => ({ title: "IRR", measures: "The annual return the policy earns on the cash you put in.", how: ["The discount rate at which the NPV of the profit signature is zero."],
    why: "Compare with your risk discount rate: a policy with IRR above it adds value.", worse: "Shown as none if the policy never turns a profit or has no initial outlay." }),
  margin_pct: () => ({ title: "Profit margin", measures: "How much of the premium becomes profit in present-value terms.", how: ["NPV ÷ present value of premiums, both at the risk discount rate."],
    why: "It is comparable across policies of different sizes.", worse: "Thin margins leave no room for a mortality surprise." }),
  g_star: () => ({ title: "G*: the premium that meets your rule", measures: "The premium at which the policy just meets your profit-test rule.", how: ["Solved by bisection: the smallest premium for which the margin, NPV, IRR or payback rule is met."],
    why: "If your price is below G*, you are selling below your own standard.", worse: "Rises when costs or mortality rise." }),
  payback: () => ({ title: "Discounted payback", measures: "Years until discounted profits repay the early outlay.", how: ["The first policy year in which cumulative discounted profit turns positive."], why: "Shorter payback needs less capital for less time.", worse: "Longer with high commission and reserves, or thin margins." }),
  claims_ratio: () => ({ title: "Claims ratio", measures: "Claims as a share of premium over the policy's life.", how: ["(deaths + maturities + surrenders) ÷ premiums, undiscounted."], why: "It shows how much of the premium goes to claims.", worse: "Above about 85% leaves little for expenses and profit." }),
};

/** Where each metric is documented on the Model page: {section id, assumption tag}. Section ids and tags come from model_doc.py. */
export const MODEL = {
  market_cap: { section: "shares" }, value_created: { section: "shares" }, ev: { section: "shares" },
  policies: { section: "lapses", tag: "A-LAP-LAMBDA" }, premium: { section: "reserving", tag: "A-SIM-MARGIN" },
  profit: { section: "reserving", tag: "A-SIM-RESMETH" }, ae: { section: "mortality", tag: "A-SEL-TAU" },
  scr_cover: { section: "capital", tag: "A-SIM-CAPITAL" }, scr: { section: "capital", tag: "A-SIM-CAPITAL" }, free_assets: { section: "capital", tag: "A-SIM-CAPITAL" },
  reserves: { section: "reserving", tag: "A-SIM-RESMETH" }, strain: { section: "reserving", tag: "A-SIM-RESMETH" },
  market_share: { section: "register", tag: "A-MKT-SHOP" }, lost_sales: { section: "register", tag: "A-MKT-SHOP" }, share_of_sales: { section: "register", tag: "A-MKT-SHOP" },
  margin: { section: "reserving", tag: "A-SIM-MARGIN" }, marketing: { section: "register", tag: "A-MKT-REACHD" },
  npv: { section: "interest", tag: "A-SIM-YIELD" }, irr: { section: "interest", tag: "A-SIM-YIELD" }, payback: { section: "interest", tag: "A-SIM-YIELD" },
  margin_pct: { section: "reserving", tag: "A-SIM-MARGIN" }, g_star: { section: "reserving", tag: "A-PT-FLOOR" }, claims_ratio: { section: "lapses", tag: "A-PT-SURR" },
};

let loader = null;
export function setExplainLoader(fn) { loader = fn; }

const sec = (h, t) => (t ? `<h4>${h}</h4>${Array.isArray(t) ? t.filter(Boolean).map((x) => `<p>${x}</p>`).join("") : `<p>${t}</p>`}` : "");

let shown = null;
export async function openExplain(key) {
  const f = E[key]; if (!f) return;
  if (!$("drawer").hidden && shown === key) { $("drawer").hidden = true; return; } // a second click on the same thing closes it
  shown = key;
  $("drawer").hidden = false;
  $("drawer-body").innerHTML = `<p class="note">Loading…</p>`;
  let c = {};
  try { c = (await loader?.()) ?? {}; } catch { c = {}; }
  if (shown !== key) return; // another explainer was asked for while this one loaded
  const x = f(c);
  $("drawer-body").innerHTML = `<h3>${x.title}</h3>${sec("What it measures", x.measures)}${sec("How it is calculated", x.how)}${sec("Why it matters", x.why)}${sec("When it gets worse", x.worse)}
    <p class="note" style="margin-top:1rem">Where these numbers come from: <a href="#" id="to-model">Model documentation${MODEL[key]?.tag ? ` (${MODEL[key].tag})` : ""}</a>.</p>`;
  const to = $("to-model");
  if (to) to.onclick = (e) => { e.preventDefault(); document.dispatchEvent(new CustomEvent("model", { detail: MODEL[key] ?? {} })); };
}
export const explainable = (k) => !!E[k];
