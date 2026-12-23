// Claude-written (13 and 22 Dec 2026). The Research and projects tab of the Decisions page. Three sections (research reports, projects,
// your findings), filtered by category and sorted by cost or time. Every card shows what it needs, coloured by whether you have it:
// money, a team with time, and any data or earlier study. Money buys reports; actuary time does projects and digests reports.
import { locked } from "./decisions-tabs.js";
import { $, P, R, Rm } from "./ui.js";
import { tip } from "./decisions-help.js";
import { findingCard } from "./findings.js";

const money = (x) => (x == null || !isFinite(x) ? "–" : Rm(x));
export const RESEARCH = {
  industry_stats: { cat: "market", short: "Find a niche to price for (fills the Market heatmap).", name: "Industry statistics", what: "A snapshot of the whole market: who is insured, at what price, by age and income. Fills the Market page heatmap and key opportunity. It goes out of date as the market moves, so buy it again when you need a fresh one.", use: "Finding a niche to price for.", effort: "Money only; arrives next quarter.", status: "built" },
  expense_survey: { cat: "costs", short: "Set your expense and commission assumptions.", name: "Industry expense survey", what: "What rivals really spend per policy, by size of book: initial, renewal and claim costs and commission. Shows up as a benchmark on the Pricing tab.", use: "Setting your expense and commission assumptions.", effort: "Money only; arrives next quarter.", status: "built" },
  rate_outlook: { cat: "costs", short: "Choose the interest rate in your pricing basis.", name: "Interest-rate outlook", what: "The rate model's forecast of where asset yields may go: the expected path and a range. The chart appears in the Pricing basis rates panel.", use: "Choosing the interest rate in your pricing basis, and how cautious to be.", effort: "Money only; arrives next quarter.", status: "built" },
  lapse_survey: { cat: "experience", short: "Decide whether and how much to allow for lapses.", name: "Lapse survey", what: "Why people leave: lapses by cause (price rise, a cheaper rival, hardship) and by how long the policy has run.", use: "Deciding whether to allow for lapses in pricing and how much.", effort: "Money only (a larger fee); arrives next quarter.", status: "built" },
  lapse_study: { cat: "experience", short: "The lapse numbers only, at a lower price.", name: "Industry lapse study", what: "The same industry-wide lapse findings, bought at a lower price when you want only the numbers.", use: "As the lapse survey.", effort: "Money only; arrives next quarter.", status: "built" },
  mortality_study: { cat: "experience", short: "Pool with your own deaths so your multiplier is not guesswork.", name: "Industry pooled mortality data", what: "Every other insurer's policies, two years old: deaths against what your pricing table expects, by age, sex, channel, underwriting level and policy year. Large, but the market's mix is not yours.", use: "Pooled with your own data in your mortality investigation, so your multiplier is not guessed from a thin book.", effort: "Money only; arrives next quarter.", status: "built" },
  mortality_data_reinsurer: { cat: "experience", short: "Closer to your mix than industry data. Free with a treaty.", name: "Reinsurer's pooled data", what: "The books of the other insurers that cede to your reinsurer, up to last quarter. Close to your own mix, so a better guide than the industry. Free once you hold a treaty.", use: "As the industry data, with a higher relevance grade.", effort: "Needs a treaty; arrives next quarter.", status: "built" },
  broker_survey: { cat: "market", short: "Set first-year commission.", name: "Broker survey", what: "How brokers rank insurers on commission, and an estimate (with a range) of how many more clients +10% commission wins, against what it costs you. Also the commission each rival pays.", use: "Setting your first-year commission (Pricing tab). Brokers steer clients to whoever pays more.", effort: "Money; an analyst digests it for a quarter.", status: "built" },
  competitor_intel: { cat: "market", short: "See where rivals really sell, and pick a niche.", name: "Competitor intelligence", what: "Where each rival really sells (by age band and channel), their underwriting menu, commission and any factor loadings, and the age band with the fewest rival policies per head.", use: "Choosing a niche, your price by band and your underwriting menu. Shows when a rival has started pricing smokers higher.", effort: "Money; an analyst digests it for a quarter.", status: "built" },
  price_sensitivity: { cat: "market", short: "See where a price cut pays and where you can charge more.", name: "Price-sensitivity study", what: "How much your sales change when you change price, by age band, with a range. Narrows as you sell more in the band.", use: "Deciding where a price cut pays and where you can charge more.", effort: "Money; an analyst digests it for a quarter.", status: "built" },
  economic_scenarios: { cat: "costs", short: "Test your book against rate and inflation shocks.", name: "Economic scenarios", what: "Five named shocks (rates down 3 points, rates up 3 points, an inflation spike, stagflation, a recession) run through your own book: what each does to your own funds and your cover ratio.", use: "Seeing whether your long reserves on cash-like assets are a real risk, and whether to commission an asset-liability matching study.", effort: "Money, plus an analyst-quarter to digest it; arrives in a couple of quarters. Out of date after eight quarters.", status: "built" },
  reinsurance_survey: { cat: "reins", short: "Compare treaty quotes with the fair price.", name: "Reinsurance market survey", what: "What each reinsurer would quote you for the main treaty types, beside the fair price on your own estimate of your claims.", use: "Choosing which treaty to buy, and seeing how much margin you pay for it.", effort: "Money, plus an analyst-quarter to digest it. Out of date after four quarters.", status: "built" },
  mortality_data_rival: { cat: "experience", short: "Current data from one rival who may sell like you.", name: "A rival's book (consultant)", what: "One rival's whole book, up to last quarter, anonymised. Current, but only as like yours as that rival is.", use: "As the industry data. Useful when a rival sells to the same people you do.", effort: "Money only; arrives next quarter.", status: "built" },
};
const CATS = { market: "Market and rivals", costs: "Costs and economy", experience: "Deaths and lapses", pricing: "Pricing and models", products: "Products", reins: "Reinsurance", ops: "Operations" };
const TEAM_NAMES = { valuation: "Valuation", pricing: "Pricing", product: "Product" };
const ui = { tab: "reports", cat: "all", sort: "suggested", ready: false }; // kept while the form is rebuilt each quarter
let view = null, items = [], coxView = null;

