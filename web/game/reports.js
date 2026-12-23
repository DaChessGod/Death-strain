// Claude-written (22 Dec 2026). The Reports page: quarter reports (what got worse, why, where to look), research findings with a
// way to the decision each supports, and finished projects with what they changed. All figures come from the engine
// (quarter_notes.py, findings.py); this file only draws them.
import { verdict } from "./budget.js";
import { findingCard } from "./findings.js";
import { reportTables } from "./report.js";
import { $, P, R, Rm } from "./ui.js";

const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const TABS = [["quarter", "Quarter reports"], ["research", "Research and studies"], ["done", "Finished projects"]];
let tab = "quarter", quarter = 0, data = null, seenN = 0, seenKey = null;

/** Which tab to open next time the page is drawn (a quarter, or finished projects). */
export function openReports(which, n = 0) { tab = which; quarter = n; }

// ---------- the decision each piece of research supports ----------
// `el` is an element of the Decisions form: the section is read from the panel it sits in, so the form can be rearranged.
const DECISION = {
  own_mortality_study: { el: "grp-basis", label: "your pricing basis" },
  ext_mortality_study: { el: "grp-basis", label: "your pricing basis" },
  ext_mortality_data_reinsurer: { el: "grp-basis", label: "your pricing basis" },
  ext_mortality_data_rival: { el: "grp-basis", label: "your pricing basis" },
  cox_model: { el: "tr-pins-factors", label: "pricing by factor" },
  own_lapse_study: { el: "p-lw-box", label: "the lapse rates in your profit test" },
  lapse_survey: { el: "p-lw-box", label: "the lapse rates in your profit test" },
  lapse_study: { el: "p-lw-box", label: "the lapse rates in your profit test" },
  reinsurance_survey: { section: "reinsurance", label: "your reinsurance" },
  treaty_renegotiation: { section: "reinsurance", label: "your reinsurance" },
  broker_survey: { el: "grp-expenses", label: "broker commission" },
  competitor_intel: { screen: "market", label: "the Market page" },
  price_sensitivity: { el: "p-margin", label: "your price" },
  economic_scenarios: { el: "pr-alm", label: "asset-liability matching" },
  alm_study: { el: "pr-strategy", label: "your asset strategy" },
  expense_survey: { el: "grp-expenses", aid: "costs", label: "your expense assumptions" },
  rate_outlook: { el: "grp-basis", aid: "interest", label: "your pricing interest rate" },
  industry_stats: { screen: "market", label: "the market heatmap" },
};
export const decisionFor = (key) => DECISION[key] ?? { screen: "decisions", label: "Decisions" };

const TOPICS = [
  ["Pricing and mortality", ["own_mortality_study", "ext_mortality_study", "ext_mortality_data_reinsurer", "ext_mortality_data_rival", "cox_model", "price_sensitivity", "rate_outlook"]],
  ["Costs and sales", ["expense_survey", "broker_survey", "competitor_intel", "industry_stats"]],
  ["Lapses", ["own_lapse_study", "lapse_survey", "lapse_study"]],
  ["Reinsurance and capital", ["reinsurance_survey", "treaty_renegotiation", "economic_scenarios", "alm_study"]],
];

// ---------- finished things ----------
/** Quarters with finished items, and how many the player has not opened yet. A new game starts the count again. */
export function unseen(done, seed) {
  if (seed !== seenKey) { seenKey = seed; seenN = 0; }
  return done.filter((d) => d.n > seenN).reduce((s, d) => s + d.items.length, 0);
}
export const markSeen = (done) => { seenN = done.at(-1)?.n ?? seenN; };

const FMT = { rate: (x) => (x == null ? "–" : x.toFixed(2)), pct: (x) => P(x), rand: (x) => (Math.abs(x) >= 1e6 ? Rm(x) : R(x)), times: (x) => "×" + x.toFixed(2), text: (x) => esc(x) };
const lookButton = (l) => (l ? `<button type="button" class="ghost" data-look="${esc(JSON.stringify(l))}">${esc(l.label)} →</button>` : "");

