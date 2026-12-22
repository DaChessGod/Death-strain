// Claude-written. Stage 3 part 3C: what the draft is expected to do, beside the control that does it (marketing, commission,
// running costs, hiring). The figures are the money bar's forecast (a "forecast" event, money-bar.js), so nothing is forecast
// twice. The one extra request is "the same without the hire" (or "with one more underwriter"), and only on the Staffing tab.
import { consider } from "./decisions-tabs.js";
import { $, N, P, R, Rm } from "./ui.js";

let fc = null, view = null, rep = null; // the last forecast event, the Decisions form's set-up and last report

const current = () => (fc && view && fc.step === view.step ? fc : null);
const pick = (answer) => (answer ? (answer.refused || !answer.after ? answer.before : answer.after) : null);
const changed = (answer) => !answer.refused && answer.after && JSON.stringify(answer.after) !== JSON.stringify(answer.before);
const per = (x, n) => (n >= 0.5 ? R(x / n) : "–");
const esc = (t) => String(t).replace(/</g, "&lt;").replace(/\.$/, "");
const WAIT = `<p class="note">Working out what to expect…</p>`;

/** A table of [label, value(side)], with a second column once the draft changes something. */
function compare(answer, rows) {
  const two = changed(answer), sides = two ? [answer.before, answer.after] : [answer.before];
  return `${answer.refused ? `<p class="note">The engine would refuse these changes, so this is what happens if you change nothing.</p>` : ""}<table class="cmp"><thead><tr><th>Expected over the next year</th>${two ? "<th>If you change nothing</th><th>With your changes</th>" : "<th>If you change nothing</th>"}</tr></thead>
    <tbody>${rows.map(([label, get]) => `<tr><td>${label}</td>${sides.map((s) => `<td>${get(s)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}

function marketing() {
  const now = view.marketing_budget, m = parseFloat($("m-budget")?.value) || 0;
  const starter = view.first_set_up && !Object.keys(draftOf()).some((k) => k !== "note" && k !== "first_product");
  const setUp = !view.first_set_up ? "" : starter ? `<p class="note">Nothing changed yet, so the starter plan will be used: a broker agreement and <b>R1.0m</b> a quarter of marketing.</p>`
    : `<p class="note">Once you change something, the starter plan is no longer added: only what you set here happens (tick the broker agreement under Distribution if you want brokers).</p>`;
  const reached = starter ? "" : m === now ? `At <b>${R(m)}</b> a quarter your direct channel reaches about <b>${N(consider(view, m))}</b> people this quarter.`
    : `People your direct channel reaches this quarter: <b>${N(consider(view, now))}</b> at ${R(now)}, <b>${N(consider(view, m))}</b> at ${R(m)}.`;
  const a = current()?.q4;
  if (!a) return `${setUp}<p>${reached}</p>${WAIT}`;
  return `${setUp}${reached ? `<p>${reached}</p>` : ""}${compare(a, [
    ["Policies sold direct", (s) => N(s.year.sales_direct)],
    ["Direct: marketing and brand spend per sale", (s) => per(s.year.money_out.marketing, s.year.sales_direct)],
    ["Policies sold by brokers", (s) => N(s.year.sales_broker)],
    ["Broker: first-year commission per sale", (s) => per(s.year.commission_initial, s.year.sales_broker)],
  ])}<p class="note">Marketing is paid whether or not anyone buys; a broker is paid only for a sale. Brand spending pays off later than this year.</p>`;
}

function commission() {
  const paid = rep?.ledger?.commission_initial, sold = rep?.new_business?.[0];
  const last = rep ? `Last quarter you paid brokers <b>${R(rep.commission ?? 0)}</b>${sold > 0 ? ` (<b>${R((paid ?? 0) / sold)}</b> of first-year commission per policy they sold)` : ""}.`
    : "You have not paid any commission yet.";
  const a = current()?.q1;
  if (!a) return `${last} Working out next quarter…`;
  const side = pick(a), row = side.rows[0], year = current().q4;
  return `${last} Next quarter, expect <b>${R(row.money_out.commission)}</b>${row.sales_broker >= 0.5 ? ` (<b>${R(row.commission_initial / row.sales_broker)}</b> per policy sold)` : ""}${changed(a) ? " with your changes" : ""}.${year ? ` Over the next year: <b>${Rm(pick(year).year.money_out.commission)}</b>.` : ""}`;
}

/** How many policies in force pay for each running cost, and where the book is heading. */
function cover() {
  const a = current()?.q4;
  if (!a) return WAIT;
  const s = pick(a), y = s.year;
  if (!(y.policy_years > 0)) return `<p class="note">No policies are expected in the next year, so there is nothing yet to pay the running costs.</p>`;
  const prem = y.money_in.premiums / y.policy_years, renew = (y.money_out.commission - y.commission_initial) / y.policy_years;
  const claims = y.money_out.claims / y.policy_years, left = prem - renew - claims;
  const costs = [["Staff", y.money_out.staff], ["Office", y.money_out.office], ["Head office", y.head_office], ["Marketing", y.money_out.marketing]];
  const need = (x) => (left > 0 ? N(x / left) : "–");
  const all = costs.reduce((t, [, x]) => t + x, 0);
  const inForce = (rep?.in_force_end ?? []).reduce((t, x) => t + x, 0);
  const table = `<table class="cmp"><thead><tr><th>Running cost</th><th>Next year</th><th>Policies needed to cover it</th></tr></thead><tbody>
    ${costs.map(([n, x]) => `<tr><td>${n}</td><td>${Rm(x)}</td><td>${need(x)}</td></tr>`).join("")}
    <tr><td><b>All four</b></td><td><b>${Rm(all)}</b></td><td><b>${need(all)}</b></td></tr></tbody></table>`;
  return `<p><b>How many policies pay for your running costs</b>${changed(a) ? " (with your changes)" : ""}</p>
    ${left > 0 ? `<p class="note">An average policy pays <b>${R(prem)}</b> a year. After ${R(renew)} renewal commission and ${R(claims)} expected claims, <b>${R(left)}</b> is left towards running costs.</p>`
      : `<p class="dn">At these prices no number of policies covers this cost: an average policy pays ${R(prem)} a year and ${R(renew + claims)} of it goes on renewal commission and expected claims.</p>`}
    ${table}
    <p>Policies in force: <b>${N(inForce)}</b> now, then expected ${s.rows.map((r, i) => `<b>${N(r.in_force)}</b> <span class="note">(Q+${i + 1})</span>`).join(", ")}.</p>
    <p class="note">Claims are for the book as it is over this year. A book that has been on for a while claims more, so it will need more policies than this.</p>`;
}

const uwHires = (d) => (d.hire?.underwriter ?? 0) + (d.hire?.grad_underwriter ?? 0);
let draftOf = () => ({});

function hiring() {
  const c = current(), a = c?.q4;
  if (!a) return WAIT;
  if (a.refused) return `<p style="margin:0" class="dn">The engine would refuse these changes: ${esc(a.refused)}.</p>`;
  const d = draftOf(), lost = (side) => N(side.year.lost_sales), mine = pick(a), hires = uwHires(d);
  let text;
  if (hires > 0) {
    const rest = withoutHire(d), other = rest === "{}" ? a.before : c.extras.nohire?.refused ? null : pick(c.extras.nohire);
    text = `Applications lost for lack of underwriters over the next year: <b>${lost(mine)}</b> with your underwriter hire${hires > 1 ? "s" : ""}, ${other ? `<b>${N(other.year.lost_sales)}</b> without` : c.extras.nohire?.refused ? "the engine cannot work out the figure without" : "working out the figure without"}.`;
  } else if (mine.year.lost_sales >= 0.5) {
    const no = c.extras.plus1?.refused, more = no ? null : pick(c.extras.plus1);
    text = `<span class="dn">About <b>${lost(mine)}</b> applications would be lost over the next year for lack of underwriters.</span> ${no ? `You cannot hire one more as things stand: ${esc(no)}.` : `With one more underwriter: ${more ? `<b>${N(more.year.lost_sales)}</b>` : "working out…"}.`}`;
  } else text = "No applications are expected to be lost for lack of underwriters over the next year.";
  return `<p style="margin:0">${text}</p><p class="note" style="margin:.3rem 0 0">A new hire starts next quarter.</p>`;
}

function withoutHire(d) {
  const { underwriter, grad_underwriter, ...others } = d.hire ?? {};
  const out = { ...d, hire: others };
  if (!Object.keys(others).length) delete out.hire;
  delete out.note;
  return JSON.stringify(out);
}

const BOXES = [["fx-marketing", marketing], ["fx-commission", commission], ["fx-cover", cover], ["fx-staff", hiring]];

function draw() {
  for (const [id, build] of BOXES) {
    const el = $(id); if (!el || !view) continue;
    el.hidden = fc === null; // no forecast from the engine: show nothing rather than a spinner for ever
    if (fc === null) continue;
    el.classList.toggle("fx-stale", !!fc.stale);
    const html = build();
    if (el.dataset.html !== html) el.innerHTML = el.dataset.html = html;
  }
}

/** The Decisions form was built or changed: redraw the help from what is already known. */
export function syncEffects(v, report, draft) { view = v; rep = report ?? null; draftOf = draft; draw(); }

/** The cost table sits inside an info panel that is redrawn as a whole, so it starts out filled. */
export const coverBox = () => `<div id="fx-cover" class="fx"${fc === null ? " hidden" : ""}>${fc && view ? cover() : ""}</div>`;

/** What else the money bar should forecast for this draft: only for the Staffing tab while it is on screen. */
export function extraForecasts(draftJson) {
  const panel = document.querySelector('#decisions-form .panel[data-sec="staffing"]');
  if (!panel || panel.hidden || !panel.offsetParent) return [];
  const d = JSON.parse(draftJson);
  if (uwHires(d) > 0) { const rest = withoutHire(d); return rest === "{}" ? [] : [{ id: "nohire", draft: rest }]; }
  if (!current() || pick(current().q4)?.year.lost_sales < 0.5) return [];
  return [{ id: "plus1", draft: JSON.stringify({ ...d, hire: { ...d.hire, underwriter: 1 } }) }];
}

document.addEventListener("forecast", (e) => { fc = e.detail; draw(); });
