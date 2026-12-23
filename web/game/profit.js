// Claude-written. Profit test screen (docs/ui-plan.md, stage 5): single-policy tabs (Overview, Cash flow, Stress tests,
// Model upgrades) and the new-business view (value of the policies actually sold last quarter). Output is gated by model level.
import { $, F2, N, P, R, Rm } from "./ui.js";
import { COLORS, lineChart, waterfall } from "./charts.js";

let tab = "overview", py = null, single = null, nb = null, queue = [];

const TABS = [["overview", "Overview"], ["cashflow", "Cash flow"], ["stress", "Stress tests"], ["newbiz", "New business"], ["upgrades", "Model upgrades"]];
const UNLOCK = [
  ["Level 0", "Free. Totals over the life of one policy: premiums, claims, commission, expenses, interest, tax and profit, undiscounted."],
  ["Level 1", "A by-policy-year grid, NPV, IRR, margin, payback, and the premium that meets your profit rule (G*). One model upgrade project."],
  ["Level 2", "Stress tests (mortality, lapses, expenses, interest) and the capital view: SCR by year, return on capital, cash strain at issue. Two more projects."],
];

const lock = (lvl, what) => `<div class="card"><h3>🔒 Locked: needs model level ${lvl}</h3><p class="note">${what}</p>
  <p><button class="ghost" data-goto="projects" data-tab="projects">Plan a model upgrade →</button></p></div>`;

export async function runProfit(pyWorker) {
  py = pyWorker;
  const inputs = [+$("pt-sex").value, +$("pt-age").value, +$("pt-term").value, +$("pt-sum").value];
  $("pt-out").innerHTML = `<p class="note">Running…</p>`;
  try {
    const v = await py.game("setup_view");
    queue = v.project_queue;
    single = await py.game("profit_test", Object.keys(v.products)[0], ...inputs); // your first product
    nb = await py.game("new_business");
  }
  catch (e) { $("pt-out").innerHTML = `<div class="error">Cannot run: ${e.message}</div>`; return; }
  draw();
}

/** Called when the screen opens: show new business straight away, even before a single-policy test is run. */
export function staleProfit() { single = null; nb = null; }
export async function openProfit(pyWorker) {
  py = pyWorker;
  if (!single) await runProfit(pyWorker);
}

function draw() {
  const out = $("pt-out");
  out.innerHTML = `<div class="tabs">${TABS.map(([id, t]) => `<button class="subnav tab" data-tab="${id}" aria-current="${id === tab}">${t}</button>`).join("")}</div><div id="pt-tab"></div>`;
  out.onclick = (e) => {
    const t = e.target.closest("[data-tab]"); if (t) { tab = t.dataset.tab; draw(); }
    const g = e.target.closest("[data-goto]"); if (g) document.dispatchEvent(new CustomEvent("goto", { detail: { screen: "decisions", section: g.dataset.goto, tab: g.dataset.tab } }));
  };
  $("pt-tab").innerHTML = { overview, cashflow, stress, newbiz, upgrades }[tab]();
}

function metricsCard(r) {
  const m = r.metrics, s = r.summary;
  const row = (k, v, x) => `<tr><td${x ? ` data-explain="${x}"` : ""}>${k}</td><td><b>${v}</b></td></tr>`;
  return `<div class="card"><div class="hd"><h3>Key metrics</h3><span class="note">one policy, level ${r.level}</span></div><table><tbody>
    ${m ? row("NPV", R(m.npv), "npv") + row("IRR", m.irr == null ? "none" : P(m.irr), "irr") + row("Profit margin (NPV ÷ EPV premiums)", P(m.margin), "margin_pct") + row("Discounted payback", m.payback == null ? "never" : m.payback + " years", "payback") + row("Premium that meets your rule (G*)", R(r.g_star), "g_star")
      : `<tr><td colspan="2" class="note">NPV, IRR and margin unlock at model level 1.</td></tr>`}
    ${row("Claims ratio", P(s.claims_ratio), "claims_ratio")}${row("Premium a year", R(r.premium))}${row("Rate per R1,000", F2(r.rate_per_1000))}</tbody></table></div>`;
}

