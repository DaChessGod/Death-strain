// Claude-written. Play dashboard: company value and rank, KPI tiles with change since last quarter, solvency light, profit trend.
import { F2, N, P, Rm, TABLE_NAME, delta, ordinal, place } from "./ui.js";
import { COLORS, lineChart, sparkline } from "./charts.js";
import { milestonesCard } from "./milestones.js";

/** Solvency colour rules (docs/ui-plan.md): green cover >= 1.5, amber 1 to 1.5, red below 1, supervision or ruin. */
export function solvency(s) {
  const c = s.cover_ratio;
  if (s.status === "ruined") return { tone: "bad", word: "Ruined", text: "Assets are below reserves. This is final.", frac: 0 };
  if (s.status === "supervision" || s.free_assets < 0) return { tone: "bad", word: "Under supervision", text: "Free assets are below zero. Raise capital or shrink risk before launching anything.", frac: 0.1 };
  if (c == null) return { tone: "good", word: "No capital requirement yet", text: "You have no policies in force, so no SCR.", frac: 1 };
  if (c < 1) return { tone: "bad", word: "Capital shortfall", text: `SCR cover ${F2(c)} · below 1.0, the regulatory minimum.`, frac: c / 1.5 };
  if (c < 1.5) return { tone: "amber", word: "Below target", text: `SCR cover ${F2(c)} · below the 1.5 target: sub loans cost more and launches are blocked.`, frac: c / 1.5 };
  if (c >= 10) return { tone: "good", word: "Very healthy", text: `SCR cover ${F2(c)}. This is high only because your book is still small: the capital the regulator asks for (SCR) grows with the policies you sell, while your capital stays put. Expect it to fall as you grow. Target: 1.5 or more.`, frac: 1 };
  return { tone: "good", word: "Healthy", text: `SCR cover ${F2(c)} · above the 1.5 target.`, frac: Math.min(1, c / 3) };
}
const TONE = { good: "up", amber: "amber", bad: "dn" };
const BAR = { good: COLORS.good, amber: COLORS.warn, bad: COLORS.bad };