/** Gate text for the factors ticked now: deaths needed for the number of terms, and growth for a refit. */
export function syncCox() {
  const c = coxView, btn = $("pr-cox"), note = $("cx-gate");
  if (!c || !btn) return;
  const ticked = [...document.querySelectorAll(".cx-f:checked")].map((x) => x.value);
  const terms = ticked.reduce((a, f) => a + c.factors[f].terms, 0);
  let need = Math.max(c.min_deaths, c.per_term * terms);
  if (c.last_deaths != null) need = Math.max(need, c.last_deaths * (1 + c.refit_growth));
  const why = !c.mortality_done ? "run your own mortality investigation first" : !ticked.length ? "tick at least one factor below" : c.queued ? "already waiting for an analyst"
    : c.have_deaths < need ? `needs ${Math.ceil(need)} deaths for ${terms} terms${c.last_deaths != null ? " (a refit needs " + Math.round(c.refit_growth * 100) + "% more than the last model)" : ""}, you have ${Math.round(c.have_deaths)}` : "";
  btn.disabled = !!why;
  if (why) btn.checked = false;
  btn.dataset.why = why;
  note.innerHTML = why ? "" : `${Math.round(c.have_deaths)} deaths for ${terms} terms.`;
}

// ---------- team time ----------
// The engine's queue (operations.run_projects): first come, first served, each team finishes so many actuary-quarters, the valuation team none in Q4.
const teamsFor = (v, kind) => v.project_info.teams_for[kind] ?? v.project_info.teams_for.default;
function simulate(v, jobs) { // jobs: [{ kind, id }] in the order the engine would queue them; returns id -> quarters until its last part is done
  const pi = v.project_info, spy = v.staffing.steps_per_year, done = {};
  let queue = [...v.project_queue.map((kind) => ({ kind })), ...jobs];
  const carry = { ...pi.carry };
  for (let n = 0; n < 24 && queue.length; n++) {
    const free = {};
    for (const [t, cap] of Object.entries(v.staffing.team_capacity)) {
      if (t === "valuation" && (v.step + n + 1) % spy === 0) { free[t] = 0; continue; }
      const total = (carry[t] ?? 0) + cap;
      free[t] = Math.floor(total + 1e-9);
      carry[t] = cap > 0 ? total - free[t] : 0;
    }
    queue = queue.filter((j) => {
      const t = teamsFor(v, j.kind).find((x) => free[x] > 0);
      if (!t) return true;
      free[t]--; if (j.id) done[j.id] = n; return false;
    });
  }
  return done;
}
const repeat = (n, kind, id) => Array.from({ length: n }, () => ({ kind, id }));
const modelUnits = (v) => { const lv = Object.values(v.products).filter((l) => l.status === "live" && l.model_level < 2).map((l) => l.model_level); return !lv.length ? 0 : Math.min(...lv) === 0 ? 1 : 2; };
const liveCount = (v) => Math.max(1, Object.values(v.products).filter((l) => l.status === "live").length);

