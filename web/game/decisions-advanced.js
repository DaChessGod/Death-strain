// Claude-written (13 Dec 2026). The Advanced and Research panels of the Decisions page: each explains what the decision is,
// why a player might take it, and what it costs, with hover tips on every option (Devon's design rule: the info to decide sits on the page).
import { locked } from "./decisions-tabs.js";
import { $, N, P, R, Rm } from "./ui.js";
import { q, tip } from "./decisions-help.js";
import { findingCard, pinnedFinding, wireFindings } from "./findings.js";

const tipped = (label, html) => `<span tabindex="0" data-tip="${tip(html)}">${label} ${q(html)}</span>`;
const useField = (use, html) => html.replace("<label ", `<label class="tr-use" data-use="${use}" `);
let treatyPy = null, treatyNow = 0, quoteSeq = 0, quoteTimer = null, lastQuoteKey = "", lastFinding = null, allFindings = [];
/** Give the Decisions page the worker (to fetch quotes), the current step (to age pinned findings) and the findings the player owns. */
export function setTreatyApi(py, step, findings = []) { treatyPy = py; treatyNow = step; lastQuoteKey = ""; lastFinding = null; allFindings = findings; }
const treatyBits = () => ({ kind: $("t-kind").value, share: parseFloat($("t-share").value) || 0, retention: parseFloat($("t-ret").value) || 0, limit: parseFloat($("t-lim").value) || null });
/** The treaty form from the Decisions draft, with the chosen reinsurer: the engine quotes the terms. */
export const treatyDecision = () => ($("t-kind").value ? [{ ...treatyBits(), reinsurer: $("t-reinsurer").value || "best" }] : null);

const money = (x) => (x == null || !isFinite(x) ? "–" : Rm(x));
const arrow = (a, b, fmt, goodDown = true) => { const same = Math.abs((a ?? 0) - (b ?? 0)) < 1e-9; return `${fmt(a)} → <b${same ? "" : ` class="${(b < a) === goodDown ? "up" : "down"}"`}>${fmt(b)}</b>`; };
/** The quotes side by side, one column a reinsurer, the chosen one highlighted. Everything is in the finding, so changing reinsurer needs no new call. */
function quoteCompare(f) {
  const sel = $("t-reinsurer")?.value || "best", chosen = sel === "best" ? f.best : sel, pr = f.proportional;
  const ratio = (x) => (x == null ? "–" : x.toFixed(2));
  const rows = [
    pr ? ["Commission to you", (i) => P(i.commission, 1)] : ["Rate (share of your premium)", (i) => P(i.rate, 2)],
    [pr ? "Share of premium ceded" : "Share of sum at risk covered", (i) => P(i.cession, 0)],
    ...(pr && f.quotes[0].financing ? [["First-year allowance", (i) => `${P(i.financing, 0)} at ${P(i.interest, 1)}`]] : []),
    ["Premium ceded a year", (i) => money(i.ceded_premium)],
    ...(pr ? [["Commission paid back a year", (i) => money(i.commission_back)]] : []),
    ["Expected recoveries a year", (i) => money(i.expected_recoveries)],
    ["Net cost a year", (i) => `<b>${money(i.net_cost)}</b>`],
    ["Requirement from your book", (i) => arrow(i.need_before, i.need_after, money)],
    ["SCR you must hold (minimum applies)", (i) => arrow(i.scr_before, i.scr_after, money)],
    ["Solvency cover", (i) => arrow(i.cover_before, i.cover_after, ratio, false)],
    ["Capital freed", (i) => money(i.capital_freed)],
    ["Counterparty charge", (i) => money(i.counterparty)],
  ];
  const head = f.quotes.map((i) => `<th class="${i.reinsurer === chosen ? "sel" : ""}"><button type="button" class="ghost" data-pick-re="${i.reinsurer}">${i.reinsurer}${i.reinsurer === f.best ? " · cheapest" : ""}</button></th>`).join("");
  const body = rows.map(([lab, fn]) => `<tr><th scope="row">${lab}</th>${f.quotes.map((i) => `<td class="${i.reinsurer === chosen ? "sel" : ""}">${fn(i)}</td>`).join("")}</tr>`).join("");
  const use = { ...f.use, label: `Pin the ${chosen} quote beside this decision`, prefill: { ...f.use.prefill, reinsurer: chosen } };
  return `<div class="finding quotes" data-finding="${f.key}"><div class="fc-hd"><b>${f.title}</b><span class="note">click a reinsurer to compare · ${sel === "best" ? "cheapest selected" : chosen + " selected"}</span></div>
    <table class="cmp fc-tbl qc"><thead><tr><th></th>${head}</tr></thead><tbody>${body}</tbody></table>
    <div class="fc-part"><span class="fc-lab">What it means for you</span><p>${f.means}</p></div>
    <details class="fc-notes"><summary>More about the reinsurers</summary>${f.notes.map((n) => `<p class="note">${n}</p>`).join("")}</details>
    <div class="fc-use"><button type="button" data-use-finding="${JSON.stringify(use.prefill).replace(/"/g, "&quot;")}" data-decision="reinsurance" data-key="${f.key}">${use.label} →</button></div></div>`;
}
const showQuotes = () => { if (lastFinding && $("tr-finding")) $("tr-finding").innerHTML = quoteCompare(lastFinding); };
export function syncTreaty() {
  const k = $("t-kind")?.value, t = TREATY[k], box = $("tr-fields");
  if (!box) return;
  box.hidden = !t;
  box.querySelectorAll(".tr-use").forEach((el) => { el.style.display = t && t.uses.includes(el.dataset.use) ? "" : "none"; });
  $("tr-what").innerHTML = t ? `<b>${t.name}.</b> ${t.what} Fill in the boxes below.` : "Choose a treaty type to see the boxes it needs.";
  for (const [name, id] of [["reinsurance", "tr-pins"], ["pricing", "tr-pins-pricing"], ["lapses", "tr-pins-lapses"], ["factors", "tr-pins-factors"]]) {
    const pin = pinnedFinding(name), slot = $(id);
    if (slot) slot.innerHTML = pin ? findingCard(pin, { now: treatyNow, pinned: true }) : "";
  }
  const key = JSON.stringify(treatyBits());
  if (!t) { $("tr-finding").innerHTML = ""; lastQuoteKey = ""; lastFinding = null; return; }
  if (key === lastQuoteKey) { showQuotes(); return; }  // only the reinsurer changed: highlight, no new call
  lastQuoteKey = key;
  $("tr-finding").classList.add("busy");
  clearTimeout(quoteTimer);
  quoteTimer = setTimeout(async () => {
    const my = ++quoteSeq;
    try {
      const f = JSON.parse(await treatyPy.game("reinsurance_quotes", JSON.stringify(treatyBits())));
      if (my === quoteSeq && f && $("tr-finding")) { lastFinding = f; showQuotes(); $("tr-finding").classList.remove("busy"); }
    } catch (e) { if ($("tr-finding")) $("tr-finding").innerHTML = `<p class="note">Quotes are not available: ${e.message ?? e}</p>`; }
  }, 120);
}
/** The "Use it" button on a quote: fill the treaty form with that quote's treaty (the player still presses Run quarter). */
export function wireTreatyFindings(form, onChange) {
  if (form.dataset.fw) return;
  form.dataset.fw = "1";
  form.addEventListener("change", (e) => { if (e.target.classList?.contains("cx-f")) syncCox(); });
  form.addEventListener("click", (e) => { const b = e.target.closest("[data-pick-re]"); if (b) { $("t-reinsurer").value = b.dataset.pickRe; onChange(); } });
  wireFindings(form, (key) => (lastFinding?.key === key ? lastFinding : allFindings.find((f) => f.key === key)), (pre, slot) => {
    if (slot === "lapses") { if (pre?.lapse_w) { pre.lapse_w.forEach((x, i) => { $(`p-lw${i}`).value = x; }); $("p-lapses").checked = true; } onChange(); return; }
    if (slot === "factors") { if (pre?.loadings) { for (const [f, t] of Object.entries(pre.loadings)) for (const [lv, x] of Object.entries(t)) { const el = document.querySelector(`.fl-in[data-f="${f}"][data-v="${lv}"]`); if (el) el.value = x; } if ($("pr-factor")) $("pr-factor").checked = true; } onChange(); return; }
    if (slot === "projects") { if (pre?.project === "alm_study" && $("pr-alm") && !$("pr-alm").disabled) $("pr-alm").checked = true; onChange(); return; }
    if (slot === "asset_strategy") { if (pre?.asset_strategy && $("pr-strategy")) $("pr-strategy").value = pre.asset_strategy; onChange(); return; }
    if (slot === "pricing") { if (pre?.commission_initial != null && $("p-c0")) $("p-c0").value = pre.commission_initial;
      if (pre?.multiplier != null) { $("b-m").value = pre.multiplier; openPricingBasis(); } onChange(); return; }
    if (slot !== "reinsurance") return;
    if (pre) {
      $("t-kind").value = pre.kind; $("t-share").value = pre.share ?? 0; if ($("t-share-r")) $("t-share-r").value = pre.share ?? 0; $("t-ret").value = pre.retention ?? 0; $("t-lim").value = pre.limit ?? 0; $("t-reinsurer").value = pre.reinsurer;
      lastQuoteKey = "";
    }
    onChange();
  });
}
const fieldLabel = (text, help, input) => `<label data-tip="${tip(help)}"><span>${text} ${q(help)}</span> ${input}</label>`;

