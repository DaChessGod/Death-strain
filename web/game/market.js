// Claude-written. Market screen (docs/ui-plan.md, stage 6): opportunity heatmap with a product filter and legend,
// "your position", share trend, your rates against rivals', key opportunity from the niche finder. Teal = opportunity.
import { $, F2, N, P } from "./ui.js";
import { COLORS, donut, lineChart } from "./charts.js";
import { relayoutTour, startTour, tourActive, tourText } from "./tour.js";

// Income bands are monthly personal income including grants (data/*/a_pop_inc_cutoffs.csv, 2025 rand), not quintiles:
// the share of Gauteng adults in each band is very uneven. Keep these in step with that file.
export const INCOME = [
  { name: "Under R1,000", short: "< R1k", range: "under R1,000 a month", share: 0.47, hint: "no income or a grant only" },
  { name: "R1,000 – R4,999", short: "R1k–5k", range: "R1,000 to R4,999 a month", share: 0.23, hint: "low income" },
  { name: "R5,000 – R11,999", short: "R5k–12k", range: "R5,000 to R11,999 a month", share: 0.14, hint: "lower middle income" },
  { name: "R12,000 – R29,999", short: "R12k–30k", range: "R12,000 to R29,999 a month", share: 0.099, hint: "upper middle income" },
  { name: "R30,000 and over", short: "R30k+", range: "R30,000 or more a month", share: 0.063, hint: "high income" },
];
const incomeOf = (b) => INCOME[b - 1];
const productName = (p) => String(p ?? "").replaceAll("_", " ");
let data = null, product = null, rows = [], mine = null;

export async function showMarket(py) {
  $("mkt").innerHTML = `<p class="note">Loading…</p>`;
  const [m, log, view] = await Promise.all([py.game("market_view", 5), py.game("log"), py.game("setup_view")]);
  data = m; rows = log; mine = view.products.level_term.rates_term20;
  product ??= m.segments[0]?.product;
  draw();
}

/** A made-up share trend for the tour: a newcomer that starts small, overtakes the industry average and nears the top rival. */
function exampleTrend() {
  const labels = ["Y1Q1", "Y1Q2", "Y1Q3", "Y1Q4", "Y2Q1", "Y2Q2", "Y2Q3", "Y2Q4"];
  return lineChart({ labels, fmt: (v) => P(v, 0), height: 150, title: "Example market share (illustration)", series: [
    { name: "You (example)", color: COLORS.you, values: [0.01, 0.025, 0.045, 0.07, 0.095, 0.115, 0.13, 0.14], fill: true },
    { name: "Industry average", color: COLORS.industry, values: [0.08, 0.08, 0.08, 0.08, 0.079, 0.078, 0.077, 0.077], dashed: true },
    { name: "Top rival", color: COLORS.blue, values: [0.3, 0.29, 0.28, 0.27, 0.26, 0.25, 0.24, 0.23], dashed: true }] });
}

