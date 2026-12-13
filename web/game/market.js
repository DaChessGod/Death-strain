// Claude-written. Market screen (docs/ui-plan.md, stage 6): opportunity heatmap with a product filter and legend,
// "your position", share trend, your rates against rivals', key opportunity from the niche finder. Teal = opportunity.
import { $, F2, N, P } from "./ui.js";
import { COLORS, donut, lineChart } from "./charts.js";

const INCOME = ["1 · lowest", "2", "3", "4", "5 · highest"];
let data = null, product = null, rows = [], mine = null;

export async function showMarket(py) {
  $("mkt").innerHTML = `<p class="note">Loading…</p>`;
  const [m, log, view] = await Promise.all([py.game("market_view", 5), py.game("log"), py.game("setup_view")]);
  data = m; rows = log; mine = view.products.level_term.rates_term20;
  product ??= m.segments[0]?.product;
  draw();
}

function heat() {
  const m = data, bands = [...new Set(m.segments.map((s) => s.age_band))], gaps = m.segments.filter((s) => s.product === product).map((s) => 1 - (s.insured_share ?? 0));
  const lo = Math.min(...gaps, 0), hi = Math.max(...gaps, 0.0001);
  const cell = (s) => {
    if (!s) return `<td></td>`;
    const gap = 1 - (s.insured_share ?? 0), a = 0.08 + 0.85 * ((gap - lo) / (hi - lo || 1));
    return `<td tabindex="0" data-age="${s.age_band}" data-inc="${s.income_band}" class="${s.under_served ? "niche" : ""}" style="background:rgba(34,184,196,${a.toFixed(2)})" title="${N(s.adults)} adults, ${N(s.insured)} insured (${P(s.insured_share)}), average price ${s.avg_price == null ? "none yet" : s.avg_price.toFixed(2)} per R1,000${s.under_served ? " · under-served" : ""}">${P(s.insured_share, 0)}${s.under_served ? " ★" : ""}</td>`;
  };
  const opts = [...new Set(m.segments.map((s) => s.product))].map((p) => `<option value="${p}" ${p === product ? "selected" : ""}>${p.replaceAll("_", " ")}</option>`).join("");
  return `<div class="hd"><h3>Market heatmap</h3><label class="note" style="margin-left:auto">Product <select id="mkt-product">${opts}</select></label></div>
    <div class="scroll-x"><table class="heat"><thead><tr><th>Age band</th>${INCOME.map((x) => `<th>Income ${x}</th>`).join("")}</tr></thead><tbody>
    ${bands.map((b) => `<tr><td>${b}</td>${[1, 2, 3, 4, 5].map((i) => cell(m.segments.find((s) => s.age_band === b && s.income_band === i && s.product === product))).join("")}</tr>`).join("")}</tbody></table></div>
    <div class="legend" style="margin-top:.6rem"><span><i style="background:rgba(34,184,196,.12)"></i>Well served (many already insured)</span>
      <span><i style="background:rgba(34,184,196,.9)"></i>Gap in the market (few insured)</span><span>★ outlined = under-served and dear</span></div>
    <div id="seg-read" class="seg-read note">Hover or focus a cell for exact figures. Click it to price for that segment.</div>
    <p class="note">Cells show the share of adults already insured. Income is the population's income quintile, 1 lowest to 5 highest.</p>`;
}

function position() {
  const a = rows.at(-1);
  if (!a) return `<div class="card"><h3>Your position</h3><p class="note">Run a quarter to see your share.</p></div>`;
  return `<div class="card"><h3>Your position</h3><div style="display:flex;gap:1rem;align-items:center"><div><div class="note">Market share</div><b style="font-size:1.8rem">${P(a.market_share)}</b></div>
    <div style="margin-left:auto">${donut(a.market_share)}</div></div>
    <table><tbody><tr><td>Industry average</td><td><b>${P(a.industry_share)}</b></td></tr><tr><td>Top rival</td><td><b>${P(a.top_rival_share)}</b></td></tr></tbody></table></div>`;
}

function opportunity() {
  const s = data.under_served[0];
  return `<div class="card"><h3>🎯 <span class="teal">Key opportunity</span></h3>${s
    ? `<p>Ages ${s.age_band}, income ${s.income_band}: only ${P(s.insured_share)} insured against ${P(data.overall_insured_share)} overall, ${N(s.adults)} adults, and rivals charge more than a fair price.</p><p class="note">Consider pricing for this group.</p>`
    : `<p class="note">No segment is clearly under-served yet. Rivals have thin books early on; check again after a few quarters.</p>`}</div>`;
}

