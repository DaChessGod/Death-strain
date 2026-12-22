// Claude-written. Guided first year and the debrief (docs/ui-plan.md, stage 7). Skippable, replayable from Help.
// Texts are templates filled with the player's own numbers; nothing here is a made-up figure.
import { F2, N, P, R, Rm, TABLE_NAME, place } from "./ui.js";

const KEY = "deathstrain.guide.v1";
const load = () => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } };
const save = (s) => { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch {} };
export const guideOff = () => !!load().off;
export const setGuide = (off) => save({ off });

const btn = (act, t, ghost) => `<button class="${ghost ? "ghost" : ""}" data-guide="${act}">${t}</button>`;
const wrap = (title, body, extra = "") => `<div class="card guide"><div class="hd"><h3>🧭 ${title}</h3><span class="note">Guided first year</span></div>${body}
  <div style="display:flex;gap:.6rem;align-items:center;flex-wrap:wrap">${extra}<button class="ghost" data-guide="skip" style="margin-left:auto">Skip the guide</button></div></div>`;

const sum = (rows, k) => rows.reduce((s, r) => s + (r[k] ?? 0), 0);

/** The card shown at the top of Play, Decisions and Market. Returns "" when the guide is off or the first year is over. */
export function guideCard(screen, summary, rows, report) {
  if (!summary || guideOff() || screen === "start" || screen === "profit" || screen === "history") return "";
  const played = summary.played_steps;
  if (played === 0) {
    if (screen === "decisions") return wrap("Set-up essentials", `<p>Your first quarter is free and immediate. Work through these, or leave everything as it is and run the quarter for a sensible starter plan.</p>
      <ol><li><b>Pricing:</b> the margin sets how much you charge over cost. The impact preview shows what it does to your share of sales and your profit per policy.</li>
      <li><b>Marketing:</b> money for reach. Without it, nobody hears about you.</li><li><b>Distribution:</b> sign a broker agreement and switch both channels on.</li>
      <li><b>Staffing:</b> hire underwriters and operations staff, and a bigger office to seat them, or you will turn buyers away.</li></ol>`, btn("dtour", "Show me around this page"));
    if (screen === "market") return wrap("Your goal", `<p>Build the <b>biggest company</b>: the one worth most to its shareholders. You are ranked against the other start-ups for three years, then against the whole market. The game carries on after year 1; there is no hard end. Every number comes from an actuarial calculation you can inspect with the "maths" buttons.</p>
      <p>Look for a gap in the market below, then go to <b>Decisions</b> to set up your company.</p>`, btn("tour", "Show me around this page") + btn("goto", "Go to Decisions →", true));
    return wrap("Your goal", `<p>Build the <b>biggest company</b>: the one worth most to its shareholders. First, set up your company on <b>Decisions</b>.</p>`, btn("goto", "Go to Decisions →"));
  }
  if (played > 4) return "";
  const a = rows.at(-1);
  if (!a) return "";
  if (screen === "decisions") {
    const tip = [
      "Hires from last quarter have just arrived. If the report said you turned applicants away, add underwriters or simplify underwriting. Changing your price now is a project: it waits for a free actuary.",
      "A/E is still noise at this size. Instead, watch your cover ratio as the book grows, and the share preview when you consider price changes.",
      "Check the profit test for the real value of a policy. NPV needs a model upgrade (Advanced, Research and projects).",
      "Last quarter of the guided year. After it you get a debrief on how things moved. Keep decisions simple so you can see cause and effect."][played - 1];
    return wrap(`Year 1, after quarter ${played}: what to decide`, `<p>${tip}</p>`, btn("dwhat", "Show me what changed") + btn("dtour", "Tour this page", true));
  }
  if (screen === "play") {
    if (played === 4) return ""; // the debrief takes over
    const lines = [
      `You sold <b>${N(a.new_business)}</b> new policies and hold <b>${N(a.in_force)}</b>. Premium is only ${Rm(a.premiums)} because a quarter of sales has barely begun, while expenses and overhead (${Rm(a.expenses)}) are already running. Early losses are normal. ${a.lost_sales > 0 ? `<b>You turned away ${N(a.lost_sales)} applicants</b>: that is lost value, hire underwriters.` : ""}`,
      `In force <b>${N(a.in_force)}</b>, market share <b>${P(a.market_share)}</b>. Deaths are still very few, so A/E (${a.ae_count == null ? "not defined yet" : F2(a.ae_count)}) swings wildly: open the "maths" button on A/E to see the confidence interval.`,
      `Cover ratio <b>${F2(a.cover_ratio)}</b> falls as the book grows: SCR rises with the policies you hold, while your capital does not. Below 1.5 you are under target, below 1 you are in trouble.`];
    return wrap(`Reading your quarter ${played} report`, `<p>${lines[played - 1]}</p>`, btn("goto", "Next: Decisions →"));
  }
  return "";
}

