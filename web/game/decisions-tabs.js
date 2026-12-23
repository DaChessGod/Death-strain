// Claude-written. The Marketing, Distribution, Underwriting and Staffing tabs of Decisions: explanations, live read-outs from the
// engine's own assumptions (setup_view.ops_info) and "unlocks later" markers. Facts: docs/growth.md §4.3 to §4.6 and §7, operations.py, market.py.
// Rule (Devon, 13 Dec): wherever a feature will come through an upgrade, show it as locked with how it might be reached.
import { teamBar, teamNext, workLists } from "./staff-work.js";
import { INCOME } from "./market.js";
import { COLORS, lineChart } from "./charts.js";
import { $, N, P, R, Rm } from "./ui.js";
import { marketCard, syncMarketCard, wageTarget } from "./decisions-growth.js";
import { q, tip } from "./decisions-help.js";

/** A block of "locked" teasers. items: [{ name, what, how }]. These are planned or documented ideas, not built. */
export const locked = (items, title = "Unlocks later") => `<div class="locked"><div class="lk-hd">🔒 <b>${title}</b> <span class="note">not available yet: shown so you know what to aim for</span></div>
  ${items.map((i) => `<div class="lk-item" tabindex="0" data-tip="${tip(`<b>${i.name}</b><p>${i.what}</p><p class='note'>How you might get there: ${i.how}</p>`)}"><b>${i.name}</b><span>${i.how}</span></div>`).join("")}</div>`;

// reach this quarter: advertising still remembered plus this budget, against rivals' noise (operations.next_adstock)
const reachFactor = (v, budget) => { const o = v.ops_info, a = o.adstock_keep * o.adstock + (1 - o.adstock_keep) * budget / o.price_index; return 1 - Math.exp(-a / (o.marketing_m0 * o.crowding)); };
// People who could consider you: uninsured adults of buying age (ops_info.pool) times the chance each is reached. Reached is not bought.
const reachRows = (v, f) => {
  const o = v.ops_info, pl = o.pool;
  return INCOME.map((x, i) => {
    const n = pl.adults[i], old = pl.adults_old[i], d = o.reach_direct[i] * f;
    return { name: x.short, n, b: o.reach_broker[i], d, bn: n * o.reach_broker[i], dn: (n - old + old * o.direct_old_factor) * d };
  });
};
/** Uninsured adults the direct channel reaches this quarter at this budget. */
export const consider = (v, budget) => reachRows(v, reachFactor(v, budget)).reduce((a, r) => a + r.dn, 0);
const bars = (rows) => {
  const tot = rows.reduce((a, r) => ({ n: a.n + r.n, bn: a.bn + r.bn, dn: a.dn + r.dn }), { n: 0, bn: 0, dn: 0 });
  return `<table class="reach"><thead><tr><th>Income a month</th><th>Uninsured adults</th><th>Broker reaches</th><th>Direct reaches</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${r.name}</td><td>${N(r.n)}</td>
  <td><i class="bar b" style="width:${(r.b * 100).toFixed(0)}%"></i> ${P(r.b, 0)} <span class="note">(${N(r.bn)})</span></td><td><i class="bar d" style="width:${(r.d * 100).toFixed(0)}%"></i> ${P(r.d, 1)} <span class="note">(${N(r.dn)})</span></td></tr>`).join("")}
  <tr><td><b>All</b></td><td><b>${N(tot.n)}</b></td><td><b>${N(tot.bn)}</b></td><td><b>${N(tot.dn)}</b></td></tr></tbody></table>
  <p class="note">Numbers are people in the game's population who are uninsured and of buying age, and how many of them each channel puts your products in front of (the two overlap). <b>Reached is not sold:</b> a reached person only <i>considers</i> you. Whether they buy at all, and whether they pick you over rival insurers, depends on your price against theirs.</p>`;
};

const ch = (rep, i) => (Array.isArray(rep?.new_business) ? rep.new_business[i] : null);
const lastQuarter = (rep, extra = "") => rep ? `<div class="info lq"><b>Last quarter:</b> ${N(rep.new_business?.reduce?.((a, b) => a + b, 0))} new policies sold${rep.lost_sales ? `, <b>${N(rep.lost_sales)} applicants lost for lack of underwriter time</b>` : ""}${rep.declined ? `, ${N(rep.declined)} declined at underwriting` : ""}.${extra}</div>` : `<div class="note lq">Nothing to compare yet: results from the last quarter appear here after you run one.</div>`;

