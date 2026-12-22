// Claude-written. The running-cost breakdown under Pricing > Expenses: what the company really spends each quarter against the
// premiums it takes, and how many policies the current expense assumptions need to cover it. Info only: no engine change.
// Data: the last Report (ledger, premiums, new_business, in_force_end) and the expense inputs on this page.
import { $, N, P, R } from "./ui.js";

const sum = (o, keys) => keys.reduce((a, k) => a + (o?.[k] ?? 0), 0);
const num = (id, d = 0) => { const x = parseFloat($(id)?.value); return isFinite(x) ? x : d; };

/** The ledger split into the lines a pricing actuary cares about. fixed = does not move with sales. */
export function costLines(ledger) {
  const L = ledger ?? {};
  return [
    { name: "Salaries", v: sum(L, ["salaries_underwriter", "salaries_operations", "salaries_actuary"]), fixed: true },
    { name: "Rent and office upkeep", v: sum(L, ["rent", "building_upkeep"]), fixed: true },
    { name: "Head office", v: L.head_office ?? 0, fixed: true },
    { name: "Marketing", v: L.marketing ?? 0, fixed: true },
    { name: "Commission", v: sum(L, ["commission_initial", "commission_renewal"]), fixed: false },
    { name: "Medical evidence", v: L.medical_evidence ?? 0, fixed: false },
    { name: "Outsourcing", v: L.outsourcing ?? 0, fixed: false },
    { name: "Research, interest and other", v: sum(L, ["research", "interest", "one_offs"]), fixed: true },
  ];
}

export function costBreakdown(c) {
  const rep = c.rep, dt = c.v.ops_info?.dt ?? 0.25, yr = 1 / dt;
  const e = num("p-e", (c.v.products.level_term ?? Object.values(c.v.products)[0]).assumptions.renewal_expense), c0 = num("p-c0"), cr = num("p-cr");
  if (!rep?.ledger || !Object.keys(rep.ledger).length) {
    return `<div class="card inner" style="margin-top:.6rem"><div class="hd"><h3>Your running costs against premium</h3></div>
      <p class="note">This fills in after your first quarter: it splits what you really spend (salaries, rent, commission, medical and the rest) and sets it against the premiums you take. Your pricing has to cover all of it. At your renewal expense of <b>${R(e)}</b> a policy a year, every policy in force pays <b>${R(e)}</b> towards fixed costs.</p></div>`;
  }
  const lines = costLines(rep.ledger), prem = rep.premiums ?? 0, inforce = (rep.in_force_end ?? []).reduce((a, b) => a + b, 0);
  const sold = (rep.new_business ?? []).reduce((a, b) => a + b, 0), total = lines.reduce((a, l) => a + l.v, 0);
  const fixedQ = lines.filter((l) => l.fixed).reduce((a, l) => a + l.v, 0), comm = lines.find((l) => l.name === "Commission").v;
  const rows = lines.filter((l) => l.v > 0).map((l) => `<tr><td>${l.name}${l.fixed ? "" : ' <span class="note">(grows with sales)</span>'}</td><td>${R(l.v)}</td><td>${prem > 0 ? P(l.v / prem, 0) : "–"}</td></tr>`).join("");
  // Per policy-year: the premium an average policy pays, and what the renewal expense in your price loads towards fixed costs.
  const avgPrem = inforce > 0 ? (prem * yr) / inforce : null;
  const fixedYr = fixedQ * yr;
  const needByLoading = e > 0 ? fixedYr / e : null; // policies in force whose renewal-expense loading pays the fixed costs
  const impliedE = inforce > 0 ? fixedYr / inforce : null;
  const salesYr = sold * yr;
  const claimsYr = (rep.claims_paid ?? 0) * yr, varYr = lines.filter((l) => !l.fixed).reduce((a, l) => a + l.v, 0) * yr;
  const margin = inforce > 0 && avgPrem ? avgPrem - (claimsYr + varYr) / inforce : null; // per policy-year, before fixed costs
  const needByMargin = margin > 0 ? fixedYr / margin : null;
  const years = (n) => (n == null || n <= inforce ? null : salesYr > 0 ? (n - inforce) / salesYr : Infinity);
  const when = (n) => { const y = years(n); return y == null ? `<b class="up">you are past it</b> (${N(inforce)} in force)` : y === Infinity ? "with no sales, never" : `about <b>${y.toFixed(1)} years</b> at your current sales, before lapses`; };
  const firstComm = avgPrem ? c0 * avgPrem : null;
  return `<div class="card inner" style="margin-top:.6rem"><div class="hd"><h3>Your running costs against premium</h3><span class="note">last quarter, from your own ledger</span></div>
    <table class="cmp"><thead><tr><th>Cost</th><th>Last quarter</th><th>% of premium</th></tr></thead><tbody>${rows}
      <tr><td><b>All costs</b> <span class="note">before claims</span></td><td><b>${R(total)}</b></td><td><b>${prem > 0 ? P(total / prem, 0) : "–"}</b></td></tr>
      <tr><td>Premiums taken</td><td>${R(prem)}</td><td>100%</td></tr></tbody></table>
    ${prem > 0 && total > prem ? `<p class="info" style="margin:.5rem 0">Costs are <b>${(total / prem).toFixed(1)} times</b> the premium you took. That is normal for a young book: fixed costs are spread over few policies. The price has to carry them as the book grows.</p>` : ""}
    <p><b>What your price assumes against what it has to cover (a year, at today's costs):</b></p>
    <ul class="why">
      <li>Fixed costs (salaries, rent, head office, marketing and the rest): <b>${R(fixedYr)}</b> a year. Your price loads <b>${R(e)}</b> a policy a year for renewal expenses${impliedE ? `; spread over your ${N(inforce)} policies in force the fixed costs really come to <b>${R(impliedE)}</b> each` : ""}.</li>
      ${needByLoading ? `<li>At that loading you need <b>${N(needByLoading)} policies in force</b> to cover fixed costs: ${when(needByLoading)}.</li>` : ""}
      ${needByMargin ? `<li>On what policies actually earned last quarter (premium less claims, commission and medical: <b>${R(margin)}</b> a policy a year) you need <b>${N(needByMargin)} in force</b>: ${when(needByMargin)}.</li>` : margin != null ? `<li class="dn">Each policy is earning <b>${R(margin)}</b> a year after claims, commission and medical, so no book size covers fixed costs yet. Look at the price or the claims.</li>` : ""}
      <li>Commission last quarter was <b>${R(comm)}</b>${prem > 0 ? ` (${P(comm / prem, 0)} of premium)` : ""}. You assume ${P(c0, 0)} of the first year's premium and ${P(cr, 0)} after${firstComm ? `: about <b>${R(firstComm)}</b> on a new policy of an average ${R(avgPrem)} a year` : ""}.</li>
      <li>Sales: <b>${N(sold)}</b> new policies last quarter, about <b>${N(salesYr)}</b> a year if that continues. ${inforce > 0 ? `You hold ${N(inforce)}.` : ""}</li>
    </ul>
    <p class="note">Fixed costs do not shrink when you sell less, so a price that loads too little for expenses loses money until the book is big enough. Raise the renewal expense in your price, or sell more. The impact preview shows what a change does to sales.</p></div>`;
}
