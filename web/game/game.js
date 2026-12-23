// Claude-written. Game shell: talks to web/py/game_api.py through PyWorker.game().
import { PyWorker } from "../lib/py-worker.js";
import { showHistory } from "./postmortem.js";
import { openProfit, runProfit, staleProfit } from "./profit.js";
import { replayDecisionsTour } from "./decisions.js";
import { replayMarketTour, showMarket } from "./market.js";
import { afterTour, forgetTour, resetTours, stopTour } from "./tour.js";
import { decisionsChangeTour, historyTour, quarterTour } from "./play-tour.js";
import { profitTour } from "./profit-tour.js";
import { initTips } from "./tip.js";
import { showModel } from "./model.js";
import { closeMaths } from "./report.js";
import { setCalendar } from "./findings.js";
import { decisionFor, finishedNotice, markSeen, openReports, showReports, unseen, wireReports } from "./reports.js";
import { openExplain, setExplainLoader } from "./explain.js";
import { renderPlay, solvency } from "./play.js";
import { debrief, guideCard, guideOff, setGuide } from "./guide.js";
import { collectDecisions, loadDecisions, openFeature, openSection, resetDraft, showSegment } from "./decisions.js";
import { offerUnlocks, pendingUnlocks } from "./unlock-tours.js";
import { extraForecasts } from "./decisions-effects.js";
import { createMoneyBar } from "./money-bar.js";
import { boardCard, budgetDraft, resetBudget, showBudget } from "./budget.js";
import { $, F2, HEART, ICON, N, P as pct, R as rand, Rm, delta, showError, toast } from "./ui.js";

const AUTOSAVE = "deathstrain.autosave.v6";  // bumped with SAVE_VERSION: older saves would replay into a different game
const BACKUP = "deathstrain.backup.v6"; // the game that was replaced, so a restart by mistake can be undone
const OLD_KEYS = ["deathstrain.autosave.v1", "deathstrain.autosave.v2", "deathstrain.autosave.v3", "deathstrain.backup.v2", "deathstrain.backup.v3", "deathstrain.autosave.v4", "deathstrain.backup.v4", "deathstrain.autosave.v5", "deathstrain.backup.v5"]; // saves from earlier versions are dropped, not converted
const SCREENS = {
  start: ["New game", "Set up the world and your rivals", "Start"],
  play: ["Your insurer at a glance", "How the company stands after the last quarter", "Play"],
  reports: ["Reports", "Quarter reports, research findings and finished projects", "Reports"],
  decisions: ["Decisions", "Set your strategy for the coming quarter", "Decisions"],
  budget: ["Budget", "Your plan for the year, and what the board makes of it", "Budget"],
  profit: ["Profit test", "See how a policy performs, and what it is worth", "Profit test"],
  market: ["Market", "Find your niche and grow your share", "Market"],
  history: ["History", "How the company got here", "History"],
  model: ["Model", "Where every number comes from: assumptions, sources and formulas", "Model"],
};

let py, bar, summary = null, savedAt = null, current = "start", yearTourPending = false, finishedPending = false;

/** An "are you sure?" box. Enter takes the focused button, Esc cancels. */
function ask({ title, body, yes, no = "Cancel", focusNo = false }, run) {
  document.getElementById("nav-confirm")?.remove();
  const box = Object.assign(document.createElement("div"), { id: "nav-confirm" });
  box.innerHTML = `<div class="nav-confirm-box" role="alertdialog" aria-modal="true" aria-labelledby="nc-t"><h3 id="nc-t">${title}</h3>${body}
    <div class="tour-btns"><span style="flex:1"></span><button class="ghost" data-nc="stay">${no}</button><button data-nc="go">${yes}</button></div></div>`;
  document.body.append(box);
  const close = () => { box.remove(); document.removeEventListener("keydown", key, true); };
  const key = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener("keydown", key, true);
  box.onclick = (e) => { const b = e.target.closest("[data-nc]"); if (!b && e.target !== box) return; close(); if (b?.dataset.nc === "go") run(); };
  box.querySelector(focusNo ? "[data-nc=stay]" : "[data-nc=go]").focus();
}

/** Before any in-page button or link takes the player to another page (the sidebar tabs are the page switcher and do not ask).
 *  `dest` names where they are going; `run` does the move. */
