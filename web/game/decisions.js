// Claude-written. Decisions screen (docs/ui-plan.md, stage 4): Core/Advanced sections, change summary, a live impact preview
// from engine calculations (game_api.impact_preview), key considerations, one "Run quarter" button. The draft is kept.
import { $, F2, N, P, R, Rm, showError } from "./ui.js";

const num = (id) => parseFloat($(id).value);
const opt = (list, sel) => list.map((v) => `<option ${v === sel ? "selected" : ""}>${v}</option>`).join("");
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const CORE = [["pricing", "Pricing"], ["marketing", "Marketing"], ["distribution", "Distribution"], ["underwriting", "Underwriting"], ["staffing", "Staffing"]];
const ADV = [["reserving", "Reserving basis"], ["reinsurance", "Reinsurance"], ["projects", "Research and projects"], ["financing", "Loans and financing"], ["office", "Office"]];
const HINTS = {
  pricing: ["A higher price or margin raises profit on each policy but sells less: the share preview shows the market's reaction if rivals keep their rates.",
    "Policies keep the premium they were sold at. After set-up a price change is a project that waits for a free actuary.", "Cheaper than rivals fills the book fast, and thin margins can lose money on every policy. Check the NPV."],
  marketing: ["Marketing reaches more shoppers on the direct channel; it is a cost every quarter whether or not it sells.", "Spending far beyond what your underwriters can process just turns buyers away."],
  distribution: ["Brokers reach more of the market but take commission. Direct is cheaper per policy but reaches fewer people.", "A broker agreement costs a one-off fee."],
  underwriting: ["Full underwriting screens out bad risks but takes underwriter time and costs for medical evidence.", "Simplified is fast and cheap, but you will see more claims than your table expects: watch A/E."],
  staffing: ["Underwriters and operations staff set how many applications you can process. Actuaries run your pricing, reserving and product projects.", "Hires arrive next quarter and cost a recruitment fee. Letting people go costs severance."],
  reserving: ["A heavier reserving basis puts more money aside now and lowers profit today, and protects you if deaths run high.", "Changing it is a project."],
  reinsurance: ["Reinsurance gives away premium to reduce claim swings and the capital you must hold. Quota share cedes a fraction; excess of loss covers big claims."],
  projects: ["A model upgrade unlocks more profit test output (grid and NPV, then stress tests and capital).", "Research reports cost money and tell you things the market will not: lapse behaviour, expenses, competitors."],
  financing: ["Loans add cash but cost interest; a subordinated loan counts as capital only up to half your SCR.", "Dividends and share issues move the share price and cover: a dividend must leave cover above 1.5."],
  office: ["A bigger office lets you employ more people. Owning is a big cash outlay but cheaper than rent over time, with a mortgage to carry."],
};
const SEC_TITLE = Object.fromEntries([...CORE, ...ADV]);

let view = null, py = null, section = "pricing", seq = 0, timer = null;

/** Forget the draft: the next visit to Decisions rebuilds the form from the engine's current set-up. */
export function resetDraft() { view = null; clearTimeout(timer); const f = $("decisions-form"); if (f) f.innerHTML = ""; }