function doneItem(it) {
  const rows = it.rows.map((r) => `<tr><th scope="row">${esc(r.what)}</th><td>${FMT[r.fmt](r.before)}</td><td class="teal">${FMT[r.fmt](r.after)}</td></tr>`).join("");
  return `<div class="done-item"><b>${esc(it.title)}</b>${it.note ? `<p class="note">${esc(it.note)}</p>` : ""}
    ${rows ? `<div class="scroll-x"><table class="cmp changes"><thead><tr><th></th><th>Before</th><th>After</th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}
    <div class="look">${lookButton(it.look)}</div></div>`;
}

function doneTab(done) {
  if (!done.length) return `<div class="card"><p>Nothing has finished yet.</p><p class="note">Projects and research you queue on Decisions show here when they are done, with what they changed.</p></div>`;
  return [...done].reverse().map((d) => `<div class="card report-block"><h3>Year ${d.year}, Q${d.q}</h3>${d.items.map(doneItem).join("")}</div>`).join("");
}

// ---------- quarter reports ----------
export function worseList(worse, { limit = 99, detail = true } = {}) {
  if (!worse.length) return `<p class="up"><b>Nothing got noticeably worse.</b></p>`;
  return `<ul class="worse">${worse.slice(0, limit).map((w) => `<li data-tone="${w.tone}"><b>${esc(w.title)}</b>${detail ? `<p>${esc(w.why)}</p><p class="note">${esc(w.check)}</p><div class="look">${w.look.map(lookButton).join("")}</div>` : ""}</li>`).join("")}</ul>`;
}

function quarterTab(q, count) {
  if (!q) return `<div class="card"><p>No quarter has been run yet. Your first report appears here after you run one.</p></div>`;
  const opts = Array.from({ length: count }, (_, i) => { const n = count - i, r = data.rows[n - 1]; return `<option value="${n}" ${n === q.n ? "selected" : ""}>Year ${r.year}, Q${r.q}${n === count ? " (latest)" : ""}</option>`; }).join("");
  return `<div class="qnav"><button type="button" class="ghost" data-q="${q.n - 1}" ${q.n <= 1 ? "disabled" : ""}>← Earlier</button>
      <select id="rep-q" aria-label="Quarter">${opts}</select>
      <button type="button" class="ghost" data-q="${q.n + 1}" ${q.n >= count ? "disabled" : ""}>Later →</button></div>
    ${q.report.year_end?.board ? verdict(q.report.year_end.board) : ""}
    <div class="card report-block"><div class="hd"><h3>What got worse</h3><span class="note">${q.n === 1 ? "first quarter: nothing to compare with yet" : "compared with the quarter before"}</span></div>${worseList(q.worse)}</div>
    <div class="card report-block" id="rep-news"><div class="hd"><h3>What rivals did</h3><span class="note">only what the whole market can see</span></div>${q.news?.length ? `<ul>${q.news.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : `<p class="note">Nothing worth reporting this quarter.</p>`}</div>
    <div class="card report-block"><h3>The full report</h3>${reportTables(q.report)}</div>`;
}

// ---------- research ----------
/** Research with no findings card: what arrived, and where it shows. */
function plainResearch(v, rv, rate) {
  const at = (k) => v.research_bought?.[k];
  const out = [];
  if (rv?.expense_survey) out.push({ key: "expense_survey", title: "Industry expense survey", step: at("expense_survey"), text: "What rivals spend per policy and as a share of premium, by size of book." });
  if (rate?.outlook) out.push({ key: "rate_outlook", title: "Interest-rate outlook", step: rate.outlook_step, text: "The rate model's expected path and likely range for the next five years." });
  out.push({ key: "industry_stats", title: "Industry statistics", step: at("industry_stats"), text: "Who is insured and at what price, by age and income. It fills the Market heatmap." });
  return out;
}