/** The guided tour of this page: one element at a time, ending with a pointer to Decisions. */
export function replayMarketTour() {
  if (!data) return;
  const s = data.under_served[0], prod = productName(product);
  const toDecisions = () => document.dispatchEvent(new CustomEvent("goto", { detail: { screen: "decisions" } }));
  const cell = data.segments.find((x) => x.age_band === "40-49" && x.income_band === 1 && x.product === product);
  startTour({ id: "market", steps: [
    { target: "#m-heatcard", place: "right", title: "Read the heatmap", body: tourText({
      look: `Each square is a group of adults: <b>age</b> down the side, <b>monthly income</b> across the top. The number is the share who already hold <b>${prod}</b> cover.
        <ul><li><b>Darker teal</b> = a bigger gap: fewer people insured.</li><li><b>★</b> = a gap where rivals are not pricing far below a fair price, so you could compete and still profit.</li></ul>` }) },
    { target: "#m-heatcard", place: "right", title: "Try a square", body: tourText({
      look: "The strip under the map shows exact figures for the square you point at." }),
      task: { text: "Click the <b>40–49</b> row, <b>Under R1,000</b> column.", on: 'td[data-age="40-49"][data-inc="1"]',
        done: () => cell ? `${N(cell.adults - cell.insured)} of the ${N(cell.adults)} adults here hold no cover: that is your potential market. The square is pinned. Click it again to unpin.` : "Pinned. Click it again to unpin." } },
    { target: "#mkt-product", title: "The product menu", body: tourText({
      look: "This menu switches the map to another product.", note: "Today you sell only level term. Each product you launch later appears here with its own map." }) },
    { target: "#m-opp", title: "Your team's key opportunity", body: tourText({
      look: s ? `Your analysts flagged the best gap: adults aged <b>${s.age_band}</b> earning <b>${incomeOf(s.income_band).range}</b>.`
              : "Your analysts scan the map for a group that is under-insured and not already undercut. None stands out yet: rivals have thin books early on.",
      act: "Treat it as a lead: can you serve this group at a profit?",
      note: "It comes from your <b>industry statistics</b>. The first edition is free; a fresh one costs R150k (Decisions, Research). Planned, not built: consumer research and a research analyst." }) },
    { target: "#m-pos", title: "Your position", body: tourText({
      look: "Your share of all policies in force, beside the <b>industry average</b> and the <b>top rival</b>.", note: "It stays empty until you have sold something." }) },
    { target: "#m-trend", title: "Market share over time", body: tourText({
      look: `One point a quarter. <b>You</b> are the solid line; the <b>industry average</b> and <b>top rival</b> are dashed.
        <ul><li><b>Above the average</b>: you are winning customers.</li><li><b>Flat</b>: rivals are matching you.</li><li><b>Falling</b>: you are losing business, usually on price or reach.</li></ul>`,
      note: rows.length < 2 ? "Yours is empty until you have played two quarters. An example, not your data:" : "An example of the three lines, not your data:", extra: exampleTrend() }) },
    { target: "#m-rates", title: "Your prices against rivals", body: tourText({
      look: `What each of you charges a year per R1,000 of cover, by buyer age. <b>You</b> are solid; the <b>rival average</b> and <b>cheapest rival</b> are dashed.
        <ul><li><b>Below the cheapest line</b>: wins sales, but can lose money on each policy.</li><li><b>Far above</b>: more profit per policy, few sales.</li></ul>` }) },
    { target: "#m-rivals", title: "The rivals", body: tourText({
      look: "Who you compete with. <b>Incumbents</b> arrive with books of policies; <b>start-ups</b> open the same day as you. You only see what the market sees." }),
      task: { text: "Point at the <b>Rate per R1,000</b> heading, far right.", on: "#m-rivals th:last-child", event: "mouseover", done: "Every heading explains itself when you point at it." } },
    { target: null, title: "That is the Market page", body: tourText({
      look: "You know where the gaps are and who you are up against.", act: "Go to <b>Decisions</b> to set up pricing, marketing, distribution and staff.", note: "Replay this tour any time from the Page tour button." }),
      actions: [{ label: "Go to Decisions →", run: toDecisions }, { label: "Stay on this page", ghost: true }] },
  ] });
}

function statsBanner() {
  const st = data.stats, fee = "R" + N(st.fee ?? 150000);
  const buy = `<button class="ghost" data-buy-stats style="padding:.15rem .6rem;margin-left:.5rem">Buy a fresh edition (${fee}) →</button>`;
  if (!st.available) return `<div class="info" id="m-stats">You have no industry statistics yet, so the heatmap cannot show who is insured. ${buy}</div>`;
  const months = Math.round(st.age_years * 12);
  return `<div class="note" id="m-stats" style="margin:.2rem 0 .6rem">Industry statistics: ${months === 0 ? "<b>up to date</b>" : `<b>${months} month${months === 1 ? "" : "s"} old</b>. The map and the key opportunity stay as they were until you buy a fresh edition`} (first edition free, then ${fee} each).${buy}</div>`;
}