function overview() {
  const r = single, s = r.summary;
  const steps = [
    { label: "Premiums", value: s.premiums, total: true }, { label: "Claims", value: -s.claims }, { label: "Expenses", value: -s.expenses },
    { label: "Commission", value: -s.commission }, { label: "Interest", value: s.interest }, { label: "Tax", value: -s.tax },
    { label: "Profit", value: s.profit_after_tax, total: true }];
  const note = s.claims_ratio > 0.85 ? "Claims take most of the premium: the margin is thin. Check A/E before cutting price."
    : s.profit_after_tax <= 0 ? "This policy loses money over its life at your current rates." : "Over its life this policy keeps a share of premium as profit after tax.";
  return `<div class="row cols-main"><div class="card"><div class="hd"><h3>Profit breakdown</h3><span class="note">rand per policy over its whole life, undiscounted</span></div>
    ${waterfall({ steps, fmt: (v) => N(Math.round(v)) })}
    <details class="nums"><summary>Show the numbers</summary><table><tbody>${steps.map((x) => `<tr><td>${x.label}</td><td>${R(x.value)}</td></tr>`).join("")}</tbody></table></details></div>
    ${metricsCard(r)}</div><div class="info">ⓘ ${note} Level ${r.level} model.</div>`;
}

function cashflow() {
  const r = single;
  if (!r.grid) return lock(1, "The by-policy-year cash flow, with NPV and IRR, comes with the first model upgrade.");
  const g = r.grid, w = g.in_force, lab = g.year.map((y) => "Y" + y);
  const wt = (a) => a.map((x, i) => x * w[i]);
  const claims = g.death_claims.map((x, i) => x + g.survival[i] + g.surrenders[i]);
  return `<div class="card"><div class="hd"><h3>Cash flow by policy year</h3><span class="note">expected rand per policy sold, by year</span></div>
    ${lineChart({ labels: lab, fmt: Rm, height: 240, title: "Cash flow", series: [
      { name: "Premium", color: COLORS.good, values: wt(g.premium) }, { name: "Claims", color: COLORS.bad, values: wt(claims) },
      { name: "Expenses and commission", color: COLORS.warn, values: wt(g.expenses.map((x, i) => x + g.commission[i])) },
      { name: "Profit", color: COLORS.blue, values: g.signature }] })}
    <details class="nums"><summary>Show the numbers</summary><div class="scroll-x"><table><thead><tr><th>Year</th><th>In force</th><th>Premium</th><th>Claims</th><th>Expenses</th><th>Reserve</th><th>Profit</th></tr></thead><tbody>
    ${g.year.map((y, i) => `<tr><td>${y}</td><td>${w[i].toFixed(3)}</td><td>${R(g.premium[i])}</td><td>${R(claims[i])}</td><td>${R(g.expenses[i])}</td><td>${R(g.reserve_start[i])}</td><td>${R(g.profit[i])}</td></tr>`).join("")}</tbody></table></div></details></div>`;
}

