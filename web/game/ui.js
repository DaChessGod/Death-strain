// Claude-written. Shared UI helpers: number formats, icons, toasts, inline errors.
export const $ = (id) => document.getElementById(id);
export const R = (x) => (x == null || !isFinite(x) ? "–" : (x < 0 ? "−R" : "R") + Math.abs(Math.round(x)).toLocaleString("en-ZA").replace(/\s/g, " "));
// Compact money for tiles: R482.3m, R42.1k
export const Rm = (x) => {
  if (x == null || !isFinite(x)) return "–";
  const a = Math.abs(x), s = x < 0 ? "−" : "";
  return a >= 1e9 ? `${s}R${(a / 1e9).toFixed(2)}bn` : a >= 1e6 ? `${s}R${(a / 1e6).toFixed(1)}m` : a >= 1e4 ? `${s}R${(a / 1e3).toFixed(0)}k` : `${s}R${Math.round(a).toLocaleString("en-ZA").replace(/\s/g, " ")}`;
};
export const N = (x) => (x == null || !isFinite(x) ? "–" : Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " "));
export const F2 = (x) => (x == null || !isFinite(x) ? "–" : x.toFixed(2));
export const P = (x, d = 1) => (x == null || !isFinite(x) ? "–" : (x * 100).toFixed(d) + "%");

/** Change since last quarter as a small coloured line. kind: "pct" relative change, "pp" percentage points, "abs" a plain number. */
export function delta(now, before, kind = "pct", goodWhenUp = true) {
  if (now == null || before == null || !isFinite(now) || !isFinite(before)) return `<span class="flat">first quarter</span>`;
  let txt, v = now - before;
  if (kind === "pct") { if (before === 0) return `<span class="flat">–</span>`; v = (now - before) / Math.abs(before); txt = Math.abs(v * 100).toFixed(1) + "%"; }
  else if (kind === "pp") txt = Math.abs(v * 100).toFixed(1) + " pts";
  else txt = Math.abs(v).toFixed(2);
  if (Math.abs(v) < 1e-9) return `<span class="flat">no change</span>`;
  const up = v > 0, good = up === goodWhenUp;
  return `<span class="${good ? "up" : "dn"}">${up ? "▲" : "▼"} ${txt}</span> <span class="flat vs">vs last quarter</span>`;
}

const I = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
export const ICON = {
  start: I('<path d="M5 3l14 9-14 9z"/>'),
  play: I('<path d="M3 11l9-8 9 8v10h-6v-6H9v6H3z"/>'),
  reports: I('<path d="M6 3h9l4 4v14H6z"/><path d="M9 17v-4M12.5 17v-7M16 17v-2"/>'),
  decisions: I('<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2" fill="currentColor"/><circle cx="15" cy="12" r="2" fill="currentColor"/><circle cx="8" cy="18" r="2" fill="currentColor"/>'),
  budget: I('<path d="M4 7h16v13H4z"/><path d="M4 7l2-3h12l2 3M9 12h6M9 16h4"/>'),
  profit: I('<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>'),
  market: I('<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'),
  history: I('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  model: I('<path d="M5 3h10l4 4v14H5z"/><path d="M14 3v5h5M8 12h8M8 16h8"/>'),
  save: I('<path d="M5 3h12l3 3v15H5z"/><path d="M8 3v6h8V3M8 21v-7h8v7"/>'),
  model: I('<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>'),
  collapse: I('<path d="M15 6l-6 6 6 6"/><path d="M4 4v16"/>'),
  help: I('<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17h.01"/>'),
};
export const HEART = `<svg viewBox="0 0 34 24" fill="none" stroke="#e0414f" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 13h7l3-9 5 17 4-11 2 3h11"/></svg>`;

export function toast(msg, ms = 4500) {
  const t = Object.assign(document.createElement("div"), { className: "toast" });
  t.innerHTML = msg;
  $("toasts").append(t);
  setTimeout(() => t.remove(), ms);
}

/** Inline error panel at the top of the main area; pass null to clear. */
export function showError(msg, title = "Something went wrong") {
  const b = $("banner");
  b.innerHTML = msg ? `<div class="error" role="alert"><b>${title}</b><br>${String(msg).replace(/</g, "&lt;")}</div>` : "";
}

/** 1st, 2nd, 3rd, 4th ... */
export const ordinal = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th");
/** "3rd of 9" for one of the two ranking tables ("startup" or "full") in a log row. */
export const place = (row, table = row.table) => (row[`rank_${table}`] == null ? "not ranked" : `${ordinal(row[`rank_${table}`])} of ${row[`n_${table}`]}`);
export const TABLE_NAME = { startup: "among start-ups", full: "in the whole market" };