function heat() {
  if (!data.stats.available) return `<div class="hd"><h3>Market heatmap</h3></div>${statsBanner()}`;
  const m = data, bands = [...new Set(m.segments.map((s) => s.age_band))], gaps = m.segments.filter((s) => s.product === product).map((s) => 1 - (s.insured_share ?? 0));
  const lo = Math.min(...gaps, 0), hi = Math.max(...gaps, 0.0001);
  const cell = (s) => {
    if (!s) return `<td></td>`;
    const gap = 1 - (s.insured_share ?? 0), a = 0.08 + 0.85 * ((gap - lo) / (hi - lo || 1));
    return `<td tabindex="0" data-age="${s.age_band}" data-inc="${s.income_band}" class="${s.under_served ? "niche" : ""}" style="background:rgba(34,184,196,${a.toFixed(2)})" title="Ages ${s.age_band}, ${incomeOf(s.income_band).range}: ${N(s.adults)} adults, ${N(s.insured)} insured (${P(s.insured_share)}), average price ${s.avg_price == null ? "none yet" : s.avg_price.toFixed(2)} per R1,000${s.under_served ? " · under-served" : ""}">${P(s.insured_share, 0)}${s.under_served ? " ★" : ""}</td>`;
  };
  const opts = [...new Set(m.segments.map((s) => s.product))].map((p) => `<option value="${p}" ${p === product ? "selected" : ""}>${p.replaceAll("_", " ")}</option>`).join("");
  return `<div class="hd"><h3>Market heatmap</h3><label class="note" style="margin-left:auto">Product <select id="mkt-product">${opts}</select></label></div>
    ${statsBanner()}<div class="scroll-x"><table class="heat"><thead><tr><th>Age</th>${INCOME.map((x) => `<th data-tip="<b>${x.name} a month</b> (${x.hint}).<p class='note'>Personal income including grants. About ${P(x.share, 0)} of adults are in this band.</p>">${x.name}</th>`).join("")}</tr></thead><tbody>
    ${bands.map((b) => `<tr><td>${b}</td>${[1, 2, 3, 4, 5].map((i) => cell(m.segments.find((s) => s.age_band === b && s.income_band === i && s.product === product))).join("")}</tr>`).join("")}</tbody></table></div>
    <div class="legend" style="margin-top:.6rem"><span><i style="background:rgba(34,184,196,.12)"></i>Well served (many already insured)</span>
      <span><i style="background:rgba(34,184,196,.9)"></i>Gap in the market (few insured)</span><span>★ outlined = under-served: few insured, and rivals not pricing far below a fair price</span></div>
    <div id="seg-read" class="seg-read note">Hover or focus a cell for exact figures. Click a cell to pin them, and use the button that appears to price for that group.</div>
    <p class="note">Each cell is the share of adults in that age and income group who already hold this product. Columns are personal monthly income including grants (2025 rand); the lowest group is nearly half of all adults, so it holds many people but little spending power.</p>`;
}

function position() {
  const a = rows.at(-1);
  if (!a) return `<div class="card" id="m-pos"><h3>Your position</h3><p class="note">Run a quarter to see your share.</p></div>`;
  return `<div class="card" id="m-pos"><h3>Your position</h3><div style="display:flex;gap:1rem;align-items:center"><div><div class="note">Market share</div><b style="font-size:1.8rem">${P(a.market_share)}</b></div>
    <div style="margin-left:auto">${donut(a.market_share)}</div></div>
    <table><tbody><tr><td>Industry average</td><td><b>${P(a.industry_share)}</b></td></tr><tr><td>Top rival</td><td><b>${P(a.top_rival_share)}</b></td></tr></tbody></table></div>`;
}

/** The key opportunity in plain sentences: who is under-served, by how much, and how far rivals' prices sit above a fair price. */
export function opportunityText(s, overall) {
  const inc = incomeOf(s.income_band), prod = productName(s.product);
  const gap = `There is a gap in the market for adults aged ${s.age_band} earning ${inc.range}: only <b>${P(s.insured_share)}</b> of the ${N(s.adults)} people in this group hold ${prod} cover, against ${P(overall)} across the whole market.`;
  if (s.avg_price == null || !isFinite(s.price_ratio))
    return `<p>${gap}</p><p>Nobody has sold to them yet, so there is no rival price to beat. A fair price, one that earns a reasonable profit, would be about R${s.benchmark_price.toFixed(2)} a year per R1,000 of cover.</p>`;
  const diff = (s.price_ratio - 1) * 100, own = `R${s.avg_price.toFixed(2)} a year per R1,000 of cover on average, against a fair R${s.benchmark_price.toFixed(2)}`;
  if (diff >= 2) return `<p>${gap}</p><p>Those who do sell there charge about <b>${diff.toFixed(0)}% more</b> than a fair, profitable price: ${own}. On a R500,000 policy that is about R${N((s.avg_price - s.benchmark_price) * 500)} a year more than it should cost, so a fairer price could win them.</p>`;
  if (diff > -2) return `<p>${gap}</p><p>Rivals charge roughly a fair price there (${own}), so the opening is in reaching these people, not in undercutting.</p>`;
  return `<p>${gap}</p><p>Rivals charge about <b>${(-diff).toFixed(0)}% less</b> than a fair, profitable price (${own}), so there is little room to undercut them and still make money. The opening is in reaching these people.</p>`;
}

