// Claude-written. Main-thread wrapper around worker.js: promise-based calls plus progress events.
export class PyWorker {
  constructor({ onProgress } = {}) {
    this.worker = new Worker(new URL("../worker.js", import.meta.url), { type: "module" });
    this.pending = new Map();
    this.nextId = 1;
    this.worker.onmessage = (e) => {
      const m = e.data;
      if (m.type === "progress") return onProgress?.(m);
      const p = this.pending.get(m.id);
      if (!p) return;
      this.pending.delete(m.id);
      m.ok ? p.resolve(m.value) : p.reject(new Error(m.error));
    };
    this.worker.onerror = (e) => {
      const err = new Error(e.message || "worker failed to start");
      for (const p of this.pending.values()) p.reject(err);
      this.pending.clear();
    };
  }
  call(type, payload = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, type, ...payload });
    });
  }
  init() { return this.call("init"); }
  run(code) { return this.call("run", { code }); }
  // Game API (web/py/game_api.py). Every function returns JSON text; this parses it.
  async game(fn, ...args) {
    const text = await this.call("game", { fn, args });
    return text ? JSON.parse(text) : null;
  }
  bench(n, opts = {}) { return this.call("bench", { n, ...opts }); }
  terminate() { this.worker.terminate(); }
}