// ---------- reserving basis ----------
export const reservingIntro = (v) => `<div class="info" style="margin-bottom:.8rem"><b>What this is.</b> Your <b>pricing basis</b> (Pricing tab) sets what you charge. Your <b>reserving basis</b> sets how much money you <i>hold back</i> against the policies you have already sold. They are separate on purpose.
  <p><b>Why use different assumptions?</b> Prices can be hopeful, because you are trying to win business. Reserves should be honest or cautious, because they protect policyholders and the regulator checks them. A heavier table or a lower interest rate makes the reserve bigger.</p>
  <p><b>How it changes the company:</b> bigger reserves mean lower reported profit and lower free assets now (so a lower solvency cover), but more cushion later if claims run high. Thinner reserves flatter profit and cover today but risk a nasty correction at the year-end valuation. A change is a <b>valuation-team project</b>: it takes an actuary's quarter, and it cannot be done in Q4 when the team does the year-end valuation.</p>
  <p class="note">Currently reserving on <b>${v.reserving_basis.table}</b> at ${v.reserving_basis.multiplier}× with interest ${P(v.reserving_basis.interest, 2)}; pricing on ${v.pricing_basis.table} at ${v.pricing_basis.multiplier}× and ${P(v.pricing_basis.interest, 2)}.</p></div>`;
export const RES_HELP = {
  table: "Whose death rates the reserve assumes. A heavier table (more deaths) gives a bigger, safer reserve. Hover a table name in the list for the lives it was built from.",
  m: "Scales the table's annual death probabilities, as in the pricing basis. Above 1 holds more back; below 1 holds less.",
  i: "The rate used to discount future claims into today's money. A lower rate makes the reserve bigger, because money set aside earns less. Use a prudent rate under what your assets actually earn.",
};