function opportunity() {
  const s = data.under_served[0];
  return `<div class="card" id="m-opp"><h3>🎯 <span class="teal">Key opportunity</span></h3>${s
    ? `${opportunityText(s, data.overall_insured_share)}<p class="note">A fair price is the price at which a policy earns a reasonable profit: an after-tax profit margin of 10% at a 12% risk discount rate (NPV above zero), on the engine's standard expenses. Click the matching cell on the heatmap to price for this group. It comes from your industry statistics, so it is only as fresh as your latest edition.</p>`
    : `<p class="note">No segment is clearly under-served yet. Rivals have thin books early on; check again after a few quarters.</p>`}</div>`;
}

function trend() {
  if (rows.length < 2) return `<div class="card" id="m-trend"><h3>Market share trend</h3><p class="note">Needs two or more quarters.</p></div>`;
  return `<div class="card" id="m-trend"><h3>Market share trend</h3>${lineChart({ labels: rows.map((r) => `Y${r.year}Q${r.q}`), fmt: (v) => P(v, 0), height: 190, title: "Market share", series: [
    { name: "You", color: COLORS.you, values: rows.map((r) => r.market_share), fill: true },
    { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_share), dashed: true },
    { name: "Top rival", color: COLORS.blue, values: rows.map((r) => r.top_rival_share), dashed: true }] })}</div>`;
}

function rates() {
  const rv = Object.values(data.rivals).map((r) => Object.values(r.rates)[0]).filter(Boolean);
  const ages = data.rate_ages;
  if (!rv.length) return `<div class="card" id="m-rates"><h3>Your rates vs rivals</h3><p class="note">No rival is selling yet.</p></div>`;
  const avg = ages.map((_, i) => rv.reduce((s, r) => s + r[i], 0) / rv.length), cheapest = ages.map((_, i) => Math.min(...rv.map((r) => r[i])));
  return `<div class="card" id="m-rates"><div class="hd"><h3>Your rates vs rivals</h3><span class="note">male, 20-year term, a year per R1,000 of cover</span></div>${lineChart({ labels: ages.map((a) => "Age " + a), fmt: (v) => v.toFixed(0), height: 220, title: "Rates by age", xTitle: "Age of the buyer", yTitle: "Rand a year per R1,000 of cover", series: [
    { name: "You", color: COLORS.you, values: mine.male }, { name: "Rival average", color: COLORS.industry, values: avg, dashed: true },
    { name: "Cheapest rival", color: COLORS.teal, values: cheapest, dashed: true }] })}</div>`;
}

const RIVAL_HEAD = (m) => [
  ["Insurer", "The rival's name."],
  ["Products", "The products this insurer sells right now."],
  ["Channels", "How it reaches customers. <b>Broker</b>: independent intermediaries who are paid commission. <b>Direct</b>: its own marketing, with no commission."],
  ["Policies", "The number of active policies the insurer has in force today."],
  ["Share", "The proportion of all policies in force in the market that belong to this company."],
  [`Rate per R1,000 <span class="note">ages ${m.rate_ages.join(" / ")}</span>`, `<b>What the insurer charges, a year, for each R1,000 of cover</b>, for a man buying a 20-year level term policy at the age shown.<p>Example: a rate of <b>5.00</b> means a R500,000 policy costs 500 × 5.00 = <b>R2,500 a year</b>. The four numbers are for ages ${m.rate_ages.join(", ")}; older buyers pay more because they are more likely to die within the term.</p><p class='note'>Compare these with your own rates in the chart above.</p>`],
].map(([h, t]) => `<th tabindex="0" data-tip="${t.replaceAll('"', "&quot;")}">${h}</th>`).join("");