// ---------- requirement chips ----------
const req = (cls, icon, text) => `<span class="req ${cls}"><b aria-hidden="true">${icon}</b> ${text}</span>`;
const met = (text) => req("ok", "✓", text), miss = (text) => req("no", "✗", text), warn = (text) => req("wait", "!", text);
function moneyChip(v, cost, others) {
  if (!cost) return met("No fee");
  const spare = v.free_assets - others, label = R(cost);
  if (cost <= spare) return met(`${label}: you can afford it`);
  if (cost <= v.assets - others) return warn(`${label}: eats into capital you must hold`);
  return miss(`${label}: you do not have it`);
}
function teamChip(v, kind, quarters, extra = 0) {
  const teams = teamsFor(v, kind), list = teams.map((t) => TEAM_NAMES[t].toLowerCase());
  const names = list.length > 1 ? `${list.slice(0, -1).join(", ")} or ${list.at(-1)}` : list[0], Names = names[0].toUpperCase() + names.slice(1);
  if (!teams.some((t) => v.staffing.team_capacity[t] > 0)) return miss(`Needs a ${names} actuary (hire in Staffing)`);
  if (quarters == null) return miss(`${Names} team is backed up for years`);
  const total = quarters + 1 + extra;
  if (quarters === 0) return met(`${Names} team has time: ${extra ? `ready in ${total} quarters` : "done this quarter"}`);
  return warn(`${Names} team is busy: ready in ${total} quarters`);
}

// ---------- the cards ----------
const card = (id, tab, cat, head, use, detail, extra = "", cls = "") => `<article class="rx ${cls}" data-id="${id}" data-tab="${tab}" data-cat="${cat}">
  <label class="rx-head">${head}</label><div class="rx-meta"><span class="rx-cat">${CATS[cat]}</span></div>
  <div class="rx-use">${use}</div><div class="rx-req"></div>${extra}<details><summary>More</summary>${detail}</details></article>`;
const tick = (attrs, name) => `<input type="checkbox" ${attrs}><b>${name}</b>`;

function reportItems(v) {
  const a = v.adv_info, bought = v.research_bought ?? {}, waiting = new Set(v.reports_waiting ?? []);
  return v.choices.research.map((r) => {
    const x = RESEARCH[r] ?? { name: r.replaceAll("_", " "), what: "", use: "", cat: "market", short: "" };
    const needsTreaty = r === "mortality_data_reinsurer" && !v.has_treaty, fee = a.fees[r];
    const split = fee && fee > a.base_fees[r] ? `<p>The fee is ${R(a.base_fees[r])} plus ${P(a.fee_scale, 1)} of your yearly premium.</p>` : "";
    const own = bought[r] != null && !waiting.has(r);
    return { id: r, cost: fee, jobs: [{ kind: "report", id: r }], el: () => document.querySelector(`.research[value="${r}"]`),
      blocked: waiting.has(r) ? "Already waiting for an analyst" : needsTreaty ? "Needs a reinsurance treaty first" : "", status: own ? "Bought before: buy again for a fresh edition" : "",
      html: card(r, "reports", x.cat, tick(`class="research" value="${r}" ${waiting.has(r) || needsTreaty ? "disabled" : ""}`, x.name), x.short,
        `<p>${x.what}</p><p><b>Useful for:</b> ${x.use}</p>${split}<p>An analyst has to digest it: one actuary-quarter from the pricing or valuation team, the same people who reprice and value.</p>`, "", own ? "owned" : "") };
  });
}

// ---------- product launches (engine/deathstrain/launches.py) ----------
const STAGES = [["design", "Design"], ["filing", "Filing"], ["approval", "Regulator"], ["ready", "Ready"]];
const have = (q) => (q.have == null ? "no capital needed yet" : q.key === "fee" ? R(q.have) : q.key === "cover" ? q.have.toFixed(2) : q.have);
const needText = (q) => (q.key === "fee" ? R(q.need) : q.need);
const requirement = (q) => (q.ok ? met : miss)(q.key === "status" || q.key === "one" ? q.label : `${q.label}: needs ${needText(q)}, have ${have(q)}`);
const quarters = (n) => `${n} quarter${n === 1 ? "" : "s"}`;

