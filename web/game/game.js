// Claude-written. Game shell: talks to web/py/game_api.py through PyWorker.game().
import { PyWorker } from "../lib/py-worker.js";
import { showHistory } from "./postmortem.js";
import { runProfit } from "./profit.js";
import { showMarket } from "./market.js";
import { closeMaths, showReport } from "./report.js";
import { collectDecisions, loadDecisions, resetDraft } from "./decisions.js";
import { $, F2, HEART, ICON, P as pct, R as rand, Rm, delta, showError, toast } from "./ui.js";

const AUTOSAVE = "deathstrain.autosave.v1";
const SCREENS = {
  start: ["New game", "Set up the world and your rivals", "Start"],
  play: ["Your insurer at a glance", "How the company stands after the last quarter", "Play"],
  decisions: ["Decisions", "Set your strategy for the coming quarter", "Decisions"],
  profit: ["Profit test", "See how a policy performs, and what it is worth", "Profit test"],
  market: ["Market", "Find your niche and grow your share", "Market"],
  history: ["History", "How the company got here", "History"],
};

let py, summary = null, savedAt = null, current = "start";

function show(screen) {
  current = screen;
  showError(null);
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== screen;
  for (const t of document.querySelectorAll(".nav[data-screen]")) t.setAttribute("aria-current", String(t.dataset.screen === screen));
  $("title").textContent = SCREENS[screen][0];
  $("subtitle").textContent = SCREENS[screen][1];
  if (screen === "play") refreshPlay();
  if (screen === "market") refreshMarket().catch((e) => showError(e.message));
  if (screen === "history") showHistory(py, summary).catch((e) => showError(e.message));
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
    const need = t.dataset.screen !== "start";
    t.dataset.locked = need && !summary ? "1" : "0";
    t.disabled = need && !summary;
  }
  $("exportsave").dataset.locked = summary ? "0" : "1";
  $("exportsave").disabled = !summary;
}

function autosavedText() {
  if (!savedAt) return "";
  const m = Math.floor((Date.now() - savedAt) / 60000);
  return `<span class="dot"></span>Autosaved ${m < 1 ? "just now" : m + "m ago"}`;
}

async function refreshPlay() {
  if (!summary) return;
  const rows = await py.game("log");
  const a = rows.at(-1), b = rows.at(-2);
  $("play-body").innerHTML = `<div class="row cols4 kpis">
    <div class="card kpi"><span class="k">Assets</span><b>${Rm(a?.assets ?? summary.cash)}</b><span class="d">${b ? delta(a.assets, b.assets) : ""}</span></div>
    <div class="card kpi"><span class="k">Free assets</span><b>${Rm(summary.free_assets)}</b><span class="d">${b ? delta(a.free_assets, b.free_assets) : ""}</span></div>
    <div class="card kpi"><span class="k">Cover ratio</span><b>${F2(summary.cover_ratio)}</b><span class="d">${b ? delta(a.cover_ratio, b.cover_ratio, "abs") : ""}</span></div>
    <div class="card kpi"><span class="k">Market share</span><b>${pct(summary.market_share)}</b><span class="d">${b ? delta(a.market_share, b.market_share, "pp") : ""}</span></div></div>
    <div class="card"><div class="hd"><h3>Last quarter</h3><span class="note">Quarters are run from the Decisions screen</span></div>
    <div id="report"><p class="note">Run a quarter to see the report.</p></div></div>`;
  if (lastReport) showReport(lastReport);
}
let lastReport = null;

function render() {
  updateTabs();
  if (!summary) return;
  const s = summary;
  $("clock").hidden = false;
  $("clock").textContent = s.game_over ? "Game over" : `Year ${s.year} · Q${s.quarter}`;
  $("autosaved").innerHTML = autosavedText();
}

async function autosave() {
  try { localStorage.setItem(AUTOSAVE, await py.call("game", { fn: "save", args: [] })); savedAt = Date.now(); $("autosaved").innerHTML = autosavedText(); } catch {}
}

