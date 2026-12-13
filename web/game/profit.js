// Claude-written. Profit test screen: what you see depends on the product's model level (0, 1, 2).
const $ = (id) => document.getElementById(id);
const R = (x) => (x == null ? "–" : "R" + Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " "));
const P = (x) => (x == null ? "–" : (x * 100).toFixed(1) + "%");
const NAMES = { claims: "Claims", commission: "Commission", expenses: "Expenses", interest: "Interest earned", tax: "Tax", profit: "Profit after tax" };

export async function runProfit(py) {
  const args = ["level_term", +$("pt-sex").value, +$("pt-age").value, +$("pt-term").value, +$("pt-sum").value];
  $("pt-out").textContent = "Running…";
  let r;
  try { r = await py.game("profit_test", ...args); }
  catch (e) { $("pt-out").textContent = "Cannot run: " + e.message; return; }
  const s = r.summary, lvl = r.level;
  let h = `<p>Level ${lvl} model. Premium ${R(r.premium)} a year (rate ${r.rate_per_1000.toFixed(2)} per R1,000).
    ${lvl < 2 ? "A model upgrade project unlocks " + (lvl === 0 ? "the by-year grid, NPV, IRR and the premium that meets your rule" : "stress tests and the capital view") + "." : ""}</p>
    <h3>Over the life of one policy (undiscounted)</h3><table><tbody>
    <tr><td>Premiums</td><td>${R(s.premiums)}</td></tr><tr><td>Claims (deaths, maturities, surrenders)</td><td>${R(s.claims)}</td></tr>
    <tr><td>Commission</td><td>${R(s.commission)}</td></tr><tr><td>Expenses</td><td>${R(s.expenses)}</td></tr>
    <tr><td>Interest earned</td><td>${R(s.interest)}</td></tr><tr><td>Profit before tax</td><td>${R(s.profit)}</td></tr>
    <tr><td>Tax</td><td>${R(s.tax)}</td></tr><tr><td>Profit after tax</td><td>${R(s.profit_after_tax)}</td></tr>
    <tr><td>Claims ratio</td><td>${P(s.claims_ratio)}</td></tr></tbody></table>
    <div class="stackbar">${Object.entries(s.shares).map(([k, v]) => v > 0 ? `<span class="seg seg-${k}" style="flex:${v}" title="${NAMES[k]} ${P(v)}">${NAMES[k]} ${P(v)}</span>` : "").join("")}</div>`;
  if (r.metrics) {
    const m = r.metrics;
    h += `<h3>Measures at your risk discount rate</h3><table><tbody>
      <tr><td>NPV</td><td>${R(m.npv)}</td></tr><tr><td>Margin (NPV ÷ EPV of premiums)</td><td>${P(m.margin)}</td></tr>
      <tr><td>IRR</td><td>${m.irr == null ? "none" : P(m.irr)}</td></tr><tr><td>Discounted payback</td><td>${m.payback == null ? "never" : m.payback + " years"}</td></tr>
      <tr><td>Premium that meets your rule (G*)</td><td>${R(r.g_star)}</td></tr></tbody></table>
      <h3>By policy year (per policy in force at the start of the year)</h3><table><thead><tr><th>Year</th><th>In force</th><th>Premium</th><th>Claims</th><th>Expenses</th><th>Reserve</th><th>Profit</th></tr></thead><tbody>
      ${r.grid.year.map((y, i) => `<tr><td>${y}</td><td>${r.grid.in_force[i].toFixed(3)}</td><td>${R(r.grid.premium[i])}</td><td>${R(r.grid.death_claims[i])}</td><td>${R(r.grid.expenses[i])}</td><td>${R(r.grid.reserve_start[i])}</td><td>${R(r.grid.profit[i])}</td></tr>`).join("")}</tbody></table>`;
  }
  if (r.stresses) {
    h += `<h3>Stress tests</h3><table><thead><tr><th>Scenario</th><th>NPV</th><th>Margin</th><th>IRR</th><th>G*</th></tr></thead><tbody>
      ${r.stresses.map((x) => `<tr><td>${x.label}</td><td>${R(x.npv)}</td><td>${P(x.margin)}</td><td>${x.irr == null ? "none" : P(x.irr)}</td><td>${R(x.g_star)}</td></tr>`).join("")}</tbody></table>`;
  }
  if (r.capital) {
    const c = r.capital;
    h += `<h3>Capital</h3><p>Cash needed per policy at issue ${R(c.new_business_strain)}; present value of capital held ${R(c.pv_capital)}; return on capital ${P(c.return_on_capital)}.</p>`;
  }
  $("pt-out").innerHTML = h;
}