function launchItem(v, p) {
  const id = `launch-${p.code}`, staff = p.staff.length > 1 ? "a product and a valuation actuary" : "a product actuary";
  const rules = `<p>${p.what}</p><p><b>Fee</b> ${R(p.fee)}, half when you start and half when it is filed. <b>Design</b> ${p.design} actuary-quarters, with ${staff} on the staff. <b>Regulator</b> ${quarters(p.approval)}. <b>Capital</b> a cover ratio of ${p.cover} after each half of the fee. <b>Upkeep</b> ${R(p.upkeep)} a year for systems, compliance and product review, once on sale as a second or later product. One launch at a time. A new product is trusted less than your company for its first year.</p>`;
  const use = p.what.split(/(?<=\.)\s/)[0];
  if (!p.stage) {
    return { id, cost: p.fee / 2, jobs: repeat(p.design, "launch", id), after: p.approval + 1, kind: "launch", el: () => document.querySelector(`.pr-launch[value="${p.code}"]`),
      blocked: p.ok ? "" : p.why, listed: true, // the card already lists what is missing
      html: card(id, "projects", "products", tick(`class="pr-launch" value="${p.code}" ${p.ok ? "" : "disabled"}`, `Launch ${p.name}`), use, rules,
        `<div class="rx-extra">${p.requirements.map(requirement).join(" ")}<span class="note">On sale ${quarters(p.earliest + 1)} after you start, if your team is free.</span></div>`) };
  }
  const at = STAGES.findIndex(([s]) => s === p.stage);
  const line = STAGES.map(([, name], i) => (i < at ? met(name) : i === at ? warn(`${name}: now`) : req("done", "○", name))).join(" ");
  const when = p.stage === "ready" ? "Approved. Set its prices on the Pricing tab, then put it on sale." : `Can be on sale from <b>${p.ready_label}</b>${p.stage === "approval" ? "" : " if nothing holds it up"}.`;
  const progress = p.stage === "design" ? ` ${p.design - p.design_left} of ${p.design} actuary-quarters done.` : "";
  const extra = `<div class="rx-extra">${line}<span class="note">${when}${progress} Fees paid: ${R(p.paid)}.</span>${p.hold ? miss(p.hold) : ""}
    ${p.can_cancel ? `<label class="inline"><input class="pr-cancel" type="checkbox" value="${p.code}"> Cancel this launch (what you paid is lost; the rest of the fee is saved)</label>` : ""}</div>`;
  const ready = p.stage === "ready";
  return { id, inflight: true, el: () => document.querySelector(ready ? `.pr-sell[value="${p.code}"]` : `.pr-cancel[value="${p.code}"]`),
    html: card(id, "projects", "products", ready ? tick(`class="pr-sell" value="${p.code}"`, `Start selling ${p.name}`) : `<b>${p.name}: being launched</b>`, use, rules, extra) };
}
document.addEventListener("change", (e) => { // one launch at a time
  if (e.target.matches?.(".pr-launch") && e.target.checked) for (const x of document.querySelectorAll(".pr-launch:checked")) if (x !== e.target) x.checked = false;
}, true);

