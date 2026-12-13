// Claude-written. Reusable guided page tour: spotlights one element at a time, dims and freezes the rest of the page,
// and offers Back / Next / Skip. Usage (see market.js):
//   startTour({ id: "market", steps: [{ target: "#m-heat", title: "…", body: "<p>…</p>" }, …] })
// A step with no target is shown centred. The last step may carry `actions: [{ label, run, ghost }]` in place of Next
// (e.g. "Go to Decisions"). A tour is remembered as seen under its id; `tourSeen(id)` / `resetTours()` manage that.
const KEY = "deathstrain.tours.v1";
const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } };
export const tourSeen = (id) => !!read()[id];
export const resetTours = () => { try { localStorage.removeItem(KEY); } catch {} };
const markSeen = (id) => { try { localStorage.setItem(KEY, JSON.stringify({ ...read(), [id]: true })); } catch {} };

let active = null;

export function stopTour() { active?.end(false); }

export function startTour({ id, steps, onEnd }) {
  stopTour();
  const root = Object.assign(document.createElement("div"), { id: "tour" });
  root.innerHTML = `<div class="tour-block"></div><div class="tour-spot"></div>
    <div class="tour-pop" role="dialog" aria-modal="true" aria-live="polite"><div class="tour-step note"></div><h3></h3><div class="tour-body"></div><div class="tour-btns"></div></div>`;
  document.body.append(root);
  const spot = root.querySelector(".tour-spot"), pop = root.querySelector(".tour-pop"), btns = root.querySelector(".tour-btns");
  let i = 0;

  const end = (finished) => {
    if (active !== api) return;
    active = null; markSeen(id);
    window.removeEventListener("resize", layout); document.removeEventListener("keydown", onKey, true);
    root.remove(); onEnd?.(finished);
  };
  const go = (n) => { i = Math.max(0, Math.min(steps.length - 1, n)); render(); };

  function layout() {
    const s = steps[i], el = s.target ? document.querySelector(s.target) : null;
    if (!el || el.offsetParent === null) { spot.hidden = true; pop.style.left = "50%"; pop.style.top = "50%"; pop.style.transform = "translate(-50%,-50%)"; return; }
    pop.style.transform = "";
    const pad = s.pad ?? 8, r = el.getBoundingClientRect();
    const x0 = Math.max(4, r.left - pad), y0 = Math.max(4, r.top - pad), x1 = Math.min(innerWidth - 4, r.right + pad), y1 = Math.min(innerHeight - 4, r.bottom + pad);
    Object.assign(spot.style, { left: x0 + "px", top: y0 + "px", width: x1 - x0 + "px", height: y1 - y0 + "px" }); spot.hidden = false;
    const pw = pop.offsetWidth, ph = pop.offsetHeight, gap = 14, clampX = (x) => Math.min(Math.max(12, x), innerWidth - pw - 12);
    let left, top;
    if (y1 + gap + ph <= innerHeight - 8) { top = y1 + gap; left = clampX(x0); }            // below
    else if (y0 - gap - ph >= 8) { top = y0 - gap - ph; left = clampX(x0); }               // above
    else if (x1 + gap + pw <= innerWidth - 8) { left = x1 + gap; top = Math.max(12, Math.min(y0, innerHeight - ph - 12)); } // right
    else if (x0 - gap - pw >= 8) { left = x0 - gap - pw; top = Math.max(12, Math.min(y0, innerHeight - ph - 12)); }       // left
    else { left = clampX(x0); top = Math.max(12, innerHeight - ph - 12); }                   // over the bottom of a tall target
    pop.style.left = left + "px"; pop.style.top = top + "px";
  }

  function render() {
    const s = steps[i], last = i === steps.length - 1;
    root.querySelector(".tour-step").textContent = `Step ${i + 1} of ${steps.length}`;
    pop.querySelector("h3").textContent = s.title;
    pop.querySelector(".tour-body").innerHTML = s.body;
    btns.innerHTML = "";
    const add = (label, cls, fn) => { const b = Object.assign(document.createElement("button"), { textContent: label, className: cls }); b.onclick = fn; btns.append(b); return b; };
    if (!last) add("Skip tour", "ghost tour-skip", () => end(false));
    const sp = document.createElement("span"); sp.style.flex = "1"; btns.append(sp);
    if (i > 0) add("Back", "ghost", () => go(i - 1));
    let primary;
    if (s.actions) s.actions.forEach((a, k) => { const b = add(a.label, a.ghost ? "ghost" : "", () => { end(true); a.run?.(); }); if (!a.ghost) primary ??= b; });
    else primary = add(last ? "Finish" : "Next", "", () => (last ? end(true) : go(i + 1)));
    const el = s.target ? document.querySelector(s.target) : null;
    el?.scrollIntoView({ block: "center", behavior: "instant" });
    layout(); primary?.focus({ preventScroll: true });
  }

  const onKey = (e) => {
    if (e.key === "Escape") { e.preventDefault(); end(false); }
    else if (e.key === "ArrowRight" && i < steps.length - 1) { e.preventDefault(); go(i + 1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); go(i - 1); }
  };
  const api = { end };
  active = api;
  window.addEventListener("resize", layout); document.addEventListener("keydown", onKey, true);
  render();
  return api;
}