/** Builds the form once per quarter. Visiting other tabs and coming back keeps what was typed. */
export async function loadDecisions(pyWorker, force = false) {
  py = pyWorker;
  if (view && !force) return;
  view = await py.game("setup_view");
  const v = view, ch = v.choices, line = v.products.level_term;
  const a = line.assumptions, c = line.criterion, pb = v.pricing_basis, rb = v.reserving_basis, sh = v.shares;
  const staff = ch.roles.map((r) => `<tr><td>${r.replaceAll("_", " ")}</td><td>${v.staff[r]}${v.hires_arriving[r] ? ` (+${v.hires_arriving[r]} arriving)` : ""}</td>
      <td>${R(v.costs.salary[r])}</td><td><input id="hire-${r}" type="number" min="0" value="0"></td><td><input id="fire-${r}" type="number" min="0" value="0"></td></tr>`).join("");
  const panel = (id, body) => `<div class="panel" data-sec="${id}" hidden><div class="hd"><h3>${SEC_TITLE[id]}</h3></div>${body}</div>`;
  const nav = (list) => list.map(([id, t]) => `<button class="subnav" data-sec="${id}">${t}</button>`).join("");
  $("decisions-form").innerHTML = `
  ${v.first_set_up ? `<p class="info" style="margin-bottom:1rem"><b>Set-up quarter.</b> Price, basis and launch changes are free and immediate this quarter. After this, each pricing or basis change is an actuarial project that waits for a free actuary. Leave everything as it is and run the quarter to get a sensible starter plan (R1m marketing, a broker agreement, both channels, a larger office).</p>` : ""}
  <div class="dec-layout">
    <nav class="dec-nav card">
      <div class="subhead">Core decisions</div>${nav(CORE)}
      <button class="subhead toggle" id="adv-toggle" aria-expanded="false">Advanced ▸</button>
      <div id="adv-list" hidden>${nav(ADV)}</div>
    </nav>
    <div class="dec-main card">
      ${panel("pricing", `
        <p class="note">Set your premium level and the basis behind it.</p>
        <div class="slider"><label for="p-scale-r">Premium level vs the rate card you would otherwise charge</label>
          <div style="display:flex;gap:.8rem;align-items:center"><input id="p-scale-r" type="range" min="0.7" max="1.4" step="0.01" value="1" style="flex:1;padding:0">
          <input id="p-scale" type="number" step="0.01" value="1" style="width:5.5rem"></div>
          <div class="note">Current: 100% of rate card. Cheaper than your basis sells more; dearer sells less.</div></div>
        <div class="grid" style="margin-top:.8rem">
          <label>Margin (loading) <input id="p-margin" type="number" step="0.01" value="${a.margin}"></label>
          <label>Initial expense per policy (R) <input id="p-I" type="number" value="${a.initial_expense}"></label>
          <label>Renewal expense per policy a year (R) <input id="p-e" type="number" value="${a.renewal_expense}"></label>
          <label>Claim expense (R) <input id="p-f" type="number" value="${a.claim_expense}"></label>
          <label>Initial commission <input id="p-c0" type="number" step="0.01" value="${a.commission_initial}"></label>
          <label>Renewal commission <input id="p-cr" type="number" step="0.01" value="${a.commission_renewal}"></label>
          <label>Pricing table <select id="b-table">${opt(v.bases, pb.table)}</select></label>
          <label>Multiplier m <input id="b-m" type="number" step="0.01" value="${pb.multiplier}"></label>
          <label>Interest i <input id="b-i" type="number" step="0.005" value="${pb.interest}"></label>
          <label>Profit test rule <select id="c-kind">${opt(ch.profit_criteria, c.kind)}</select></label>
          <label>Target <input id="c-target" type="number" step="0.01" value="${c.target}"></label>
          <label class="inline"><input id="p-lapses" type="checkbox" ${line.lapses_in_pricing ? "checked" : ""}> Allow for lapses in pricing</label>
        </div>`)}
      ${panel("marketing", `<div class="grid"><label>Marketing budget (R a quarter) <input id="m-budget" type="number" step="10000" value="${v.marketing_budget}"></label></div>`)}
      ${panel("distribution", `<div class="grid">
        <label class="inline"><input id="ch-broker" type="checkbox" ${v.channels_on.broker ? "checked" : ""}> Broker channel on ${v.broker_agreement_step < 0 ? `(needs an agreement, ${R(v.costs.broker_fee)})` : ""}</label>
        <label class="inline"><input id="ch-direct" type="checkbox" ${v.channels_on.direct ? "checked" : ""}> Direct channel on</label>
        <label class="inline"><input id="sign-broker" type="checkbox"> Sign a broker agreement</label></div>`)}
      ${panel("underwriting", `<div class="grid">
        <label>Underwriting, broker <select id="uw-broker">${opt(ch.underwriting, v.underwriting.broker)}</select></label>
        <label>Underwriting, direct <select id="uw-direct">${opt(ch.underwriting, v.underwriting.direct)}</select></label></div>`)}
      ${panel("staffing", `<table><thead><tr><th>Role</th><th>Now</th><th>Cost a year</th><th>Hire</th><th>Let go</th></tr></thead><tbody>${staff}</tbody></table>`)}
      ${panel("reserving", `<div class="grid">
        <label>Table <select id="r-table">${opt(v.bases, rb.table)}</select></label>
        <label>Multiplier m <input id="r-m" type="number" step="0.01" value="${rb.multiplier}"></label>
        <label>Interest i <input id="r-i" type="number" step="0.005" value="${rb.interest}"></label></div>`)}
      ${panel("reinsurance", `<div class="grid">
        <label>New treaty <select id="t-kind"><option value="">none</option>${opt(ch.treaty_kinds)}</select></label>
        <label>Share ceded <input id="t-share" type="number" step="0.05" value="0.3"></label>
        <label>Retention (R) <input id="t-ret" type="number" step="100000" value="0"></label>
        <label>Limit (R) <input id="t-lim" type="number" step="1000000" value="0"></label>
        <label>Rate (XOL) <input id="t-rate" type="number" step="0.005" value="0"></label>
        <label>Commission <input id="t-com" type="number" step="0.01" value="0.2"></label></div>
        <p class="note">In force: ${v.treaties.map((t) => t.kind).join(", ") || "none"}</p>`)}
      ${panel("projects", `<div class="grid">
        <label class="inline"><input id="pr-model" type="checkbox"> Model upgrade project</label>
        ${ch.research.map((r) => `<label class="inline"><input class="research" value="${r}" type="checkbox"> Buy ${r.replaceAll("_", " ")}</label>`).join("")}</div>
        <p class="note">Queue now: ${v.project_queue.join(", ") || "empty"}</p>`)}
      ${panel("financing", `<div class="grid">
        <label>Mortgage (needs a bought office; owed ${R(v.loans.mortgage)}) <input id="l-mort" type="number" step="100000" value="0"></label>
        <label>Subordinated loan (owed ${R(v.loans.sub_loan)}) <input id="l-sub" type="number" step="100000" value="0"></label>
        <label>Standby facility limit <input id="l-standby" type="number" step="100000" value="${v.loans.standby_limit}"></label>
        <label>Dividend (R${sh.dividend_allowed_now ? `, up to ${N(sh.max_dividend)}` : ", only in the first quarter of a year"}) <input id="s-div" type="number" step="100000" value="0" ${sh.dividend_allowed_now ? "" : "disabled"}></label>
        <label>Raise capital by issuing shares (R; price ${F2(sh.issue_price)} a share) <input id="s-issue" type="number" step="1000000" value="0"></label></div>`)}
      ${panel("office", `<div class="grid">
        <label>Office now: ${v.office.size}${v.office.owned ? " (owned)" : " (rented)"}. Move to <select id="o-move"><option value="">stay</option>${opt(ch.office_sizes)}</select></label>
        <label class="inline"><input id="o-buy" type="checkbox"> Buy the office</label>
        <label class="inline"><input id="o-sell" type="checkbox" ${v.office.owned ? "" : "disabled"}> Sell the office</label></div>`)}
      <label class="note" style="display:block;margin-top:1rem">Your note (kept in the history)<input id="d-note" type="text" maxlength="2000" style="width:100%"></label>
    </div>
    <aside class="dec-side">
      <div class="card" id="considerations"></div>
      <div class="card" id="impact"><div class="hd"><h3>Impact preview</h3><span class="note">expected</span></div><div id="impact-body" class="note">Calculating…</div></div>
    </aside>
  </div>
  <div class="card actions" style="display:flex;gap:1rem;align-items:center;margin-top:1rem;position:sticky;bottom:.5rem">
    <div style="min-width:0"><div id="change-sum" style="font-weight:600"></div><div class="note" id="change-list"></div></div><span style="margin-left:auto"></span>
    <button class="ghost" data-act="reset">Reset to current</button>
    <button data-act="run" id="run-btn">Run quarter →</button></div>`;
  const f = $("decisions-form");
  f.oninput = f.onchange = (e) => { syncScale(e); touched(); };
  f.onclick = (e) => {
    if (e.target.closest("[data-act=reset]")) { loadDecisions(py, true); return; }
    const sub = e.target.closest(".subnav"); if (sub) openSection(sub.dataset.sec);
    if (e.target.closest("#adv-toggle")) toggleAdv();
  };
  openSection(section);
  touched();
}