function projectItems(v) {
  const g = v.programmes, c = g.campaign, rn = g.renegotiation, m = v.alm, gates = v.gates ?? {}, q = new Set(v.project_queue);
  const out = [];
  const study = (id, elId, kind, cat, name, use, detail, gate, ranBefore) => out.push({ id, jobs: [{ kind, id }], el: () => $(elId),
    blocked: q.has(kind) ? "Already waiting for an analyst" : gate?.ok ? "" : gate?.why ?? "", gateText: gate?.ok ? "Data gate met" : "", status: ranBefore ? "Done before: run again to update" : "",
    html: card(id, "projects", cat, tick(`id="${elId}" ${gate?.ok && !q.has(kind) ? "" : "disabled"}`, name), use, detail) });
  study("mort", "pr-mort", "own_mortality_study", "experience", "Own mortality investigation", "Shows if your prices are right for the deaths you are seeing.",
    "<p>Compares your actual deaths with what your pricing table expects, by age, sex, channel, underwriting level and policy year, with a range for each. Your data's weight grows with expected deaths, so early on the answer leans on pooled external data. Buy external data first for a better answer.</p>",
    gates.own_mortality_study, (v.finding_steps ?? {}).own_mortality_study != null);
  study("lapse", "pr-lapse", "own_lapse_study", "experience", "Own lapse investigation", "Shows how price-sensitive your policyholders are.",
    "<p>Counts the lapses on your own book in the last year, tests whether you lose more where your price is above the cheapest on the market, and blends the answer with industry lapse rates.</p>",
    gates.own_lapse_study, (v.finding_steps ?? {}).own_lapse_study != null);
  out.push({ id: "retention", toggle: true, el: () => $("pr-ret"), running: v.retention_programme.cost,
    html: card("retention", "projects", "experience", tick(`id="pr-ret" ${v.retention_programme.on ? "checked" : ""}`, "Retention programme"),
      `Cuts lapses by about ${Math.round(v.retention_programme.cut * 100)}%.`, `<p>Service calls and win-back offers to policyholders who are about to leave, mostly the price-driven ones. Runs until you untick it. Needs no actuary time.</p>`) });
  const units = modelUnits(v);
  out.push({ id: "model", jobs: repeat(units, "model_upgrade", "model"), el: () => $("pr-model"), blocked: !units ? "Every live product is at the top level" : q.has("model_upgrade") ? "Already waiting for an analyst" : "",
    html: card("model", "projects", "pricing", tick(`id="pr-model" ${units && !q.has("model_upgrade") ? "" : "disabled"}`, "Model upgrade"), "Unlocks more of the profit test.",
      `<p>Level 0 to 1 gives the full profit test with NPV, IRR and margin (one actuary-quarter). Level 1 to 2 adds stress tests and capital (two).</p>`) });
  const boxes = Object.entries(v.cox.factors).map(([f, sp]) => `<label class="inline" data-tip="${tip("<b>" + sp.name + "</b><p>" + sp.how + "</p><p>Levels: " + sp.levels.map((l) => l[1]).join(", ") + ".</p>")}"><input class="cx-f" type="checkbox" value="${f}"> ${sp.name}</label>`).join("");
  out.push({ id: "cox", jobs: repeat(2, "cox_model", "cox"), el: () => $("pr-cox"), blocked: () => $("pr-cox")?.dataset.why ?? "", gateText: "Data gate met",
    html: card("cox", "projects", "pricing", tick(`id="pr-cox" disabled`, "Build a Cox model"), "Measures how much each trait changes death rates on your book.",
      `<p>Fits your own policies with age as the time scale and gives a hazard ratio, range and p-value for each factor level. Two actuary-quarters. Needs your own mortality investigation and about ten deaths per fitted term. Fewer traits collected means a cheaper medical but less to price on.</p>`,
      `<div class="rx-extra"><span class="note">Factors to test:</span> ${boxes} <span class="note" id="cx-gate"></span></div><div id="tr-pins-factors"></div>`) });
  if (v.cox.have_model) out.push({ id: "factor", jobs: repeat(liveCount(v), "factor_pricing", "factor"), el: () => $("pr-factor"), blocked: v.cox.pricing_queued ? "Already waiting for an analyst" : "", status: v.cox.active ? "Currently on" : "Not on yet",
    html: card("factor", "projects", "pricing", tick(`id="pr-factor" ${v.cox.pricing_queued ? "disabled" : ""}`, "Price by factor"), "Charge each group what it costs: smokers more, non-smokers less.",
      `<p>One pricing actuary-quarter for each live product. Loadings are a multiple of the standard premium (1.00 is no change), made neutral on your current book, so the average price does not rise. Rivals that do not load smokers will win them.</p>`,
      `<div class="rx-extra grid">${loadingRows(v)}</div>${v.cox.active ? `<label class="inline"><input id="pr-factor-off" type="checkbox"> Stop pricing by factor</label>` : ""}`) });
  for (const p of v.launchable ?? []) out.push(launchItem(v, p));
  out.push({ id: "alm", jobs: [{ kind: "alm_study", id: "alm" }], el: () => $("pr-alm"), blocked: m.queued ? "Already waiting for an analyst" : gates.alm_study?.ok ? "" : gates.alm_study?.why ?? "", gateText: "Scenario report in hand", status: m.have_study ? "Done before: run again to update" : "",
    html: card("alm", "projects", "costs", tick(`id="pr-alm" ${gates.alm_study?.ok && !m.queued ? "" : "disabled"}`, "Asset-liability matching study"), "Compares cash and matched assets on capital, yield and a rate fall.",
      `<p>Your reserves are long promises (about ${m.duration.toFixed(1)} years${m.measured ? "" : ", a default until your first year end"}) but your assets are cash-like. If rates fall, the reserves grow and the assets do not. A <b>matched</b> strategy hedges about ${P(m.hedge, 0)} of that gap, which cuts the interest-rate part of your SCR (now ${R(m.interest_scr)}), and costs about ${P(m.giveup, 1)} a year of yield.</p>`,
      `<label class="rx-extra">Asset strategy <select id="pr-strategy"><option value="cash" ${m.strategy === "cash" ? "selected" : ""}>Cash-like (current yield)</option><option value="matched" ${m.strategy === "matched" ? "selected" : ""} ${m.have_study ? "" : "disabled"}>Matched to reserves${m.have_study ? "" : " (needs the study)"}</option></select></label><div id="tr-pins-alm"></div>`) });
  const effect = {
    automated_uw: ["Saves underwriter time, so fewer lost sales.", `Simplified applications need no underwriter time and full ones ${P(g.uw_cut, 0)} less.`],
    claims_management: [`Recovers about ${P(g.recover, 0)} of early claims.`, `Investigates claims in the first ${g.claims_years} policy years. Brokers dislike repudiations, so awareness fades a little faster while it runs.`],
    digital_platform: [`Raises direct reach among people under ${g.digital_age}.`, `Direct reach up ${P(g.digital_reach, 0)} for them. Pays when direct is your main channel for younger buyers.`],
  };
  for (const x of g.items) out.push({ id: x.key, cost: x.build, running: x.run, jobs: [{ kind: x.key, id: x.key }], el: () => document.querySelector(`.pr-prog[value="${x.key}"]`),
    blocked: x.queued ? "Already waiting for an analyst" : "", status: x.live ? "Running" : "", live: x.live,
    html: card(x.key, "projects", x.key === "digital_platform" ? "market" : "ops", tick(`class="pr-prog" value="${x.key}" ${x.live || x.queued ? "disabled" : ""}`, x.name), effect[x.key][0],
      `<p>${effect[x.key][1]}</p><p>${R(x.build)} to build, then ${R(x.run)} a year while you keep it.</p>`, "", x.live ? "owned" : "") });
  out.push({ id: "reneg", jobs: [{ kind: "treaty_renegotiation", id: "reneg" }], el: () => $("pr-reneg"), blocked: rn.queued ? "Already waiting for an analyst" : rn.ok ? "" : rn.why, gateText: "Study and treaty in place",
    html: card("reneg", "projects", "reins", tick(`id="pr-reneg" ${rn.ok && !rn.queued ? "" : "disabled"}`, "Renegotiate your treaties"), "Re-quote on your own experience. It can go either way.",
      `<p>Each reinsurer re-quotes your running treaties on today's book and your credible experience. Good underwriting lowers the price; bad experience raises it.</p>`) });
  out.push({ id: "campaign", jobs: [{ kind: "brand_campaign", id: "campaign" }], el: () => $("pr-campaign"), amount: true, blocked: c.queued ? "Already waiting for an analyst" : "",
    html: `<article class="rx" data-id="campaign" data-tab="projects" data-cat="market"><div class="rx-head"><b>Brand campaign</b></div><div class="rx-meta"><span class="rx-cat">${CATS.market}</span></div>
      <div class="rx-use">A one-off spend that lifts awareness, then fades.</div><div class="rx-req"></div>
      <label class="rx-extra">Spend (${Rm(c.min)} to ${Rm(c.max)}, 0 for none) <input id="pr-campaign" type="number" step="500000" min="0" max="${c.max}" value="0" ${c.queued ? "disabled" : ""}></label>
      <details><summary>More</summary><p>Your awareness is ${P(c.awareness, 0)}; R${(c.b0 / 1e6).toFixed(0)}m would close about 63% of the gap to 100%. It takes a quarter to land.</p></details></article>` });
  return out;
}