// ---------- reinsurance ----------
export const TREATY = {
  quota_share: { name: "Quota share", what: "You hand a fixed share (say 30%) of every policy's premium and every claim to the reinsurer.", why: "Cuts the risk and the capital you need in proportion, and the reinsurer pays you a commission for the business. Good for a small insurer that wants to grow faster than its capital allows.", cost: "You give up the same share of the profit.", uses: ["share", "com"] },
  surplus: { name: "Surplus", what: "You keep up to a fixed amount of cover on each policy (the retention) and cede the rest. Small policies stay yours; big ones are mostly ceded.", why: "Takes the sting out of a few large claims without giving away the profit on small policies.", cost: "Ceded premium on the large policies.", uses: ["ret", "com"] },
  xol_per_risk: { name: "Excess of loss, per risk", what: "The reinsurer pays the part of any single claim above the retention, up to the limit. You pay a premium as a share of your premium.", why: "Protects you from one very large claim. Cheap relative to the cover when large sums insured are rare.", cost: "The premium is paid every year whether or not there is a claim.", uses: ["ret", "lim", "rate"] },
  xol_per_event: { name: "Excess of loss, per event", what: "Cover for a single event that kills many insureds at once, such as a disaster or pandemic wave.", why: "Protects against an event hitting many policies together.", cost: "You pay a premium, but the game has no such events yet, so it pays nothing for now (planned with mortality shocks).", uses: ["ret", "lim", "rate"] },
  aggregate_xol: { name: "Aggregate excess of loss", what: "The reinsurer pays the part of your year's total claims above the retention, up to the limit.", why: "A cap on a bad year: if deaths run far above expectation, the reinsurer pays the excess.", cost: "A yearly premium, paid in good years too.", uses: ["ret", "lim", "rate"] },
  financing_quota_share: { name: "Financing quota share", what: "A quota share whose reinsurer pays you most of the first-year premium you cede as an allowance up front, to cover the cost of writing new business. You pay it back, with interest, out of the profit on the ceded business.", why: "The way a young insurer pays for growth without raising shares: new business strain is financed, not borne from capital.", cost: "Interest on what you owe, and the ceded profit goes to the reinsurer until it is repaid. Whatever is still owed when the treaty ends is repaid in cash.", uses: ["share"] },
  aggregate_quota_share: { name: "Aggregate quota share", what: "A quota share whose payments stop at a yearly limit.", why: "A cheaper way to share risk when you want the share but not an open-ended commitment.", cost: "You keep claims above the limit.", uses: ["share", "lim", "com"] },
};
const treatyHtml = (k) => { const t = TREATY[k]; return `<b>${t.name}</b><p>${t.what}</p><p><b>Why use it:</b> ${t.why}</p><p><b>Cost:</b> ${t.cost}</p>`; };
export const reinsurancePanel = (v) => `<div class="info" style="margin-bottom:.8rem"><b>What reinsurance is.</b> You buy insurance for your insurance company. A <b>reinsurer</b> agrees to take on part of your risk, either a share of everything or the big or unusual claims, in return for part of the premium. It lowers the <b>capital</b> you must hold (your SCR), steadies your results and lets a small insurer take on a bigger book. It costs you some of the profit, and a ceded risk is no longer your upside.
  <p><b>Two rules to know.</b> Reinsurers set the price, not you: each quotes from its own view of your book (below). And you may keep at most <b>${Rm(v.reins.retention_limit)}</b> of cover on one life: bigger applicants (sums of R5m) are only accepted when a treaty takes the excess${v.reins.turned_away ? `, and <b>${v.reins.turned_away}</b> ${v.reins.turned_away === 1 ? "was" : "were"} turned away last quarter for that` : ""}. Your SCR is ${Rm(v.reins.scr)} against a minimum of ${Rm(v.reins.scr_floor)}: reinsurance only frees capital above the minimum.</p></div>
  <div id="tr-pins"></div>
  <p class="note">Hover each treaty type for how it works. Pick one, fill in only the boxes it uses, and the impact preview shows the effect on your cover.</p>
  <div class="tr-cards">${Object.entries(TREATY).map(([k, t]) => `<div class="tr-card" tabindex="0" data-tip="${tip(treatyHtml(k))}"><b>${t.name}</b><span class="note">${t.what}</span></div>`).join("")}</div>
  <div class="grid">
    <label data-tip="${tip("Choose the kind of treaty to take out. Leave on none to change nothing. Hover the cards above to compare.")}">New treaty ${q("Choose the kind of treaty to take out. Leave on none to change nothing. Hover the cards above to compare.")}
      <select id="t-kind"><option value="">none</option>${v.choices.treaty_kinds.map((k) => `<option value="${k}">${TREATY[k]?.name ?? k}</option>`).join("")}</select></label>
    <label data-tip="${tip("Who writes it. The cheapest quote is the default. A cheaper reinsurer may be a weaker credit, which costs you capital (the counterparty charge in the quotes).")}">Reinsurer ${q("Who writes it. The cheapest quote is the default. A cheaper reinsurer may be a weaker credit, which costs you capital (the counterparty charge in the quotes).")}
      <select id="t-reinsurer"><option value="best">Cheapest quote</option>${v.reins.panel.map((r) => `<option>${r.name}</option>`).join("")}</select></label>
  </div>
  <div id="tr-what" class="note" style="margin:.5rem 0"></div>
  <div class="grid" id="tr-fields" hidden>
    ${useField("share", fieldLabel("Share ceded", "Quota shares: the fraction of premium and claims you hand over (0.3 is 30%).", `<span class="inp"><input id="t-share-r" type="range" min="0.05" max="1" step="0.05" value="0.3"><input id="t-share" type="number" step="0.05" value="0.3"><em>fraction</em></span>`))}
    ${useField("ret", fieldLabel("Retention", "What you keep: surplus, the cover per policy you hold yourself; excess of loss, the size of claim (or yearly total) before the reinsurer pays.", `<span class="inp"><input id="t-ret" type="number" step="100000" value="0"><em>R</em></span>`))}
    ${useField("lim", fieldLabel("Limit", "The most the reinsurer pays per claim (or per year for aggregate treaties).", `<span class="inp"><input id="t-lim" type="number" step="1000000" value="0"><em>R</em></span>`))}
  </div>
  <div id="tr-finding"></div>
  <p class="note">In force: ${v.treaties.length ? v.treaties.map((t) => TREATY[t.kind]?.name ?? t.kind).join(", ") : "none"}. Your solvency cover is ${v.cover_ratio == null ? "not yet measured" : v.cover_ratio.toFixed(2)}.</p>`;

