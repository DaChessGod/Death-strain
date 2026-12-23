// Claude-written. Decision aids for the Decisions page (Devon, 13 Dec 2026): "if we can change something on one page, we should also have
// the information needed to decide it there". A live price panel that moves with the rate-card controls, and a "Data for this decision"
// button on each pricing section that opens summarised statistics (with pointers to the page that has the detail).
import { COLORS, lineChart } from "./charts.js";
import { costBenchmark, locked } from "./decisions-tabs.js";
import { costBreakdown } from "./decisions-costs.js";
import { INCOME } from "./market.js";
import { endowmentReturn, inflationBlock } from "./decisions-growth.js";
import { $, N, P, R } from "./ui.js";

export const aidButton = (id, label = "📊 Data for this decision") => `<div class="aidwrap"><button type="button" class="ghost aidbtn" data-aid="${id}" aria-expanded="false">${label}</button><div class="aid card inner" id="aid-${id}" hidden></div></div>`;
const goto = (screen, label) => `<button type="button" class="ghost linkbtn" data-goto-page="${screen}">${label} →</button>`;
const f2 = (x) => (x == null || !isFinite(x) ? "–" : x.toFixed(2));
const AGES = [25, 35, 45, 55];

// ---------- the live price panel ----------
let live = { cover: 500000, age: 35, base: null, ctx: null, scale: 1 };

/** Rival average and cheapest rate per R1,000 a year at the four sample ages (male, 20-year term). */
export function rivalRates(mk, product = "level_term") {
  const rows = Object.values(mk?.rivals ?? {}).map((r) => r.rates?.[product]).filter(Boolean);
  if (!rows.length) return null;
  const col = (i) => rows.map((r) => r[i]);
  return { avg: AGES.map((_, i) => col(i).reduce((a, b) => a + b, 0) / rows.length), min: AGES.map((_, i) => Math.min(...col(i))), n: rows.length };
}

export function livePricePanel() {
  return `<div class="card inner live" id="live-price"><div class="hd"><h3>Your prices, live</h3><span class="note">moves as you change the margin, expenses, basis or the slider</span></div>
    <div class="live-ctl"><label>Example: male, age <select id="lp-age">${AGES.map((a) => `<option ${a === live.age ? "selected" : ""}>${a}</option>`).join("")}</select></label>
      <label>20-year term, cover <select id="lp-cover">${[250000, 500000, 1000000, 2000000].map((c) => `<option value="${c}" ${c === live.cover ? "selected" : ""}>${R(c)}</option>`).join("")}</select></label></div>
    <div id="lp-body" class="note">Calculating…</div></div>`;
}

/** Forget the last rate card, e.g. when the player switches product and the next preview is not back yet. */
export function resetLive() { live.base = null; }

/** Called with the engine's preview rates ({ages, before, after}, per R1,000 a year, male, 20-year term). */
export function updateLive(rates, ctx, scale) {
  if (rates) live.base = { before: rates.before, after: rates.after, scale: scale || 1 };
  live.ctx = ctx ?? live.ctx; live.scale = scale || 1;
  drawLive();
}
/** The premium-level slider moves the whole card by one number, so redraw at once from the last card the engine gave us. */
export function rescaleLive(scale) { live.scale = scale || 1; drawLive(); }