const loadingRows = (v) => {
  const c = v.cox, found = v.findings.find((f) => f.key === "cox_model"), sug = found?.use?.prefill?.loadings ?? {}, act = c.active?.loadings ?? {};
  const names = (f, lv) => Object.fromEntries(c.factors[f].levels.map(([val, lab]) => [String(val), lab]))[lv] ?? lv;
  const keys = Object.entries({ ...sug, ...Object.fromEntries(Object.entries(act).filter(([f]) => !(f in sug))) });
  return keys.flatMap(([f, t]) => Object.entries(t).map(([lv, x]) => `<label><span>${c.factors[f].name}: ${names(f, lv)}</span> <input class="fl-in" data-f="${f}" data-v="${lv}" type="number" step="0.01" min="0.5" max="3" value="${act[f]?.[lv] ?? x}"></label>`)).join("");
};

export function projectsPanel(v) {
  view = v; coxView = v.cox;
  items = [...reportItems(v), ...projectItems(v)];
  items.forEach((it, i) => { it.order = i; });
  const found = v.findings ?? [];
  const tab = (id, name, n) => `<button type="button" class="rx-tab" data-rx-tab="${id}">${name} <span class="rx-n">${n}</span></button>`;
  const count = (t) => items.filter((i) => i.html.includes(`data-tab="${t}"`)).length;
  const cats = ["all", ...Object.keys(CATS)].map((c) => `<button type="button" class="rx-chip" data-rx-cat="${c}">${c === "all" ? "All" : CATS[c]}</button>`).join("");
  return `<div class="info rx-intro"><b>Research</b> costs money and tells you things. <b>Projects</b> change things. Both take actuary time, so hire actuaries (Staffing) to do more each quarter. Colours show what you have: <span class="req ok"><b>✓</b> met</span> <span class="req wait"><b>!</b> possible, with a catch</span> <span class="req no"><b>✗</b> missing</span></div>
    <div class="rx-status" id="rx-status"></div>
    <div class="rx-tabs">${tab("reports", "Research reports", count("reports"))}${tab("projects", "Projects", count("projects"))}${tab("findings", "Your findings", found.length)}</div>
    <div class="rx-bar" id="rx-bar"><div class="rx-chips">${cats}</div>
      <label class="inline">Sort by <select id="rx-sort"><option value="suggested">Ready first</option><option value="cheap">Cost: low to high</option><option value="dear">Cost: high to low</option><option value="quick">Time: quickest first</option><option value="name">Name</option></select></label>
      <label class="inline"><input id="rx-ready" type="checkbox"> Only what I can start now</label></div>
    <div class="rx-grid" id="rx-grid">${items.map((i) => i.html).join("")}</div>
    <p class="note" id="rx-empty" hidden>Nothing matches these filters.</p>
    <div id="rx-findings" hidden>${found.length ? found.map((f) => findingCard(f, { now: v.step })).join("") : `<p class="note">Nothing yet. Reports and studies put what they found here.</p>`}</div>
    <div id="rx-locked">${locked([{ name: "In-house research analyst", what: "A hired analyst who produces reports instead of buying them.", how: "planned as a hire on Staffing" }])}</div>`;
}

