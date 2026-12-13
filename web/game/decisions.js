// Claude-written. Decisions screen: builds a form from game_api.setup_view() and returns only what changed.
const $ = (id) => document.getElementById(id);
const rand = (x) => "R" + Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " ");
const num = (id) => parseFloat($(id).value);
const opt = (list, sel) => list.map((v) => `<option ${v === sel ? "selected" : ""}>${v}</option>`).join("");

let view = null, py = null;

/** Forget the draft: the next visit to Decisions rebuilds the form from the engine's current set-up. */
export function resetDraft() { view = null; }

/** Builds the form once per quarter. Visiting other tabs and coming back keeps what was typed. */
export async function loadDecisions(pyWorker, force = false) {
  py = pyWorker;
  if (view && !force) return;
  view = await py.game("setup_view");
  const v = view, ch = v.choices, line = v.products.level_term;
  const a = line.assumptions, c = line.criterion, pb = v.pricing_basis, rb = v.reserving_basis;
  const staff = ch.roles.map((r) => `<tr><td>${r.replaceAll("_", " ")}</td><td>${v.staff[r]}${v.hires_arriving[r] ? ` (+${v.hires_arriving[r]} arriving)` : ""}</td>
      <td>${rand(v.costs.salary[r])}</td><td><input id="hire-${r}" type="number" min="0" value="0"></td><td><input id="fire-${r}" type="number" min="0" value="0"></td></tr>`).join("");
  $("decisions-form").innerHTML = `
  ${v.first_set_up ? `<p class="note warn">This is your set-up quarter: price, basis and launch changes are free and immediate. After this, each pricing or basis change is an actuarial project that waits for a free actuary.</p>` : ""}
  <fieldset><legend>Pricing, ${v.first_set_up ? "now" : "queued as a project"}</legend>
    <div class="grid">
      <label>Margin (loading) <input id="p-margin" type="number" step="0.01" value="${a.margin}"></label>
      <label>Initial expense per policy (R) <input id="p-I" type="number" value="${a.initial_expense}"></label>
      <label>Renewal expense per policy a year (R) <input id="p-e" type="number" value="${a.renewal_expense}"></label>
      <label>Claim expense (R) <input id="p-f" type="number" value="${a.claim_expense}"></label>
      <label>Initial commission <input id="p-c0" type="number" step="0.01" value="${a.commission_initial}"></label>
      <label>Renewal commission <input id="p-cr" type="number" step="0.01" value="${a.commission_renewal}"></label>
      <label>Pricing table <select id="b-table">${opt(v.bases, pb.table)}</select></label>
      <label>Multiplier m <input id="b-m" type="number" step="0.01" value="${pb.multiplier}"></label>
      <label>Interest i <input id="b-i" type="number" step="0.005" value="${pb.interest}"></label>
      <label>Price scale (manual, × list) <input id="p-scale" type="number" step="0.01" value="1"></label>
      <label>Profit test rule <select id="c-kind">${opt(ch.profit_criteria, c.kind)}</select></label>
      <label>Target <input id="c-target" type="number" step="0.01" value="${c.target}"></label>
    </div>
    <p class="note" id="price-preview"></p>
    <p><label><input id="p-lapses" type="checkbox" ${line.lapses_in_pricing ? "checked" : ""}> Allow for lapses in pricing</label></p>
  </fieldset>
  <fieldset><legend>Reserving basis</legend><div class="grid">
    <label>Table <select id="r-table">${opt(v.bases, rb.table)}</select></label>
    <label>Multiplier m <input id="r-m" type="number" step="0.01" value="${rb.multiplier}"></label>
    <label>Interest i <input id="r-i" type="number" step="0.005" value="${rb.interest}"></label></div></fieldset>
  <fieldset><legend>Sales</legend><div class="grid">
    <label>Marketing budget (R a quarter) <input id="m-budget" type="number" step="10000" value="${v.marketing_budget}"></label>
    <label><input id="ch-broker" type="checkbox" ${v.channels_on.broker ? "checked" : ""}> Broker channel on ${v.broker_agreement_step < 0 ? `(needs an agreement, ${rand(v.costs.broker_fee)})` : ""}</label>
    <label><input id="ch-direct" type="checkbox" ${v.channels_on.direct ? "checked" : ""}> Direct channel on</label>
    <label>Underwriting, broker <select id="uw-broker">${opt(ch.underwriting, v.underwriting.broker)}</select></label>
    <label>Underwriting, direct <select id="uw-direct">${opt(ch.underwriting, v.underwriting.direct)}</select></label>
    <label><input id="sign-broker" type="checkbox"> Sign a broker agreement</label></div></fieldset>
  <fieldset><legend>Staff</legend><table><thead><tr><th>Role</th><th>Now</th><th>Cost a year</th><th>Hire</th><th>Let go</th></tr></thead><tbody>${staff}</tbody></table></fieldset>
  <fieldset><legend>Office and loans</legend><div class="grid">
    <label>Office now: ${v.office.size}${v.office.owned ? " (owned)" : " (rented)"}. Move to <select id="o-move"><option value="">stay</option>${opt(ch.office_sizes)}</select></label>
    <label><input id="o-buy" type="checkbox"> Buy the office</label><label><input id="o-sell" type="checkbox" ${v.office.owned ? "" : "disabled"}> Sell the office</label>
    <label>Mortgage (needs a bought office; owed ${rand(v.loans.mortgage)}) <input id="l-mort" type="number" step="100000" value="0"></label>
    <label>Subordinated loan (owed ${rand(v.loans.sub_loan)}) <input id="l-sub" type="number" step="100000" value="0"></label>
    <label>Standby facility limit <input id="l-standby" type="number" step="100000" value="${v.loans.standby_limit}"></label></div></fieldset>
  <fieldset><legend>Projects, research, new products</legend><div class="grid">
    <label><input id="pr-model" type="checkbox"> Model upgrade project</label>
    ${ch.research.map((r) => `<label><input class="research" value="${r}" type="checkbox"> Buy ${r.replaceAll("_", " ")}</label>`).join("")}
    </div><p class="note">Queue now: ${v.project_queue.join(", ") || "empty"}</p></fieldset>
  <fieldset><legend>Reinsurance</legend><div class="grid">
    <label>New treaty <select id="t-kind"><option value="">none</option>${opt(ch.treaty_kinds)}</select></label>
    <label>Share ceded <input id="t-share" type="number" step="0.05" value="0.3"></label>
    <label>Retention (R) <input id="t-ret" type="number" step="100000" value="0"></label>
    <label>Limit (R) <input id="t-lim" type="number" step="1000000" value="0"></label>
    <label>Rate (XOL) <input id="t-rate" type="number" step="0.005" value="0"></label>
    <label>Commission <input id="t-com" type="number" step="0.01" value="0.2"></label></div>
    <p class="note">In force: ${v.treaties.map((t) => t.kind).join(", ") || "none"}</p></fieldset>
  <label>Your note (kept in the history) <input id="d-note" type="text" maxlength="2000" style="width:100%"></label>
  <div class="card actions" style="display:flex;gap:1rem;align-items:center;margin-top:1rem;position:sticky;bottom:.5rem">
    <span class="note" id="change-sum"></span><span style="margin-left:auto"></span>
    <button class="ghost" data-act="reset">Reset to current</button>
    <button data-act="run" id="run-btn">Run quarter →</button></div>`;
  $("decisions-form").oninput = $("decisions-form").onchange = updateSummary;
  $("decisions-form").onclick = (e) => { if (e.target.closest("[data-act=reset]")) loadDecisions(py, true); };
  updateSummary();
  for (const id of ["p-margin", "p-I", "p-e", "p-f", "p-c0", "p-cr", "b-table", "b-m", "b-i"]) $(id).oninput = refreshPreview;
  refreshPreview();
}