function confirmGo(dest, run) {
  ask({ title: `Leave the ${SCREENS[current]?.[2] ?? "this page"} page?`, body: `<p>This takes you to <b>${dest}</b>.</p>`, yes: `Go to ${dest.split(" · ")[0]} →`, no: "Stay here" }, run);
}

/** The stored autosave, if it holds at least one quarter played. */
function playedSave(key = AUTOSAVE) {
  try { const text = localStorage.getItem(key); return text && JSON.parse(text).history.length ? text : null; } catch { return null; }
}

/** Warn before another game takes the place of this one, and keep this one so it can be brought back. */
function replaceGame(what, run) {
  const save = playedSave();
  if (!save && !summary?.played_steps) { run(); return; }
  const at = summary?.played_steps ? `, now at <b>Year ${summary.year}, Q${summary.quarter}</b>` : "";
  ask({ title: "Replace your current game?", yes: what, no: "Keep my game", focusNo: true,
    body: `<p>You have a game in progress${at}. This replaces it.</p><p class="note">A copy is kept: <b>Restore previous game</b> on the New game page brings it back. It holds one game only, so replacing twice loses this one. Use <b>Download save</b> first if you want to keep it for good.</p>` },
    () => { try { if (save) localStorage.setItem(BACKUP, save); } catch {} run(); });
}

/** The buttons under the New game form follow what there is to go back to. */
function startButtons() {
  const saved = !!localStorage.getItem(AUTOSAVE);
  $("resume").hidden = !summary && !saved;
  $("resume").textContent = summary ? "← Back to your game" : "Resume autosave";
  $("resume").className = summary || saved ? "" : "ghost";
  $("go").className = summary || saved ? "ghost" : "";
  $("go").textContent = summary || saved ? "Start a new game…" : "Start game →";
  $("restore").hidden = !playedSave(BACKUP);
}

const SECTION = { projects: "Research and projects", pricing: "Pricing", reserving: "Reserving basis", reinsurance: "Reinsurance", financing: "Loans and financing", office: "Office" };
const where = (screen, section) => `${SCREENS[screen]?.[2] ?? screen}${section ? ` · ${SECTION[section] ?? section[0].toUpperCase() + section.slice(1).replaceAll("_", " ")} section` : ""}`;

function show(screen, opts = {}) {
  current = screen; stopTour();
  bar?.screen(screen);
  showError(null);
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== screen;
  for (const t of document.querySelectorAll(".nav[data-screen]")) t.setAttribute("aria-current", String(t.dataset.screen === screen));
  refreshGuide();
  $("title").textContent = SCREENS[screen][0];
  $("subtitle").textContent = SCREENS[screen][1];
  if (screen === "play") refreshPlay();
  if (screen === "start") startButtons();
  if (screen === "reports") showReports(py, summary).then((done) => { markSeen(done); refreshBadge(); }).catch((e) => showError(e.message));
  // opts.tour: the Decisions tour sends the player here to carry on, so the page tour starts even if it has been seen
  if (screen === "profit") openProfit(py).then(() => { if (current === "profit") profitTour(!opts.tour); }).catch((e) => showError(e.message));
  if (screen === "market") refreshMarket().catch((e) => { console.error(e.stack); showError(e.message); });
  if (screen === "model") showModel(py).catch((e) => showError(e.message));
  if (screen === "history") showHistory(py, summary).catch((e) => showError(e.message));
  if (screen === "budget") showBudget(py, summary, collectDecisions()).catch((e) => showError(e.message));
  // The draft is kept: the form is only rebuilt when a quarter has run (or "Reset to current").
  if (screen === "decisions") loadDecisions(py).catch((e) => showError(e.message, "Could not load the Decisions screen"));
}

function busy(msg) {
  $("loading").hidden = !msg;
  $("loading-msg").textContent = msg ?? "";
  for (const b of document.querySelectorAll("button")) b.disabled = !!msg || b.dataset.locked === "1";
}

function updateTabs() {
  for (const t of document.querySelectorAll(".nav[data-screen]")) {
    const need = t.dataset.screen !== "start" && t.dataset.screen !== "model"; // the Model page needs no game
    t.dataset.locked = need && !summary ? "1" : "0";
    t.disabled = need && !summary;
  }
  $("exportsave").dataset.locked = summary ? "0" : "1";
  $("exportsave").disabled = !summary;
}

/** How many finished things the player has not opened yet, on the Reports tab. */
async function refreshBadge() {
  const b = document.querySelector('.nav[data-screen="reports"] em');
  if (!b || !summary) return;
  const n = unseen(await py.game("completions"), summary.seed);
  b.textContent = n || "";
}