function drawLive() {
  const body = $("lp-body"); if (!body) return;
  live.age = +($("lp-age")?.value ?? live.age); live.cover = +($("lp-cover")?.value ?? live.cover);
  const b = live.base; if (!b) { if ($("lp-mini")) $("lp-mini").textContent = ""; return; }
  const i = AGES.indexOf(live.age), k = live.cover / 1000, ratio = live.scale / b.scale;
  const mine = b.after[i] * ratio, was = b.before[i];
  const product = live.ctx?.product ?? "level_term";
  const rr = rivalRates(live.ctx?.mk, product), money = (x) => R(x * k), mo = (x) => R((x * k) / 12);
  const d = (x, y) => (Math.abs(x - y) < 1e-9 * Math.max(1, Math.abs(y)) ? `<span class="flat">no change</span>` : `<b class="${x > y ? "up" : "dn"}">${x > y ? "+" : "−"}${P(Math.abs(x / y - 1), 1)}</b>`);
  const pos = rr ? (Math.abs(mine - rr.avg[i]) < 0.005 ? "level with the rival average" : mine < rr.min[i] ? "below the cheapest rival" : mine < rr.avg[i] ? "below the rival average" : "above the rival average") : "no rival is selling yet";
  // the same example in the bar at the bottom of the page, so it is in view wherever the player has scrolled
  if ($("lp-mini")) $("lp-mini").innerHTML = `<span class="note">Sample premium · male ${live.age}, ${R(live.cover)}</span><b>${mo(mine)} a month</b><span class="note">${d(mine, was)}</span>`;
  body.className = "";
  body.innerHTML = `<div class="live-hero"><div><div class="note">Premium for this example</div><div class="big" id="lp-premium">${mo(mine)} <small>a month</small></div><div class="note">${money(mine)} a year · ${mine.toFixed(2)} per R1,000 a year</div></div>
    <div><div class="note">Change from your current rate card</div><div class="big">${d(mine, was)}</div><div class="note">now ${mo(was)} a month</div></div>
    ${rr ? `<div><div class="note">Rivals, same example</div><div class="mini"><span>Average</span><b>${mo(rr.avg[i])}</b></div><div class="mini"><span>Cheapest</span><b>${mo(rr.min[i])}</b></div><div class="note">You are ${pos}.</div></div>` : ""}</div>
    <table class="cmp"><thead><tr><th>Rate per R1,000 a year</th>${AGES.map((a) => `<th>Age ${a}</th>`).join("")}</tr></thead><tbody>
      <tr><td>Your current card</td>${b.before.map((x) => `<td>${x.toFixed(2)}</td>`).join("")}</tr>
      <tr><td><b>With your changes</b></td>${b.after.map((x) => `<td><b>${(x * ratio).toFixed(2)}</b></td>`).join("")}</tr>
      ${rr ? `<tr><td>Rival average</td>${rr.avg.map((x) => `<td>${x.toFixed(2)}</td>`).join("")}</tr><tr><td>Cheapest rival</td>${rr.min.map((x) => `<td>${x.toFixed(2)}</td>`).join("")}</tr>` : ""}</tbody></table>
    ${product === "endowment" ? endowmentReturn(live.ctx.v, mine) : ""}
    <p class="note">Rates are what the engine would charge for a man on a 20-year ${product.replaceAll("_", " ")}. The share-of-sales line in the impact preview shows how the market would react.</p>`;
}

export function wireLive() { for (const id of ["lp-age", "lp-cover"]) $(id)?.addEventListener("change", drawLive); }

// ---------- aids ----------
const lastQ = (v, rep) => (rep ? rep : null);

function rateCardAid(c) {
  const rr = rivalRates(c.mk, c.product), t = (c.v.products[c.product] ?? Object.values(c.v.products)[0]).rates_term20;
  return `<p><b>Where your prices stand.</b> Rate per R1,000 a year for a man on a 20-year ${c.product.replaceAll("_", " ")}.</p>
    <table class="cmp"><thead><tr><th></th>${AGES.map((a) => `<th>Age ${a}</th>`).join("")}</tr></thead><tbody><tr><td>You (current card)</td>${t.male.map((x) => `<td>${x.toFixed(2)}</td>`).join("")}</tr>
    ${rr ? `<tr><td>Rival average (${rr.n})</td>${rr.avg.map((x) => `<td>${x.toFixed(2)}</td>`).join("")}</tr><tr><td>Cheapest rival</td>${rr.min.map((x) => `<td>${x.toFixed(2)}</td>`).join("")}</tr>` : ""}</tbody></table>
    ${rr ? "" : `<p class="note">No rival is selling yet, so there is no market price to compare with.</p>`}
    <p class="note">Rule of thumb: within about 10% of the rival average sells normally; well below the cheapest rival needs a lower cost base to stay profitable; well above sells little. ${goto("market", "Market page: heatmap and niche finder")}</p>`;
}

function costsAid(c) { return `${costBreakdown(c)}${costBenchmark(c.rs, c.rep)}<p class="note">Commission is a share of premium paid to the broker (first year and later years). The survey, once bought, shows what rivals pay in total. ${goto("history", "History: your own quarterly costs")}</p>`; }