/** Shown on Play after quarter 4: how the first year moved, and why. */
export function debrief(summary, rows, report) {
  if (!summary || guideOff() || summary.played_steps !== 4 || rows.length < 4) return "";
  const a = rows[0], b = rows[3];
  const ye = report?.year_end, sh = report?.shares;
  const row = (k, x, y, f) => `<tr><td>${k}</td><td>${f(x)}</td><td>${f(y)}</td></tr>`;
  const sold = sum(rows, "new_business"), lost = sum(rows, "lost_sales"), prof = sum(rows, "profit");
  const why = [];
  why.push(`<b>Growth:</b> you sold ${N(sold)} policies in the year and ended with ${N(b.in_force)} in force, a market share of ${P(b.market_share)} (industry average ${P(b.industry_share)}).${lost > 0 ? ` You turned away ${N(lost)} applicants for lack of underwriter time; that is growth you paid to attract and did not keep.` : ""}`);
  why.push(`<b>Profit:</b> operating profit over the year was ${Rm(prof)}. ${prof < 0 ? "Losses in year one are normal for a start-up: costs are fixed and premium arrives policy by policy, and every new policy needs a reserve." : "You are already profitable, which is unusual in year one."}`);
  if (ye) why.push(`<b>Experience:</b> cumulative A/E is ${F2(ye.ae_count_cum)}, but credibility is only ${F2(ye.credibility)}. ${ye.credibility < 0.3 ? "With so few deaths expected, treat this as noise and do not re-price on it yet." : "There is enough experience to start acting on it."}`);
  why.push(`<b>Capital:</b> cover went from ${F2(a.cover_ratio)} to ${F2(b.cover_ratio)}. ${b.cover_ratio < 1.5 ? "You are below the 1.5 target: growth now needs capital." : "Still comfortably above the 1.5 target, so you can afford to grow faster."}`);
  if (sh) why.push(`<b>Value:</b> market cap is ${Rm(b.market_cap)}. It follows embedded value (${Rm(sh.ev)}): net worth of ${Rm(sh.net_worth)} plus the value of the business in force. Selling at a profit adds to the second part; start-up costs eat the first. ${b.rank == null ? "You are not ranked until your first sale." : `You are ${place(b)} ${TABLE_NAME[b.table]}.`}`);
  return `<div class="card guide" id="debrief"><div class="hd"><h3>🏁 Your first year, in review</h3><span class="note">Guided first year · debrief</span></div>
    <div class="row cols-main"><div><table><thead><tr><th></th><th>Quarter 1</th><th>Quarter 4</th></tr></thead><tbody>
      ${row("Policies in force", a.in_force, b.in_force, N)}${row("Premium in the quarter", a.premiums, b.premiums, Rm)}${row("Operating profit", a.profit, b.profit, Rm)}
      ${row("A/E by count", a.ae_count, b.ae_count, F2)}${row("SCR cover", a.cover_ratio, b.cover_ratio, F2)}${row("Market share", a.market_share, b.market_share, P)}
      ${row("Market cap", a.market_cap, b.market_cap, Rm)}${row("Rank among start-ups", a.rank_startup, b.rank_startup, (x) => (x == null ? "–" : "#" + x))}</tbody></table></div>
      <div>${why.map((w) => `<p>${w}</p>`).join("")}</div></div>
    <p class="note">What next: keep an eye on cover as you grow, use the profit test to price on value, and read the market heatmap for gaps rivals have missed.</p>
    <p>${btn("done", "Got it, finish the guide")} ${btn("goto", "Go to Decisions", true)}</p></div>`;
}