function autosavedText() {
  if (!savedAt) return "";
  const m = Math.floor((Date.now() - savedAt) / 60000);
  return `<span class="dot"></span>Autosaved ${m < 1 ? "just now" : m + "m ago"}`;
}

let stripFor = null;
/** The persistent company snapshot under the title: always visible, so context never needs a tab switch. */
async function refreshStrip() {
  const el = $("strip");
  if (!summary || !summary.played_steps) { el.hidden = true; return; }
  if (stripFor === summary.step) return;
  stripFor = summary.step;
  try {
    const rows = await py.game("log"), v = await py.game("setup_view"), a = rows.at(-1), s = v.staff;
    const sv = solvency({ ...summary, status: v.status });
    const item = (k, val, x, cls = "") => `<div class="si"${x ? ` data-explain="${x}"` : ""}><span>${k}</span><b class="${cls}">${val}</b></div>`;
    el.innerHTML = item("Market cap", Rm(a.market_cap), "market_cap") + item(a.table === "startup" ? "Rank (start-ups)" : "Rank", a.rank == null ? "–" : `#${a.rank}/${a.n_ranked}`, "value_created") + item("Market share", pct(a.market_share), "market_share") +
      item("SCR cover", F2(a.cover_ratio), "scr_cover", { good: "up", amber: "amber", bad: "dn" }[sv.tone]) + item("Free assets", Rm(a.free_assets), "free_assets") +
      item("Staff", `${s.underwriter} UW · ${s.operations} ops · ${(s.actuary_valuation ?? 0) + (s.actuary_pricing ?? 0) + (s.actuary_product ?? 0)} act`) +
      item("A/E", a.ae_count == null ? "–" : F2(a.ae_count), "ae");
    el.hidden = false;
  } catch { el.hidden = true; }
}

async function refreshGuide() {
  const el = $("guide");
  if (!summary) { el.innerHTML = ""; return; }
  try {
    const rows = summary.played_steps ? await py.game("log") : [];
    const report = summary.played_steps ? await py.game("last_report") : null;
    el.innerHTML = (current === "play" ? debrief(summary, rows, report) : "") || guideCard(current, summary, rows, report);
  } catch { el.innerHTML = ""; }
}

async function refreshPlay() {
  if (!summary) return;
  const rows = await py.game("log");
  $("play-body").innerHTML = renderPlay(summary, rows, await py.game("quarter_report", 0));
  if (rows.length) $("pl-report").insertAdjacentHTML("beforebegin", boardCard(await py.game("budget_view")));
  if (rows.length) {
    const report = await py.game("last_report");
    if (yearTourPending) { yearTourPending = false; await refreshGuide(); quarterTour(summary, rows, report, true); }
    // after the quarter tour if one is open: first what finished, then a short tour of anything that now works
    const unlocks = () => pendingUnlocks(py, summary).then((list) => offerUnlocks(list, summary, jumpTo)).catch(() => {});
    const entry = finishedPending ? (await py.game("completions")).at(-1) : null;
    finishedPending = false;
    if (entry?.n === rows.length) afterTour(() => finishedNotice(entry, { see: () => { openReports("done"); show("reports"); }, later: unlocks }));
    else unlocks();
  }
}

function render() {
  updateTabs();
  if (!summary) return;
  const s = summary;
  setCalendar(s.step - s.played_steps, s.steps_per_year);
  refreshStrip();
  refreshBadge();
  $("clock").hidden = false;
  $("clock").textContent = s.game_over ? "Game over" : `Year ${s.year} · Q${s.quarter}`;
  $("autosaved").innerHTML = autosavedText();
}

async function autosave() {
  try { localStorage.setItem(AUTOSAVE, await py.call("game", { fn: "save", args: [] })); savedAt = Date.now(); $("autosaved").innerHTML = autosavedText(); } catch {}
}

function startCfg() {
  return {
    n_lives: +$("n_lives").value, horizon_years: +$("horizon").value, dt: +$("dt").value, seed: +$("seed").value,
    market_activity: +$("activity").value, n_incumbents: +$("n_inc").value, n_startups: +$("n_start").value,
  };
}