function syncScale(e) {
  if (e?.target?.id === "p-scale-r") $("p-scale").value = $("p-scale-r").value;
  if (e?.target?.id === "p-scale") $("p-scale-r").value = $("p-scale").value;
}

function toggleAdv(force) {
  const open = force ?? $("adv-list").hidden;
  $("adv-list").hidden = !open;
  $("adv-toggle").textContent = open ? "Advanced ▾" : "Advanced ▸";
  $("adv-toggle").setAttribute("aria-expanded", String(open));
}

export function openSection(id) {
  section = id;
  if (ADV.some(([s]) => s === id)) toggleAdv(true);
  document.querySelectorAll(".panel").forEach((p) => (p.hidden = p.dataset.sec !== id));
  document.querySelectorAll(".subnav").forEach((b) => b.setAttribute("aria-current", String(b.dataset.sec === id)));
  $("considerations").innerHTML = `<div class="hd"><h3>💡 Key considerations</h3></div>${HINTS[id].map((t) => `<p class="note">${t}</p>`).join("")}`;
}

const assumptionsNow = () => ({ initial_expense: num("p-I"), renewal_expense: num("p-e"), claim_expense: num("p-f"),
  commission_initial: num("p-c0"), commission_renewal: num("p-cr"), margin: num("p-margin") });
