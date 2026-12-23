// Claude-written. Decisions screen (docs/ui-plan.md, stage 4): Core/Advanced sections, change summary, a live impact preview
// from engine calculations (game_api.impact_preview), key considerations, one "Run quarter" button. The draft is kept.
import { firstProductPicker } from "./first-product.js";
import { $, F2, N, P, R, Rm, showError } from "./ui.js";
import { RES_HELP, financingPanel, officePanel, reinsurancePanel, reservingIntro, setTreatyApi, syncTreaty, treatyDecision, wireTreatyFindings } from "./decisions-advanced.js";
import { projectsPanel, showResearch, syncCox, syncResearch, wireResearch } from "./research.js";
import { aidButton, fillAids, livePricePanel, rescaleLive, resetLive, toggleAid, updateLive, wireLive } from "./decisions-aids.js";
import { bandLabel, marketingAimBlock, marketingAim, nichePriceBlock, priceAgeScale, syncAim, syncNichePrice } from "./decisions-niche.js";
import { distributionPanel, marketingPanel, staffingPanel, syncMarketing, syncRaise, syncStudy, syncUnderwriting, underwritingPanel } from "./decisions-tabs.js";
import { syncEffects } from "./decisions-effects.js";
import { capitalCard, coverRisesBlock, endowmentInterestField, leverReach } from "./decisions-growth.js";
import { INTEREST_HELP, LAPSE_HELP, REVIEWABLE_HELP, REVIEW_HELP, MULT_HELP, NOTE_HELP, RATE_CARD, RULE, RULE_HELP, SCALE_HELP, TIP, costTip, presetCard, presetHelp, q, ruleHint, startDecisionsTour, tableHelp, tip } from "./decisions-help.js";