function trend() {
  if (rows.length < 2) return `<div class="card"><h3>Market share trend</h3><p class="note">Needs two or more quarters.</p></div>`;
  return `<div class="card"><h3>Market share trend</h3>${lineChart({ labels: rows.map((r) => `Y${r.year}Q${r.q}`), fmt: (v) => P(v, 0), height: 190, title: "Market share", series: [
    { name: "You", color: COLORS.you, values: rows.map((r) => r.market_share), fill: true },
    { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_share), dashed: true },
    { name: "Top rival", color: COLORS.blue, values: rows.map((r) => r.top_rival_share), dashed: true }] })}</div>`;
}

function rates() {
  const rv = Object.values(data.rivals).map((r) => Object.values(r.rates)[0]).filter(Boolean);
  const ages = data.rate_ages;
  if (!rv.length) return `<div class="card"><h3>Your rates vs rivals</h3><p class="note">No rival is selling yet.</p></div>`;
  const avg = ages.map((_, i) => rv.reduce((s, r) => s + r[i], 0) / rv.length), cheapest = ages.map((_, i) => Math.min(...rv.map((r) => r[i])));
  return `<div class="card"><div class="hd"><h3>Your rates vs rivals</h3><span class="note">male, 20-year term, per R1,000</span></div>${lineChart({ labels: ages.map((a) => "Age " + a), fmt: (v) => v.toFixed(0), height: 190, title: "Rates by age", series: [
    { name: "You", color: COLORS.you, values: mine.male }, { name: "Rival average", color: COLORS.industry, values: avg, dashed: true },
    { name: "Cheapest rival", color: COLORS.teal, values: cheapest, dashed: true }] })}</div>`;
}

function draw() {
  const m = data, f = (x) => P(x), n0 = N;
  const riv = Object.entries(m.rivals).sort((a, b) => b[1].in_force - a[1].in_force).map(([n, r]) =>
    `<tr><td>${n}</td><td>${r.products.join(", ")}</td><td>${Object.entries(r.channels).filter(([, on]) => on).map(([c]) => c).join(" + ") || "none"}</td>
     <td>${n0(r.in_force)}</td><td>${f(r.market_share)}</td><td>${Object.values(r.rates)[0]?.map((x) => x.toFixed(2)).join(" / ") ?? "–"}</td></tr>`).join("");
  $("mkt").innerHTML = `<div class="row cols-main"><div class="card">${heat()}</div><div style="display:flex;flex-direction:column;gap:1rem">${position()}${opportunity()}</div></div>
    <div class="row cols2">${trend()}${rates()}</div>
    <div class="card"><h3>Rivals</h3><div class="scroll-x"><table><thead><tr><th>Insurer</th><th>Products</th><th>Channels</th><th>Policies</th><th>Share</th><th>Rate per R1,000, ages ${m.rate_ages.join(" / ")}, 20 years</th></tr></thead><tbody>${riv}</tbody></table></div>
    <p class="note">Only what the market can see: published rates, channels and policy counts. Hidden risk is never shown.</p></div>`;
  $("mkt-product").onchange = (e) => { product = e.target.value; draw(); };
  const segOf = (td) => data.segments.find((s) => s.age_band === td.dataset.age && String(s.income_band) === td.dataset.inc && s.product === product);
  const read = (td) => { const s = td?.dataset?.age && segOf(td); if (!s) return;
    $("seg-read").innerHTML = `<b>Ages ${s.age_band}, income ${s.income_band}</b>: ${N(s.adults)} adults, ${N(s.insured)} insured (<b>${P(s.insured_share)}</b>), ${N(s.adults - s.insured)} uninsured. Average price ${s.avg_price == null ? "none yet" : s.avg_price.toFixed(2) + " per R1,000"}.${s.under_served ? ' <span class="teal">Under-served.</span>' : ""} <span class="teal">Click to price for this group →</span>`; };
  const heatEl = document.querySelector(".heat");
  heatEl.onmouseover = (e) => read(e.target.closest("td")); heatEl.onfocusin = (e) => read(e.target.closest("td"));
  heatEl.onclick = (e) => { const td = e.target.closest("td[data-age]"); if (td) document.dispatchEvent(new CustomEvent("goto", { detail: { screen: "decisions", section: "pricing", segment: segOf(td) } })); };
  heatEl.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); heatEl.onclick(e); } };
}