function draw() {
  const m = data, f = (x) => P(x), n0 = N;
  const riv = Object.entries(m.rivals).sort((a, b) => b[1].in_force - a[1].in_force).map(([n, r]) =>
    `<tr><td>${n}${r.status === "run_off" ? ' <span class="note">(Closed)</span>' : ""}</td><td>${r.products.map(productName).join(", ") || "–"}</td><td>${Object.entries(r.channels).filter(([, on]) => on).map(([c]) => c).join(" + ") || "none"}</td>
     <td>${n0(r.in_force)}</td><td>${f(r.market_share)}</td><td>${Object.values(r.rates)[0]?.map((x) => x.toFixed(2)).join(" / ") ?? "–"}</td></tr>`).join("");
  $("mkt").innerHTML = `<div style="display:flex;justify-content:flex-end;margin:-.4rem 0 .5rem"><button class="ghost" data-tour style="padding:.25rem .8rem">🧭 Page tour</button></div><div class="row cols-main"><div class="card" id="m-heatcard">${heat()}</div><div style="display:flex;flex-direction:column;gap:1rem">${position()}${opportunity()}</div></div>
    <div class="row cols2">${trend()}${rates()}</div>
    <div class="card" id="m-rivals"><h3>Rivals</h3><div class="scroll-x"><table><thead><tr>${RIVAL_HEAD(m)}</tr></thead><tbody>${riv}</tbody></table></div>
    <p class="note">Only what the market can see: published rates, channels and policy counts. Hidden risk is never shown. Hover a column heading to see what it means.</p></div>`;
  $("mkt-product").onchange = (e) => { product = e.target.value; draw(); };
  const segOf = (td) => data.segments.find((s) => s.age_band === td.dataset.age && String(s.income_band) === td.dataset.inc && s.product === product);
  let pinned = null; // the pinned heatmap square, if any
  const read = (td) => { const s = td?.dataset?.age && segOf(td); if (!s) return;
    $("seg-read").innerHTML = `<b>Ages ${s.age_band}, income ${incomeOf(s.income_band).range}</b>: ${N(s.adults)} adults, ${N(s.insured)} insured (<b>${P(s.insured_share)}</b>), ${N(s.adults - s.insured)} uninsured. Average price ${s.avg_price == null ? "none yet" : s.avg_price.toFixed(2) + " per R1,000"}.${s.under_served ? ' <span class="teal">Under-served.</span>' : ""} ${pinned ? `<br><span class="note">Pinned: click this square again to unpin.</span>${tourActive() ? "" : ` <button class="ghost" data-price style="padding:.15rem .7rem;margin-left:.4rem">Price this segment →</button>`}` : '<br><span class="note">Click a square to pin these figures.</span>'}`; };
  document.querySelector("[data-tour]").onclick = replayMarketTour;
  document.querySelectorAll("[data-buy-stats]").forEach((b) => (b.onclick = () => { if (!tourActive()) document.dispatchEvent(new CustomEvent("goto", { detail: { screen: "decisions", section: "projects" } })); }));
  const heatEl = document.querySelector(".heat");
  if (!heatEl) return;
  heatEl.onmouseover = (e) => { if (!pinned) read(e.target.closest("td")); }; heatEl.onfocusin = (e) => { if (!pinned) read(e.target.closest("td")); };
  heatEl.onclick = (e) => { // a click pins a square: the read-out stays on it until it is clicked again; another click moves the pin
    const td = e.target.closest("td[data-age]"); if (!td) return;
    heatEl.querySelectorAll("td.sel").forEach((x) => x.classList.remove("sel"));
    pinned = pinned === td ? null : td;
    if (pinned) pinned.classList.add("sel");
    read(td);
  };
  $("seg-read").onclick = (e) => { if (e.target.closest("[data-price]") && pinned && !tourActive()) document.dispatchEvent(new CustomEvent("goto", { detail: { screen: "decisions", section: "pricing", segment: segOf(pinned) } })); };
  relayoutTour();
  heatEl.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); heatEl.onclick(e); } };
}
