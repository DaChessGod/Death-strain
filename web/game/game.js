// Claude-written. Game shell: talks to web/py/game_api.py through PyWorker.game().
import { PyWorker } from "../lib/py-worker.js";
import { showHistory } from "./postmortem.js";
import { runProfit } from "./profit.js";
import { showMarket } from "./market.js";
import { closeMaths, showReport } from "./report.js";
import { collectDecisions, loadDecisions } from "./decisions.js";

const $ = (id) => document.getElementById(id);
const AUTOSAVE = "deathstrain.autosave.v1";
const rand = (x) => "R" + (x == null ? "–" : Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " "));
const pct = (x) => (x == null ? "–" : (x * 100).toFixed(1) + "%");

let py, summary = null;

function show(screen) {
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== screen;
  for (const t of document.querySelectorAll(".tab")) t.setAttribute("aria-current", String(t.dataset.screen === screen));
  if (screen === "market") refreshMarket();
  if (screen === "history") showHistory(py, summary);
  if (screen === "decisions") loadDecisions(py).catch((e) => ($("decisions-form").textContent = "Failed: " + e.message));
}

function busy(msg) {
  $("loading").hidden = !msg;
  $("loading").textContent = msg ?? "";
  for (const b of document.querySelectorAll("button")) b.disabled = !!msg || b.dataset.locked === "1";
}

function updateTabs() {
  for (const t of document.querySelectorAll(".tab")) {
    const need = t.dataset.screen !== "start";
    t.dataset.locked = need && !summary ? "1" : "0";
    t.disabled = need && !summary;
  }
}

function render() {
  updateTabs();
  if (!summary) return;
  const s = summary;
  $("clock").textContent = `Year ${s.year}, Q${s.quarter} · seed ${s.seed}`;
  $("when").textContent = s.game_over ? "Game over" : `Year ${s.year}, quarter ${s.quarter} (step ${s.played_steps} of ${s.total_steps})`;
  $("kpis").innerHTML = [
    ["Assets", rand(s.cash)], ["Free assets", rand(s.free_assets)],
    ["Cover ratio", s.cover_ratio == null ? "–" : s.cover_ratio.toFixed(2)], ["Market share", pct(s.market_share)],
  ].map(([k, v]) => `<div class="kpi"><b>${v}</b><span>${k}</span></div>`).join("");
  $("step").disabled = s.game_over;
  $("step").dataset.locked = s.game_over ? "1" : "0";
}

async function autosave() {
  try { localStorage.setItem(AUTOSAVE, await py.call("game", { fn: "save", args: [] })); } catch {}
}

async function newGame() {
  const cfg = {
    n_lives: +$("n_lives").value, horizon_years: +$("horizon").value, dt: +$("dt").value, seed: +$("seed").value,
    market_activity: +$("activity").value, n_incumbents: +$("n_inc").value, n_startups: +$("n_start").value,
  };
  busy("Building the world and running the incumbents' warm-up years. About 20 seconds at 500,000 lives…");
  try {
    summary = await py.game("new_game", JSON.stringify(cfg));
    await autosave();
    render(); show("market");
  } catch (e) { alert("Could not start: " + e.message); }
  busy(null); render();
}

async function loadSave(text) {
  busy("Replaying the saved game…");
  try { summary = await py.game("load_save", text); render(); show("play"); }
  catch (e) { alert("Could not load: " + e.message); }
  busy(null); render();
}

async function stepOnce(withDecisions) {
  const dec = withDecisions ? collectDecisions() : {};
  busy("Running the quarter…");
  try {
    const out = await py.game("step", JSON.stringify(dec));
    summary = out.summary;
    showReport(out.report);
    await autosave();
    $("run-err").textContent = "";
    busy(null); render(); show(summary.status === "ruined" || summary.game_over ? "history" : "play"); return;
  } catch (e) { $("run-err").textContent = "Refused: " + e.message; if (withDecisions) alert("Refused: " + e.message); }
  busy(null); render();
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
  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => show(t.dataset.screen)));
  $("go").onclick = newGame;
  $("step").onclick = () => stepOnce(false);
  $("drawer-close").onclick = closeMaths;
  $("pt-run").onclick = () => runProfit(py);
  $("run").onclick = () => stepOnce(true);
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
main().catch((e) => { $("loading").hidden = false; $("loading").classList.add("err"); $("loading").textContent = "Failed: " + e.message; });
