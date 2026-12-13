// Claude-written. History charts, and the post-mortem when the insurer is ruined or the game is over.
import { $, F2, N, P, R, Rm } from "./ui.js";
import { COLORS, lineChart } from "./charts.js";
import { tourSeen } from "./tour.js";
import { guideOff } from "./guide.js";
const sum = (rows, k) => rows.reduce((s, r) => s + (r[k] ?? 0), 0);

const NAMES = { marketing_budget: "marketing", channels_on: "channels", underwriting: "underwriting", hire: "hires", fire: "dismissals", move_office_to: "office move",
  buy_office: "bought office", sell_office: "sold office", borrow_mortgage: "mortgage", borrow_sub_loan: "sub loan", standby_limit: "standby facility", dividend: "dividend",
  issue_shares: "share issue", projects: "model upgrade", buy_research: "research", reinsure: "reinsurance", sign_broker: "broker agreement", products: "pricing change",
  pricing_basis: "pricing basis", reserving_basis: "reserving basis" };

/** Event markers for what the player did each quarter. */
function markersFrom(hist) {
  return hist.map((d, i) => {
    const keys = Object.keys(d).filter((k) => k !== "note");
    if (!keys.length) return null;
    const label = (i === 0 && d.note === "starter defaults" ? "Starter plan: " : "") + keys.map((k) => NAMES[k] ?? k).join(", ") + (d.note && d.note !== "starter defaults" ? ` · "${d.note}"` : "");
    return { i, label: `Q${i + 1}: ${label}` };
  }).filter(Boolean);
}

export async function showHistory(py, summary) {
  const rows = await py.game("log");
  if (!rows.length) { $("history-body").innerHTML = "<p class='note'>No quarters played yet.</p>"; return; }
  const ruined = rows.find((r) => r.status === "ruined"), last = rows[rows.length - 1];
  const supervised = rows.find((r) => r.status !== "active");
  const prem = sum(rows, "premiums"), claims = sum(rows, "claims"), exp = sum(rows, "expenses");
  const notes = [];
  if (exp > prem) notes.push(`Expenses and overhead (${R(exp)}) exceeded premiums (${R(prem)}) over the whole game: the book was too small for the cost base. Check staff and office size against policies in force.`);
  if (claims > 0.7 * prem && prem > 0) notes.push(`Claims took ${(100 * claims / prem).toFixed(0)}% of premiums. Compare A/E and your price margin.`);
  const ae = last.ae_count;
  if (ae != null && ae > 1.15) notes.push(`A/E ended at ${ae.toFixed(2)}: deaths ran ahead of your reserving basis. Prices based on a lighter table than reality lose money here.`);
  if (rows.length >= 4 && last.in_force < rows[3].in_force) notes.push("The book shrank after year 1: lapses or a weak sales engine. Check marketing, channels and rate cards against rivals.");
  const head = ruined ? `<h3>Post-mortem: ruined in year ${ruined.year}, quarter ${ruined.q}</h3>`
    : supervised ? `<h3>Under supervision since year ${supervised.year}, quarter ${supervised.q}</h3>`
    : summary.game_over ? "<h3>Game over</h3>" : "<h3>History</h3>";
  const offer = !guideOff() && !tourSeen(rows.length < 2 ? "history-first" : "history-charts")
    ? `<div class="card guide" id="hist-offer"><div class="hd"><h3>🧭 New to this page?</h3><span class="note">Guided first year</span></div><p>A two-minute look at what History shows and how to read it.</p>
      <div style="display:flex;gap:.6rem"><button data-hist-tour>Show me around this page</button><button class="ghost" data-hist-hide>Not now</button></div></div>` : "";
  $("history-body").innerHTML = `${offer}<div style="display:flex;justify-content:flex-end"><button class="ghost" data-hist-tour style="padding:.25rem .8rem">🧭 History tour</button></div>${head}
    <table><tbody><tr><td>Quarters played</td><td>${rows.length}</td></tr><tr><td>Premiums, whole game</td><td>${R(prem)}</td></tr>
    <tr><td>Claims paid</td><td>${R(claims)}</td></tr><tr><td>Expenses and overhead</td><td>${R(exp)}</td></tr>
    <tr><td>Policies in force now</td><td>${Math.round(last.in_force).toLocaleString("en-ZA")}</td></tr></tbody></table>
    ${notes.length ? "<h4>What to look at</h4><ul>" + notes.map((n) => `<li>${n}</li>`).join("") + "</ul>" : ""}
    <div id="hist-charts"></div>`;
  const labels = rows.map((r) => `Y${r.year}Q${r.q}`), mk = markersFrom(await py.game("decision_history"));
  const card = (title, opts) => `<div class="card"><div class="hd"><h3>${title}</h3></div>${lineChart({ labels, height: 190, title, ...opts })}</div>`;
  $("hist-charts").innerHTML = `<div class="row cols2">
    ${card("Market cap", { fmt: Rm, markers: mk, series: [{ name: "You", color: COLORS.you, values: rows.map((r) => r.market_cap) }, { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_cap), dashed: true }] })}
    ${card("Profit per quarter", { fmt: Rm, markers: mk, series: [{ name: "You", color: COLORS.you, values: rows.map((r) => r.profit) }, { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_profit), dashed: true }] })}
    ${card("Premium and claims", { fmt: Rm, series: [{ name: "Premium", color: COLORS.good, values: rows.map((r) => r.premiums) }, { name: "Claims paid", color: COLORS.bad, values: rows.map((r) => r.claims) }] })}
    ${card("Free assets", { fmt: Rm, markers: mk, series: [{ name: "Free assets", color: COLORS.blue, values: rows.map((r) => r.free_assets), fill: true }] })}
    ${card("SCR cover ratio", { fmt: (v) => v.toFixed(1), series: [{ name: "Cover ratio", color: COLORS.teal, values: rows.map((r) => r.cover_ratio) }, { name: "Target 1.5", color: COLORS.warn, values: rows.map(() => 1.5), dashed: true }] })}
    ${card("Policies in force", { fmt: N, series: [{ name: "In force", color: COLORS.you, values: rows.map((r) => r.in_force), fill: true }] })}
    ${card("Market share", { fmt: (v) => P(v, 0), series: [{ name: "You", color: COLORS.you, values: rows.map((r) => r.market_share) }, { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_share), dashed: true }] })}
    ${card("A/E (deaths vs expected)", { fmt: F2, series: [{ name: "Cumulative A/E", color: COLORS.warn, values: rows.map((r) => r.ae_count) }, { name: "Expected = 1", color: COLORS.industry, values: rows.map(() => 1), dashed: true }] })}
  </div>`;
}
