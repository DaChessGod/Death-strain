// Claude-written. The Budget page, the board card on Play and the year-end result (stage 5 part 5C).
// Data: game_api.budget_view(decisions_json). The player's own figures and a mid-year reforecast ride along with the
// quarter's decisions as `budget` (budgetDraft below); lines they leave alone follow the forecast.
import { $, N, Rm } from "./ui.js";

const esc = (s) => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll('"', "&quot;");
const MONEY = (k) => k !== "sales";
const COSTS = ["marketing", "running", "one_off"]; // over is bad; for the other lines under is bad
const show = (k, x) => (x == null ? "–" : MONEY(k) ? Rm(x) : N(x));

let edits = {}, reforecast = false, forStep = null;

/** What the quarter's decisions should carry, or null when the player has left the budget alone. */
export function budgetDraft(summary) {
  if (summary?.step !== forStep || (!reforecast && !Object.keys(edits).length)) return null;
  return { plan: { ...edits }, ...(reforecast ? { reforecast: true } : {}) };
}

export function resetBudget() { edits = {}; reforecast = false; forStep = null; }

const pts = (p) => `${p > 0 ? "+" : p < 0 ? "−" : "±"}${Math.abs(Math.round(p * 10) / 10)}`;
const tone = (level) => ({ high: "up", normal: "", low: "amber", final: "dn" })[level];
const bar = (c, level) => `<div class="progress" style="height:8px"><i style="width:${Math.max(2, c)}%;margin:0;animation:none;background:var(--${{ high: "good", normal: "teal", low: "warn", final: "bad" }[level]})"></i></div>`;

/** The board card: confidence, why it last moved, what happens at the next level. */
export function boardCard(v, { link = true } = {}) {
  return `<div class="card" id="board-card"><div class="hd"><h3>Your board</h3><span class="note">confidence in you, 0 to 100</span></div>
    <div class="kpi"><b class="${tone(v.level)}" style="font-size:1.6rem">${Math.round(v.confidence)}</b></div>
    ${bar(v.confidence, v.level)}
    <p>${v.why ? esc(v.why) : "The board judges your plan at the end of the year."}</p>
    ${v.warned ? `<p class="dn"><b>Final warning.</b> Finish this year under 20 again and the board replaces you.</p>` : ""}
    ${v.fired && v.history.at(-1)?.replaced ? `<p class="dn"><b>The board has replaced you.</b></p>` : ""}
    <p class="note">${esc(v.level_text)}</p>
    ${link ? `<p><button type="button" class="ghost" data-goto-screen="budget">Open the budget →</button></p>` : ""}</div>`;
}

/** Plan against result for one judged year. */
export function verdict(h) {
  const split = [["Sales and premiums", h.split.sales], ["Costs", h.split.costs], ["Claims luck", h.split.claims_luck], ["Investment", h.split.investment]];
  const eff = (x) => (Math.abs(x) < 500 ? `<span class="flat">no difference</span>` : `<span class="${x > 0 ? "up" : "dn"}">${x > 0 ? "+" : "−"}${Rm(Math.abs(x))}</span>`);
  return `<div class="card report-block"><div class="hd"><h3>Year ${h.year}: plan against result</h3>
      <span class="note">board confidence <b class="${h.points >= 0 ? "up" : "dn"}">${pts(h.points)}</b>, now ${Math.round(h.confidence)}</span></div>
    <ul>${h.reasons.map((r) => `<li><b class="${r.points > 0 ? "up" : "dn"}">${pts(r.points)}</b> ${esc(r.text)}</li>`).join("")}</ul>
    <p>You planned a profit of <b>${Rm(h.plan.profit)}</b> and made <b>${Rm(h.actual.profit)}</b>. What made the difference:</p>
    <table class="cmp"><tbody>${split.map(([t, x]) => `<tr><td>${t}</td><td>${eff(x)}</td></tr>`).join("")}</tbody></table>
    <p class="note">${h.luck_taken_out ? "The board sets claims luck aside: a good board does not punish a manager for random deaths."
      : h.split.claims_luck ? "Claims have run above expected three years in a row, so the board now treats it as your pricing, not luck." : ""}</p></div>`;
}