// While the player reads the Start screen the worker is idle, so build the world for the current settings in advance.
// Starting with the same settings then takes the finished world (same seed, same result). Waits 3 s after the last change,
// so a click right after an edit never queues behind a build of the old settings; skipped mid-game or with a save to resume.
let prebuildTimer = null;
function schedulePrebuild() {
  clearTimeout(prebuildTimer);
  if (summary || localStorage.getItem(AUTOSAVE)) return;
  prebuildTimer = setTimeout(() => { if (current === "start" && !summary) py.game("prebuild", JSON.stringify(startCfg())).catch(() => {}); }, 3000);
}

async function newGame() {
  clearTimeout(prebuildTimer);
  const cfg = startCfg();
  busy("Building the world and running the incumbents' warm-up years. A few seconds at 500,000 lives, longer on a slow computer…");
  try {
    summary = await py.game("new_game", JSON.stringify(cfg));
    resetDraft(); resetBudget(); bar.reset(); staleProfit(); stripFor = null; forgetTour("profit");
    await autosave();
    busy(null); render(); show("market"); return;
  } catch (e) { busy(null); render(); showError(e.message, "Could not start the game"); return; }
}

async function loadSave(text) {
  busy("Replaying the saved game…");
  try { summary = await py.game("load_save", text); resetBudget(); resetDraft(); bar.reset(); staleProfit(); stripFor = null; await autosave(); busy(null); render(); show("play"); return; }
  catch (e) { busy(null); render(); showError(e.message, "Could not load that save"); return; }
}

async function runQuarter() {
  let dec;
  try { dec = collectDecisions(); } catch (e) { showError(e.message, "Check your decisions"); return; }
  const budget = budgetDraft(summary);
  if (budget) dec.budget = budget;
  busy("Running the quarter…");
  bar.beforeRun(dec); // the quarter goes ahead of any waiting forecast
  try {
    const before = summary;
    const out = await py.game("step", JSON.stringify(dec));
    summary = out.summary; resetDraft(); resetBudget(); staleProfit(); stripFor = null; finishedPending = true; openReports("quarter");
    await autosave();
    busy(null); render(); bar.afterRun(out.report);
    toast(`<b>Year ${before.year}, Q${before.quarter} done.</b><br>Premiums ${Rm(out.report.premiums)}, cover ${F2(out.report.cover_ratio)}, free assets ${Rm(out.report.free_assets_end)}.`);
    if (summary.fired && out.report.year_end?.board?.replaced) toast("<b>The board has replaced you.</b> Its confidence was under 20 two year ends running.");
    yearTourPending = !(summary.status === "ruined" || summary.game_over); // the quarter tour starts when the Play page has drawn
    show(summary.status === "ruined" || summary.game_over ? "history" : "play"); return;
  } catch (e) { bar.runFailed(); busy(null); render(); showError(e.message, "The engine refused those decisions"); }
}

/** Take the player to where a new feature lives (no confirm: they asked to be shown), with its section and panel open. */
async function jumpTo(w) {
  show(w.screen);
  if (w.screen === "decisions") { await loadDecisions(py); openFeature(w.section, w.group, w.aid); }
}