const basisOf = (t, m, i) => ({ table: $(t).value, multiplier: num(m), interest: num(i) });

/** One readable line per change, for the summary under the form. */
function describe(d) {
  const out = [], line = view.products.level_term, pd = d.products?.level_term;
  if (pd?.assumptions) for (const [k, val] of Object.entries(pd.assumptions)) if (val !== line.assumptions[k]) out.push(`${k.replaceAll("_", " ")} ${line.assumptions[k]} → ${val}`);
  if (pd?.price_scale) out.push(`premium level ${(pd.price_scale * 100).toFixed(0)}%`);
  if (pd?.criterion) out.push("profit test rule");
  if (pd?.lapses_in_pricing !== undefined) out.push("lapses in pricing");
  if (d.pricing_basis) out.push(`pricing basis ${d.pricing_basis.table} ×${d.pricing_basis.multiplier} @ ${d.pricing_basis.interest}`);
  if (d.reserving_basis) out.push(`reserving basis ${d.reserving_basis.table} ×${d.reserving_basis.multiplier} @ ${d.reserving_basis.interest}`);
  if (d.marketing_budget !== undefined) out.push(`marketing ${R(view.marketing_budget)} → ${R(d.marketing_budget)}`);
  if (d.channels_on) out.push(`channels broker ${d.channels_on.broker ? "on" : "off"}, direct ${d.channels_on.direct ? "on" : "off"}`);
  if (d.underwriting) out.push(`underwriting ${d.underwriting.broker} / ${d.underwriting.direct}`);
  if (d.sign_broker) out.push("sign broker agreement");
  for (const [r, n] of Object.entries(d.hire ?? {})) out.push(`hire ${n} ${r.replaceAll("_", " ")}`);
  for (const [r, n] of Object.entries(d.fire ?? {})) out.push(`let go ${n} ${r.replaceAll("_", " ")}`);
  if (d.move_office_to) out.push(`move to a ${d.move_office_to} office`);
  if (d.buy_office) out.push("buy the office"); if (d.sell_office) out.push("sell the office");
  if (d.borrow_mortgage) out.push(`mortgage ${R(d.borrow_mortgage)}`); if (d.borrow_sub_loan) out.push(`sub loan ${R(d.borrow_sub_loan)}`);
  if (d.standby_limit !== undefined) out.push(`standby limit ${R(d.standby_limit)}`);
  if (d.dividend) out.push(`dividend ${R(d.dividend)}`); if (d.issue_shares) out.push(`issue shares ${R(d.issue_shares)}`);
  if (d.projects) out.push("model upgrade project"); if (d.buy_research) out.push(`buy ${d.buy_research.join(", ")}`);
  if (d.reinsure) out.push(`reinsurance: ${d.reinsure[0].kind}`);
  return out;
}

function touched() {
  let d = {}, err = null;
  try { d = collectDecisions(); } catch (e) { err = e.message; }
  const lines = describe(d), n = Object.keys(d).filter((k) => k !== "note").length;
  $("change-sum").textContent = n ? `${n} change${n > 1 ? "s" : ""}` : view.first_set_up ? "No changes: the starter plan will be applied" : "No changes: carry on as you are";
  $("change-list").textContent = lines.slice(0, 6).join(" · ") + (lines.length > 6 ? ` · +${lines.length - 6} more` : "");
  $("run-btn").textContent = n ? `Run quarter (${n}) →` : "Run quarter →";
  clearTimeout(timer);
  timer = setTimeout(() => refreshImpact(d, err), 350);
}