function researchTab(v, rv, rate) {
  const cards = v.findings ?? [], plain = plainResearch(v, rv, rate);
  const fresh = (step) => step != null && step >= v.step - 1;
  const known = TOPICS.flatMap(([, k]) => k);
  const topics = [...TOPICS, ["Other", cards.map((c) => c.key).filter((k) => !known.includes(k))]];
  const goto = (key) => `<div class="look"><button type="button" class="ghost" data-decide="${esc(key)}">Go to ${esc(decisionFor(key).label)} →</button></div>`;
  return topics.map(([name, keys]) => {
    const items = keys.flatMap((key) => [
      ...cards.filter((c) => c.key === key).map((c) => `<div class="research-item">${fresh(c.as_at) ? `<span class="badge teal">New this quarter</span>` : ""}${findingCard(c, { now: v.step })}${goto(key)}</div>`),
      ...plain.filter((p) => p.key === key).map((p) => `<div class="research-item">${fresh(p.step) ? `<span class="badge teal">New this quarter</span>` : ""}<div class="finding"><b>${p.title}</b><span class="note">${p.text}</span></div>${goto(key)}</div>`),
    ]);
    return items.length ? `<div class="card report-block"><h3>${name}</h3>${items.join("")}</div>` : "";
  }).join("") + `<p class="note">Buy more research on Decisions, under Research and projects.</p>`;
}

// ---------- page ----------
export async function showReports(py, summary) {
  const rows = await py.game("log");
  if (quarter > rows.length) quarter = 0;
  const [q, v, rv, rate, done] = await Promise.all([py.game("quarter_report", quarter), py.game("setup_view"), py.game("research_view"), py.game("rate_view"), py.game("completions")]);
  data = { py, summary, rows, q, v, rv, rate, done };
  draw();
  return done;
}

function draw() {
  const { rows, q, v, rv, rate, done } = data;
  const body = tab === "quarter" ? quarterTab(q, rows.length) : tab === "research" ? researchTab(v, rv, rate) : doneTab(done);
  $("reports-body").innerHTML = `<div class="tabs" role="tablist">${TABS.map(([id, t]) => `<button type="button" class="tab ghost" role="tab" data-tab="${id}" aria-selected="${id === tab}">${t}</button>`).join("")}</div>${body}`;
}

/** Clicks on the Reports page. `onLook(look)` goes to a page; `onDecide(key, use)` goes to the decision a finding supports
 *  (`use` = {prefill, decision} when the player pressed the card's "Use it" button). */
export function wireReports(root, { onLook, onDecide }) {
  root.addEventListener("click", async (e) => {
    const t = e.target.closest("[data-tab]");
    if (t && t.classList.contains("tab")) { tab = t.dataset.tab; draw(); return; }
    const q = e.target.closest("[data-q]");
    if (q) { quarter = +q.dataset.q; data.q = await data.py.game("quarter_report", quarter); draw(); return; }
    const l = e.target.closest("[data-look]");
    if (l) {
      const look = JSON.parse(l.dataset.look);
      if (look.screen === "reports") { tab = "research"; draw(); return; }
      onLook(look); return;
    }
    const d = e.target.closest("[data-decide]");
    if (d) { onDecide(d.dataset.decide, null); return; }
    const u = e.target.closest("[data-use-finding]");
    if (u) onDecide(u.dataset.key, { prefill: u.dataset.useFinding, decision: u.dataset.decision });
  });
  root.addEventListener("change", async (e) => { if (e.target.id === "rep-q") { quarter = +e.target.value; data.q = await data.py.game("quarter_report", quarter); draw(); } });
}

/** The notice after a quarter in which something finished. `see()` opens the page, `later()` carries on. */
export function finishedNotice(entry, { see, later }) {
  document.getElementById("done-notice")?.remove();
  const box = Object.assign(document.createElement("div"), { id: "done-notice" });
  box.innerHTML = `<div class="nav-confirm-box" role="alertdialog" aria-modal="true" aria-labelledby="dn-t"><h3 id="dn-t">Finished this quarter</h3>
    <ul>${entry.items.map((i) => `<li>${esc(i.title)}</li>`).join("")}</ul>
    <div class="tour-btns"><span style="flex:1"></span><button class="ghost" data-dn="later">Later</button><button data-dn="see">See what changed →</button></div></div>`;
  document.body.append(box);
  const close = (fn) => { box.remove(); document.removeEventListener("keydown", key, true); fn(); };
  const key = (e) => { if (e.key === "Escape") { e.preventDefault(); close(later); } };
  document.addEventListener("keydown", key, true);
  box.onclick = (e) => { const b = e.target.closest("[data-dn]"); if (b) close(b.dataset.dn === "see" ? see : later); };
  box.querySelector("[data-dn=see]").focus();
}