/** The value and rank card. Arrows compare the same table with last quarter, so the change of table never reads as a fall. */
function heroCard(a, b, caps) {
  const t = a.table, other = t === "startup" ? "full" : "startup", now = a[`rank_${t}`], before = b?.[`rank_${t}`];
  const move = now == null || before == null || now === before ? ""
    : `<span class="${now < before ? "up" : "dn"}" style="font-size:.9rem"> ${now < before ? "▲" : "▼"} ${Math.abs(before - now)}</span>`;
  const head = now == null ? `<b style="font-size:1.3rem">Not ranked until your first sale</b>`
    : `<b>#${now} of ${a[`n_${t}`]}${move} <span class="pill ${now === 1 ? "up" : "flat"}" style="font-size:.8rem;vertical-align:middle">${TABLE_NAME[t]}</span></b>`;
  const second = a[`rank_${other}`] == null ? ""
    : `<span class="d" style="display:block">${other === "full" ? "Against everyone" : "Among start-ups"}: <strong>${place(a, other)}</strong></span>`;
  const notice = a.switch_soon && a.rank_full != null
    ? `<p class="note" style="margin:.5rem 0 0">From next year you are ranked against the whole market. You would be <strong>${ordinal(a.rank_full)} of ${a.n_full}</strong> today.</p>`
    : a.switched && a.rank != null
      ? `<div class="card" style="margin:.6rem 0 0"><strong>You are now ranked against the whole market.</strong>
          <p class="note" style="margin:.3rem 0 0">Your first years were measured against the companies that opened when you did. From here the established insurers count too. Whole market: <strong>${place(a, "full")}</strong>. Start-ups: <strong>${place(a, "startup")}</strong>.</p></div>`
      : "";
  return `<div class="card kpi hero" id="pl-hero" data-explain="market_cap">
      <span class="k">Your goal: build the most valuable insurer</span>
      ${head}
      ${second}
      <span class="d">Shareholder value <strong>${Rm(a.score)}</strong>${a.top_rival_cap == null ? "" : ` · top rival's market cap ${Rm(a.top_rival_cap)}`}</span>
      <div style="position:absolute;right:1rem;top:1rem">${sparkline(caps)}</div>
      ${notice}
      <ul class="note" style="margin:.6rem 0 0;padding-left:1.1rem">
        <li><strong>Market cap ${Rm(a.market_cap)}</strong>: what investors think your company is worth. <strong>Share price</strong> ${F2(a.share_price)} × the number of shares.</li>
        <li><strong>Shareholder value</strong>: market cap, plus dividends you paid out, minus capital you raised. It is what ranks you.</li>
        <li><strong>Fair start:</strong> for your first three years the main rank is against the other start-ups. After that it is against everyone.</li>
      </ul>
      <p class="note" style="margin-top:.4rem">Click the card for how the price is worked out, including embedded value (${Rm(a.ev)}).</p>
    </div>`;
}

export function renderPlay(summary, rows) {
  const a = rows.at(-1), b = rows.at(-2);
  if (!a) {
    const mini = {
      dec: `<svg viewBox="0 0 120 50" width="100%" height="50" aria-hidden="true"><rect x="6" y="10" width="108" height="5" rx="2.5" fill="#223050"/><rect x="6" y="10" width="64" height="5" rx="2.5" fill="#e0414f"/><circle cx="70" cy="12.5" r="6" fill="#e8ecf5"/><rect x="6" y="30" width="48" height="12" rx="4" fill="#223050"/><rect x="62" y="30" width="52" height="12" rx="4" fill="#c8323f"/></svg>`,
      pt: `<svg viewBox="0 0 120 50" width="100%" height="50" aria-hidden="true">${[[8, 8, 34, "#2fbf8a"], [30, 8, 20, "#c8323f"], [52, 28, 8, "#c8323f"], [74, 28, 6, "#c8323f"], [96, 22, 14, "#2fbf8a"]].map(([x, y, h, c]) => `<rect x="${x}" y="${y}" width="16" height="${h}" rx="2" fill="${c}"/>`).join("")}</svg>`,
      mkt: `<svg viewBox="0 0 120 50" width="100%" height="50" aria-hidden="true">${[0, 1, 2, 3].flatMap((r) => [0, 1, 2, 3, 4].map((c) => `<rect x="${6 + c * 22}" y="${4 + r * 11}" width="20" height="9" rx="2" fill="#22b8c4" fill-opacity="${(0.15 + ((r * 5 + c * 3) % 7) * 0.12).toFixed(2)}"/>`)).join("")}</svg>`,
    };
    const next = (n, t, txt, m, scr, label) => `<div class="card"><div class="hd"><h3>${n}. ${t}</h3></div>${m}<p class="note">${txt}</p><p><button class="${n === 1 ? "" : "ghost"}" data-goto-screen="${scr}">${label}</button></p></div>`;
    return `<div class="card"><h3>Welcome to your insurer</h3><p>You have no policies yet. Here is how to get going.</p></div>
      <div class="row cols3">
        ${next(1, "Set up the company", "Pick a price, marketing, channels and staff. One click applies a recommended starter.", mini.dec, "decisions", "Open Decisions →")}
        ${next(2, "Find a gap", "The heatmap shows who is already insured. Bright teal is a gap in the market.", mini.mkt, "market", "Open Market →")}
        ${next(3, "Price a policy", "The profit test shows what one policy earns over its life before you sell any.", mini.pt, "profit", "Open Profit test →")}
      </div><p class="note">Previews above are illustrations. Your own numbers appear here after the first quarter.</p><div id="report"></div>`;
  }
  const sv = solvency(summary), spark = (f) => (rows.length > 1 ? `<div class="spark">${sparkline(rows.map((r) => r[f]), COLORS.teal, 56, 22)}</div>` : "");
  const KEY = { in_force: "policies", premiums: "premium", profit: "profit", ae_count: "ae", cover_ratio: "scr_cover", free_assets: "free_assets", market_share: "market_share" };
  const tile = (k, v, d, f) => `<div class="card kpi" id="t-${f}" data-explain="${KEY[f]}"><span class="k">${k}</span><b>${v}</b><span class="d">${d}</span>${f ? spark(f) : ""}</div>`;
  const d = (f, kind = "pct", up = true) => (b ? delta(a[f], b[f], kind, up) : `<span class="flat">first quarter</span>`);
  const caps = rows.map((r) => r.market_cap), labels = rows.map((r) => `Y${r.year}Q${r.q}`);
  return `
  <div style="display:flex;justify-content:flex-end;margin:-.4rem 0 .5rem"><button class="ghost" data-year-tour style="padding:.25rem .8rem">🧭 Quarter tour</button></div>
  <div class="row cols-main">
    ${heroCard(a, b, caps)}
    <div class="card" id="pl-solv" data-explain="scr_cover"><div class="hd"><h3>Solvency</h3></div>
      <div class="kpi"><b class="${TONE[sv.tone]}" style="font-size:1.3rem">${sv.word}</b></div>
      <p class="note">${sv.text}</p>
      <div class="progress" style="height:8px"><i style="width:${Math.max(4, sv.frac * 100)}%;margin:0;animation:none;background:${BAR[sv.tone]}"></i></div></div>
  </div>
  <div class="row tiles" id="pl-tiles">
    ${tile("Policies in force", N(a.in_force), d("in_force"), "in_force")}
    ${tile("Premium this quarter", Rm(a.premiums), d("premiums"), "premiums")}
    ${tile("Profit this quarter", Rm(a.profit), d("profit"), "profit")}
    ${tile("A/E (deaths vs expected)", a.ae_count == null ? "–" : F2(a.ae_count), d("ae_count", "abs", false), "ae_count")}
    ${tile("SCR cover", F2(a.cover_ratio), d("cover_ratio", "abs"), "cover_ratio")}
    ${tile("Free assets", Rm(a.free_assets), d("free_assets"), "free_assets")}
    ${tile("Market share", P(a.market_share), d("market_share", "pp"), "market_share")}
  </div>
  <p class="note" style="margin:-.4rem 0 .4rem">Arrows show the change since last quarter.</p>
  <div class="row cols-main">
    <div class="card" id="pl-profit"><div class="hd"><h3>Profit trend</h3><span class="note">operating profit per quarter, before tax</span></div>
      ${lineChart({ labels, fmt: Rm, title: "Profit trend", series: [
        { name: "Your company", color: COLORS.you, values: rows.map((r) => r.profit), fill: true },
        { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_profit), dashed: true }] })}</div>
    <div class="card" id="pl-cap"><div class="hd"><h3>Market cap vs rivals</h3></div>
      ${lineChart({ labels, fmt: Rm, height: 230, width: 340, title: "Market cap", series: [
        { name: "You", color: COLORS.you, values: caps },
        { name: "Industry average", color: COLORS.industry, values: rows.map((r) => r.industry_cap), dashed: true },
        { name: "Top rival", color: COLORS.blue, values: rows.map((r) => r.top_rival_cap), dashed: true }] })}</div>
  </div>
  ${milestonesCard(rows)}
  ${a.lost_sales > 0 ? `<p class="warn"><b>You turned away ${N(a.lost_sales)} applicants</b> for lack of underwriter time. Hire underwriters (and desks) or move to simplified underwriting.</p>` : ""}
  <div class="card" id="pl-report"><div class="hd"><h3>Last quarter's report</h3><span class="note">Quarters are run from the Decisions screen</span></div>
    <div id="report"><p class="note">Run a quarter to see the report.</p></div></div>`;
}