// ---------- live state ----------
const cardOf = (it) => document.querySelector(`#rx-grid .rx[data-id="${it.id}"]`);
const ticked = (it) => { const el = it.el(); if (!el) return false; return it.amount ? parseFloat(el.value) > 0 : it.toggle ? false : el.checked; };
const costNow = (it) => (it.amount ? parseFloat(it.el()?.value) || 0 : it.cost ?? 0);

/** Recolour every card for what is ticked now. `draft` is the Decisions draft, whose reprices and basis changes use the same teams. */
export function syncResearch(v, draft = {}) {
  if (!v || !$("rx-grid")) return;
  const early = [];
  if (!v.first_set_up) {
    Object.keys(draft.products ?? {}).forEach(() => early.push({ kind: "reprice" }));
    if (draft.pricing_basis && !draft.products) early.push({ kind: "pricing_basis" });
    if (draft.reserving_basis) early.push({ kind: "reserving_basis" });
  }
  // the engine queues launches, then studies, models, programmes and last the reports
  const order = (it) => (it.kind === "launch" ? 0 : it.jobs?.[0]?.kind === "report" ? 2 : 1);
  const queued = (extra) => simulate(v, [...early, ...items.filter((i) => i.jobs && (i === extra || ticked(i))).sort((a, b) => order(a) - order(b) || a.order - b.order).flatMap((i) => i.jobs)]);
  const chosen = items.filter(ticked), spent = chosen.reduce((a, i) => a + costNow(i), 0);
  for (const it of items) {
    const el = cardOf(it); if (!el) continue;
    const blocked = typeof it.blocked === "function" ? it.blocked() : it.blocked;
    const on = ticked(it), cost = costNow(it), others = spent - (on ? cost : 0), chips = [];
    let eta = 0, short = false;
    if (!it.live && !it.inflight) {
      if (it.amount && !cost) chips.push(met("Choose a spend below"));
      else { chips.push(moneyChip(v, cost, others)); short = cost > v.assets - others; }
      if (it.running) chips.push(req("wait", "↻", `then ${R(it.running)} a year`));
      if (it.jobs?.length) {
        const q = queued(it)[it.id];
        eta = q == null ? 99 : q + (it.after ?? 0);
        chips.push(teamChip(v, it.jobs[0].kind, q, it.after ?? 0));
        short ||= !teamsFor(v, it.jobs[0].kind).some((t) => v.staffing.team_capacity[t] > 0);
      }
    }
    if (blocked && !it.listed) chips.push(miss(blocked)); else if (it.gateText) chips.push(met(it.gateText));
    if (it.status) chips.push(req("done", "●", it.status));
    el.querySelector(".rx-req").innerHTML = chips.join("");
    el.classList.toggle("ticked", on);
    el.dataset.cost = cost || it.running || 0; el.dataset.eta = eta; el.dataset.ready = blocked || short || it.live ? 0 : 1;
  }
  const after = queued(null), cap = v.staffing.team_capacity;
  const teams = Object.entries(TEAM_NAMES).map(([t, n]) => `<span class="${cap[t] > 0 ? "" : "rx-zero"}">${n} <b>${cap[t].toFixed(1)}</b></span>`).join("");
  const waiting = v.project_queue.length + chosen.filter((i) => i.jobs?.length && after[i.id] > 0).length;
  $("rx-status").innerHTML = `<div><span class="note">Spare capital</span><b class="${v.free_assets >= 0 ? "teal" : "dn"}">${money(v.free_assets)}</b><span class="note">above what you must hold</span></div>
    <div><span class="note">Ticked here</span><b>${chosen.length}</b><span class="note">${spent ? `${R(spent)} this quarter` : "no fees"}</span></div>
    <div><span class="note">Team time a quarter</span><span class="rx-teams">${teams}</span><span class="note">${(v.step + 1) % v.staffing.steps_per_year === 0 ? "Q4: valuation is on the year end" : "1.0 is one project a quarter"}</span></div>
    <div><span class="note">Will be left waiting</span><b class="${waiting ? "amber" : ""}">${waiting}</b><span class="note">${v.project_queue.length ? (v.queue_names ?? v.project_queue).map((x) => (RESEARCH[x]?.name ?? x.replaceAll("_", " "))).join(", ") : "queue is empty now"}</span></div>`;
}