/** From a report to the decision a finding supports, filling it in if the player pressed "Use it". */
async function decide(key, use) {
  const d = decisionFor(key);
  if (d.screen === "market") { show("market"); return; }
  await loadDecisions(py);
  show("decisions");
  const el = d.el ? $(d.el) : null, section = d.section ?? el?.closest(".panel")?.dataset.sec ?? "projects";
  openFeature(section, null, d.aid);
  for (let p = el; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
  if (use) { // press the same button inside the form, so the form's own handler fills it in and pins the finding
    const b = Object.assign(document.createElement("button"), { type: "button", hidden: true });
    Object.assign(b.dataset, { useFinding: use.prefill, decision: use.decision, key });
    $("decisions-form").append(b); b.click(); b.remove();
  }
  const target = el?.closest("label, details, .grp, .card") ?? el ?? document.querySelector(`.panel[data-sec="${section}"]`);
  target?.scrollIntoView({ block: "center" });
  target?.classList.add("flash"); setTimeout(() => target?.classList.remove("flash"), 2500);
}

async function refreshMarket() {
  await showMarket(py);
}

function updateSizeNote() {
  const n = +$("n_lives").value;
  $("size-note").textContent = n > 500_000
    ? "Above 500,000 lives the browser needs more memory and each quarter takes longer."
    : "500,000 lives is the design size: a new game takes about 10 seconds (it starts building while you read this page, so often less) and each quarter about 1 second on a typical laptop.";
}

/** "Live since 18:57 (5 min ago) · 4c3e255": when the deployed version was built, in the viewer's own time zone. */
async function showBuild() {
  try {
    const b = await (await fetch("../build.json", { cache: "no-store" })).json(), t = new Date(b.built);
    const show = () => {
      const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
      const ago = mins < 1 ? "just now" : mins < 60 ? `${mins} min ago` : mins < 2880 ? `${Math.round(mins / 60)} h ago` : `${Math.round(mins / 1440)} days ago`;
      const when = t.toLocaleString("en-ZA", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
      $("build").textContent = `Live since ${when} (${ago}) · ${b.commit === "local" ? "local build" : b.commit}`;
    };
    show(); setInterval(show, 60000);
  } catch { $("build").textContent = ""; }
}

async function main() {
  showBuild();
  document.querySelectorAll(".nav[data-screen]").forEach((t) => {
    const [, , label] = SCREENS[t.dataset.screen];
    t.innerHTML = ICON[t.dataset.screen] + `<span>${label}</span>` + (t.dataset.screen === "reports" ? `<em class="nav-badge"></em>` : "");
    t.addEventListener("click", () => show(t.dataset.screen));
  });
  $("logo-ico").innerHTML = HEART; $("exportsave").innerHTML = ICON.save + "<span>Download save</span>"; $("help").innerHTML = ICON.help + "<span>Guide</span>";
  initTips();
  setInterval(() => { if (savedAt) $("autosaved").innerHTML = autosavedText(); }, 20000);
  $("decisions").addEventListener("click", (e) => { if (e.target.closest("[data-act=run]")) runQuarter(); });
  // Metric explainers link here: document.dispatchEvent(new CustomEvent("model", { detail: { section: "tax", tag: "A-TAX-CAP" } }))
  document.addEventListener("model", (e) => confirmGo("Model · the assumptions and formulas behind this number", async () => { closeMaths(); show("model"); await showModel(py, e.detail ?? {}); }));
  document.addEventListener("goto", (e) => {
    if (e.detail.tour) { show(e.detail.screen, { tour: true }); return; } // the tour's own button: no second question
    confirmGo(where(e.detail.screen, e.detail.section) + (e.detail.segment ? ` · pricing for ages ${e.detail.segment.age_band}` : ""), async () => { show(e.detail.screen); if (e.detail.screen !== "decisions") return; await loadDecisions(py); if (e.detail.section === "projects") openFeature("projects", e.detail.tab); else if (e.detail.section) openSection(e.detail.section); if (e.detail.segment) showSegment(e.detail.segment); });
  });
  // sidebar: full or icon-only, remembered
  const side = (on) => { document.body.classList.toggle("collapsed", on); $("collapse").innerHTML = ICON.collapse + `<span>${on ? "Expand" : "Collapse"}</span>`; try { localStorage.setItem("deathstrain.side", on ? "1" : "0"); } catch {} };
  $("collapse").onclick = () => side(!document.body.classList.contains("collapsed"));
  side(localStorage.getItem("deathstrain.side") === "1");
  document.querySelectorAll(".nav[data-screen]").forEach((t) => (t.title = SCREENS[t.dataset.screen][2]));
  const lookAt = (l) => document.dispatchEvent(new CustomEvent("goto", { detail: l }));
  wireReports($("reports-body"), {
    onLook: lookAt,
    onDecide: (key, use) => confirmGo(where(decisionFor(key).screen ?? "decisions"), () => decide(key, use).catch((e) => showError(e.message))),
  });
  $("play-body").addEventListener("click", async (e) => { if (e.target.closest("[data-open-report]")) { openReports("quarter"); show("reports"); return; } if (e.target.closest("[data-year-tour]")) { const rows = await py.game("log"); quarterTour(summary, rows, await py.game("last_report"), false); return; } const b = e.target.closest("[data-goto-screen]"); if (b) confirmGo(where(b.dataset.gotoScreen), () => show(b.dataset.gotoScreen)); });
  $("history-body").addEventListener("click", async (e) => { if (e.target.closest("[data-hist-hide]")) { $("hist-offer")?.remove(); return; } if (e.target.closest("[data-hist-tour]")) historyTour(await py.game("log"), false); });
  $("guide").addEventListener("click", (e) => {
    const g = e.target.closest("[data-guide]"); if (!g) return;
    if (g.dataset.guide === "skip" || g.dataset.guide === "done") { setGuide(true); refreshGuide(); if (current === "play") refreshPlay(); }
    if (g.dataset.guide === "goto") confirmGo(where("decisions"), () => show("decisions"));
    if (g.dataset.guide === "tour") replayMarketTour();
    if (g.dataset.guide === "dtour") replayDecisionsTour();
    if (g.dataset.guide === "dwhat") py.game("log").then((rows) => decisionsChangeTour(rows));
  });
  $("help").onclick = () => { setGuide(false); resetTours(); if (summary) show(summary.played_steps === 0 ? "market" : "play"); toast("Guide switched back on. It covers your first year."); };
  // every [data-explain] element opens its explainer in the drawer; [data-goto-screen] links jump to a screen
  setExplainLoader(async () => {
    if (!summary) return {};
    const rows = summary.played_steps ? await py.game("log") : [], r = summary.played_steps ? await py.game("last_report") : null;
    return { s: summary, rows, a: rows.at(-1), r, sh: r?.shares, v: await py.game("setup_view") };
  });
  document.addEventListener("click", (e) => {
    const x = e.target.closest("[data-explain]"); if (x) { openExplain(x.dataset.explain); return; }
    const g = e.target.closest("#drawer [data-goto-screen]"); if (g) { e.preventDefault(); const to = g.dataset.gotoScreen; confirmGo(where(to), () => { closeMaths(); show(to); }); }
  });
  $("go").onclick = () => replaceGame("Start a new game", newGame);
  $("drawer-close").onclick = closeMaths;
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !document.getElementById("tour")) closeMaths(); });
  $("pt-run").onclick = () => runProfit(py);
  $("pt-tour").onclick = () => profitTour(false);
  $("n_lives").oninput = updateSizeNote; updateSizeNote();
  $("import").onclick = () => $("file").click();
  $("file").onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const text = await f.text(); e.target.value = "";
    replaceGame("Load that save", () => loadSave(text));
  };
  $("resume").onclick = () => (summary ? show("play") : loadSave(localStorage.getItem(AUTOSAVE)));
  $("restore").onclick = () => { const text = localStorage.getItem(BACKUP); replaceGame("Restore the previous game", () => loadSave(text)); };
  $("exportsave").onclick = async () => {
    const text = await py.call("game", { fn: "save", args: [] });
    const a = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(new Blob([text], { type: "application/json" })),
      download: `deathstrain-${summary.seed}-y${summary.year}q${summary.quarter}.json`,
    });
    a.click(); URL.revokeObjectURL(a.href);
  };
  try { OLD_KEYS.forEach((k) => localStorage.removeItem(k)); } catch {}

  py = new PyWorker({ onProgress: (m) => busy(m.message) });
  bar = createMoneyBar({ host: $("top"), game: (...a) => py.game(...a), draft: collectDecisions, summary: () => summary, extras: extraForecasts });
  await py.init();
  const o = await py.game("options");
  const KIND = {
    naive: ["Fixed", "<b>Fixed prices.</b> Sets its price as cost plus its margin and never changes it, however its claims turn out."],
    credibility: ["Adaptive", "<b>Adaptive prices.</b> Each year end it compares its actual claims with what it expected. Once it has enough experience to trust, it moves its prices towards what the claims say."],
  };
  const ENTRY = { incumbent: "Incumbent", startup: "Start-up" };
  $("rivals").tBodies[0].innerHTML = o.rivals.map((r) => {
    const [k, t] = r.kind ? KIND[r.kind] ?? [r.kind, ""] : ["Differs", "<b>Every game is different.</b> A start-up's prices, marketing, commission and plans are drawn from the seed. Watch the Market page and the rival news to learn them."];
    return `<tr><td>${r.name}</td><td>${ENTRY[r.entry] ?? r.entry}</td><td tabindex="0" data-tip="${t.replaceAll('"', "&quot;")}">${k}</td><td>${r.margin == null ? "Differs" : pct(r.margin)}</td></tr>`;
  }).join("");
  for (const id of ["n_lives", "horizon", "dt", "seed", "activity", "n_inc", "n_start"]) $(id).addEventListener("input", schedulePrebuild);
  schedulePrebuild();
  busy(null); updateTabs(); show("start");
}
main().catch((e) => { $("loading").hidden = false; $("loading").classList.add("err"); $("loading-msg").textContent = "Failed to start: " + e.message; });