// ---------- marketing ----------
export function marketingPanel(v, rep) {
  const o = v.ops_info, uw = v.staff.underwriter, cap = uw * o.uw_capacity * o.dt;
  const direct = ch(rep, 1), perPolicy = direct > 0 ? v.marketing_budget / direct : null;
  return `<p>Marketing buys <b>reach on the direct channel</b>: the share of shoppers who get to hear of you and will <b>consider</b> your cover. Reach is not a sale: a reached person still compares your price with rivals and may buy nothing. It is a cost every quarter, whether or not it sells. With no budget you make no direct sales at all.</p>
    <div class="slider"><label for="m-budget-r">Marketing budget ${q("The same number as the key lever at the top. Set it with this slider or the box up there; they move together.")}</label>
      <div style="display:flex;gap:.8rem;align-items:center"><input id="m-budget-r" type="range" min="0" max="3000000" step="50000" value="${v.marketing_budget}" style="flex:1;padding:0"><b id="mkt-amt"></b><span class="note">a quarter</span></div></div>
    <div id="fx-marketing" class="card inner fx" hidden></div>
    <div class="mkt-grid"><div class="card inner"><div class="note">Share of shoppers your direct channel puts your cover in front of</div><div class="big" id="mkt-reach"></div><div class="note" id="mkt-abs"></div>
      <div class="note" id="mkt-marginal"></div></div>
      <div class="card inner"><div class="note">Reach at some budgets (diminishing returns)</div>${[250000, 500000, 1000000, 2000000].map((m) => `<div class="mini"><span>${R(m)}</span><b>${P(reachFactor(v, m), 0)}</b></div>`).join("")}</div></div>
    <p class="note">Reach builds up: people remember ${P(o.adstock_keep, 0)} of last quarter's advertising, so steady spending counts for more than one big quarter. The first rand works hardest, rivals' advertising drowns out some of yours, and a young company is only considered by some buyers (yours: ${P(o.trust, 0)}). Spend beyond what your underwriters can process turns buyers away: your <b>${uw}</b> underwriter${uw === 1 ? "" : "s"} can assess about <b>${N(cap)}</b> full applications a quarter.</p>
    ${marketCard(v, rep)}
    <div id="mkt-by-income"></div>
    ${lastQuarter(rep, perPolicy ? ` Marketing cost per direct policy sold: <b>${R(perPolicy)}</b> (your current budget ÷ direct sales).` : "")}
    <p class="note"><b>What to do here:</b> raise the budget until the extra reach stops being worth it, hire underwriters before you do (Staffing), and compare the cost per direct policy with what a policy is worth in the profit test.</p>
    <div class="card inner" style="margin-top:.8rem"><div class="hd"><h3>Brand building</h3><span class="note">slow, long-run</span></div>
      <p class="note" style="margin-top:0">Marketing above buys reach <b>this quarter</b>. Brand spending builds <b>awareness</b>, a stock that grows slowly while you keep spending and fades when you stop (${P(o.brand_decay, 0)} a year). Aware buyers are easier to reach on both channels: direct reach up by as much as ${P(o.brand_lift_direct, 0)} and broker reach by ${P(o.brand_lift_broker, 0)}.</p>
      <div style="display:flex;gap:.8rem;align-items:center"><input id="brand-r" type="range" min="0" max="3000000" step="50000" value="${v.brand_budget ?? 0}" style="flex:1;padding:0">
        <span class="inp"><input id="m-brand" type="number" step="50000" min="0" value="${v.brand_budget ?? 0}" style="width:8rem"><em>R a quarter</em></span></div>
      <div class="mkt-grid"><div><div class="note">Awareness now</div><div class="big">${P(v.awareness ?? 0, 0)}</div></div><div><div class="note">At this spend it settles near</div><div class="big" id="brand-steady"></div><div class="note" id="brand-lift"></div></div></div></div>
    ${locked([{ name: "Spread marketing across products", what: "Today you sell one product, so all the budget goes to it. With several products you will split the budget between them.", how: "launch a second product: launching needs a product actuary, a year of trading and SCR cover of 1.5 after the fee" },
      { name: "Consumer research", what: "Find out how buyers react to price for each product, so you can price with less guessing.", how: "a research purchase tied to model upgrades (planned)" }])}`;
}
export function syncMarketing(v) {
  if (!$("mkt-amt")) return;
  const m = parseFloat($("m-budget").value) || 0, f = reachFactor(v, m), o = v.ops_info;
  $("mkt-amt").textContent = R(m);
  syncMarketCard(v, m);
  $("mkt-reach").textContent = P(f, 0);
  $("mkt-marginal").textContent = `The next R100,000 adds about ${(100 * (reachFactor(v, m + 100000) - f)).toFixed(1)} points of reach.`;
  const rows = reachRows(v, f);
  $("mkt-abs").innerHTML = `About <b>${N(rows.reduce((a, r) => a + r.dn, 0))}</b> of the ${N(o.pool.adults.reduce((a, b) => a + b, 0))} uninsured adults would consider you through direct (not all will buy).`;
  $("mkt-by-income").innerHTML = `<div class="note" style="margin:.4rem 0">Who each channel reaches at this budget (broker reach does not depend on marketing):</div>${bars(rows)}`;
  if ($("m-budget-r")) $("m-budget-r").value = Math.min(3_000_000, m);
  if ($("m-brand")) {
    const b = parseFloat($("m-brand").value) || 0, effort = 1 - Math.exp(-b / o.brand_b0), g = o.brand_build * effort, a = g / (g + o.brand_decay);
    $("brand-steady").textContent = P(a, 0);
    $("brand-lift").textContent = `Direct reach +${(o.brand_lift_direct * a * 100).toFixed(0)}%, broker reach +${(o.brand_lift_broker * a * 100).toFixed(0)}% when it gets there (years, not quarters).`;
    $("brand-r").value = Math.min(3_000_000, b);
  }
}