// ---------- research and projects ----------
export const RESEARCH = {
  industry_stats: { name: "Industry statistics", what: "A snapshot of the whole market: who is insured, at what price, by age and income. Fills the Market page heatmap and key opportunity. It goes out of date as the market moves, so buy it again when you need a fresh one.", use: "Finding a niche to price for.", effort: "Money only; arrives next quarter.", status: "built" },
  expense_survey: { name: "Industry expense survey", what: "What rivals really spend per policy, by size of book: initial, renewal and claim costs and commission. Shows up as a benchmark on the Pricing tab.", use: "Setting your expense and commission assumptions.", effort: "Money only; arrives next quarter.", status: "built" },
  rate_outlook: { name: "Interest-rate outlook", what: "The rate model's forecast of where asset yields may go: the expected path and a range. The chart appears in the Pricing basis rates panel.", use: "Choosing the interest rate in your pricing basis, and how cautious to be.", effort: "Money only; arrives next quarter.", status: "built" },
  lapse_survey: { name: "Lapse survey", what: "Why people leave: lapses by cause (price rise, a cheaper rival, hardship) and by how long the policy has run.", use: "Deciding whether to allow for lapses in pricing and how much.", effort: "Money only (a larger fee); arrives next quarter.", status: "built" },
  lapse_study: { name: "Industry lapse study", what: "The same industry-wide lapse findings, bought at a lower price when you want only the numbers.", use: "As the lapse survey.", effort: "Money only; arrives next quarter.", status: "built" },
  mortality_study: { name: "Industry pooled mortality data", what: "Every other insurer's policies, two years old: deaths against what your pricing table expects, by age, sex, channel, underwriting level and policy year. Large, but the market's mix is not yours.", use: "Pooled with your own data in your mortality investigation, so your multiplier is not guessed from a thin book.", effort: "Money only; arrives next quarter.", status: "built" },
  mortality_data_reinsurer: { name: "Reinsurer's pooled data", what: "The books of the other insurers that cede to your reinsurer, up to last quarter. Close to your own mix, so a better guide than the industry. Free once you hold a treaty.", use: "As the industry data, with a higher relevance grade.", effort: "Needs a treaty; arrives next quarter.", status: "built" },
  broker_survey: { name: "Broker survey", what: "How brokers rank insurers on commission, and an estimate (with a range) of how many more clients +10% commission wins, against what it costs you. Also the commission each rival pays.", use: "Setting your first-year commission (Pricing tab). Brokers steer clients to whoever pays more.", effort: "Money; an analyst digests it for a quarter.", status: "built" },
  competitor_intel: { name: "Competitor intelligence", what: "Where each rival really sells (by age band and channel), their underwriting menu, commission and any factor loadings, and the age band with the fewest rival policies per head.", use: "Choosing a niche, your price by band and your underwriting menu. Shows when a rival has started pricing smokers higher.", effort: "Money; an analyst digests it for a quarter.", status: "built" },
  price_sensitivity: { name: "Price-sensitivity study", what: "How much your sales change when you change price, by age band, with a range. Narrows as you sell more in the band.", use: "Deciding where a price cut pays and where you can charge more.", effort: "Money; an analyst digests it for a quarter.", status: "built" },
  economic_scenarios: { name: "Economic scenarios", what: "Five named shocks (rates down 3 points, rates up 3 points, an inflation spike, stagflation, a recession) run through your own book: what each does to your own funds and your cover ratio.", use: "Seeing whether your long reserves on cash-like assets are a real risk, and whether to commission an asset-liability matching study.", effort: "Money, plus an analyst-quarter to digest it; arrives in a couple of quarters. Out of date after eight quarters.", status: "built" },
  reinsurance_survey: { name: "Reinsurance market survey", what: "What each reinsurer would quote you for the main treaty types, beside the fair price on your own estimate of your claims.", use: "Choosing which treaty to buy, and seeing how much margin you pay for it.", effort: "Money, plus an analyst-quarter to digest it. Out of date after four quarters.", status: "built" },
  mortality_data_rival: { name: "A rival's book (consultant)", what: "One rival's whole book, up to last quarter, anonymised. Current, but only as like yours as that rival is.", use: "As the industry data. Useful when a rival sells to the same people you do.", effort: "Money only; arrives next quarter.", status: "built" },
};
const PROJECTS = [
  ["Own mortality investigation", "Actual against expected deaths in your own book, with intervals, blended with any external data you have bought. Takes one valuation actuary-quarter.", "Valuation team"],
  ["Reprice a product", "Change prices or assumptions after the set-up quarter. Takes one pricing actuary-quarter and waits for a free actuary.", "Pricing team"],
  ["Change the pricing basis", "Switch table, multiplier or interest for pricing. One pricing project.", "Pricing team"],
  ["Model upgrade", "Level 0 to 1 gives the full profit test with NPV, IRR and margin (one pricing project). Level 1 to 2 adds stress tests and capital (two more).", "Pricing team"],
  ["Change the reserving basis", "A valuation-team project, impossible in Q4 when the team does the year-end valuation.", "Valuation team"],
  ["Launch a product", "Two product projects, a launch cost and a countdown, and your cover must be at least " + "1.5.", "Product team (a valuation actuary can help)"],
];
const launchPanel = (v) => !v.launchable?.length ? "" : `<div class="card inner"><b>Launch a product</b>
  <p class="note">Two product-team projects, then a short countdown before it sells. Needs a cover ratio of 1.5 and no other launch under way. A new line starts at starter prices on your basis; reprice it from the Pricing tab (use the product selector there).</p>
  ${v.launchable.map((p) => `<label class="inline res-card" data-tip="${tip("<b>" + p.name + "</b><p>" + p.what + "</p>")}"><input class="pr-launch" type="checkbox" value="${p.code}" ${p.ok ? "" : "disabled"}><span><b>Launch ${p.name}</b><span class="note">${p.what} <b>${p.ok ? "Ready." : "Not yet: " + p.why + "."}</b></span></span></label>`).join("")}</div>`;