const rate = (r) => r.map((x) => x.toFixed(2)).join(" / ");
const chg = (a, b, f, goodUp = true) => {
  if (a == null || b == null) return `<b>${b == null ? "–" : f(b)}</b>`;
  const same = Math.abs(a - b) < 1e-9 * Math.max(1, Math.abs(a));
  const cls = same ? "flat" : (b > a) === goodUp ? "up" : "dn";
  return `<span class="flat">${f(a)}</span> → <b class="${cls}">${f(b)}</b>`;
};

async function refreshImpact(d, err) {
  const my = ++seq, body = $("impact-body");
  if (err) { body.innerHTML = `<div class="error">${err}</div>`; return; }
  let r;
  try { r = await py.game("impact_preview", JSON.stringify(d)); }
  catch (e) { if (my === seq) body.innerHTML = `<div class="error">Preview failed: ${e.message}</div>`; return; }
  if (my !== seq || !body.isConnected) return;
  if (r.refused) { body.innerHTML = `<div class="error"><b>The engine would refuse this.</b><br>${r.refused.replace(/</g, "&lt;")}</div>`; return; }
  const pp = r.profit_point, b = pp?.before, a = pp?.after, s = r.share, c = r.cover;
  const row = (k, v, hint = "") => `<tr><td>${k}${hint ? `<div class="note" style="font-size:.72rem">${hint}</div>` : ""}</td><td>${v}</td></tr>`;
  const lvl = b?.level ?? 0;
  body.className = "";
  body.innerHTML = `<table class="impact"><tbody>
    ${r.rates ? `<tr><td colspan="2" style="text-align:left">Rate per R1,000, 20-year term, ages ${r.rates.ages.join(" / ")}<br><span class="flat">${rate(r.rates.before)}</span> → <b>${rate(r.rates.after)}</b></td></tr>` : ""}
    ${s?.before != null ? row("Share of new sales", chg(s.before, s.after, (x) => P(x)), "if rivals keep their rates") : ""}
    ${a?.available ? row("Profit per policy (NPV)", lvl >= 1 ? chg(b.npv, a.npv, R) : `<span class="note">Needs a model upgrade (level 1)</span>`, `model policy: male 40, 20 years, R500k`) : ""}
    ${a?.available && lvl >= 1 ? row("IRR", chg(b.irr, a.irr, (x) => P(x))) + row("Profit margin", chg(b.margin, a.margin, (x) => P(x))) : ""}
    ${a?.available ? row("Profit after tax, undiscounted", chg(b.profit_after_tax, a.profit_after_tax, R)) : ""}
    ${row("SCR cover", chg(c.before.cover_ratio, c.after.cover_ratio, (x) => (x == null ? "–" : F2(x))))}
    ${row("Free assets", chg(c.before.free_assets, c.after.free_assets, Rm))}
    ${r.one_offs ? row("One-off costs now", `<b>${R(r.one_offs)}</b>`) : ""}
    ${r.extra_running_cost ? row("Running cost each quarter", `<b class="${r.extra_running_cost > 0 ? "dn" : "up"}">${r.extra_running_cost > 0 ? "+" : ""}${R(r.extra_running_cost)}</b>`) : ""}
    </tbody></table>
    <p class="note" style="margin-top:.4rem">Expected, not promised: the quarter still has random deaths and rival moves. ${r.setup ? "Price changes apply now." : `Price changes apply ${r.takes_effect}.`}</p>
    ${(r.notes ?? []).map((n) => `<p class="note">${n}</p>`).join("")}`;
}

// Only what differs from the current set-up goes to the engine.
export function collectDecisions() {
  if (!view) return {};
  const v = view, d = {}, line = v.products.level_term;
  const pbNew = basisOf("b-table", "b-m", "b-i"), rbNew = basisOf("r-table", "r-m", "r-i");
  if (!same(pbNew, v.pricing_basis)) d.pricing_basis = pbNew;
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
  if (num("s-div") > 0) d.dividend = num("s-div");
  if (num("s-issue") > 0) d.issue_shares = num("s-issue");
  if ($("pr-model").checked) d.projects = ["model_upgrade"];
  const research = [...document.querySelectorAll(".research:checked")].map((x) => x.value);
  if (research.length) d.buy_research = research;
  if ($("t-kind").value) {
    d.reinsure = [{ kind: $("t-kind").value, share: num("t-share"), retention: num("t-ret"),
      limit: num("t-lim") > 0 ? num("t-lim") : null, rate: num("t-rate"), commission: num("t-com") }];
  }
  if ($("d-note").value.trim()) d.note = $("d-note").value.trim();
  return d;
}