function basisAid(c) {
  const t = c.tbl, ye = c.rep?.year_end, sel = $("b-table")?.value;
  const ages = t?.ages ?? [25, 35, 45, 55, 65];
  const rows = t ? Object.entries(t.tables).map(([n, x]) => `<tr${n === sel ? ' style="background:rgba(34,184,196,.1)"' : ""}><td>${n}</td>${ages.map((a) => `<td>${x.male[a][0].toFixed(1)} / ${x.male[a][1].toFixed(1)}</td>`).join("")}</tr>`).join("") : "";
  const exp = ye ? `<p><b>Your own experience (to the last year end):</b> actual ÷ expected deaths ${f2(ye.ae_count_cum)} by count, credibility ${f2(ye.credibility)}, suggested multiplier <b>${f2(ye.suggested_m)}</b>.</p>`
    : `<p class="note">Your own deaths versus the table (A/E) and a suggested multiplier appear after your first year end. Until then there is too little experience to move m.</p>`;
  return `<p><b>Death rates per 1,000, male, policy year 1 / year 5</b> for each table at entry ages ${ages.join(", ")}. Your selected table is shaded.</p>
    <div class="scroll-x"><table class="cmp"><thead><tr><th>Table</th>${ages.map((a) => `<th>Age ${a}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>
    ${exp}${locked([{ name: "Industry mortality study", what: "Pooled actual-over-expected deaths of the whole market against SA85-90, by age band and channel.", how: "research report (the money is taken, the findings are not built yet)" }], "Coming")}
    <p class="note">${goto("history", "History: A/E over time")} ${goto("model", "Model page: how the tables are used")}</p>`;
}

function multAid(c) {
  const ye = c.rep?.year_end, cur = +($("b-m")?.value ?? 1);
  const sug = ye?.suggested_m;
  return `<p><b>The multiplier m scales the table's annual death probabilities</b> q<sub>x</sub> (not the force of mortality): a death rate of 2.0 per 1,000 at m = 1.20 becomes 2.4 per 1,000, never above 1. It applies at every age and duration.</p>
    <div class="quickm"><span class="note">Set m:</span>${[0.9, 1, 1.1, 1.25, 1.5].map((m) => `<button type="button" class="ghost" data-setm="${m}">${m.toFixed(2)}${m === cur ? " ✓" : ""}</button>`).join("")}${sug ? `<button type="button" data-setm="${sug.toFixed(2)}">Use my suggested ${f2(sug)}</button>` : ""}</div>
    <p class="note">${ye ? `Suggested ${f2(sug)} comes from your A/E ${f2(ye.ae_count_cum)} weighted by credibility ${f2(ye.credibility)}.` : "A suggested value appears after your first year end."} Rough guides: a mass-market book on SA85-90 light needs about 1.1 to 1.3; a high-income, fully underwritten book about 1.0.</p>
    ${locked([{ name: "Multipliers by smoker status, occupation or weight", what: "Different mortality scales (and so different prices) for smokers and non-smokers and other visible risks, instead of one number for everyone.", how: "needs risk-class price lists: not built. Rating (Underwriting tab) already charges more for visible risk." },
      { name: "Multipliers by age band or duration", what: "Scale mortality up at older ages only, or in the first years only.", how: "later extension to the pricing basis" }], "Coming")}`;
}

function interestAid(c) {
  const rv = c.rv; if (!rv) return `<p class="note">Interest information appears once a game is running.</p>`;
  const h = rv.history, lo = Math.min(...h), hi = Math.max(...h), avg = h.reduce((a, b) => a + b, 0) / h.length;
  const labels = h.map((_, i) => `Q${i + 1}`), fc = rv.outlook;
  const chart = h.length + (fc ? fc.mean.length : 0) < 2 ? `<p class="note">The history builds up as you play quarters.</p>` : lineChart({ labels: [...labels, ...(fc ? fc.mean.map((_, i) => `+${(i + 1) / 4}y`) : [])], fmt: (v) => P(v, 1), height: 170, title: "Asset yield",
    series: [{ name: "Asset yield so far", color: COLORS.you, values: [...h, ...(fc ? Array(fc.mean.length).fill(null) : [])] },
      ...(fc ? [["Expected (model)", COLORS.teal, fc.mean], ["10th percentile", COLORS.industry, fc.p10], ["90th percentile", COLORS.industry, fc.p90]].map(([name, color, vals]) => ({ name, color, dashed: true, values: [...Array(h.length - 1).fill(null), h[h.length - 1], ...vals] })) : [])] });
  const mine = +($("b-i")?.value ?? 0.04);
  return `${earnedBlock(c, mine, "pricing")}${sensBlock(c)}<div class="mkt-grid" style="margin:.2rem 0"><div><div class="note">Your assets earn now</div><div class="big">${P(rv.asset_yield, 2)}</div></div><div><div class="note">Prime (loans)</div><div class="big">${P(rv.prime, 2)}</div></div></div>
    ${inflationBlock(rv)}
    <p>You are pricing with <b>i = ${P(mine, 2)}</b>: ${mine < rv.asset_yield ? `${P(rv.asset_yield - mine, 2)} below what your assets earn now, so the gap is a cushion if rates fall` : `at or above what your assets earn now, so a fall in rates would make the policy loss-making`}.</p>
    ${chart}
    <p class="note">Since the game began: low ${P(lo, 1)}, high ${P(hi, 1)}, average ${P(avg, 1)} (${h.length} quarters).</p>
    <details><summary><b>How the rate model works</b></summary><p class="note">The short rate follows a <b>CIR model</b>: each quarter it is pulled back towards a long-run level (${P(rv.long_run_yield - rv.asset_spread, 2)}) at speed ${rv.kappa} a year, plus a random shock that is bigger when rates are high (volatility ${rv.sigma}). Rates never go negative and drift back to normal but can stay away for years. Inflation follows the rate (long run about ${P(rv.inflation_long_run ?? 0.05, 1)}) and drives your wages, rent, head-office and medical costs and the rivals' prices; premiums and cover already sold stay fixed unless a level term policy was sold with cover that rises with inflation. Your assets earn the rate + ${P(rv.asset_spread, 2)} (long run ${P(rv.long_run_yield, 1)}); prime is the rate + 3.5%.</p>
      <p class="note">Price policies at a rate you expect to earn <b>over their whole life</b>, not today's. Reserving at a low i is prudent: it costs profit now and protects you if rates fall.</p></details>
    ${fc ? `<p class="note">The dashed fan is the model's own expectation with an 80% band, from the outlook you bought.</p>` : locked([{ name: "Rate outlook report", what: "The model's expected path for your asset yield over the next five years, with a band showing how uncertain it is.", how: `buy it in Advanced, Research and projects (${R(rv.outlook_fee)})` }], "Forecast")}
    <p class="note">${goto("model", "Model page: the interest-rate section")}</p>`;
}

function profitAid(c) {
  const pp = c.preview?.profit_point, b = pp?.before, a = pp?.after, kind = $("c-kind")?.value;
  const fmt = (x, fn) => (x == null || !isFinite(x) ? "–" : fn(x));
  const row = (k, key, fn) => (b && b.level >= 1 ? `<tr><td>${k}</td><td>${fmt(b[key], fn)}</td><td>${fmt(a?.[key], fn)}</td></tr>` : "");
  return `<p><b>Risk discount rate (RDR)</b> is the yearly return you demand on money tied up in the business, currently <b>${P((c.v.products.level_term ?? Object.values(c.v.products)[0]).criterion.rdr, 0)}</b>. A rand of profit due in ten years is worth less than one today, and RDR sets how much less. Margin, NPV and payback all use it; IRR is compared with it.</p>
    ${b && b.level >= 1 ? `<table class="cmp"><thead><tr><th>Model policy (male 40, 20 years, R500,000)</th><th>Current</th><th>With your changes</th></tr></thead><tbody>${row("Profit margin", "margin", (x) => P(x, 1))}${row("NPV", "npv", R)}${row("IRR", "irr", (x) => P(x, 1))}${row("Payback", "payback", (x) => `${x} years`)}</tbody></table>
      <p class="note">${kind === "margin" ? "Your rule is profit margin: aim for the number you set as the target." : `Your rule is ${kind}.`} Margin and NPV above target mean your price meets the rule.</p>`
      : `<p class="note">NPV, IRR and margin need a model upgrade (level 1): buy it under Advanced, Research and projects. Until then the preview shows undiscounted profit after tax only.</p>`}
    <p class="note">${goto("profit", "Profit test page: cash flows, stress tests and capital")}</p>`;
}

/** What 1 point of interest does to a model policy: premium on the pricing basis, year-10 net reserve on the reserving basis. */
const sensBlock = (c) => {
  const s = c.sens; if (!s) return `<p class="note">Working out what a point of interest does to a model policy…</p>`;
  const pct = (x, base) => (x / base - 1) * 100, sg = (x) => `${x >= 0 ? "+" : ""}${x.toFixed(1)}%`;
  return `<table class="cmp"><thead><tr><th>Model policy: male 40, 20 years, R500,000</th><th>i − 1 point</th><th>Your i</th><th>i + 1 point</th></tr></thead><tbody>
    <tr><td>Premium a year (pricing basis)</td><td>${R(s.premium[0])} (${sg(pct(s.premium[0], s.premium[1]))})</td><td>${R(s.premium[1])}</td><td>${R(s.premium[2])} (${sg(pct(s.premium[2], s.premium[1]))})</td></tr>
    <tr><td>Reserve after 10 years (reserving basis)</td><td>${R(s.reserve[0])} (${sg(pct(s.reserve[0], s.reserve[1]))})</td><td>${R(s.reserve[1])}</td><td>${R(s.reserve[2])} (${sg(pct(s.reserve[2], s.reserve[1]))})</td></tr></tbody></table>
    <p class="note">A lower i makes the premium higher (the money you collect is assumed to earn less) and the reserve bigger. The reserve is the net premium reserve, no expenses.</p>`;
};
const earnedBlock = (c, i, what) => {
  const rv = c.rv; if (!rv) return "";
  const h = rv.history, avg = h.reduce((x, y) => x + y, 0) / h.length, lr = rv.long_run_yield;
  const gap = (x) => (x >= 0 ? `${P(x, 2)} below` : `${P(-x, 2)} above`);
  return `<div class="mkt-grid" style="margin:.2rem 0"><div><div class="note">Assets earn now</div><div class="big">${P(rv.asset_yield, 2)}</div></div><div><div class="note">Long-run level</div><div class="big">${P(lr, 2)}</div></div><div><div class="note">Average earned so far</div><div class="big">${P(avg, 2)}</div></div><div><div class="note">Your ${what} i</div><div class="big">${P(i, 2)}</div></div></div>
    <p>Your i is <b>${gap(rv.asset_yield - i)}</b> what your assets earn now and <b>${gap(lr - i)}</b> the long-run level. That gap is your <b>prudence margin</b>: ${i < lr ? "you are assuming less than you expect to earn, so if rates fall within the gap you still meet your promises" : "you are assuming at least what you expect to earn, so a fall in rates would eat into profit or capital"}.</p>`;
};
function reservingInterestAid(c) {
  const rb = c.v.reserving_basis, pb = c.v.pricing_basis;
  const i = +($("r-i")?.value ?? rb.interest), pi = +($("b-i")?.value ?? pb.interest);
  return `${earnedBlock(c, i, "reserving")}${sensBlock(c)}
    <p><b>Why reserve at a lower rate than you price at.</b> Pricing is what you hope to earn over the policy's life, and you are competing for business. Reserving must hold up if things go badly, because it protects policyholders and the regulator checks it. ${i < pi ? `You reserve at ${P(i, 2)} against a pricing rate of ${P(pi, 2)}, so each reserve is a little bigger than the premium assumed: that is the usual cautious setup.` : i === pi ? "You reserve at the same rate you price at, so the reserve carries no extra caution." : `You reserve at ${P(i, 2)}, above your pricing rate of ${P(pi, 2)}: the reserve is thinner than your price assumed, which flatters profit now.`}</p>
    <p class="note">Rule of thumb: pick a rate comfortably under the long-run asset yield (${P(c.rv?.long_run_yield ?? 0, 1)}) and under what your assets earn now. A lower rate costs profit and cover today and protects you if rates fall. A change to the reserving basis takes a project to carry out. ${goto("model", "Model page: the interest-rate section")}</p>`;
}
/** The Market page's heatmap, opened beside the price-by-age-band boxes. */
function heatAid(c) {
  const m = c.mk;
  if (!m?.stats?.available) return `<p class="note">You have no industry statistics yet, so there is no heatmap. Buy an edition under Research and projects.</p>`;
  const all = m.segments, product = all.some((s) => s.product === c.product) ? c.product : all[0]?.product;
  const segs = all.filter((s) => s.product === product), bands = [...new Set(segs.map((s) => s.age_band))];
  const gaps = segs.map((s) => 1 - (s.insured_share ?? 0)), lo = Math.min(...gaps, 0), hi = Math.max(...gaps, 0.0001);
  const cell = (s) => s ? `<td style="background:rgba(34,184,196,${(0.08 + 0.85 * ((1 - (s.insured_share ?? 0) - lo) / (hi - lo || 1))).toFixed(2)})" class="${s.under_served ? "niche" : ""}" title="${N(s.adults)} adults, ${N(s.insured)} insured, average price ${s.avg_price == null ? "none yet" : s.avg_price.toFixed(2)} per R1,000">${P(s.insured_share, 0)}${s.under_served ? " ★" : ""}<div style="font-size:.7rem">${s.avg_price == null ? "no price" : "R" + s.avg_price.toFixed(2)}</div></td>` : "<td></td>";
  return `<p><b>Who holds ${product.replaceAll("_", " ")} cover</b>: age down the side, monthly income across. Each square shows the share insured and the average price per R1,000. Darker teal is a bigger gap; ★ is under-served.</p>
    <div class="scroll-x"><table class="heat"><thead><tr><th>Age</th>${INCOME.map((x) => `<th>${x.short}</th>`).join("")}</tr></thead><tbody>
    ${bands.map((b) => `<tr><td>${b}</td>${[1, 2, 3, 4, 5].map((i) => cell(segs.find((s) => s.age_band === b && s.income_band === i))).join("")}</tr>`).join("")}</tbody></table></div>
    <p class="note">From your industry statistics, so it is only as fresh as your latest edition. ${goto("market", "Market page")}</p>`;
}

const BUILD = { heat: heatAid, ratecard: rateCardAid, costs: costsAid, basis: basisAid, mult: multAid, interest: interestAid, rinterest: reservingInterestAid, profit: profitAid };
export const AID_ORDER = Object.keys(BUILD);

/** Fill (or refresh) every aid panel from the data we hold. Cheap: only open panels are drawn. */
export function fillAids(ctx) {
  for (const id of AID_ORDER) { const el = $("aid-" + id); if (el && !el.hidden) el.innerHTML = BUILD[id](ctx); }
  if (["interest", "rinterest"].some((k) => $("aid-" + k) && !$("aid-" + k).hidden)) refreshSens(ctx);
}
export function toggleAid(id, ctx) {
  const el = $("aid-" + id), btn = document.querySelector(`[data-aid="${id}"]`); if (!el) return;
  el.hidden = !el.hidden; btn?.setAttribute("aria-expanded", String(!el.hidden));
  if (!el.hidden) { el.innerHTML = BUILD[id](ctx); if (id === "interest" || id === "rinterest") refreshSens(ctx, id); }
}
let sensTimer = null;
/** Recompute the interest sensitivity from the rates typed in the form (debounced) and redraw the open interest panels. */
export function refreshSens(c, id) {
  if (!c.py) return; clearTimeout(sensTimer);
  sensTimer = setTimeout(async () => {
    const basis = (t, m, i, b) => JSON.stringify({ table: $(t)?.value ?? b.table, multiplier: +($(m)?.value ?? b.multiplier), interest: +($(i)?.value ?? b.interest) });
    try {
      c.sens = await c.py.game("interest_sensitivity", JSON.stringify((c.v.products.level_term ?? Object.values(c.v.products)[0]).assumptions), basis("b-table", "b-m", "b-i", c.v.pricing_basis), basis("r-table", "r-m", "r-i", c.v.reserving_basis));
    } catch { c.sens = null; }
    for (const k of ["interest", "rinterest"]) { const el = $("aid-" + k); if (el && !el.hidden) el.innerHTML = BUILD[k](c); }
  }, 150);
}