let coxView = null;
/** Gate text for the factors ticked now: deaths needed for the number of terms, and growth for a refit. */
export function syncCox() {
  const c = coxView, btn = $("pr-cox"), note = $("cx-gate");
  if (!c || !btn) return;
  const ticked = [...document.querySelectorAll(".cx-f:checked")].map((x) => x.value);
  const terms = ticked.reduce((a, f) => a + c.factors[f].terms, 0);
  let need = Math.max(c.min_deaths, c.per_term * terms);
  if (c.last_deaths != null) need = Math.max(need, c.last_deaths * (1 + c.refit_growth));
  const why = !c.mortality_done ? "run your own mortality investigation first" : !ticked.length ? "tick at least one factor" : c.queued ? "already waiting for an analyst"
    : c.have_deaths < need ? `needs ${Math.ceil(need)} deaths for ${terms} terms${c.last_deaths != null ? " (a refit needs " + Math.round(c.refit_growth * 100) + "% more than the last model)" : ""}, you have ${Math.round(c.have_deaths)}` : "";
  btn.disabled = !!why;
  if (why) btn.checked = false;
  note.innerHTML = why ? `<b>Not yet: ${why}.</b>` : `<b>Data gate met</b> (${Math.round(c.have_deaths)} deaths for ${terms} terms).`;
}
const loadingRows = (v) => {
  const c = v.cox, card = v.findings.find((f) => f.key === "cox_model"), sug = card?.use?.prefill?.loadings ?? {}, act = c.active?.loadings ?? {};
  const names = (f, lv) => Object.fromEntries(c.factors[f].levels.map(([val, lab]) => [String(val), lab]))[lv] ?? lv;
  const keys = Object.entries({ ...sug, ...Object.fromEntries(Object.entries(act).filter(([f]) => !(f in sug))) });
  return keys.flatMap(([f, t]) => Object.entries(t).map(([lv, x]) => `<label><span>${c.factors[f].name}: ${names(f, lv)}</span> <input class="fl-in" data-f="${f}" data-v="${lv}" type="number" step="0.01" min="0.5" max="3" value="${act[f]?.[lv] ?? x}"></label>`)).join("");
};
export const coxPanel = (v) => {
  const c = v.cox; coxView = c;
  const boxes = Object.entries(c.factors).map(([f, sp]) => `<label class="inline" data-tip="${tip("<b>" + sp.name + "</b><p>" + sp.how + "</p><p>Levels: " + sp.levels.map((l) => l[1]).join(", ") + ".</p>")}"><input class="cx-f" type="checkbox" value="${f}"> ${sp.name}</label>`).join("");
  const rows = c.have_model ? loadingRows(v) : "";
  return `<div class="card inner" id="cox-box" style="display:flex;flex-direction:column;gap:.6rem"><b>Cox model and pricing by factor</b>
    <p class="note">A Cox model measures how much each trait changes death rates on your own book, allowing for the other traits. Pricing by factor then charges for it: smokers pay more, non-smokers less. Rivals that do not load smokers will win them, so your smokers leave and your A/E improves. Fewer traits collected means a cheaper medical but less to price on.</p>
    <div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(11rem,1fr))">${boxes}</div>
    <label class="inline res-card" data-tip="${tip("<b>Cox model</b><p>Fits your own policies with age as the time scale (each policy is watched from the age it was bought at) and gives a hazard ratio, range and p-value for each factor level. Two actuary-quarters. Needs your own mortality investigation first and about ten deaths per fitted term.</p>")}"><input id="pr-cox" type="checkbox" disabled><span><b>Build a Cox model</b> <span class="note" id="cx-gate"></span></span></label>
    <div id="tr-pins-factors"></div>
    ${c.have_model ? `<div class="note">Loadings are a multiple of the standard premium for that group (1.00 = no change). They are made neutral on your current book, so the average price does not rise.</div><div class="grid">${rows}</div>
    <label class="inline res-card" data-tip="${tip("<b>Price by factor</b><p>A pricing actuary-quarter for each live product. When it lands, the premium for each applicant is the standard rate times the loadings for their declared traits. Conditions found by a medical rate the premium at issue.</p>")}"><input id="pr-factor" type="checkbox" ${c.pricing_queued ? "disabled" : ""}><span><b>Price by these loadings</b><span class="note">${c.active ? "Currently on. Change the numbers above and tick to update." : "Not on yet."}${c.pricing_queued ? " Waiting for an analyst." : ""}</span></span></label>
    ${c.active ? `<label class="inline"><input id="pr-factor-off" type="checkbox"> Stop pricing by factor</label>` : ""}` : `<div class="note">Build a Cox model to get loadings to price by.</div>`}</div>`;
}
export function projectsPanel(v) {
  const a = v.adv_info, sf = v.staffing, bought = v.research_bought ?? {}, queue = v.project_queue ?? [];
  const cap = (t) => sf.team_capacity[t];
  const rows = v.choices.research.map((r) => {
    const x = RESEARCH[r] ?? { name: r.replaceAll("_", " "), what: "", use: "", effort: "", status: "built" };
    const own = bought[r] != null, waiting = (v.reports_waiting ?? []).includes(r);
    const feeNote = a.fees[r] === 0 ? "free" : `${R(a.fees[r])}` + (a.fees[r] > a.base_fees[r] ? ` (${R(a.base_fees[r])} plus ${P(a.fee_scale, 1)} of your yearly premium)` : "");
    const gate = `needs 1 analyst-quarter (pricing or valuation team)`;
    const html = `<b>${x.name}</b><p>${x.what}</p><p><b>Useful for:</b> ${x.use}</p><p><b>Costs:</b> ${feeNote}. <b>Needs:</b> an analyst to digest it, one team-quarter, taken from the same people who reprice and value. ${waiting ? "<b>Already waiting for an analyst.</b>" : ""}</p>`;
    return `<label class="res-card${own ? " owned" : ""}" tabindex="0" data-tip="${tip(html)}"><input class="research" value="${r}" type="checkbox" ${waiting ? "disabled" : ""} ${r === "mortality_data_reinsurer" && !v.has_treaty ? "disabled title=\"Needs a treaty first\"" : ""}>
      <span><b>${x.name}</b> ${x.status === "planned" ? `<span class="note">(findings coming later)</span>` : ""}<span class="note">${x.what}</span>
      <span class="res-meta"><b>${a.fees[r] === 0 ? "free" : R(a.fees[r])}</b> · ${gate}${waiting ? " · <b>waiting for an analyst</b>" : ""}${own && !waiting ? " · <b class=\"up\">bought before</b>" : ""}</span></span></label>`;
  }).join("");
  return `<div class="info" style="margin-bottom:.8rem"><b>This is how your company makes progress.</b> <b>Research</b> buys knowledge with money: findings that help you set prices, costs and interest. <b>Projects</b> change things with your actuaries' time: reprice, upgrade your models, change reserving, launch products. More and better actuaries (Staffing) mean more projects each quarter, so hiring and research feed each other.</div>
    <h4>Research reports <span class="note">tick to buy this quarter; hover for what each does and what it costs</span></h4>
    <div class="res-grid">${rows}</div>
    <h4 style="margin-top:1rem">Projects <span class="note">use actuary time, not money</span></h4>
    <label class="inline res-card" tabindex="0" data-tip="${tip("<b>Own mortality investigation</b><p>Compares your actual deaths with what your pricing table expects, cut by age, sex, channel, underwriting level and policy year, with a range for each. Your data's weight (credibility) grows with expected deaths, so early on the answer leans on pooled external data.</p><p>A valuation actuary-quarter. Buy external data first for a better answer.</p>")}"><input id="pr-mort" type="checkbox" ${v.gates?.own_mortality_study?.ok ? "" : "disabled"}><span><b>Queue an own mortality investigation</b><span class="note">${(v.finding_steps ?? {}).own_mortality_study != null ? "Run before; run it again to update." : "Shows if your prices are right for the deaths you are seeing."} Needs a valuation actuary (not in Q4). <b>${v.gates?.own_mortality_study?.ok ? "Data gate met." : "Not yet: " + (v.gates?.own_mortality_study?.why ?? "")}</b></span></span></label>
    <label class="inline res-card" tabindex="0" data-tip="${tip("<b>Own lapse investigation</b><p>Counts the lapses on your own book in the last year, tests whether you lose more policies where your price is above the cheapest on the market, and blends the answer with the industry lapse rates.</p><p>A pricing actuary-quarter. Needs enough lapses to say anything.</p>")}"><input id="pr-lapse" type="checkbox" ${v.gates?.own_lapse_study?.ok ? "" : "disabled"}><span><b>Queue an own lapse investigation</b><span class="note">${(v.finding_steps ?? {}).own_lapse_study != null ? "Run before; run it again to update." : "Shows how price-sensitive your policyholders are."} <b>${v.gates?.own_lapse_study?.ok ? "Data gate met." : "Not yet: " + (v.gates?.own_lapse_study?.why ?? "")}</b></span></span></label>
    <label class="inline res-card" tabindex="0" data-tip="${tip("<b>Retention programme</b><p>Service calls and win-back offers to policyholders who are about to leave. It cuts lapse chances by " + Math.round(v.retention_programme.cut * 100) + "%, mostly the price-driven ones.</p><p>Costs " + money(v.retention_programme.cost) + " a year while it runs; untick to stop.</p>")}"><input id="pr-ret" type="checkbox" ${v.retention_programme.on ? "checked" : ""}><span><b>Run a retention programme</b><span class="note">Costs ${money(v.retention_programme.cost)} a year. Cuts lapses by about ${Math.round(v.retention_programme.cut * 100)}%.</span></span></label>
    ${launchPanel(v)}
    ${coxPanel(v)}
    ${almPanel(v)}
    ${programmesPanel(v)}
    <label class="inline res-card" tabindex="0" data-tip="${tip("<b>Model upgrade</b><p>Level 0 to 1 gives the full profit test grid with NPV, IRR and margin, one pricing project. Level 1 to 2 adds stress tests and capital, two more. Needs a pricing actuary.</p>")}"><input id="pr-model" type="checkbox"><span><b>Queue a model upgrade project</b><span class="note">Lifts your profit-test model one level. Needs a pricing actuary; waits in the queue until one is free.</span></span></label>
    <table class="cmp proj"><thead><tr><th>Project</th><th>What it does</th><th>Whose time</th></tr></thead><tbody>${PROJECTS.map(([n, w, t]) => `<tr><td><b>${n}</b></td><td>${w}</td><td>${t}</td></tr>`).join("")}</tbody></table>
    <div class="mkt-grid"><div class="card inner"><div class="note">Capacity this quarter (projects)</div><div class="mini"><span>Valuation team</span><b>${cap("valuation").toFixed(1)}</b></div><div class="mini"><span>Pricing team</span><b>${cap("pricing").toFixed(1)}</b></div><div class="mini"><span>Product team</span><b>${cap("product").toFixed(1)}</b></div><div class="note">Hire actuaries and graduates in Staffing to raise it.</div></div>
      <div class="card inner"><div class="note">Waiting in the queue</div><div class="big">${queue.length}</div><div class="note">${queue.length ? (v.queue_names ?? queue).map((x) => x.replaceAll("_", " ")).join(", ") : "Nothing is waiting."}</div></div></div>
    ${(v.findings ?? []).length ? `<h4 style="margin-top:1rem">Your findings <span class="note">what the reports and studies found, and what it means for you</span></h4>${v.findings.map((f) => findingCard(f, { now: v.step })).join("")}` : ""}
    ${locked([{ name: "In-house research analyst", what: "A hired analyst who produces reports instead of buying them.", how: "planned as a hire on Staffing" }])}`;
}

