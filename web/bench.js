// Claude-written. Drives bench.html: one fresh worker per population size.
import { PyWorker } from "./lib/py-worker.js";
import { PYODIDE_VERSION } from "./lib/config.js";

const $ = (s) => document.querySelector(s);
const MB = 1024 * 1024;
const fmtS = (s) => (s < 1 ? `${(s * 1000).toFixed(0)} ms` : `${s.toFixed(2)} s`);
const fmtMB = (b) => (b == null ? "n/a" : `${(b / MB).toFixed(0)} MB`);
const fmtN = (n) => n.toLocaleString("en-ZA");

const env = {
  userAgent: navigator.userAgent,
  cores: navigator.hardwareConcurrency ?? null,
  deviceMemoryGB: navigator.deviceMemory ?? null, // Chromium only, rounded
  pyodide: PYODIDE_VERSION,
  date: new Date().toISOString(),
};
let runs = [];

function setStatus(text, err = false) {
  $("#status").textContent = text;
  $("#status").classList.toggle("err", err);
}

function render() {
  $("#results tbody").innerHTML = runs
    .map((r) =>
      r.error
        ? `<tr><td>${fmtN(r.n)}</td><td colspan="8" style="text-align:left">Failed: ${r.error}</td></tr>`
        : `<tr><td>${fmtN(r.n)}</td><td>${fmtS(r.start_s)}</td><td>${fmtS(r.setup_s)}</td>` +
          `<td>${fmtS(r.step_first_s)}</td><td><strong>${fmtS(r.step_median_s)}</strong></td>` +
          `<td>${r.bytes_per_life_resident.toFixed(0)} B</td><td>${r.bytes_per_life_peak.toFixed(0)} B</td>` +
          `<td>${fmtMB(r.peak_bytes_step)}</td><td>${fmtMB(r.heap_bytes_after)}</td></tr>`
    )
    .join("");
  const ok = runs.filter((r) => !r.error);
  if (ok.length) {
    const phases = Object.keys(ok[0].phases_median_s);
    $("#phases thead").innerHTML = `<tr><th>Phase</th>${ok.map((r) => `<th>${fmtN(r.n)}</th>`).join("")}</tr>`;
    $("#phases tbody").innerHTML = phases
      .map((p) => `<tr><td>${p.replaceAll("_", " ")}</td>${ok.map((r) => `<td>${r.phases_median_s[p].toFixed(3)}</td>`).join("")}</tr>`)
      .join("");
  }
  $("#env").textContent = JSON.stringify({ ...env, numpy: ok[0]?.numpy, python: ok[0]?.python }, null, 2);
}

function markdown() {
  const head =
    "| Lives | Worker start | Build pop. | Step first | Step median | B/life resident | B/life peak | Python peak | Wasm heap |\n" +
    "|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n";
  const rows = runs
    .filter((r) => !r.error)
    .map(
      (r) =>
        `| ${fmtN(r.n)} | ${fmtS(r.start_s)} | ${fmtS(r.setup_s)} | ${fmtS(r.step_first_s)} | ${fmtS(r.step_median_s)} | ` +
        `${r.bytes_per_life_resident.toFixed(0)} | ${r.bytes_per_life_peak.toFixed(0)} | ${fmtMB(r.peak_bytes_step)} | ${fmtMB(r.heap_bytes_after)} |`
    )
    .join("\n");
  const ok = runs.find((r) => !r.error);
  return (
    `Death Strain placeholder-step benchmark, ${env.date.slice(0, 10)}\n\n${head}${rows}\n\n` +
    `Pyodide ${env.pyodide}, Python ${ok?.python ?? "?"}, numpy ${ok?.numpy ?? "?"}, ${env.cores ?? "?"} cores, ` +
    `deviceMemory ${env.deviceMemoryGB ?? "n/a"} GB\n${env.userAgent}\n`
  );
}

async function runOne(n, years) {
  const t0 = performance.now();
  const py = new PyWorker({ onProgress: (m) => setStatus(`${fmtN(n)} lives: ${m.message}`) });
  try {
    const info = await py.init();
    const start_s = (performance.now() - t0) / 1000;
    setStatus(`${fmtN(n)} lives: running ${years} dummy years…`);
    const r = await py.bench(n, { years });
    return { ...r, start_s, python: info.python, load: info.load_timings_s };
  } finally {
    py.terminate(); // frees the whole Wasm heap before the next size
  }
}

$("#go").addEventListener("click", async () => {
  const sizes = [...document.querySelectorAll(".size:checked")].map((el) => Number(el.value));
  const years = Math.max(2, Math.min(20, Number($("#years").value) || 5));
  if (!sizes.length) return setStatus("Pick at least one size.", true);
  $("#go").disabled = true;
  $("#copy").disabled = true;
  runs = [];
  render();
  for (const n of sizes) {
    try {
      runs.push(await runOne(n, years));
    } catch (err) {
      runs.push({ n, error: err.message });
    }
    render();
  }
  const failed = runs.filter((r) => r.error).length;
  setStatus(failed ? `Done, ${failed} run(s) failed.` : "Done. Copy the Markdown into roadmap.md or the project chat.", failed > 0);
  $("#go").disabled = false;
  $("#copy").disabled = false;
  window.__benchResults = { env, runs }; // handy for automated reading
});

$("#copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(markdown());
    setStatus("Copied.");
  } catch {
    $("#env").textContent = markdown();
    setStatus("Clipboard blocked: the Markdown is in the Environment box below.");
  }
});

render();