function countChanges() {
  try { const d = collectDecisions(); return Object.keys(d).filter((k) => k !== "note").length; } catch { return 0; }
}
function updateSummary() {
  const n = countChanges();
  $("change-sum").textContent = n ? `${n} change${n > 1 ? "s" : ""} will apply when you run the quarter.` : view.first_set_up ? "No changes: the starter plan will be applied." : "No changes: carry on as you are.";
  $("run-btn").textContent = n ? `Run quarter (${n} change${n > 1 ? "s" : ""}) →` : "Run quarter →";
}

const assumptionsNow = () => ({ initial_expense: num("p-I"), renewal_expense: num("p-e"), claim_expense: num("p-f"),
  commission_initial: num("p-c0"), commission_renewal: num("p-cr"), margin: num("p-margin") });
const basisOf = (t, m, i) => ({ table: $(t).value, multiplier: num(m), interest: num(i) });

async function refreshPreview() {
  try {
    const r = await py.game("price_preview", JSON.stringify(assumptionsNow()), JSON.stringify(basisOf("b-table", "b-m", "b-i")));
    const was = view.products.level_term.rates_term20;
    $("price-preview").textContent = "Rate per R1,000, 20-year term, ages " + r.ages.join(" / ") + ": " +
      r.male.map((x) => x.toFixed(2)).join(" / ") + "   (now " + was.male.map((x) => x.toFixed(2)).join(" / ") + ")";
  } catch (e) { $("price-preview").textContent = "Preview failed: " + e.message; }
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Only what differs from the current set-up goes to the engine.
export function collectDecisions() {
  if (!view) return {};
  const v = view, d = {}, line = v.products.level_term;
  const pbNew = basisOf("b-table", "b-m", "b-i"), rbNew = basisOf("r-table", "r-m", "r-i");
  const basisChanged = !same(pbNew, v.pricing_basis);
  if (basisChanged) d.pricing_basis = pbNew;
  if (!same(rbNew, v.reserving_basis)) d.reserving_basis = rbNew;
  const pd = {};
  const an = assumptionsNow();
  if (!same(an, line.assumptions)) pd.assumptions = an;
  const crit = { kind: $("c-kind").value, target: num("c-target"), rdr: line.criterion.rdr };
  if (!same(crit, line.criterion)) pd.criterion = crit;
  if ($("p-lapses").checked !== line.lapses_in_pricing) pd.lapses_in_pricing = $("p-lapses").checked;
  if (num("p-scale") !== 1) pd.price_scale = num("p-scale");
  if (Object.keys(pd).length) d.products = { level_term: pd };
  if (num("m-budget") !== v.marketing_budget) d.marketing_budget = num("m-budget");
  const chn = { broker: $("ch-broker").checked, direct: $("ch-direct").checked };
  if (!same(chn, v.channels_on)) d.channels_on = chn;
  const uw = { broker: $("uw-broker").value, direct: $("uw-direct").value };
  if (!same(uw, v.underwriting)) d.underwriting = uw;
  if ($("sign-broker").checked) d.sign_broker = true;
  const hire = {}, fire = {};
  for (const r of v.choices.roles) {
    if (num(`hire-${r}`) > 0) hire[r] = num(`hire-${r}`);
    if (num(`fire-${r}`) > 0) fire[r] = num(`fire-${r}`);
  }
  if (Object.keys(hire).length) d.hire = hire;
  if (Object.keys(fire).length) d.fire = fire;
  if ($("o-move").value) d.move_office_to = $("o-move").value;
  if ($("o-buy").checked) d.buy_office = true;
  if ($("o-sell").checked) d.sell_office = true;
  if (num("l-mort") > 0) d.borrow_mortgage = num("l-mort");
  if (num("l-sub") > 0) d.borrow_sub_loan = num("l-sub");
  if (num("l-standby") !== v.loans.standby_limit) d.standby_limit = num("l-standby");
  const projects = [];
  if ($("pr-model").checked) projects.push("model_upgrade");
  if (projects.length) d.projects = projects;
  const research = [...document.querySelectorAll(".research:checked")].map((x) => x.value);
  if (research.length) d.buy_research = research;
  if ($("t-kind").value) {
    d.reinsure = [{ kind: $("t-kind").value, share: num("t-share"), retention: num("t-ret"),
      limit: num("t-lim") > 0 ? num("t-lim") : null, rate: num("t-rate"), commission: num("t-com") }];
  }
  if ($("d-note").value.trim()) d.note = $("d-note").value.trim();
  return d;
}