const num = (id) => parseFloat($(id).value);
const opt = (list, sel) => list.map((v) => `<option ${v === sel ? "selected" : ""}>${v}</option>`).join("");
/** An input with its unit shown beside it (R, %, years...). */
const U = (input, unit) => `<span class="inp">${input}<em>${unit}</em></span>`;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const CORE = [["pricing", "Pricing"], ["marketing", "Marketing"], ["distribution", "Distribution"], ["underwriting", "Underwriting"], ["staffing", "Staffing"], ["projects", "Research and projects"]];
const ADV = [["reserving", "Reserving basis"], ["reinsurance", "Reinsurance"], ["financing", "Loans and financing"], ["office", "Office"]];
const HINTS = {
  pricing: ["A higher price or margin raises profit on each policy but sells less: the share preview shows the market's reaction if rivals keep their rates.",
    "Policies keep the premium they were sold at. After set-up a price change is a project that waits for a free actuary.", "Cheaper than rivals fills the book fast, and thin margins can lose money on every policy. Check the NPV."],
  marketing: ["Marketing builds up: steady spending reaches more than one big quarter, and it is a cost every quarter whether or not it sells.", "Spending far beyond what your underwriters can process just turns buyers away."],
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

let ctx = {}, view = null, py = null, section = "pricing", seq = 0, timer = null, curProduct = "level_term", firstProduct = "level_term";
const lineOf = (v) => v.products[curProduct] ?? v.products.level_term;
/** Changes to products other than the one on screen: {code: {pd, reviewable, review, fields}}. Run with the quarter like the rest. */
let drafts = {};
let allChanges = false; // the change list is expanded

/** Forget the draft: the next visit to Decisions rebuilds the form from the engine's current set-up. */
export function resetDraft() { view = null; firstProduct = "level_term"; drafts = {}; clearTimeout(timer); const f = $("decisions-form"); if (f) f.innerHTML = ""; }

/** The Pricing tab for the product on screen. */
function pricingBody() {
  const v = view, ch = v.choices, line = lineOf(v);
  const a = line.assumptions, c = line.criterion, pb = v.pricing_basis;
  return `
        ${Object.keys(v.products).length > 1 ? `<label class="inline" data-tip="${tip("<b>Which product you are pricing</b><p>Each product has its own price, assumptions, profit-test rule and lapse rates. Change as many products as you like: each keeps its own draft until you run the quarter.</p>")}"><span><b>Product</b></span> <select id="p-product">${Object.entries(v.products).map(([c, ln]) => `<option value="${c}" ${c === curProduct ? "selected" : ""}>${c.replaceAll("_", " ")}${ln.status === "ready" ? " (not on sale yet)" : ""}</option>`).join("")}</select></label>` : ""}
        <div id="seg-banner"></div>
        <p class="note" style="margin-top:0">${RATE_CARD}</p>
        <div class="slider"><label for="p-scale-r" data-tip="${tip(SCALE_HELP)}">Premium level vs the rate card you would otherwise charge ${q(SCALE_HELP)}</label>
          <div style="display:flex;gap:.8rem;align-items:center"><input id="p-scale-r" type="range" min="0.7" max="1.4" step="0.01" value="1" style="flex:1;padding:0">
          ${U(`<input id="p-scale" type="number" step="0.01" value="1" style="width:5.5rem">`, "× rate card")}</div>
          <div class="note">Current: 1.00 × rate card. Below 1 sells more; above 1 sells less. The margin (key levers above) sets the rate card itself.</div></div>
        ${livePricePanel()}
        ${aidButton("ratecard", "📊 Rivals' prices and where you stand")}
        ${nichePriceBlock(v, line)}
        <details class="grp" id="grp-expenses"><summary>Expenses and commission <span class="note">per-policy cost assumptions</span></summary><div class="grid">
          <label data-tip="${tip(costTip("I"))}"><span>Initial expense per policy ${q(costTip("I"))}</span> ${U(`<input id="p-I" type="number" value="${a.initial_expense}">`, "R")}</label>
          <label data-tip="${tip(costTip("e"))}"><span>Renewal expense per policy ${q(costTip("e"))}</span> ${U(`<input id="p-e" type="number" value="${a.renewal_expense}">`, "R a year")}</label>
          <label data-tip="${tip(costTip("f"))}"><span>Claim expense ${q(costTip("f"))}</span> ${U(`<input id="p-f" type="number" value="${a.claim_expense}">`, "R per claim")}</label>
          <label data-tip="${tip(costTip("c0"))}"><span>Initial commission ${q(costTip("c0"))}</span> ${U(`<input id="p-c0" type="number" step="0.01" max="${curProduct === "funeral" ? 1 : 0.85}" value="${a.commission_initial}">`, "× premium")}<em class="note">${curProduct === "funeral" ? "No legal cap on funeral cover." : "Legal cap: 32.5% on 10-year, 48.8% on 15-year, 65% on 20-year policies. Anything above is not paid."}</em></label>
          <label data-tip="${tip(costTip("cr"))}"><span>Renewal commission ${q(costTip("cr"))}</span> ${U(`<input id="p-cr" type="number" step="0.01" value="${a.commission_renewal}">`, "× premium")}</label>${endowmentInterestField(v, a, curProduct)}</div><p class="note fx" id="fx-commission" hidden></p>${aidButton("costs", "📊 What do costs and commission really look like?")}</details>
        <details class="grp" id="grp-basis"><summary>Pricing basis <span class="note">mortality table, multiplier, interest</span></summary><div id="tr-pins-pricing"></div><div class="grid">
          <label><span>Pricing table ${q(tableHelp(pb.table))}</span> <select id="b-table">${opt(v.bases, pb.table)}</select></label>
          <label data-tip="${tip(MULT_HELP)}"><span><button type="button" class="ghost linkbtn" data-aid="mult" aria-expanded="false">Multiplier m (scales mortality rates) ▾</button></span> ${U(`<input id="b-m" type="number" step="0.01" value="${pb.multiplier}">`, "× table")}</label>
          <label data-tip="${tip(INTEREST_HELP)}"><span>Interest i ${q(INTEREST_HELP)} <button type="button" class="ghost linkbtn" data-aid="interest" aria-expanded="false">📈 rates and model ▾</button></span> ${U(`<input id="b-i" type="number" step="0.005" value="${pb.interest}">`, "a year")}</label></div><div class="aid card inner" id="aid-mult" hidden></div><div class="aid card inner" id="aid-interest" hidden></div><div class="note tbl-info" id="b-table-info"></div>${aidButton("basis", "📊 Compare tables and see my own experience")}</details>
        <details class="grp" id="grp-profit"><summary>Profit-test rule <span class="note">the standard a price must meet</span></summary><div class="grid">
          <label data-tip="${tip(RULE_HELP)}"><span>Rule ${q(RULE_HELP)}</span> <select id="c-kind">${ch.profit_criteria.map((k) => `<option value="${k}" ${k === c.kind ? "selected" : ""}>${RULE[k].label}</option>`).join("")}</select></label>
          <label><span>Target <span id="c-target-q"></span></span> ${U(`<input id="c-target" type="number" step="0.01" value="${c.target}">`, "of premium")}</label>
                    <label class="inline" data-tip="${tip(LAPSE_HELP)}"><input id="p-lapses" type="checkbox" ${line.lapses_in_pricing ? "checked" : ""}> Allow for lapses in pricing ${q(LAPSE_HELP)}</label></div>
          <div id="tr-pins-lapses"></div><div class="grid" id="p-lw-box" data-tip="${tip("<b>Lapse rates in your profit test</b><p>The share of policies you assume lapse in policy year 1, year 2 and year 3 onwards. Used only when 'Allow for lapses in pricing' is ticked. Buy the lapse study to see what the market and your own book show.</p>")}">
            ${[0, 1, 2].map((i) => `<label><span>Lapse rate, year ${i + 1}${i === 2 ? "+" : ""}</span> ${U(`<input id="p-lw${i}" type="number" step="0.01" min="0" max="0.95" value="${line.lapse_w[i]}">`, "a year")}</label>`).join("")}</div>
          <div class="note tbl-info" id="c-info"></div>${aidButton("profit", "📊 Where my policy stands against this rule")}</details>
        ${coverRisesBlock(v, line, curProduct)}
        <details class="grp" id="grp-review"><summary>Reviewable premiums <span class="note">start cheaper, raise later</span></summary><div style="display:flex;flex-direction:column;gap:.6rem;margin:.5rem 0">
          <label class="inline" data-tip="${tip(REVIEWABLE_HELP)}"><input id="p-reviewable" type="checkbox" ${line.reviewable ? "checked" : ""}> Sell new policies on reviewable terms ${q(REVIEWABLE_HELP)}</label>
          <label data-tip="${tip(REVIEW_HELP)}"><span>Raise in-force premiums ${q(REVIEW_HELP)}</span> ${U(`<input id="p-review" type="number" min="0" max="${v.ops_info.review_max * 100}" step="1" value="0" style="width:5rem" ${line.review_ok_now ? "" : "disabled"}>`, "% (once a year)")}</label></div>
          <div class="note" id="review-info">Reviewable policies keep their premium for ${v.ops_info.review_guarantee_years} years from the start, then you can raise them by up to ${Math.round(v.ops_info.review_max * 100)}%, once a year. ${line.review_ok_now ? "A review is allowed now." : "You reviewed premiums less than a year ago, so the next review has to wait."} <b>Lapse risk:</b> a raise pushes some policyholders to leave, healthiest first, and rivals' cheaper prices win them. Only policies sold after you switch this on are reviewable.</div></details>`;
}

/** Builds the form once per quarter. Visiting other tabs and coming back keeps what was typed. */
export async function loadDecisions(pyWorker, force = false) {
  py = pyWorker;
  if (view && !force) return;
  view = await py.game("setup_view", firstProduct);
  // At set-up the form starts from the starter plan, and only what differs from it is sent: the engine keeps the rest.
  const plan = view.starter_plan;
  if (plan) { view.marketing_budget = plan.marketing_budget; view.channels_on = { ...plan.channels_on }; }
  let rep = null, rv = null; try { rep = await py.game("last_report"); } catch {}
  let rs = null; try { rv = await py.game("rate_view"); } catch {}
  let mk = null, tbl = null; try { rs = await py.game("research_view"); } catch {}
  try { mk = await py.game("market_view", 5); } catch {}
  try { tbl = await py.game("table_stats"); } catch {}
  ctx = { v: view, rep, rv, rs, mk, tbl, preview: null, py, product: curProduct };
  if (!Object.keys(view.products).includes(curProduct)) curProduct = Object.keys(view.products)[0];
  ctx.product = curProduct;
  const v = view, ch = v.choices, line = lineOf(v);
  const a = line.assumptions, c = line.criterion, pb = v.pricing_basis, rb = v.reserving_basis, sh = v.shares;
  const panel = (id, body) => `<div class="panel" data-sec="${id}" hidden><div class="hd"><h3>${SEC_TITLE[id]}</h3></div>${body}</div>`;
  const nav = (list) => list.map(([id, t]) => `<button class="subnav" data-sec="${id}">${t}</button>`).join("");
  $("decisions-form").innerHTML = `
  ${v.first_set_up ? `<p class="info" style="margin-bottom:1rem"><b>Set-up quarter.</b> Price and basis changes are free and immediate now. After this they are actuarial projects that wait for a free actuary. The starter plan is already filled in (a broker agreement, both channels, marketing and a larger office): change any part of it and the rest stays.</p>` : ""}
  ${firstProductPicker(v, firstProduct)}
  <div class="card levers" id="levers-card"><div class="hd"><h3>Key levers</h3><span class="note">the three that move results most</span>
    <button class="ghost" data-act="tour" style="margin-left:auto">Tour this page</button>
    <label class="note" id="preset-label" data-tip="${tip(presetHelp)}">Starter presets <select id="preset"><option value="">Choose…</option><option value="starter">Recommended starter</option><option value="cautious">Cautious</option><option value="growth">Aggressive growth</option></select></label></div>
    <div class="lev-grid">
      <div class="lev"><label for="p-margin-r" data-explain="margin" data-tip="${tip(TIP.margin)}">Margin (loading) ${q(TIP.margin)}</label><div class="lev-row"><input id="p-margin-r" type="range" min="0" max="0.5" step="0.01" value="${a.margin}">
        ${U(`<input id="p-margin" type="number" step="0.01" value="${a.margin}" style="width:5rem">`, "× premium")}</div><div class="note" id="margin-pct"></div></div>
      <div class="lev"><label for="m-budget" data-explain="marketing" data-tip="${tip(TIP.marketing)}">Marketing budget ${q(TIP.marketing)}</label><div class="lev-row">${U(`<input id="m-budget" type="number" step="100000" value="${v.marketing_budget}" style="width:9rem">`, "R a quarter")}</div><div class="note" id="lever-reach"></div></div>
      <div class="lev"><label data-tip="${tip(TIP.channels)}">Distribution channels ${q(TIP.channels)}</label><div class="lev-row">
        <label class="inline" data-tip="${tip(TIP.broker)}"><input id="ch-broker" type="checkbox" ${v.channels_on.broker ? "checked" : ""}> Broker ${v.broker_agreement_step < 0 ? "(needs agreement)" : ""}</label>
        <label class="inline" data-tip="${tip(TIP.direct)}"><input id="ch-direct" type="checkbox" ${v.channels_on.direct ? "checked" : ""}> Direct</label></div></div>
    </div><div id="preset-info"></div></div>
  <div class="dec-layout">
    <nav class="dec-nav card">
      <div class="subhead">Core decisions</div>${nav(CORE)}
      <button class="subhead toggle" id="adv-toggle" aria-expanded="false">Advanced ▸</button>
      <div id="adv-list" hidden>${nav(ADV)}</div>
    </nav>
    <div class="dec-main card">
      ${panel("pricing", `<div id="pricing-body">${pricingBody()}</div>`)}
      ${panel("marketing", marketingPanel(v, rep) + marketingAimBlock(v))}
      ${panel("distribution", distributionPanel(v))}
      ${panel("underwriting", underwritingPanel(v, rep))}
      ${panel("staffing", `<div id="fx-staff" class="card inner fx" hidden></div>${staffingPanel(v)}`)}
      ${panel("reserving", `${reservingIntro(v)}<div class="grid">
        <label data-tip="${tip(RES_HELP.table)}"><span>Table ${q(RES_HELP.table)}</span> <select id="r-table">${opt(v.bases, rb.table)}</select></label>
        <label data-tip="${tip(RES_HELP.m)}"><span>Multiplier m (scales mortality rates) ${q(RES_HELP.m)}</span> ${U(`<input id="r-m" type="number" step="0.01" value="${rb.multiplier}">`, "× table")}</label>
        <label data-tip="${tip(RES_HELP.i)}"><span>Interest i ${q(RES_HELP.i)} <button type="button" class="ghost linkbtn" data-aid="rinterest" aria-expanded="false">📈 what to choose ▾</button></span> ${U(`<input id="r-i" type="number" step="0.005" value="${rb.interest}">`, "a year")}</label></div><div class="aid card inner" id="aid-rinterest" hidden></div><div class="note tbl-info" id="r-table-info"></div>`)}
      ${panel("reinsurance", reinsurancePanel(v))}
      ${panel("projects", projectsPanel(v))}
      ${panel("financing", financingPanel(v))}
      ${panel("office", officePanel(v))}
      <label class="note" id="note-field" data-tip="${tip(NOTE_HELP)}" style="display:block;margin-top:1rem">Your note (kept in the history) ${q(NOTE_HELP)}<input id="d-note" type="text" maxlength="2000" style="width:100%"></label>
    </div>
    <aside class="dec-side">
      <div class="card" id="considerations"></div>
      <div class="card" id="impact"><div class="hd"><h3>Impact preview</h3><span class="note">expected</span></div><div id="impact-body" class="note">Calculating…</div></div>
      ${capitalCard(v)}
    </aside>
  </div>
  <div class="card actions" style="display:flex;gap:1rem;align-items:center;margin-top:1rem;position:sticky;bottom:.5rem">
    <div style="min-width:0"><div id="change-sum" style="font-weight:600"></div><div class="note" id="change-list"></div></div><span style="margin-left:auto"></span>
    <div id="lp-mini"></div>
    <button class="ghost" data-act="reset">Reset to current</button>
    <button data-act="run" id="run-btn">Run quarter →</button></div>`;
  for (const el of document.querySelectorAll('[name="first-product"]')) {
    el.oninput = (e) => e.stopPropagation(); // the form's own handlers would read the new product from the old view
    el.onchange = async (e) => {
      e.stopPropagation();
      firstProduct = curProduct = el.value; drafts = {}; clearTimeout(timer);
      await loadDecisions(py, true);
    };
  }
  const f = $("decisions-form");
  setTreatyApi(py, view.step, view.findings); wireTreatyFindings(f, () => { syncHelp(); touched(); }); wireResearch(f);
  f.oninput = f.onchange = (e) => { if (e.target.id === "p-product") { if (e.type === "change") switchProduct(e.target.value); return; } syncScale(e); if (e.target.id === "p-scale" || e.target.id === "p-scale-r") rescaleLive(num("p-scale")); if (e.target.id === "preset") { if (e.target.value) { applyPreset(e.target.value); $("preset-info").innerHTML = presetCard(e.target.value); e.target.value = ""; } } syncHelp(); touched(); };
  f.onclick = (e) => {
    if (e.target.closest("[data-act=reset]")) { drafts = {}; loadDecisions(py, true); return; }
    if (e.target.closest("[data-act=tour]")) { replayDecisionsTour(); return; }
    if (e.target.closest("[data-act=more]")) { allChanges = !allChanges; touched(); return; }
    const on = e.target.closest("[data-open-niche]"); if (on) { $("grp-niche").open = true; $("grp-niche").scrollIntoView({ block: "center" }); $(`p-age-${on.dataset.openNiche}`).focus(); return; }
    const ab = e.target.closest("[data-aim-band]"); if (ab) { openSection("marketing"); $("aim-band").value = ab.dataset.aimBand; if (!(num("aim-share") >= 25)) $("aim-share").value = 60; syncHelp(); touched(); $("aim-card").scrollIntoView({ block: "center" }); return; }
    const aid = e.target.closest("[data-aid]"); if (aid) { toggleAid(aid.dataset.aid, ctx); return; }
    const mv = e.target.closest("[data-move]"); if (mv) { $("o-move").value = mv.dataset.move; syncHelp(); touched(); return; }
    const sm = e.target.closest("[data-setm]"); if (sm) { $("b-m").value = sm.dataset.setm; syncHelp(); touched(); fillAids(ctx); return; }
    const gp = e.target.closest("[data-goto-page]"); if (gp) { document.dispatchEvent(new CustomEvent("goto", { detail: { screen: gp.dataset.gotoPage } })); return; }
    const sub = e.target.closest(".subnav"); if (sub) openSection(sub.dataset.sec);
    if (e.target.closest("#adv-toggle")) toggleAdv();
  };
  openSection(section);
  wireLive();
  if (v.starter_plan) { $("sign-broker").checked = v.starter_plan.sign_broker; $("o-move").value = v.starter_plan.move_office_to; }
  syncStudy(v);
  syncScale();
  syncHelp();
  touched();
  showResearch();
}

// inside the Pricing tab but company-wide (basis), or not a decision at all (example picker, product picker)
const NOT_PRODUCT = ["p-product", "b-table", "b-m", "b-i", "lp-age", "lp-cover"];
const productFields = () => [$("p-margin"), $("p-margin-r"), ...$("pricing-body").querySelectorAll("input[id], select[id]")].filter((el) => !NOT_PRODUCT.includes(el.id));
const valueOf = (el) => (el.type === "checkbox" ? el.checked : el.value);
const setValue = (el, x) => { if (el.type === "checkbox") el.checked = x; else el.value = x; };

/** Show another product's pricing. What was typed for this one is kept and still runs with the quarter. */
function switchProduct(code) {
  const mine = productChanges();
  if (mine.pd || mine.reviewable !== undefined || mine.review !== undefined || mine.escalate !== undefined) drafts[curProduct] = { ...mine, fields: Object.fromEntries(productFields().map((el) => [el.id, valueOf(el)])) };
  else delete drafts[curProduct];
  const open = [...$("pricing-body").querySelectorAll("details.grp[open]")].map((g) => g.id);
  const basis = ["b-table", "b-m", "b-i"].map((id) => $(id).value);
  curProduct = code; ctx.product = code; ctx.preview = null; resetLive();
  $("pricing-body").innerHTML = pricingBody();
  ["b-table", "b-m", "b-i"].forEach((id, i) => ($(id).value = basis[i]));
  open.forEach((id) => { if ($(id)) $(id).open = true; });
  const draft = drafts[code]; delete drafts[code];
  $("p-margin").value = $("p-margin-r").value = lineOf(view).assumptions.margin;
  if (draft) for (const el of productFields()) if (el.id in draft.fields) setValue(el, draft.fields[el.id]);
  wireLive(); syncScale(); rescaleLive(num("p-scale")); syncHelp(); touched();
}

/** Table descriptions and the profit-rule hint follow what is selected. */
function syncHelp() {
  for (const [sel, box] of [["b-table", "b-table-info"], ["r-table", "r-table-info"]]) if ($(sel)) $(box).innerHTML = tableHelp($(sel).value);
  leverReach(view); syncMarketing(view); syncEffects(view, ctx?.rep, collectDecisions); syncAim(view); syncNichePrice(view, ctx?.mk, curProduct); syncUnderwriting(view); syncStudy(view); syncRaise(view); syncTreaty(); syncCox();
  if ($("c-kind")) { $("c-info").innerHTML = ruleHint($("c-kind").value); $("c-target-q").innerHTML = q(ruleHint($("c-kind").value)); const u = { margin: "of premium", npv: "rand", irr: "a year", payback: "years" }[$("c-kind").value]; $("c-target").nextElementSibling.textContent = u; $("c-target").step = $("c-kind").value === "npv" ? "1000" : $("c-kind").value === "payback" ? "1" : "0.01"; }
}

/** The guided tour of this page (also offered from the guide card). */
export function replayDecisionsTour() {
  if (!view) return;
  startDecisionsTour({ openSection,
    showAid: (id) => { const el = $("aid-" + id); if (el?.hidden) toggleAid(id, ctx); },
    hideAids: () => document.querySelectorAll("#decisions-form .aid").forEach((el) => { if (!el.hidden) { el.hidden = true; document.querySelector(`[data-aid="${el.id.slice(4)}"]`)?.setAttribute("aria-expanded", "false"); } }) });
}

function syncScale(e) {
  const pair = [["p-scale-r", "p-scale"], ["p-margin-r", "p-margin"], ["m-budget-r", "m-budget"], ["brand-r", "m-brand"], ["t-share-r", "t-share"]];
  for (const [r, n] of pair) {
    if (e?.target?.id === r) $(n).value = $(r).value;
    if (e?.target?.id === n) $(r).value = $(n).value;
  }
  if ($("margin-pct")) $("margin-pct").textContent = `= ${(num("p-margin") * 100).toFixed(0)}% loading on the equivalence premium`;
}

const PRESETS = {
  starter: { margin: 0.1, budget: 1_000_000, broker: true, direct: true, sign: true, office: "large", note: "Recommended starter: a 10% margin, R1m marketing, both channels with a broker agreement, a larger office." },
  cautious: { margin: 0.15, budget: 500_000, broker: false, direct: true, sign: false, office: "", note: "Cautious: a higher margin, modest marketing, direct only. Grows slowly and keeps capital." },
  growth: { margin: 0.03, budget: 3_000_000, broker: true, direct: true, sign: true, office: "large", note: "Aggressive growth: thin margin, heavy marketing, both channels. Sells fast; watch capital and A/E." },
};
function applyPreset(name) {
  const p = PRESETS[name]; if (!p) return;
  $("p-margin").value = p.margin; $("m-budget").value = p.budget; $("ch-broker").checked = p.broker; $("ch-direct").checked = p.direct;
  if (view.broker_agreement_step < 0) $("sign-broker").checked = p.sign && p.broker;
  if (view.starter_plan) $("o-move").value = p.office;
  else if (p.office && view.office.size !== p.office) $("o-move").value = p.office;
  $("d-note").value = p.note.split(":")[0];
  syncScale({ target: $("p-margin") });
}

/** Called from the Market heatmap: show which segment the player is pricing for. */
export function showSegment(seg) {
  if (!$("seg-banner") || !seg) return;
  const lo = parseInt(seg.age_band, 10), bi = view.age_bands.findIndex((b) => b[0] === lo);
  $("seg-banner").innerHTML = `<div class="info" style="margin-bottom:.8rem">🎯 <b>Pricing for ages ${seg.age_band}, income ${seg.income_band}</b>: ${P(seg.insured_share)} insured, ${N(seg.adults)} adults${seg.avg_price == null ? "" : `, average price ${seg.avg_price.toFixed(2)} per R1,000`}. Use the price level, the age-band prices or the margin, and watch the share of new sales in the impact preview.
    ${bi < 0 ? "" : `<div style="margin-top:.5rem;display:flex;gap:.5rem;flex-wrap:wrap"><button type="button" class="ghost" data-open-niche="${bi}">Price this age band →</button><button type="button" class="ghost" data-aim-band="${bi}">Aim marketing at ages ${bandLabel(view.age_bands[bi])} →</button></div>`}</div>`;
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
  document.dispatchEvent(new Event("draft")); // a tab can want its own forecast (decisions-effects.js)
}

const assumptionsNow = () => ({ initial_expense: num("p-I"), renewal_expense: num("p-e"), claim_expense: num("p-f"),
  commission_initial: num("p-c0"), commission_renewal: num("p-cr"), margin: num("p-margin"), interest: $("p-end-i") ? num("p-end-i") / 100 : lineOf(view).assumptions.interest });
const basisOf = (t, m, i) => ({ table: $(t).value, multiplier: num(m), interest: num(i) });

/** One readable line per change, for the summary under the form. */
function describe(d) {
  const out = [], label = (c) => (Object.keys(view.products).length > 1 ? `${c.replaceAll("_", " ")}: ` : "");
  for (const [code, pd] of Object.entries(d.products ?? {})) {
    const line = view.products[code], p = label(code);
    if (pd.assumptions) for (const [k, val] of Object.entries(pd.assumptions)) if (val !== line.assumptions[k]) out.push(`${p}${k.replaceAll("_", " ")} ${line.assumptions[k]} → ${val}`);
    if (pd.price_scale) out.push(`${p}premium level ${(pd.price_scale * 100).toFixed(0)}%`);
    if (pd.price_age_scale) out.push(`${p}age-band prices ${pd.price_age_scale.map((x) => "×" + x.toFixed(2)).join(" / ")}`);
    if (pd.criterion) out.push(`${p}profit test rule`);
    if (pd.lapses_in_pricing !== undefined) out.push(`${p}lapses in pricing`);
    if (pd.lapse_w !== undefined) out.push(`${p}lapse rates`);
  }
  if (d.first_product) out.push(`open with ${d.first_product.replaceAll("_", " ")}`);
  for (const code of d.launches ?? []) out.push(`launch ${code.replaceAll("_", " ")}`);
  for (const code of d.cancel_launch ?? []) out.push(`cancel the ${code.replaceAll("_", " ")} launch`);
  for (const code of d.start_sales ?? []) out.push(`start selling ${code.replaceAll("_", " ")}`);
  if (d.marketing_age) out.push(`marketing aim ${d.marketing_age.map((x) => Math.round(x * 100) + "%").join(" / ")}`);
  if (d.pricing_basis) out.push(`pricing basis ${d.pricing_basis.table} ×${d.pricing_basis.multiplier} @ ${d.pricing_basis.interest}`);
  if (d.reserving_basis) out.push(`reserving basis ${d.reserving_basis.table} ×${d.reserving_basis.multiplier} @ ${d.reserving_basis.interest}`);
  if (d.marketing_budget !== undefined) out.push(`marketing ${R(view.marketing_budget)} → ${R(d.marketing_budget)}`);
  if (d.brand_budget !== undefined) out.push(`brand building ${R(view.brand_budget ?? 0)} → ${R(d.brand_budget)}`);
  if (d.channels_on) out.push(`channels broker ${d.channels_on.broker ? "on" : "off"}, direct ${d.channels_on.direct ? "on" : "off"}`);
  if (d.uw_menu) out.push(`underwriting menu: ${Object.entries(d.uw_menu).map(([k, x]) => `${k} ${x >= 0 ? "+" : ""}${Math.round(x * 100)}%`).join(", ")}`);
  if (d.rating) out.push(`rating broker ${d.rating.broker ? "on" : "off"}, direct ${d.rating.direct ? "on" : "off"}`);
  if (d.sign_broker !== undefined) out.push(d.sign_broker ? "sign broker agreement" : "no broker agreement");
  for (const [r, n] of Object.entries(d.hire ?? {})) out.push(`hire ${n} ${r.replaceAll("_", " ")}`);
  for (const [r, n] of Object.entries(d.fire ?? {})) out.push(`let go ${n} ${r.replaceAll("_", " ")}`);
  for (const [r, x] of Object.entries(d.pay ?? {})) out.push(`pay ${r.replaceAll("_", " ")} at ${Math.round(x * 100)}% of market`);
  for (const [t, l] of Object.entries(d.study ?? {})) out.push(`${t} team exam support: ${l}`);
  if (d.raise_rate !== undefined) out.push(`yearly pay rise ${(d.raise_rate * 100).toFixed(1)}%`);
  if (d.move_office_to !== undefined) out.push(d.move_office_to ? `move to a ${d.move_office_to} office` : `stay in the ${view.office.size} office`);
  if (d.buy_office) out.push("buy the office"); if (d.sell_office) out.push("sell the office");
  if (d.borrow_mortgage) out.push(`mortgage ${R(d.borrow_mortgage)}`); if (d.borrow_sub_loan) out.push(`sub loan ${R(d.borrow_sub_loan)}`);
  if (d.standby_limit !== undefined) out.push(`standby limit ${R(d.standby_limit)}`);
  if (d.dividend) out.push(`dividend ${R(d.dividend)}`); if (d.issue_shares) out.push(`issue shares ${R(d.issue_shares)}`);
  if (d.projects) out.push(...d.projects.map((x) => x.replaceAll("_", " "))); if (d.buy_research) out.push(`buy ${d.buy_research.join(", ")}`);
  if (d.reinsure) out.push(`reinsurance: ${d.reinsure[0].kind}`);
  for (const [c, on] of Object.entries(d.reviewable ?? {})) out.push(label(c) + (on ? "sell on reviewable terms" : "stop selling reviewable policies"));
  for (const [c, x] of Object.entries(d.review ?? {})) out.push(`${label(c)}raise reviewable premiums ${Math.round(x * 100)}%`);
  for (const [c, on] of Object.entries(d.escalate ?? {})) out.push(label(c) + (on ? "new cover rises with inflation" : "new cover stays fixed"));
  if (d.retention_programme !== undefined) out.push(`retention programme ${d.retention_programme ? "on" : "off"}`);
  if (d.asset_strategy) out.push(`asset strategy: ${d.asset_strategy}`);
  if (d.brand_campaign) out.push(`brand campaign ${R(d.brand_campaign)}`);
  if (d.cox_factors) out.push(`Cox model: ${d.cox_factors.join(", ")}`);
  if (d.factor_loadings) out.push(Object.keys(d.factor_loadings).length ? "price by factor" : "stop pricing by factor");
  return out;
}

function touched() {
  let d = {}, err = null;
  try { d = collectDecisions(); } catch (e) { err = e.message; }
  document.dispatchEvent(new Event("draft")); // the money bar (money-bar.js) follows the draft
  const lines = describe(d), n = Object.keys(d).filter((k) => k !== "note").length;
  syncResearch(view, d);
  $("change-sum").textContent = n ? `${n} change${n > 1 ? "s" : ""}` : view.first_set_up ? "No changes: the starter plan is filled in" : "No changes: carry on as you are";
  const list = $("change-list"), hidden = lines.length - 6;
  const key = JSON.stringify([lines, allChanges]);
  if (list.dataset.key !== key) { // rebuilding on every event would swap the button out from under the click that follows typing
    list.dataset.key = key;
    list.title = lines.join("\n");
    list.textContent = allChanges && hidden > 0 ? "" : lines.slice(0, 6).join(" · ");
    if (hidden > 0) {
      if (allChanges) { const ul = document.createElement("ul"); ul.append(...lines.map((t) => Object.assign(document.createElement("li"), { textContent: t }))); list.append(ul); }
      list.append(" ", Object.assign(document.createElement("button"), { type: "button", className: "ghost linkbtn", textContent: allChanges ? "Show less" : `+${hidden} more`, ariaExpanded: String(allChanges) }));
      list.lastChild.dataset.act = "more";
    }
  }
  $("run-btn").textContent = n ? `Run quarter (${n}) →` : "Run quarter →";
  clearTimeout(timer);
  timer = setTimeout(() => refreshImpact(d, err), 200);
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
  try { r = await py.game("impact_preview", JSON.stringify(d), curProduct); }
  catch (e) { if (my === seq) body.innerHTML = `<div class="error">Preview failed: ${e.message}</div>`; return; }
  if (my !== seq || !body.isConnected) return;
  if (r.refused) { body.innerHTML = `<div class="error"><b>The engine would refuse this.</b><br>${r.refused.replace(/</g, "&lt;")}</div>`; return; }
  ctx.preview = r;
  if (r.rates) updateLive(r.rates, ctx, d.products?.[curProduct]?.price_scale ?? 1);
  fillAids(ctx);
  const pp = r.profit_point, b = pp?.before, a = pp?.after, s = r.share, c = r.cover;
  const row = (k, v, hint = "", x = "") => `<tr><td${x ? ` data-explain="${x}"` : ""}>${k}${hint ? `<div class="note" style="font-size:.72rem">${hint}</div>` : ""}</td><td>${v}</td></tr>`;
  const lvl = b?.level ?? 0;
  body.className = "";
  body.innerHTML = `<table class="impact"><tbody>
    ${r.inflow && !document.querySelector("#money-bar:not([hidden])") ? row("Expected money in this quarter", chg(r.inflow.before.total, r.inflow.after.total, R), `book ${R(r.inflow.after.book)} + new sales ${R(r.inflow.after.new_business)} + investment ${R(r.inflow.after.investment)}`, "inflow") : ""}
    ${r.rates ? `<tr><td colspan="2" style="text-align:left">Rate per R1,000, 20-year term, ages ${r.rates.ages.join(" / ")}<br><span class="flat">${rate(r.rates.before)}</span> → <b>${rate(r.rates.after)}</b></td></tr>` : ""}
    ${s?.before != null ? row("Share of new sales", chg(s.before, s.after, (x) => P(x)), "if rivals keep their rates", "share_of_sales") : ""}
    ${a?.available ? row("Profit per policy (NPV)", lvl >= 1 ? chg(b.npv, a.npv, R) : `<span class="note">Needs a model upgrade (level 1)</span>`, `model policy: male 40, 20 years, R500k`) : ""}
    ${a?.available && lvl >= 1 ? row("IRR", chg(b.irr, a.irr, (x) => P(x))) + row("Profit margin", chg(b.margin, a.margin, (x) => P(x))) : ""}
    ${a?.available ? row("Profit after tax, undiscounted", chg(b.profit_after_tax, a.profit_after_tax, R)) : ""}
    ${row("SCR cover", chg(c.before.cover_ratio, c.after.cover_ratio, (x) => (x == null ? "–" : F2(x))), "", "scr_cover")}
    ${row("Free assets", chg(c.before.free_assets, c.after.free_assets, Rm), "", "free_assets")}
    ${r.one_offs ? row("One-off costs now", `<b>${R(r.one_offs)}</b>`) : ""}
    ${r.extra_running_cost ? row("Running cost each quarter", `<b class="${r.extra_running_cost > 0 ? "dn" : "up"}">${r.extra_running_cost > 0 ? "+" : ""}${R(r.extra_running_cost)}</b>`) : ""}
    </tbody></table>
    <p class="note" style="margin-top:.4rem">Expected, not promised: the quarter still has random deaths and rival moves. ${r.setup ? "Price changes apply now." : `Price changes apply ${r.takes_effect}.`}</p>
    ${(r.notes ?? []).map((n) => `<p class="note">${n}</p>`).join("")}`;
}

/** What differs for the product on screen. */
function productChanges() {
  const v = view, line = lineOf(v), pd = {}, out = {};
  const an = assumptionsNow();
  if ($("p-end-i") && Math.abs(an.interest - (line.assumptions.interest ?? v.endowment.pricing_interest)) < 1e-9) an.interest = line.assumptions.interest; // unchanged
  if (!same(an, line.assumptions)) pd.assumptions = an;
  const crit = { kind: $("c-kind").value, target: num("c-target"), rdr: line.criterion.rdr };
  if (!same(crit, line.criterion)) pd.criterion = crit;
  if ($("p-lapses").checked !== line.lapses_in_pricing) pd.lapses_in_pricing = $("p-lapses").checked;
  const lw = [0, 1, 2].map((i) => num(`p-lw${i}`));
  if (lw.some((x, i) => Math.abs(x - line.lapse_w[i]) > 1e-9)) pd.lapse_w = lw;
  if (num("p-scale") !== 1) pd.price_scale = num("p-scale");
  const byAge = priceAgeScale(v); if (byAge) pd.price_age_scale = byAge;
  if (Object.keys(pd).length) out.pd = pd;
  if ($("p-reviewable").checked !== !!line.reviewable) out.reviewable = $("p-reviewable").checked;
  if (num("p-review") > 0) out.review = num("p-review") / 100;
  if ($("p-escalate") && $("p-escalate").checked !== !!line.escalate) out.escalate = $("p-escalate").checked;
  return out;
}

// Only what differs from the current set-up goes to the engine.
export function collectDecisions() {
  if (!view) return {};
  const v = view, d = {};
  const pbNew = basisOf("b-table", "b-m", "b-i"), rbNew = basisOf("r-table", "r-m", "r-i");
  if (!same(pbNew, v.pricing_basis)) d.pricing_basis = pbNew;
  if (!same(rbNew, v.reserving_basis)) d.reserving_basis = rbNew;
  const aim = marketingAim(v); if (aim) d.marketing_age = aim;
  const all = { ...drafts, [curProduct]: productChanges() };
  for (const [code, x] of Object.entries(all)) {
    if (x.pd) (d.products ??= {})[code] = x.pd;
    if (x.reviewable !== undefined) (d.reviewable ??= {})[code] = x.reviewable;
    if (x.review !== undefined) (d.review ??= {})[code] = x.review;
    if (x.escalate !== undefined) (d.escalate ??= {})[code] = x.escalate;
  }
  for (const [cls, key] of [["pr-launch", "launches"], ["pr-cancel", "cancel_launch"], ["pr-sell", "start_sales"]]) {
    const codes = [...document.querySelectorAll(`.${cls}:checked`)].map((x) => x.value);
    if (codes.length) d[key] = codes;
  }
  if (v.first_set_up && firstProduct !== "level_term") d.first_product = firstProduct;
  if (num("m-budget") !== v.marketing_budget) d.marketing_budget = num("m-budget");
  if (num("m-brand") !== (v.brand_budget ?? 0)) d.brand_budget = num("m-brand");
  const chn = { broker: $("ch-broker").checked, direct: $("ch-direct").checked };
  if (!same(chn, v.channels_on)) d.channels_on = chn;
  const menu = {};
  for (const lv of ["full", "simplified", "none"]) if ($(`uwm-offer-${lv}`).checked) menu[lv] = (num(`uwm-adj-${lv}`) || 0) / 100;
  const sameMenu = Object.keys(menu).length === Object.keys(v.uw_menu).length && Object.keys(menu).every((k) => k in v.uw_menu && Math.abs(menu[k] - v.uw_menu[k]) < 1e-9);
  if (Object.keys(menu).length && !sameMenu) d.uw_menu = menu;
  const rt = { broker: $("rate-broker").checked, direct: $("rate-direct").checked };
  if (!same(rt, v.rating ?? { broker: false, direct: false })) d.rating = rt;
  const signs = v.starter_plan?.sign_broker ?? false; // ticked already at set-up
  if ($("sign-broker").checked !== signs) d.sign_broker = !signs;
  const hire = {}, fire = {};
  for (const r of v.choices.roles) {
    if (num(`hire-${r}`) > 0) hire[r] = num(`hire-${r}`);
    if (num(`fire-${r}`) > 0) fire[r] = num(`fire-${r}`);
  }
  const pay = {}, study = {};
  for (const r of v.choices.roles) if (Math.round(num(`pay-${r}`)) !== Math.round(v.staffing.pay[r] * 100)) pay[r] = num(`pay-${r}`) / 100; // the box shows whole percent: pay drifts by a fraction with inflation, which is not a change
  for (const t of ["valuation", "pricing", "product", "underwriter", "operations"]) if ($(`study-${t}`).value !== v.staffing.study[t]) study[t] = $(`study-${t}`).value;
  if (Object.keys(pay).length) d.pay = pay;
  if (Math.abs(num("raise-rate") / 100 - v.staffing.raise_rate) > 1e-9) d.raise_rate = num("raise-rate") / 100;
  if (Object.keys(study).length) d.study = study;
  if (Object.keys(hire).length) d.hire = hire;
  if (Object.keys(fire).length) d.fire = fire;
  if ($("o-move").value !== (v.starter_plan?.move_office_to ?? "")) d.move_office_to = $("o-move").value || null;
  if ($("pr-ret") && $("pr-ret").checked !== !!v.retention_programme.on) d.retention_programme = $("pr-ret").checked;
  if ($("pr-strategy") && $("pr-strategy").value !== v.alm.strategy) d.asset_strategy = $("pr-strategy").value;
  if (num("pr-campaign") > 0) d.brand_campaign = num("pr-campaign");
  if ($("o-buy").checked) d.buy_office = true;
  if ($("o-sell").checked) d.sell_office = true;
  if (num("l-mort") > 0) d.borrow_mortgage = num("l-mort");
  if (num("l-sub") > 0) d.borrow_sub_loan = num("l-sub");
  if (num("l-standby") !== v.loans.standby_limit) d.standby_limit = num("l-standby");
  if (num("s-div") > 0) d.dividend = num("s-div");
  if (num("s-issue") > 0) d.issue_shares = num("s-issue");
  const projects = [...(($("pr-model").checked) ? ["model_upgrade"] : []), ...(($("pr-mort").checked) ? ["own_mortality_study"] : []), ...(($("pr-lapse")?.checked) ? ["own_lapse_study"] : []), ...(($("pr-alm")?.checked) ? ["alm_study"] : []), ...[...document.querySelectorAll(".pr-prog:checked")].map((x) => x.value), ...(($("pr-reneg")?.checked) ? ["treaty_renegotiation"] : [])];
  if (projects.length) d.projects = projects;
  const cf = [...document.querySelectorAll(".cx-f:checked")].map((x) => x.value);
  if ($("pr-cox")?.checked && cf.length) d.cox_factors = cf;
  if ($("pr-factor-off")?.checked) d.factor_loadings = {};
  else if ($("pr-factor")?.checked) {
    const fl = {};
    document.querySelectorAll(".fl-in").forEach((el) => { (fl[el.dataset.f] ??= {})[el.dataset.v] = parseFloat(el.value); });
    d.factor_loadings = fl;
  }
  const picked = new Set([...document.querySelectorAll(".research:checked")].map((x) => x.value));
  const research = v.choices.research.filter((x) => picked.has(x)); // the engine's order, however the cards are sorted
  if (research.length) d.buy_research = research;
  if ($("t-kind").value) d.reinsure = treatyDecision();
  if ($("d-note").value.trim()) d.note = $("d-note").value.trim();
  return d;
}

/** Open a Decisions section, a group inside it and an info panel, for a tour that points at a freshly unlocked feature. */
export function openFeature(section, group, aid) {
  openSection(section);
  if (group && $(group)) $(group).open = true;
  if (section === "projects") showResearch(group ?? "reports");
  if (aid && $("aid-" + aid)?.hidden) toggleAid(aid, ctx);
}