/** Show a section, filtered and sorted as chosen. Re-sorts only when asked, so cards do not jump while you tick them. */
export function showResearch(tab) {
  if (tab) ui.tab = tab;
  const grid = $("rx-grid"); if (!grid) return;
  const key = { suggested: (a, b) => b.dataset.ready - a.dataset.ready, cheap: (a, b) => a.dataset.cost - b.dataset.cost, dear: (a, b) => b.dataset.cost - a.dataset.cost,
    quick: (a, b) => b.dataset.ready - a.dataset.ready || a.dataset.eta - b.dataset.eta, name: (a, b) => a.querySelector(".rx-head b").textContent.localeCompare(b.querySelector(".rx-head b").textContent) }[ui.sort];
  const cards = items.map(cardOf).filter(Boolean);
  [...cards].sort(key).forEach((el) => grid.appendChild(el));
  let shown = 0;
  for (const el of cards) {
    el.hidden = el.dataset.tab !== ui.tab || (ui.cat !== "all" && el.dataset.cat !== ui.cat) || (ui.ready && el.dataset.ready !== "1" && !el.classList.contains("ticked"));
    if (!el.hidden) shown++;
  }
  const listing = ui.tab !== "findings";
  grid.hidden = !listing; $("rx-bar").hidden = !listing; $("rx-findings").hidden = listing;
  $("rx-empty").hidden = !listing || shown > 0;
  const present = new Set(cards.filter((c) => c.dataset.tab === ui.tab).map((c) => c.dataset.cat));
  document.querySelectorAll("[data-rx-cat]").forEach((b) => { b.hidden = b.dataset.rxCat !== "all" && !present.has(b.dataset.rxCat); b.setAttribute("aria-pressed", String(b.dataset.rxCat === ui.cat)); });
  document.querySelectorAll("[data-rx-tab]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.rxTab === ui.tab)));
  $("rx-sort").value = ui.sort; $("rx-ready").checked = ui.ready;
}
export function wireResearch(form) {
  if (form.dataset.rx) return;
  form.dataset.rx = "1";
  form.addEventListener("click", (e) => {
    const t = e.target.closest("[data-rx-tab]"); if (t) { ui.cat = "all"; showResearch(t.dataset.rxTab); return; }
    const c = e.target.closest("[data-rx-cat]"); if (c) { ui.cat = c.dataset.rxCat; showResearch(); }
  });
  form.addEventListener("change", (e) => {
    if (e.target.id === "rx-sort") { ui.sort = e.target.value; showResearch(); }
    if (e.target.id === "rx-ready") { ui.ready = e.target.checked; showResearch(); }
  });
}