/** Red with a sign when a line is off plan the wrong way. */
function gapCell(k, expected, plan) {
  const d = expected - plan, bad = COSTS.includes(k) ? d > 0 : d < 0;
  const small = Math.abs(d) < (MONEY(k) ? Math.max(200_000, 0.05 * Math.abs(plan)) : Math.max(20, 0.05 * plan));
  const text = `${show(k, expected)}`;
  return small || !bad ? text : `<span class="dn">${text} <small>(${d > 0 ? "+" : "−"}${show(k, Math.abs(d))})</small></span>`;
}

function inputCell(k, value) {
  const money = MONEY(k), x = money ? (value / 1e6).toFixed(2) : Math.round(value);
  return `<span class="inp">${money ? "R" : ""}<input type="number" step="${money ? 0.1 : 10}" ${k === "profit" ? "" : 'min="0"'} data-budget="${k}" value="${x}" style="width:6rem">${money ? "m" : ""}</span>`;
}

function page(v) {
  const editing = v.can_set || reforecast;
  const rows = v.lines.map(([k, name]) => {
    const plan = k in edits ? edits[k] : reforecast ? v.reforecast_figures[k] : v.plan[k];
    return `<tr><td>${name}</td><td>${editing ? inputCell(k, plan) : show(k, plan)}</td>
      <td>${show(k, v.actual_to_date?.[k])}</td><td>${editing && v.can_set ? show(k, v.expected[k]) : gapCell(k, v.expected[k], v.plan[k])}</td>
      <td>${show(k, v.last_year?.[k])}</td></tr>`;
  }).join("");
  const intro = v.can_set
    ? `<p>This is your plan for year ${v.year}. It is filled in from the forecast of your current decisions: change any figure, or leave it and it is accepted as it stands when you run the quarter.</p>`
    : reforecast ? `<p>Your new figures for year ${v.year} take effect when you run this quarter.</p>`
    : `<p class="note">Your plan for year ${v.year} is set. Figures that are off plan the wrong way are marked in red.</p>`;
  return `<div class="row cols-main">
    <div class="card"><div class="hd"><h3>Year ${v.year} budget</h3><span class="note">quarter ${v.quarter} comes next</span></div>
      ${intro}
      ${v.refused ? `<p class="error">Your draft decisions would be refused: ${esc(v.refused)}. These figures leave them out.</p>` : ""}
      <div class="scroll-x"><table class="cmp"><thead><tr><th></th><th>Plan</th><th>So far this year</th><th>Expected, full year</th><th>Last year</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="note">The board compares profit with your plan, sets claims luck aside, and counts marketing or other running costs that run more than 10% over. A plan far below the forecast reads as too easy.</p>
      ${v.can_reforecast ? `<p><button type="button" class="ghost" data-reforecast aria-pressed="${reforecast}">${reforecast ? "Keep the old plan" : `Reforecast the year (costs ${v.reforecast_cost} points)`}</button></p>` : ""}
      ${v.can_set ? `<p><button type="button" class="ghost" data-goto-screen="decisions">On to Decisions →</button></p>` : ""}</div>
    ${boardCard(v, { link: false })}
  </div>
  ${[...v.history].reverse().map(verdict).join("")}`;
}

let last = null, wired = false;

export async function showBudget(py, summary, draft) {
  const root = $("budget-body");
  if (summary.step !== forStep) { resetBudget(); forStep = summary.step; }
  last = await py.game("budget_view", JSON.stringify(draft));
  root.innerHTML = page(last);
  if (wired) return;
  wired = true;
  root.addEventListener("change", (e) => {
    const i = e.target.closest("[data-budget]"); if (!i) return;
    const k = i.dataset.budget, x = i.valueAsNumber;
    if (!Number.isFinite(x) || (k !== "profit" && x < 0)) delete edits[k];
    else edits[k] = MONEY(k) ? x * 1e6 : x;
    root.innerHTML = page(last);
  });
  root.addEventListener("click", (e) => {
    if (!e.target.closest("[data-reforecast]")) return;
    reforecast = !reforecast; edits = {};
    root.innerHTML = page(last);
  });
}