/** Asset-liability matching: the study project and the asset strategy it unlocks. */
const almPanel = (v) => {
  const m = v.alm, g = v.gates?.alm_study;
  const info = `<b>Asset-liability matching</b><p>Your reserves are long promises (about ${m.duration.toFixed(1)} years${m.measured ? "" : ", a default until your first year end"}) but your assets are cash-like. If rates fall, the reserves grow in value and the assets do not. A <b>matched</b> strategy hedges about ${P(m.hedge, 0)} of that gap, which cuts the interest-rate part of your SCR (now ${R(m.interest_scr)}), and costs about ${P(m.giveup, 1)} a year of yield.</p><p>The study is a valuation actuary-quarter and needs the economic scenario report first.</p>`;
  return `<div class="card inner" tabindex="0" data-tip="${tip(info)}" style="margin:.6rem 0"><label class="inline"><input id="pr-alm" type="checkbox" ${g?.ok && !m.queued ? "" : "disabled"}><span><b>Queue an asset-liability matching study</b><span class="note">${m.have_study ? "Done; run it again to update." : "Compares cash and matched assets on capital, yield and a rate fall."} <b>${g?.ok ? (m.queued ? "Waiting for an analyst." : "Open.") : "Not yet: " + (g?.why ?? "")}</b></span></span></label>
    <label>Asset strategy <select id="pr-strategy"><option value="cash" ${m.strategy === "cash" ? "selected" : ""}>Cash-like (current yield)</option><option value="matched" ${m.strategy === "matched" ? "selected" : ""} ${m.have_study ? "" : "disabled"}>Matched to reserves${m.have_study ? "" : " (needs the study)"}</option></select></label>
    <div id="tr-pins-alm"></div></div>`;
};