async function newGame() {
  const cfg = {
    n_lives: +$("n_lives").value, horizon_years: +$("horizon").value, dt: +$("dt").value, seed: +$("seed").value,
    market_activity: +$("activity").value, n_incumbents: +$("n_inc").value, n_startups: +$("n_start").value,
  };
  busy("Building the world and running the incumbents' warm-up years. About 20 seconds at 500,000 lives…");
  try {
    summary = await py.game("new_game", JSON.stringify(cfg));
    lastReport = null; resetDraft();
    await autosave();
    busy(null); render(); show("market"); return;
  } catch (e) { busy(null); render(); showError(e.message, "Could not start the game"); return; }
}

async function loadSave(text) {
  busy("Replaying the saved game…");
  try { summary = await py.game("load_save", text); lastReport = null; resetDraft(); busy(null); render(); show("play"); return; }
  catch (e) { busy(null); render(); showError(e.message, "Could not load that save"); return; }
}

async function runQuarter() {
  let dec;
  try { dec = collectDecisions(); } catch (e) { showError(e.message, "Check your decisions"); return; }
  busy("Running the quarter…");
  try {
    const before = summary;
    const out = await py.game("step", JSON.stringify(dec));
    summary = out.summary; lastReport = out.report; resetDraft();
    await autosave();
    busy(null); render();
    toast(`<b>Year ${before.year}, Q${before.quarter} done.</b><br>Premiums ${Rm(out.report.premiums)}, cover ${F2(out.report.cover_ratio)}, free assets ${Rm(out.report.free_assets_end)}.`);
    show(summary.status === "ruined" || summary.game_over ? "history" : "play"); return;
  } catch (e) { busy(null); render(); showError(e.message, "The engine refused those decisions"); }
}

async function refreshMarket() {
  await showMarket(py);
}

function updateSizeNote() {
  const n = +$("n_lives").value;
  $("size-note").textContent = n > 500_000
    ? "Above 500,000 lives the browser needs more memory and each quarter takes longer."
    : "500,000 lives is the design size: a new game takes about 20 seconds and each quarter about 2 seconds on a typical laptop.";
}

async function main() {
  document.querySelectorAll(".nav[data-screen]").forEach((t) => {
    const [, , label] = SCREENS[t.dataset.screen];
    t.innerHTML = ICON[t.dataset.screen] + `<span>${label}</span>`;
    t.addEventListener("click", () => show(t.dataset.screen));
  });
  $("logo-ico").innerHTML = HEART; $("exportsave").innerHTML = ICON.save + "<span>Download save</span>";
  setInterval(() => { if (savedAt) $("autosaved").innerHTML = autosavedText(); }, 20000);
  $("decisions").addEventListener("click", (e) => { if (e.target.closest("[data-act=run]")) runQuarter(); });
  $("go").onclick = newGame;
  $("drawer-close").onclick = closeMaths;
  $("pt-run").onclick = () => runProfit(py);
  $("n_lives").oninput = updateSizeNote; updateSizeNote();
  $("import").onclick = () => $("file").click();
  $("file").onchange = async (e) => { const f = e.target.files[0]; if (f) await loadSave(await f.text()); };
  $("exportsave").onclick = async () => {
    const text = await py.call("game", { fn: "save", args: [] });
    const a = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(new Blob([text], { type: "application/json" })),
      download: `deathstrain-${summary.seed}-y${summary.year}q${summary.quarter}.json`,
    });
    a.click(); URL.revokeObjectURL(a.href);
  };
  const saved = localStorage.getItem(AUTOSAVE);
  if (saved) { $("resume").hidden = false; $("resume").onclick = () => loadSave(saved); }

  py = new PyWorker({ onProgress: (m) => busy(m.message) });
  await py.init();
  const o = await py.game("options");
  $("rivals").tBodies[0].innerHTML = o.rivals.map((r) =>
    `<tr><td>${r.name}</td><td>${r.entry}</td><td>${r.kind}</td><td>${pct(r.margin)}</td></tr>`).join("");
  busy(null); updateTabs(); show("start");
}
main().catch((e) => { $("loading").hidden = false; $("loading").classList.add("err"); $("loading-msg").textContent = "Failed to start: " + e.message; });