// ---------- distribution ----------
export function distributionPanel(v) {
  const o = v.ops_info, f = reachFactor(v, v.marketing_budget), signed = v.broker_agreement_step >= 0, opens = v.broker_agreement_step > v.step;
  const status = !signed ? "No broker agreement yet." : opens ? "Agreement signed: the broker channel opens next quarter." : "Agreement signed and in force.";
  return `<p>A <b>channel</b> is the route by which buyers find you. You can sell through brokers, direct, or both. They differ in who they reach, what they cost and how long the customers stay.</p>
    <table class="cmp"><thead><tr><th></th><th>Broker</th><th>Direct</th></tr></thead><tbody>
      <tr><td>Who sells</td><td>Independent advisers, who put your product in front of their clients</td><td>Your own website and call centre</td></tr>
      <tr><td>Set-up cost</td><td>${R(v.costs.broker_fee)} signing fee, once</td><td>None</td></tr>
      <tr><td>Running cost</td><td>Commission on every policy sold (set under Pricing: initial and renewal)</td><td>Your marketing budget, spent whether or not it sells</td></tr>
      <tr><td>Reach</td><td>${P(o.reach_broker[0], 0)} of the lowest income group to ${P(o.reach_broker[4], 0)} of the highest</td><td>${P(o.reach_direct[0], 0)} to ${P(o.reach_direct[4], 0)}, times your marketing reach; cut to ${P(o.direct_old_factor, 0)} from age ${o.direct_old_age}</td></tr>
      <tr><td>Lapses (years 1, 2, 3+)</td><td>${o.lapse_broker.map((x) => P(x, 0)).join(" / ")} a year</td><td>${o.lapse_direct.map((x) => P(x, 0)).join(" / ")} a year</td></tr>
      <tr><td>Best for</td><td>Wealthier buyers, fast growth, steady books</td><td>Cheaper policies, a lean cost base, price-driven buyers</td></tr></tbody></table>
    <div class="info" style="margin:.8rem 0"><b>What signing a broker agreement does.</b> You pay the one-off ${R(v.costs.broker_fee)} fee and the broker channel switches on from the <b>next quarter</b>. From then on, brokers can sell your policies and you pay them commission only when they sell (so a broker costs nothing until it works), at the rates in Pricing. When a person can be reached by both channels, about ${P(o.broker_pref, 0)} choose the broker. You can switch the channel off again without losing the agreement.<br><b>Status:</b> ${status}</div>
    <div class="grid" style="max-width:34rem"><label class="inline"><input id="sign-broker" type="checkbox"> Sign a broker agreement ${q("One-off fee. Opens the broker channel from next quarter. Commission is then paid per policy sold.")} <em class="note">${R(v.costs.broker_fee)} one-off</em></label></div>
    <div class="note" style="margin:.6rem 0">Switch each channel on or off in the key levers at the top of this page. How far each reaches, by income group (direct at your marketing budget of ${R(v.marketing_budget)}):</div>
    ${bars(reachRows(v, f))}
    ${locked([{ name: "A sales force (tied agents)", what: "Your own agents, paid a salary plus commission. A third channel with its own reach, costs and lapses.", how: "later: needs hiring and a larger office (documented in the growth design, not built)" },
      { name: "More distribution agreements", what: "Agreements with different kinds of distributors, each with its own reach and terms.", how: "not designed yet: your suggestions welcome" }])}`;
}