function stress() {
  const r = single;
  if (!r.stresses) return lock(2, "Stress tests show NPV under heavier mortality, more lapses, higher expenses and lower interest, beside your base case.");
  const xs = r.stresses, W = 620, L = 150, H = 26 * xs.length + 20;
  const lo = Math.min(0, ...xs.map((x) => x.npv)), hi = Math.max(0, ...xs.map((x) => x.npv)), span = hi - lo || 1;
  const X = (v) => L + ((v - lo) / span) * (W - L - 60);
  const bars = xs.map((x, i) => `<g><text x="${L - 8}" y="${i * 26 + 18}" text-anchor="end">${x.label}</text>
    <rect x="${Math.min(X(0), X(x.npv))}" y="${i * 26 + 5}" width="${Math.max(1.5, Math.abs(X(x.npv) - X(0)))}" height="16" rx="2" fill="${i === 0 ? COLORS.blue : x.npv >= 0 ? COLORS.good : COLORS.bad}" fill-opacity="${i === 0 ? 1 : .8}"/>
    <text x="${X(Math.max(0, x.npv)) + 6}" y="${i * 26 + 18}" style="fill:var(--fg)">${Rm(x.npv)}</text></g>`).join("");
  return `<div class="card"><div class="hd"><h3>NPV under stress</h3><span class="note">per policy; the base case is blue</span></div>
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Stress tests"><line x1="${X(0)}" x2="${X(0)}" y1="0" y2="${H}" stroke="${COLORS.grid}"/>${bars}</svg>
    <details class="nums"><summary>Show the numbers</summary><table><thead><tr><th>Scenario</th><th>NPV</th><th>Margin</th><th>IRR</th><th>G*</th></tr></thead><tbody>
    ${xs.map((x) => `<tr><td>${x.label}</td><td>${R(x.npv)}</td><td>${P(x.margin)}</td><td>${x.irr == null ? "none" : P(x.irr)}</td><td>${R(x.g_star)}</td></tr>`).join("")}</tbody></table></details></div>
    ${r.capital ? `<div class="card" style="margin-top:1rem"><h3>Capital</h3><p>Cash needed per policy at issue <b>${R(r.capital.new_business_strain)}</b> · PV of capital held <b>${R(r.capital.pv_capital)}</b> · return on capital <b>${P(r.capital.return_on_capital)}</b>.</p></div>` : ""}`;
}

function newbiz() {
  if (!nb || nb.n === 0) return `<div class="card"><h3>Value of new business</h3><p class="note">Run a quarter first. This view runs the profit test over every policy you actually sold last quarter.</p></div>`;
  const t = nb.totals, steps = [
    { label: "Premiums", value: t.premiums, total: true }, { label: "Claims", value: -t.claims }, { label: "Expenses", value: -t.expenses },
    { label: "Commission", value: -t.commission }, { label: "Interest", value: t.interest }, { label: "Tax", value: -t.tax }, { label: "Profit", value: t.profit_after_tax, total: true }];
  return `<div class="row cols-main"><div class="card"><div class="hd"><h3>Last quarter's new business</h3><span class="note">${N(nb.n)} policies, undiscounted over their lives</span></div>
    ${waterfall({ steps, fmt: (v) => Rm(v) })}</div>
    <div class="card"><div class="hd"><h3>Value of new business</h3></div><table><tbody>
    <tr><td>Policies sold</td><td><b>${N(nb.n)}</b></td></tr><tr><td>Annual premium written</td><td><b>${R(nb.annual_premium)}</b></td></tr>
    ${nb.npv != null ? `<tr><td>Value of new business (NPV)</td><td><b class="${nb.npv >= 0 ? "up" : "dn"}">${R(nb.npv)}</b></td></tr><tr><td>NPV per policy</td><td><b>${R(nb.npv_per_policy)}</b></td></tr>
      <tr><td>Margin</td><td><b>${P(nb.margin)}</b></td></tr><tr><td>IRR</td><td><b>${nb.irr == null ? "none" : P(nb.irr)}</b></td></tr>`
      : `<tr><td colspan="2" class="note">NPV, IRR and margin unlock at model level 1.</td></tr>`}</tbody></table>
    <p class="note">${nb.assumption}. This is what growth is worth: it feeds your embedded value and share price.</p></div></div>`;
}

function upgrades() {
  const lvl = single.model_level;
  return `<div class="card"><div class="hd"><h3>Model upgrades</h3><span class="note">your level: ${lvl}</span></div>
    <table><tbody>${UNLOCK.map(([n, t], i) => `<tr><td style="white-space:nowrap"><b class="${i <= lvl ? "up" : "flat"}">${i <= lvl ? "✓" : "🔒"} ${n}</b></td><td style="text-align:left">${t}</td></tr>`).join("")}</tbody></table>
    <p class="note">Each upgrade is an actuarial project: it needs a free product actuary and takes about a quarter each. Queue now: ${queue.join(", ") || "empty"}.</p>
    ${lvl < 2 ? `<p><button data-goto="projects" data-tab="projects">Plan a model upgrade →</button></p>` : `<p class="up">You have every level.</p>`}</div>`;
}
