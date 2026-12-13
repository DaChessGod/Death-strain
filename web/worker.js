// Claude-written. Pyodide Web Worker (spec.md §14).
// Loads Pyodide + numpy off the main thread so the UI never freezes, then
// answers messages. The engine (engine/deathstrain, Devon's) is loaded from
// engine.zip when the site build includes it; until then it is reported as
// missing and only the placeholder benchmark runs.
//
// Messages in:   {id, type: "init"}
//                {id, type: "run", code}            run Python, return repr of the result
//                {id, type: "bench", n, years, seed} placeholder benchmark (web/py/bench_step.py)
// Messages out:  {type: "progress", stage, message}
//                {id, type: "result", ok: true, value} | {id, type: "result", ok: false, error}

import { PYODIDE_VERSION, PYODIDE_INDEX_URL } from "./lib/config.js";

let pyodide = null;
let initPromise = null;

const now = () => performance.now() / 1000;
const progress = (stage, message) => postMessage({ type: "progress", stage, message });

function heapBytes() {
  // WebAssembly memory only ever grows, so after a run this is the high-water mark.
  try {
    return pyodide._module.HEAP8.buffer.byteLength;
  } catch {
    return null;
  }
}

async function fetchText(rel) {
  const res = await fetch(new URL(rel, import.meta.url), { cache: "no-cache" });
  if (!res.ok) throw new Error(`fetch ${rel}: HTTP ${res.status}`);
  return res.text();
}

async function fs_write(name, rel) {
  pyodide.FS.writeFile(`/home/pyodide/web_py/${name}`, await fetchText(rel));
}

async function init() {
  const t = {};
  let t0 = now();
  progress("pyodide", `Loading Pyodide ${PYODIDE_VERSION}…`);
  const { loadPyodide } = await import(`${PYODIDE_INDEX_URL}pyodide.mjs`);
  pyodide = await loadPyodide({ indexURL: PYODIDE_INDEX_URL });
  t.pyodide_s = now() - t0;

  t0 = now();
  progress("numpy", "Loading numpy…");
  await pyodide.loadPackage("numpy", { messageCallback: () => {} });
  t.numpy_s = now() - t0;

  // Placeholder benchmark module lives in web/py/, written into Pyodide's file system.
  pyodide.FS.mkdirTree("/home/pyodide/web_py");
  pyodide.FS.writeFile("/home/pyodide/web_py/bench_step.py", await fetchText("./py/bench_step.py"));
  await fs_write("game_api.py", "./py/game_api.py");
  pyodide.runPython("import sys; sys.path.insert(0, '/home/pyodide/web_py')");

  // Engine package, if the site build bundled it (scripts/build_site.py).
  t0 = now();
  let engine = { found: false };
  let build = { engine: false, commit: "dev" };
  try {
    const b = await fetch(new URL("./build.json", import.meta.url), { cache: "no-cache" });
    if (b.ok) build = await b.json();
  } catch {}
  try {
    const res = build.engine ? await fetch(new URL("./engine.zip", import.meta.url), { cache: "no-cache" }) : null;
    if (res?.ok) {
      progress("engine", "Loading the Death Strain engine…");
      pyodide.unpackArchive(await res.arrayBuffer(), "zip", { extractDir: "/home/pyodide/engine" });
      pyodide.runPython("import sys; sys.path.insert(0, '/home/pyodide/engine')");
      const ver = pyodide.runPython(
        "import importlib; m = importlib.import_module('deathstrain'); getattr(m, '__version__', 'unknown')"
      );
      engine = { found: true, version: String(ver) };
    }
  } catch (err) {
    engine = { found: false, error: String(err) };
  }
  t.engine_s = now() - t0;

  const versions = pyodide.runPython(
    "import sys, numpy; f'{sys.version.split()[0]}|{numpy.__version__}'"
  ).split("|");
  progress("ready", "Ready");
  return {
    pyodide: pyodide.version,
    python: versions[0],
    numpy: versions[1],
    engine,
    build,
    load_timings_s: t,
    heap_bytes: heapBytes(),
  };
}

let gameQueue = Promise.resolve();

async function runGame(msg) {
  await (initPromise ??= init());
  pyodide.globals.set("_game_args", pyodide.toPy([msg.fn, msg.args ?? []]));
  return await pyodide.runPythonAsync(`
import game_api
_fn, _args = _game_args
getattr(game_api, _fn)(*_args)
`);
}

async function handle(msg) {
  switch (msg.type) {
    case "init":
      initPromise ??= init();
      return initPromise;
    case "run": {
      await (initPromise ??= init());
      const out = await pyodide.runPythonAsync(msg.code);
      const value = out?.toJs ? out.toJs({ dict_converter: Object.fromEntries }) : out;
      out?.destroy?.();
      return value;
    }
    case "game": {
      // {fn, args}: call web/py/game_api.py; every function takes and returns JSON text.
      // Calls share one Python global for their arguments, so they run one at a time.
      const turn = gameQueue; let release; gameQueue = new Promise((r) => (release = r));
      await turn;
      try { return await runGame(msg); } finally { release(); }
    }
    case "bench": {
      await (initPromise ??= init());
      const heapBefore = heapBytes();
      pyodide.globals.set("_bench_args", pyodide.toPy([msg.n, msg.seed ?? 20261211, msg.years ?? 5]));
      const t0 = now();
      const proxy = await pyodide.runPythonAsync(`
import json, bench_step
_n, _seed, _years = _bench_args
json.dumps(bench_step.run_benchmark(int(_n), seed=int(_seed), years=int(_years)))
`);
      const result = JSON.parse(proxy);
      result.wall_s = now() - t0;
      result.heap_bytes_before = heapBefore;
      result.heap_bytes_after = heapBytes();
      return result;
    }
    default:
      throw new Error(`unknown message type: ${msg.type}`);
  }
}

self.onmessage = async (e) => {
  const msg = e.data;
  try {
    postMessage({ id: msg.id, type: "result", ok: true, value: await handle(msg) });
  } catch (err) {
    postMessage({ id: msg.id, type: "result", ok: false, error: String(err?.message ?? err) });
  }
};