// ---------- underwriting ----------
export const RATING_HELP = (v) => `<b>Rating: charge more instead of saying no</b>
<p>Ticked: an applicant whose visible risk is above ${v.ops_info.rate_threshold}× normal mortality is <b>accepted at a higher premium</b> instead of being declined (up to ${v.ops_info.rate_decline}×). The extra premium is ${P(v.ops_info.rate_share, 0)} of the extra mortality, so someone with double the mortality pays about ${P(v.ops_info.rate_share, 0)} more, up to ${v.ops_info.rate_cap}× the normal premium.</p>
<p><b>Upside:</b> you earn a fair price for the risk and sell to people you would have declined. <b>Downside:</b> you cannot rate what you cannot see (only full and simplified underwriting see anything), unseen risk is not rated, and the loaded premium is fixed when the policy is sold.</p>`;
export const UW_LABEL = { full: "Full medical underwriting", simplified: "Simplified (questionnaire)", none: "None (guaranteed issue)" };
export function uwTable(v) {
  const o = v.ops_info, th = o.decline_threshold, cost = { full: o.medical_full, simplified: o.medical_simplified, none: 0 };
  const time = (k) => o.uw_units[k] ? `${o.uw_units[k] === 1 ? "1 unit" : "¼ unit"} per application: about ${N(o.uw_capacity * o.dt / o.uw_units[k])} a quarter per underwriter` : "none";
  const rows = [
    ["Underwriter time", ["full", "simplified", "none"].map(time)],
    ["Cost per application", ["full", "simplified", "none"].map((k) => R(cost[k]))],
    ["What you learn about the buyer", ["Smoker status, weight (BMI), medical conditions, HIV, occupation", "Smoker status and the conditions the buyer declares. No HIV test or weight", "Nothing"]],
    ["Who is turned away", [`Anyone whose visible risk is more than ${th}× normal mortality`, `Declared conditions that put them above ${th}× normal`, "Nobody"]],
    ["Upside", ["Keeps out the worst risks, so deaths run close to the table.", "A quarter of the underwriter time and a sixth of the cost: much faster growth.", "No underwriter time and no medical fees: sales limited only by reach."]],
    ["Higher-risk applicants", [`Declined above ${th}× normal, or with rating on, accepted at a higher premium up to ${o.rate_decline}×`, "The same, for what it can see", "Cannot be rated: nothing is seen"]],
    ["Downside", ["Slow and costly: few applications per underwriter, a medical fee on every one.", "Misses what the buyer does not declare, so more bad risks get in.", "You collect the people every other insurer declined: expect deaths well above the table in the first years."]],
  ];
  return `<table class="cmp uwt"><thead><tr><th></th><th>Full medical</th><th>Simplified (questionnaire)</th><th>None (guaranteed issue)</th></tr></thead><tbody>
    ${rows.map(([h, c]) => `<tr><td><b>${h}</b></td>${c.map((x) => `<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}
const UW_MENU_HELP = {
  full: "Full medical: the applicant has a check-up. You learn their health, decline or load the riskiest, and pay the medical fee and underwriter time. Healthy people like a discount for it.",
  simplified: "Simplified: a questionnaire on smoking and declared conditions. A quarter of the underwriter time and a sixth of the fee.",
  none: "None (guaranteed issue): no checks, no fee, no underwriter time. People who know they are unwell like it, so charge more.",
};
export function underwritingPanel(v, rep) {
  const menu = v.uw_menu, st = v.uw_stats, o = v.ops_info;
  const total = Object.values(st).reduce((a, x) => a + x.written, 0);
  const row = (lv) => {
    const x = st[lv], on = lv in menu, adj = on ? menu[lv] : o.uw_default_menu[lv];
    return `<tr data-lv="${lv}"><td tabindex="0" data-tip="${tip(UW_MENU_HELP[lv])}"><b>${UW_LABEL[lv]}</b> ${q(UW_MENU_HELP[lv])}<div class="note" style="font-size:.72rem" id="uwm-cost-${lv}"></div></td>
      <td><label class="inline"><input id="uwm-offer-${lv}" type="checkbox" ${on ? "checked" : ""}> offer</label></td>
      <td><span class="inp"><input id="uwm-adj-${lv}" type="number" step="1" min="-30" max="50" value="${Math.round(adj * 100)}"><em>%</em></span></td>
      <td>${total ? `${P(x.written / total, 0)} <span class="note">(${N(x.written)})</span>` : "–"}</td>
      <td>${x.deaths_per_1000 == null ? '<span class="note">too few yet</span>' : x.deaths_per_1000.toFixed(1)}</td>
</tr>`;
  };
  return `<p>Underwriting is how closely you check a buyer before you accept them. You now offer a <b>menu</b>, and <b>each applicant chooses</b> the level they want at the price you set for it. Healthy people take a discount for a full medical, and people who know they are unwell tend to skip checks, so each level collects a different kind of customer.</p>
    <div class="scroll-x"><table class="cmp uwm"><thead><tr><th>Level (cost to you per applicant)</th><th>Offer?</th><th>Premium adjustment</th><th>Share of sales</th><th>Deaths per 1,000 years</th></tr></thead><tbody>${["full", "simplified", "none"].map(row).join("")}</tbody></table></div>
    <div class="note" id="uw-menu-note" style="margin:.4rem 0"></div>
    <p class="note">A discount is a negative number (-8 means 8% cheaper); a loading is positive. Offer at least one level. If you offer only one, everyone gets it. Rivals offer menus of their own, so check how you compare.</p>
    ${uwTable(v)}
    <div class="grid" style="margin-top:.4rem">${["broker", "direct"].map((c) => `<label class="inline" data-tip="${tip(RATING_HELP(v))}"><input id="rate-${c}" type="checkbox" ${v.rating?.[c] ? "checked" : ""}> Rate higher-risk applicants on the ${c} channel ${q(RATING_HELP(v))}</label>`).join("")}</div>
    <div class="info" style="margin:.8rem 0"><b>Why it matters.</b> A big discount for full medicals pulls in healthy buyers but costs fees and underwriter time on all of them; a cheap "none" pulls in the people who know something you do not. Watch deaths per 1,000 policy-years by level once a few years of data build up (not age-adjusted), and raise the loading on a level whose deaths run high. The people you turn away still shop and end up at whoever does not check.</div>
    <div class="note" id="uw-capacity"></div>
    ${lastQuarter(rep)}
    ${locked([{ name: "Waiting periods", what: "Guaranteed-issue cover that only pays full claims after a waiting period, cutting the cost of anti-selection.", how: "later extension, not built" },
      { name: "A different menu for each channel", what: "Offer brokers and direct buyers different levels and prices.", how: "later extension, not built (one menu for the company for now)" }])}`;
}
export function syncUnderwriting(v) {
  if (!$("uw-capacity")) return;
  const o = v.ops_info, uw = v.staff.underwriter, scale = 1 + o.scale_max;
  for (const lv of ["full", "simplified", "none"]) {
    const fee = lv === "full" ? o.medical_full : lv === "simplified" ? o.medical_simplified : 0, units = o.uw_units[lv];
    $(`uwm-cost-${lv}`).textContent = `${fee ? R(fee) + " fee" : "no fee"}, ${units ? units + " underwriter-unit" + (units === 1 ? "" : "s") : "no underwriter time"}`;
    $(`uwm-adj-${lv}`).disabled = !$(`uwm-offer-${lv}`).checked;
  }
  const on = ["full", "simplified", "none"].filter((lv) => $(`uwm-offer-${lv}`).checked);
  $("uw-menu-note").innerHTML = on.length ? `Applicants will choose among: <b>${on.map((lv) => UW_LABEL[lv]).join(", ")}</b>.` : `<span class="dn">Offer at least one level.</span>`;
  const cap = (lvl) => !o.uw_units[lvl] ? "no limit from underwriter time" : `about ${N(uw * o.uw_capacity * o.dt / o.uw_units[lvl])} applications a quarter`;
  $("uw-capacity").innerHTML = `Your ${uw} underwriter${uw === 1 ? "" : "s"} can assess ${cap("full")} if all choose full medicals, ${cap("simplified")} if all choose simplified (up to ${N(scale * 100 - 100)}% more with a big book). Applications beyond that are <b>lost sales</b>, so a deep discount that fills the medical queue needs underwriters (Staffing). Accepted people are charged the fee (${R(o.medical_full)} full, ${R(o.medical_simplified)} simplified).`;
}

// ---------- staffing ----------
export const ROLE = {
  underwriter: { what: (o) => `Assesses applications. One full-medical underwriter handles about ${N(o.uw_capacity * o.dt)} a quarter; simplified uses a quarter of the time. Applicants beyond capacity are lost.`,
    unlocks: "More growth, and a safer book: capacity is what lets marketing and brokers turn into sales." },
  operations: { what: (o) => `Looks after policies already in force, about ${N(o.ops_capacity)} each. Above that, extra policies are outsourced at ${R(o.outsource_fee)} a year each.`,
    unlocks: "A bigger book at a low cost per policy. They also handle claims." },
  actuary_valuation: { what: () => `The head of your actuarial function (a licensed insurer must keep one). Does the year-end valuation, which takes them in the fourth quarter, and does reserving-basis changes and helps with launches. Otherwise a generalist who can also run pricing projects.`,
    unlocks: "Reserving-basis changes (Advanced), launches with a product actuary, and a first model upgrade." },
  actuary_pricing: { what: () => `Runs repricing, pricing-basis changes and model upgrades. Each pricing actuary does one project at a time, so more of them means changes arrive sooner.`,
    unlocks: "Model upgrades: level 1 gives the full profit-test grid with NPV, IRR and margin; level 2 adds stress tests and capital." },
  grad_underwriter: { what: (o) => `A trainee underwriter. Adds ${o.grad_output ?? 0.4} of an underwriter's capacity, less training time, and becomes a full underwriter if you support their training.`, unlocks: "More applications processed for much less than a full underwriter." },
  grad_operations: { what: (o) => `A trainee operations clerk. Adds ${o.grad_output ?? 0.4} of a clerk's capacity, less training time, and can become a full clerk.`, unlocks: "A bigger book looked after cheaply." },
  grad_valuation: { what: (o) => `A junior actuarial analyst in the valuation team. Adds ${o.grad_output ?? 0.4} of a project a quarter, less time spent studying, and qualifies over the years if you support their exams.`, unlocks: "Capacity for the year-end work and reserving changes, and your next head of valuation." },
  grad_pricing: { what: (o) => `A junior actuarial analyst in the pricing team. Adds ${o.grad_output ?? 0.4} of a project a quarter, less study time, and can qualify.`, unlocks: "Faster repricing and model upgrades at a lower cost than another qualified actuary." },
  grad_product: { what: (o) => `A junior actuarial analyst in the product team. Adds ${o.grad_output ?? 0.4} of a project a quarter, less study time, and can qualify.`, unlocks: "Faster launches for the same budget, once the team has a qualified actuary." },
  actuary_product: { what: () => `Builds and launches new products, with a valuation actuary helping. Launching needs a product actuary, a year of trading and SCR cover of 1.5 after the fee.`,
    unlocks: "New products beyond level term (decreasing term, endowment), each with its own heatmap on the Market page." },
};
const roleTip = (r, o) => { const x = ROLE[r]; return `<b>${r.replaceAll("_", " ")}</b><p>${x.what(o)}</p><p><b>What it opens up:</b> ${x.unlocks}</p>`; };
const TEAM_NAME = { valuation: "Valuation team", pricing: "Pricing team", product: "Product team", underwriter: "Underwriters", operations: "Operations clerks" };
const TEAM_ROLE = { valuation: "actuary_valuation", pricing: "actuary_pricing", product: "actuary_product", underwriter: "underwriter", operations: "operations" };
const TEAM_GRAD = { valuation: "grad_valuation", pricing: "grad_pricing", product: "grad_product", underwriter: "grad_underwriter", operations: "grad_operations" };
const TEAM_UNIT = { valuation: "qualified actuary", pricing: "qualified actuary", product: "qualified actuary", underwriter: "underwriter", operations: "operations clerk" };
const pct = (x) => `${Math.round(x * 100)}%`;
const staffRow = (v, r, label, note = "") => {
  const sf = v.staffing, n = v.staff[r], arr = v.hires_arriving[r];
  return `<tr><td tabindex="0" data-tip="${tip(roleTip(r, v.ops_info))}"><b>${label}</b> ${q(roleTip(r, v.ops_info))}${note ? `<div class="note" style="font-size:.72rem">${note}</div>` : ""}</td>
    <td>${n}${sf.founders[r] ? ` <span class="pill" data-tip="${tip("A founder is someone the company started with. Founders cannot be poached, so the company can never be left with nobody. If you let a founder go you give up that protection.")}">${sf.founders[r] === n ? "founder" : sf.founders[r] + " founder"}</span>` : ""}${arr ? ` <b class="up">(+${arr} arriving)</b>` : ""}
      ${n ? `<div class="note" style="font-size:.72rem">${sf.tenure_avg[r].toFixed(1)} yrs in the job, +${Math.round((sf.boost[r] - 1) * 100)}% output</div>` : ""}</td>
    <td><span class="inp"><input id="pay-${r}" type="number" min="50" max="200" step="5" value="${Math.round(sf.pay[r] * 100)}"><em>% of market</em></span><div class="note" style="font-size:.72rem">market ${Rm(sf.market_pay[r])} · you <span id="payabs-${r}">${Rm(sf.your_pay[r])}</span><br><span id="leave-${r}"></span></div></td>
    <td><label class="inline">Hire <input id="hire-${r}" type="number" min="0" value="0"></label><div class="note" style="font-size:.72rem">joins ${v.hire_arrives}</div><label class="inline">Let go <input id="fire-${r}" type="number" min="0" value="0"></label></td>
  </tr>`;
};
const teamBlock = (v, t) => {
  const sf = v.staffing, o = v.ops_info, qr = TEAM_ROLE[t], gr = TEAM_GRAD[t], actuarial = ["valuation", "pricing", "product"].includes(t);
  const levels = `<label class="inline">${actuarial ? "Exam support" : "Training support"} for ${actuarial ? "junior analysts" : "trainees"} <select id="study-${t}">${sf.study_levels.map((x) => `<option value="${x.level}" ${x.level === sf.study[t] ? "selected" : ""}>${x.level === "off" ? "None" : x.level === "standard" ? "Standard" : "Full"}</option>`).join("")}</select></label> <span class="note" id="study-info-${t}"></span>`;
  const name = TEAM_UNIT[t];
  return `<details class="team" ${v.staff[qr] + v.staff[gr] === 0 ? "" : ""}><summary><b>${TEAM_NAME[t]}</b>
      <span class="chips"><span class="chip">${v.staff[qr]} ${v.staff[qr] === 1 ? name : name.replace(/actuary$/, "actuarie") + "s"}</span><span class="chip">${v.staff[gr]} ${actuarial ? "junior analyst" : "trainee"}${v.staff[gr] === 1 ? "" : "s"}</span>
      <span class="chip" id="cap-${t}"></span></span>${teamBar(v, t)}</summary>
    <div class="team-body">${teamNext(v, t)}<div class="team-study">${levels}</div>
    <table class="staff"><thead><tr><th>Role</th><th>Now</th><th>Pay</th><th>Change</th></tr></thead><tbody>
      ${staffRow(v, qr, name[0].toUpperCase() + name.slice(1))}${staffRow(v, gr, actuarial ? "Junior analyst" : `Trainee ${name}`, actuarial ? `adds ${o.grad_output ?? 0.4} of a project each, up to ${sf.grad_per_actuary} per qualified actuary` : `becomes a full ${name} with training`)}
    </tbody></table></div></details>`;
};
export function staffRows(v) {
  return ["valuation", "pricing", "product", "underwriter", "operations"].map((t) => teamBlock(v, t)).join("");
}
const quitP = (sf, role, pay, study) => {
  const grad = role.startsWith("grad_"), key = grad ? (study !== "off" ? "grad_study" : "grad") : role.startsWith("actuary_") ? "actuary" : role;
  return Math.min(0.6, Math.max(0.01, sf.quit_base[key] * Math.exp(-sf.pay_sens * (pay - 1))));
};
/** Yearly pay rise (Devon, 13 Dec): market wages follow inflation, so a rise under it lowers pay against the market. */
function payRoundCard(v) {
  const sf = v.staffing, mg = sf.market_growth_last_year, lr = sf.last_raise;
  const when = sf.next_round_in === 0 ? "at the start of this quarter's year" : `in ${sf.next_round_in} quarter${sf.next_round_in === 1 ? "" : "s"}`;
  const hint = `The pay round is applied once a year, at the start of each year after the first. Market wages move with inflation, so pay against the market changes by (1 + your rise) ÷ (1 + market wage growth). A rise below inflation makes people feel under-paid: they become more likely to leave or be poached. A rise above it costs more but keeps people. Rivals' pay rise matches the market.`;
  return `<div class="card inner" id="pay-round" data-tip="${tip(hint)}"><div class="hd"><b>Yearly pay rise</b> ${q(hint)}<span class="note">next round ${when}</span></div>
    <label style="display:flex;gap:.6rem;align-items:center;margin:.4rem 0"><span>Rise at each year start</span> <span class="inp"><input id="raise-rate" type="number" step="0.5" min="-10" max="30" value="${(sf.raise_rate * 100).toFixed(1)}" style="width:5rem"><em>% a year</em></span></label>
    <div class="note" id="raise-info" style="margin-bottom:.4rem"></div>
    <div class="mkt-grid" style="margin:.4rem 0"><div><div class="note">Inflation, last 12 months</div><div class="big">${P(sf.inflation_now, 1)}</div>${wageTarget(sf.inflation_now)}</div>
      <div><div class="note">Market wage growth, last year</div><div class="big">${mg == null ? "not yet" : P(mg, 1)}</div></div>
      <div><div class="note">Rivals' last rise</div><div class="big">${mg == null ? "not yet" : P(mg, 1)}</div></div></div>
    <p class="note"><b>How to decide.</b> Matching inflation (about ${P(sf.inflation_now, 1)} now) keeps pay level with the market. Go lower to save cost, but each year below inflation cuts pay against the market and raises leave chances (see the table below). Go higher to build loyalty, or to repair pay that has already slipped. ${lr.step >= 0 ? `Last round (quarter ${lr.step + 1}): you gave ${P(lr.raise, 1)} against market wage growth of ${P(lr.market, 1)}.` : "No round has happened yet."} You can also set any role's pay directly in its team.</p></div>`;
}

export function syncRaise(v) {
  const el = $("raise-rate"), box = $("raise-info");
  if (!el || !box) return;
  const sf = v.staffing, r = parseFloat(el.value) / 100, m = sf.inflation_now;
  const rel = (1 + r) / (1 + m);
  const x = sf.pay.actuary_pricing * rel;
  box.innerHTML = `If inflation stays near ${P(m, 1)}, a ${P(r, 1)} rise moves pay to <b>${P(rel, 1)}</b> of last year's level against the market (${rel < 1 ? "under-paying: more people leave" : rel > 1 ? "paying more than the market" : "level with the market"}). An actuary paid ${P(sf.pay.actuary_pricing, 0)} of market now would be at ${P(Math.min(2, Math.max(0.5, x)), 0)}.`;
}

export function syncStudy(v) {
  if (!$("study-valuation")) return;
  const sf = v.staffing, o = v.ops_info;
  for (const t of ["valuation", "pricing", "product", "underwriter", "operations"]) {
    const x = sf.study_levels.find((l) => l.level === $(`study-${t}`).value), actuarial = ["valuation", "pricing", "product"].includes(t);
    $(`study-info-${t}`).textContent = x.level === "off" ? `${actuarial ? "Junior analysts" : "Trainees"} never qualify and leave more often.` : `${R(x.cost)} each a year, ${pct(1 - x.work)} of their time ${actuarial ? "studying" : "in training"}, ${pct(x.chance)} qualify each year.`;
    const qr = TEAM_ROLE[t], gr = TEAM_GRAD[t], q0 = v.staff[qr], g0 = v.staff[gr];
    const cap = q0 >= 1 ? q0 * sf.boost[qr] + o.grad_output * Math.min(g0, sf.grad_per_actuary * q0) * x.work * sf.boost[gr] : 0;
    $(`cap-${t}`).textContent = actuarial ? `${cap.toFixed(1)} project${cap === 1 ? "" : "s"} a quarter` : `${cap.toFixed(1)} full-time equivalents`;
    for (const r of [qr, gr]) {
      const pay = (parseFloat($(`pay-${r}`).value) || 100) / 100, founder = sf.founders[r] >= v.staff[r] && v.staff[r] > 0;
      $(`leave-${r}`).textContent = founder ? "founder: never leaves" : `${P(quitP(sf, r, pay, x.level), 0)} leave each year`;
      $(`payabs-${r}`).textContent = Rm(sf.market_pay[r] * pay);
    }
  }
}
export function staffingPanel(v) {
  const o = v.ops_info, sf = v.staffing, arriving = Object.entries(v.hires_arriving).filter(([, n]) => n);
  const ev = sf.events, left = Object.entries(ev.left), qual = Object.entries(ev.qualified);
  const qb = sf.quit_by_pay, people = Object.values(v.staff).reduce((a, b) => a + b, 0);
  return `<p>Your people work in <b>teams</b>. Open a team to hire, set pay and choose exam or training support. <b>Qualified staff</b> do the work; <b>junior analysts and trainees</b> add capacity cheaply and can qualify. You <b>choose pay</b> as a % of the market rate, and anyone can be poached, except the <b>founders</b> you started with. People also get better with experience.</p>
    <div class="mkt-grid"><div class="card inner"><div class="note">People on the payroll</div><div class="big">${people}</div><div class="note">Your ${v.office.size.replace("_", " ")} office allows ${v.adv_info.offices.find((x) => x.size === v.office.size).leaders} leader${v.adv_info.offices.find((x) => x.size === v.office.size).leaders > 1 ? "s" : ""} and ${v.adv_info.offices.find((x) => x.size === v.office.size).juniors} juniors in each team. A bigger office (Advanced, Office) raises both.</div></div>
      <div class="card inner"><div class="note">Last quarter</div>${left.length || qual.length ? `${qual.map(([t, n]) => `<div><b>${n} qualified</b> in ${t}</div>`).join("")}${left.map(([r, n]) => `<div><b>${n} ${r.replaceAll("_", " ")}</b> left for another employer</div>`).join("")}` : `<div class="note">Nobody joined or left.</div>`}
        ${arriving.length ? `<div class="note">Arriving: ${arriving.map(([r, n]) => `${n} ${r.replaceAll("_", " ")}`).join(", ")}</div>` : ""}</div></div>
    <h4 style="margin:.8rem 0 .2rem">How busy is each team? <span class="note">open a team to hire or change pay</span></h4>
    ${staffRows(v)}
    ${workLists(v)}
    ${payRoundCard(v)}
    <details class="team"><summary><b>Market pay and who leaves</b> <span class="note">chance a person leaves in a year, by your pay against the market</span></summary><div class="team-body">
      <div class="scroll-x"><table class="cmp"><thead><tr><th>Pay as % of market</th>${qb.ratios.map((x) => `<th>${pct(x)}</th>`).join("")}</tr></thead><tbody>
      <tr><td>Qualified actuary</td>${qb.actuary.map((x) => `<td>${P(x, 0)}</td>`).join("")}</tr>
      <tr><td>Junior analyst (with support)</td>${qb.graduate.map((x) => `<td>${P(x, 0)}</td>`).join("")}</tr>
      <tr><td>Underwriter</td>${qb.underwriter.map((x) => `<td>${P(x, 0)}</td>`).join("")}</tr>
      <tr><td>Operations clerk</td>${qb.operations.map((x) => `<td>${P(x, 0)}</td>`).join("")}</tr></tbody></table></div>
      <p class="note">Market pay (cost to company a year): qualified actuary ${R(sf.market_pay.actuary_valuation)}, junior analyst ${R(sf.market_pay.grad_valuation)}, underwriter ${R(sf.market_pay.underwriter)}, operations clerk ${R(sf.market_pay.operations)}. Pay above market costs more every quarter but nearly guarantees people stay; pay below saves money until they leave. A graduate who qualifies takes the qualified pay setting. Study and training costs are part of the salary bill.</p>
      <p class="note"><b>Experience:</b> output rises with the average time in the job, by up to ${P(sf.exp_gain, 0)} (about two-thirds of it after ${sf.exp_tau} years), so keeping people pays off and poaching hurts.</p></div></details>
    <p class="note">Hires arrive next quarter, cost a recruitment fee of ${P(o.recruit_share, 0)} of a year's pay and must fit the office limits on leaders and juniors (see Advanced, Office). Letting someone go costs ${o.severance_months} month of pay.</p>
    ${locked([{ name: "Research analyst", what: "A person on your payroll who produces industry reports for you, instead of buying each one.", how: "later: planned as a hire (about R600k a year) that produces one report a quarter" },
      { name: "Experience team of actuaries", what: "Specialists who analyse your own deaths and costs, faster than a generalist.", how: "later extension to the actuarial teams, not built" }])}`;
}

// ---------- interest rates (rates.py: CIR short rate) ----------
/** Where interest rates stand, free: today's earned rate and prime, the history, and the forecast fan once the rate outlook is bought. */
export function ratesCard(rv) {
  if (!rv) return "";
  const pc = (x) => P(x, 2), n = rv.history.length;
  const fc = rv.outlook, labels = [...rv.history.map((_, i) => `Q${i + 1}`), ...(fc ? fc.mean.map((_, i) => `+${(i + 1) / 4}y`) : [])];
  const hist = [...rv.history, ...(fc ? Array(fc.mean.length).fill(null) : [])];
  const chart = labels.length < 2 ? `<p class="note">The history builds up as you play quarters.</p>` : lineChart({ labels, fmt: (v) => P(v, 1), height: 170, title: "Asset yield",
    series: [{ name: "Asset yield so far", color: COLORS.you, values: hist },
      ...(fc ? [{ name: "Expected (model)", color: COLORS.teal, values: [...Array(n - 1).fill(null), rv.history[n - 1], ...fc.mean], dashed: true },
        { name: "10th percentile", color: COLORS.industry, values: [...Array(n - 1).fill(null), rv.history[n - 1], ...fc.p10], dashed: true },
        { name: "90th percentile", color: COLORS.industry, values: [...Array(n - 1).fill(null), rv.history[n - 1], ...fc.p90], dashed: true }] : [])] });
  return `<div class="rates card inner"><div class="hd"><h3>Interest rates now</h3><span class="note">they move: assets earn this, loans cost prime</span></div>
    <div class="mkt-grid" style="margin:.4rem 0"><div><div class="note">Your assets earn</div><div class="big">${pc(rv.asset_yield)}</div></div><div><div class="note">Prime (loans)</div><div class="big">${pc(rv.prime)}</div></div></div>
    <p class="note">Long-run level about ${pc(rv.long_run_yield)} for assets. The rate drifts back towards it but can stay away for years (model: CIR, see the Model page).</p>
    ${chart}
    ${fc ? `<p class="note">The outlook above is the model's own expectation and an 80% band, from the report you bought in quarter ${rv.outlook_step + 1}. The future is still random.</p>`
      : `<div>${locked([{ name: "Rate outlook report", what: "The model's expected path for your asset yield over the next five years, with a band showing how uncertain it is.", how: `buy it in Advanced, Research and projects (${R(rv.outlook_fee)})` }], "Forecast")}</div>`}</div>`;
}

// ---------- industry cost benchmark (expense survey) ----------
/** What to match with your expense and commission assumptions: your own unit costs (free) and, once the industry expense survey is bought, the rivals'. */
export function costBenchmark(rs, rep) {
  const uc = rep?.unit_costs ?? {}, has = (x) => x != null && isFinite(x);
  const mine = has(uc.I_hat) ? `<p><b>Your own costs, last year:</b> initial ${R(uc.I_hat)} per new policy, renewal ${R(uc.e_hat)} per policy a year${has(uc.f_hat) ? `, ${R(uc.f_hat)} per claim` : ""}. Move your assumptions above towards these if they differ much.</p>` : `<p class="note">Your own unit costs appear here after your first year: they are the best guide to what to assume.</p>`;
  const s = rs?.expense_survey, rows = s?.by_size ? Object.entries(s.by_size).filter(([, b]) => b.insurers) : [];
  const f = (x, fn) => (has(x) ? fn(x) : "–");
  const table = rows.length ? `<div class="scroll-x"><table class="cmp"><thead><tr><th>Rivals by book size</th><th>Initial</th><th>Renewal</th><th>Claim</th><th>Overhead per policy a year</th><th>Commission, % of premium</th><th>Expenses and overhead, % of premium</th><th>All costs, % of premium</th></tr></thead><tbody>
    ${rows.map(([lab, b]) => `<tr${s.own?.size_band === lab ? ' style="background:rgba(34,184,196,.1)"' : ""}><td>${lab} <span class="note">(${b.insurers} rival${b.insurers > 1 ? "s" : ""})</span></td><td>${f(b.I_hat, R)}</td><td>${f(b.e_hat, R)}</td><td>${f(b.f_hat, R)}</td><td>${f(b.overhead_per_policy_year, R)}</td><td>${f(b.commission_ratio, (x) => P(x, 0))}</td><td>${f(b.expense_ratio, (x) => P(x, 0))}</td><td><b>${f(b.cost_ratio, (x) => P(x, 0))}</b></td></tr>`).join("")}
    ${s.own ? `<tr><td><b>You</b> <span class="note">(${s.own.size_band})</span></td><td>${f(s.own.I_hat, R)}</td><td>${f(s.own.e_hat, R)}</td><td>${f(s.own.f_hat, R)}</td><td>${f(s.own.overhead_per_policy_year, R)}</td><td>${f(s.own.commission_ratio, (x) => P(x, 0))}</td><td>${f(s.own.expense_ratio, (x) => P(x, 0))}</td><td><b>${f(s.own.cost_ratio, (x) => P(x, 0))}</b></td></tr>` : ""}</tbody></table></div>
    <p class="note">Last year's averages, from the quarter you bought the survey. A small book spreads fixed costs over fewer policies, so compare with your own size band (shaded). If your price assumes much lower costs than rivals really have, expect losses.</p>`
    : `<div>${locked([{ name: "Industry expense survey", what: "What rivals really spend: initial, renewal and claim costs per policy, overhead, and commission, expenses and total costs as a share of premium, by size of book. The overall cost figure is what your price has to cover.", how: `buy it in Advanced, Research and projects (${R(rs?.fee_expense_survey ?? 100000)})` }], "Industry benchmark")}</div>`;
  return `<div class="card inner" style="margin-top:.6rem"><div class="hd"><h3>What do costs really look like?</h3></div>${mine}${table}</div>`;
}