/** Operations projects: three programmes with a build cost and a running cost, a brand campaign, and treaty renegotiation. */
const programmesPanel = (v) => {
  const g = v.programmes, c = g.campaign, rn = g.renegotiation;
  const effect = {
    automated_uw: `Simplified applications need no underwriter time and full ones ${P(g.uw_cut, 0)} less. Frees underwriter capacity, so fewer lost sales.`,
    claims_management: `Investigates claims in the first ${g.claims_years} policy years and recovers about ${P(g.recover, 0)} of them. Brokers dislike repudiations, so awareness fades a little faster while it runs.`,
    digital_platform: `Raises direct reach by ${P(g.digital_reach, 0)} among people under ${g.digital_age}. Pays when direct is your main channel for younger buyers.`,
  };
  const rows = g.items.map((x) => `<label class="inline res-card" tabindex="0" data-tip="${tip(`<b>${x.name}</b><p>${effect[x.key]}</p><p><b>Costs:</b> ${R(x.build)} to build, then ${R(x.run)} a year while you keep it. <b>Needs:</b> a product or pricing actuary-quarter.</p>`)}"><input class="pr-prog" value="${x.key}" type="checkbox" ${x.live || x.queued ? "disabled" : ""}><span><b>${x.name}</b><span class="note">${effect[x.key]} <b>${R(x.build)} build, ${R(x.run)} a year.</b> ${x.live ? "Running." : x.queued ? "Waiting for an analyst." : ""}</span></span></label>`).join("");
  return `<div class="card inner" style="margin:.6rem 0"><b>Operations projects</b> <span class="note">a build now, a running cost every year</span>${rows}
    <label class="inline res-card" tabindex="0" data-tip="${tip(`<b>Treaty renegotiation</b><p>Each reinsurer re-quotes your running treaties on today's book and your credible experience. Good underwriting lowers the price; bad experience raises it, so it can cost you.</p><p>A pricing actuary-quarter. Needs an own mortality investigation and a running treaty.</p>`)}"><input id="pr-reneg" type="checkbox" ${rn.ok && !rn.queued ? "" : "disabled"}><span><b>Renegotiate your treaties</b><span class="note">Reprices from your experience; it can go either way. <b>${rn.ok ? (rn.queued ? "Waiting for an analyst." : "Open.") : "Not yet: " + rn.why}</b></span></span></label>
    <label data-tip="${tip(`<b>Brand campaign</b><p>A one-off spend that lifts awareness now, then fades like any awareness. Your awareness is ${P(c.awareness, 0)}; R${(c.b0 / 1e6).toFixed(0)}m would close about 63% of the gap to 100%. It takes a quarter to land.</p>`)}">Brand campaign (rand, ${Rm(c.min)} to ${Rm(c.max)}; 0 for none)
      <input id="pr-campaign" type="number" step="500000" min="0" max="${c.max}" value="0" ${c.queued ? "disabled" : ""}></label></div>`;
};

// ---------- loans and financing ----------
export const financingPanel = (v) => {
  const a = v.adv_info, sh = v.shares, L = v.loans;
  const fieldDivs = [
    ["Mortgage", `Borrow against an office you own. Up to ${P(a.mortgage_ltv, 0)} of its value, over ${a.mortgage_years} years, at prime plus ${P(a.mortgage_margin, 1)}. Cheap, but you need to have bought an office first.`, `Owed ${R(L.mortgage)}.`, `<span class="inp"><input id="l-mort" type="number" step="100000" value="0"><em>R</em></span>`],
    ["Subordinated loan", `Long-term money that counts towards your capital, so it raises your solvency cover. Up to ${P(a.sub_cap, 0)} of your SCR, repaid in one go after ${a.sub_years} years, at prime plus ${P(a.sub_spreads[0], 0)} to ${P(a.sub_spreads[2], 0)} (dearer when your cover is low).`, `Owed ${R(L.sub_loan)}.`, `<span class="inp"><input id="l-sub" type="number" step="100000" value="0"><em>R</em></span>`],
    ["Standby facility limit", `A credit line you draw on automatically if you run short of cash. You pay ${P(a.standby_fee, 1)} a year on the limit, drawn or not. Needs solvency cover of at least ${a.standby_min_cover}.`, `Limit now ${R(L.standby_limit)}.`, `<span class="inp"><input id="l-standby" type="number" step="100000" value="${L.standby_limit}"><em>R</em></span>`],
    ["Dividend", sh.dividend_allowed_now ? `Pay profits out to shareholders, up to ${R(sh.max_dividend)}. It lowers your assets and cover; paid only in the first quarter of a year.` : "Pay profits out to shareholders. Only in the first quarter of a year, after the results.", sh.dividend_allowed_now ? "Allowed now." : "Not this quarter.", `<span class="inp"><input id="s-div" type="number" step="100000" value="0" ${sh.dividend_allowed_now ? "" : "disabled"}><em>R</em></span>`],
    ["Issue shares", `Raise new capital from shareholders at about ${sh.issue_price.toFixed(2)} a share, less an issue discount. No repayment and no interest, but existing owners are diluted.`, "", `<span class="inp"><input id="s-issue" type="number" step="1000000" value="0"><em>R</em></span>`]];
  return `<div class="info" style="margin-bottom:.8rem"><b>Why take a loan?</b> To get capital when you need it and cannot earn it fast enough: to <b>grow</b> (more policies need more capital), to <b>lift a low solvency cover</b> back above the target (the subordinated loan counts as capital), to <b>buy an office</b> instead of renting, or to ride out a <b>cash squeeze</b> (the standby facility). Debt costs interest every quarter whether times are good or bad, and repayment dates can arrive at a bad moment, so borrow for a reason you can name. Raising shares avoids repayment but costs ownership.</div>
    <div class="mkt-grid"><div class="card inner"><div class="note">Prime rate now</div><div class="big">${P(a.prime, 2)}</div><div class="note">Moves with the interest-rate model. Loan rates are prime plus a spread.</div></div>
      <div class="card inner"><div class="note">Your solvency cover</div><div class="big">${v.cover_ratio == null ? "not yet measured" : v.cover_ratio.toFixed(2)}</div><div class="note">Target 1.5 or more. Loans and shares are the ways to raise it; dividends lower it.</div></div></div>
    <div class="fin-grid">${fieldDivs.map(([n, h, s, inp]) => `<div class="card inner" data-tip="${tip(`<b>${n}</b><p>${h}</p>`)}"><b>${n}</b> ${q(h)}<div class="note">${h}</div>${inp}<div class="note">${s}</div></div>`).join("")}</div>`;
};

// ---------- office ----------
export function officePanel(v) {
  const a = v.adv_info, o = v.office, cur = o.size, used = a.desks_used;
  const label = { small: "Small", medium: "Medium", large: "Large", head_office: "Head office" };
  const cards = a.offices.map((x) => {
    const need = Object.values(a.team_now), isCur = x.size === cur, fits = need.every((t) => t.leaders <= x.leaders && t.juniors <= x.juniors), rent = x.desks * x.rent_desk_month * 12;
    const rentTxt = isCur && o.owned ? `owned (upkeep ${P(a.maintenance, 1)} of value a year)` : `${Rm(rent)} a year rent (${R(x.rent_desk_month)} a desk a month)`;
    const html = `<b>${label[x.size]} office</b><p>Each team can have ${x.leaders} leader${x.leaders > 1 ? "s" : ""} and ${x.juniors} juniors (${x.juniors_per_leader} per leader); ${x.desks} desks in all. ${x.move ? `Moving in costs ${R(x.move)} once.` : "No moving cost."} ${x.price ? `Can be bought for ${R(x.price)}.` : "Cannot be bought."}</p>`;
    return `<div class="off-card${isCur ? " cur" : ""}${fits ? "" : " nofit"}" data-tip="${tip(html)}" tabindex="0"><div class="off-hd"><b>${label[x.size]}</b>${isCur ? `<span class="pill">you are here</span>` : ""}${o.moving_to === x.size ? `<span class="pill">arriving next quarter</span>` : ""}</div>
      <div class="big">${x.leaders} <span class="note">leader${x.leaders > 1 ? "s" : ""}</span> + ${x.juniors} <span class="note">juniors</span></div><div class="note">in each team</div><div class="note">${x.desks} desks: more people, more rent</div><div class="note">${rentTxt}</div>
      <div class="note">${x.move ? `Move cost ${R(x.move)}` : "No move cost"} · ${x.price ? `buy for ${R(x.price)}` : "cannot buy"}</div>
      ${isCur ? "" : `<button type="button" class="ghost" data-move="${x.size}" ${fits ? "" : "disabled"}>${fits ? "Move here" : "Too small for your teams"}</button>`}</div>`;
  }).join("");
  return `<div class="info" style="margin-bottom:.8rem"><b>Your office</b> decides how big each team can grow. Every team (valuation, pricing, product, underwriters, operations) may have a set number of <b>leaders</b> (qualified people) and <b>juniors</b> working under them. Yours allows <b>${a.offices.find((x) => x.size === cur).leaders}</b> leader${a.offices.find((x) => x.size === cur).leaders > 1 ? "s" : ""} and <b>${a.offices.find((x) => x.size === cur).juniors}</b> juniors a team. A bigger office raises both limits, and costs more rent. Hiring above the limit is refused, so move up a size before you grow a team. Renting is flexible; buying ties up capital in a building (which counts partly towards your assets, and can carry a mortgage) but stops the rent.</div>
    <div class="off-grid">${cards}</div>
    <div class="grid" style="margin-top:.8rem">
      <label data-tip="${tip("The size to move to. Clicking Move here on a card sets this. A move takes effect next quarter and costs the moving fee once.")}">Move to <select id="o-move"><option value="">stay in the ${label[cur].toLowerCase()} office</option>${v.choices.office_sizes.filter((s) => s !== cur).map((s) => `<option value="${s}">${label[s]}</option>`).join("")}</select></label>
      <label class="inline" data-tip="${tip("Buy the office you are moving to (or the one you are in) instead of renting. Needs the capital; you can take a mortgage under Loans and financing.")}"><input id="o-buy" type="checkbox"> Buy the office</label>
      <label class="inline" data-tip="${tip(`Sell the building you own and rent instead. Selling costs ${P(a.sell_cost, 0)} of the value.`)}"><input id="o-sell" type="checkbox" ${o.owned ? "" : "disabled"}> Sell the office</label></div>
    <p class="note">${o.owned ? `You own this building (value ${R(o.building_value)}, which grows ${P(a.property_growth, 0)} a year).` : "You rent."}</p>`;
}
