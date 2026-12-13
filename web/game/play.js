// Claude-written. Play dashboard: company value and rank, KPI tiles with change since last quarter, solvency light, profit trend.
import { F2, N, P, Rm, delta } from "./ui.js";
import { COLORS, lineChart, sparkline } from "./charts.js";

/** Solvency colour rules (docs/ui-plan.md): green cover >= 1.5, amber 1 to 1.5, red below 1, supervision or ruin. */
export function solvency(s) {
  const c = s.cover_ratio;
  if (s.status === "ruined") return { tone: "bad", word: "Ruined", text: "Assets are below reserves. This is final.", frac: 0 };
  if (s.status === "supervision" || s.free_assets < 0) return { tone: "bad", word: "Under supervision", text: "Free assets are below zero. Raise capital or shrink risk before launching anything.", frac: 0.1 };
  if (c == null) return { tone: "good", word: "No capital requirement yet", text: "You have no policies in force, so no SCR.", frac: 1 };
  if (c < 1) return { tone: "bad", word: "Capital shortfall", text: `SCR cover ${F2(c)} · below 1.0, the regulatory minimum.`, frac: c / 1.5 };
  if (c < 1.5) return { tone: "amber", word: "Below target", text: `SCR cover ${F2(c)} · below the 1.5 target: sub loans cost more and launches are blocked.`, frac: c / 1.5 };
  return { tone: "good", word: "Healthy", text: `SCR cover ${F2(c)} · above the 1.5 target.`, frac: Math.min(1, c / 3) };
}
const TONE = { good: "up", amber: "amber", bad: "dn" };
const BAR = { good: COLORS.good, amber: COLORS.warn, bad: COLORS.bad };

export function renderPlay(summary, rows) {
  const a = rows.at(-1), b = rows.at(-2);
  if (!a) {
    return `<div class="card"><h3>Welcome</h3><p>Nothing has happened yet. Open <b>Decisions</b>, set up your company and run the first quarter.</p></div>
      <div id="report"></div>`;
  }
  const sv = solvency(summary), tile = (k, v, d, extra = "") => `<div class="card kpi"><span class="k">${k}</span><b>${v}</b><span class="d">${d}</span>${extra}</div>`;
  const d = (f, kind = "pct", up = true) => (b ? delta(a[f], b[f], kind, up) : `<span class="flat">first quarter</span>`);
  const caps = rows.map((r) => r.market_cap), labels = rows.map((r) => `Y${r.year}Q${r.q}`);
  return `
  <div class="row cols-main">
    <div class="card kpi hero">
      <span class="k">Market cap · your rank by value created</span>
      <b>${Rm(a.market_cap)} <span class="pill ${a.rank === 1 ? "up" : "flat"}" style="font-size:.8rem;vertical-align:middle">#${a.rank} of ${a.n_ranked}</span></b>
      <span class="d">${d("market_cap")} · share price ${F2(a.share_price)} · value created ${Rm(a.value_created)}${a.top_rival_cap == null ? "" : ` · top rival ${Rm(a.top_rival_cap)}`}</span>
      <div style="position:absolute;right:1rem;top:1rem">${sparkline(caps)}</div>
      <p class="note" style="margin-top:.5rem">Share price times shares. Embedded value ${Rm(a.ev)} is free assets plus the value of the in-force book. The winner is whoever has created the most value: market cap plus dividends paid, less capital raised and starting capital.</p>
    </div>
    <div class="card"><div class="hd"><h3>Solvency</h3></div>
      <div class="kpi"><b class="${TONE[sv.tone]}" style="font-size:1.3rem">${sv.word}</b></div>
      <p class="note">${sv.text}</p>
      <div class="progress" style="height:8px"><i style="width:${Math.max(4, sv.frac * 100)}%;margin:0;animation:none;background:${BAR[sv.tone]}"></i></div></div>
  </div>
  <div class="row tiles">
    ${tile("Policies in force", N(a.in_force), d("in_force"))}
    ${tile("Premium this quarter", Rm(a.premiums), d("premiums"))}
    ${tile("Profit this quarter", Rm(a.profit), d("profit"))}
    ${tile("A/E (deaths vs expected)", a.ae_count == null ? "–" : F2(a.ae_count), d("ae_count", "abs", false))}
    ${tile("SCR cover", F2(a.cover_ratio), d("cover_ratio", "abs"))}
    ${tile("Free assets", Rm(a.free_assets), d("free_assets"))}
    ${tile("Market share", P(a.market_share), d("market_share", "pp"))}
  </div>
  <p class="note" style="margin:-.4rem 0 .4rem">Arrows show the change since last quarter.</p>
  <div class="row cols-main">
    <div class="card"><div class="hd"><h3>Profit trend</h3><span class="note">operating profit per quarter, before tax</span></div>
      ${lineChart({ labels, fmt: Rm, title: "Profit trend", series: [
        { name: "Your company", color: COLORS.you, values: rows.map((r) => r.profit), fill: true },
        { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_profit), dashed: true }] })}</div>
    <div class="card"><div class="hd"><h3>Market cap vs rivals</h3></div>
      ${lineChart({ labels, fmt: Rm, height: 230, width: 340, title: "Market cap", series: [
        { name: "You", color: COLORS.you, values: caps },
        { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_cap), dashed: true },
        { name: "Top rival", color: COLORS.blue, values: rows.map((r) => r.top_rival_cap), dashed: true }] })}</div>
  </div>
  ${a.lost_sales > 0 ? `<p class="warn"><b>You turned away ${N(a.lost_sales)} applicants</b> for lack of underwriter time. Hire underwriters (and desks) or move to simplified underwriting.</p>` : ""}
  <div class="card"><div class="hd"><h3>Last quarter's report</h3><span class="note">Quarters are run from the Decisions screen</span></div>
    <div id="report"><p class="note">Run a quarter to see the report.</p></div></div>`;
}
