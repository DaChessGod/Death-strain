// Claude-written (13 Dec 2026). The findings card used by every report, study and quote (docs/research-projects.md section 2):
// what we found, what it means for you, and a "Use it" button that pre-fills the decision (never applies it) and pins the finding beside it.
// The engine builds the finding (engine/deathstrain/findings.py); this file draws it, remembers pins and wires the button.
const KEY = "ds-pins";
const load = () => { try { return JSON.parse(sessionStorage.getItem(KEY) || "{}"); } catch { return {}; } };
const save = (o) => { try { sessionStorage.setItem(KEY, JSON.stringify(o)); } catch {} };
const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/** Pin a finding to a decision slot (for example "reinsurance"); it shows beside that decision until it is replaced. */
export const pinFinding = (slot, f) => { const o = load(); o[slot] = f; save(o); };
export const unpinFinding = (slot) => { const o = load(); delete o[slot]; save(o); };
export const pinnedFinding = (slot) => load()[slot] ?? null;
let start = 0, spy = 4;
/** The engine step the player's first quarter starts at (rivals are warmed up before it), so dates read as the game's own years. */
export const setCalendar = (startStep, stepsPerYear) => { start = startStep; spy = stepsPerYear; };
const quarter = (step) => `Y${Math.floor((step - start) / spy) + 1} Q${((step - start) % spy) + 1}`;

/** The card. `now` is the current step: a finding older than its stale_after steps is shown faded. */
export function findingCard(f, { now = f.as_at, pinned = false } = {}) {
  const stale = now - f.as_at >= f.stale_after;
  const head = f.found.cols.map((c) => `<th>${esc(c)}</th>`).join("");
  const rows = f.found.rows.map((r) => `<tr>${r.map((c, i) => (i ? `<td>${esc(c)}</td>` : `<th scope="row">${esc(c)}</th>`)).join("")}</tr>`).join("");
  const notes = f.notes?.length ? `<details class="fc-notes"><summary>More about this</summary>${f.notes.map((n) => `<p class="note">${esc(n)}</p>`).join("")}</details>` : "";
  const use = f.use && !pinned && !stale ? `<button type="button" data-use-finding="${esc(JSON.stringify(f.use.prefill))}" data-decision="${esc(f.use.decision)}" data-key="${esc(f.key)}">${esc(f.use.label)} →</button>` : "";
  return `<div class="finding${stale ? " stale" : ""}${pinned ? " pinned" : ""}" data-finding="${esc(f.key)}">
    <div class="fc-hd"><b>${esc(f.title)}</b><span class="note">as at ${quarter(f.as_at)}${stale ? " · out of date: buy it again for a fresh one" : ""}${pinned ? " · pinned beside this decision" : ""}</span></div>
    <div class="fc-part"><span class="fc-lab">What we found</span><table class="cmp fc-tbl"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>
    <div class="fc-part"><span class="fc-lab">What it means for you</span><p>${esc(f.means)}</p></div>
    ${notes}<div class="fc-use">${use}${pinned ? `<button type="button" class="ghost" data-unpin="${esc(f.use?.decision ?? "")}">Unpin</button>` : ""}</div></div>`;
}

/** Wire the "Use it" and "Unpin" buttons inside `root`. `onUse(prefill, decision, finding)` fills the decision form; the finding is then pinned. */
export function wireFindings(root, getFinding, onUse) {
  root.addEventListener("click", (e) => {
    const u = e.target.closest("[data-use-finding]");
    if (u) { const f = getFinding(u.dataset.key); const slot = u.dataset.decision; if (f) pinFinding(slot, f); onUse(JSON.parse(u.dataset.useFinding), slot, f); return; }
    const x = e.target.closest("[data-unpin]");
    if (x) { unpinFinding(x.dataset.unpin); onUse(null, x.dataset.unpin, null); }
  });
}
