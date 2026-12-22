// Claude-written. Reusable guided page tour: spotlights one element at a time, dims and freezes the rest of the page,
// and offers Back / Next / Skip. Usage (see market.js):
//   startTour({ id: "market", steps: [{ target: "#m-heat", title: "…", body: "<p>…</p>" }, …] })
// The spotlit element stays fully usable (hover, click, menus); everything else is dimmed, blocked and the page cannot scroll.
// A step may set `place: "right"` to put the card beside a tall target. Call `relayoutTour()` after redrawing the page under a tour.
// A step may carry `before()`, run just before it is shown (to open a tab or section its target lives in).
// A step may carry `task: { text, on, event, done }`: an interactive "try it" moment. The player does `event` ("click", "mouseover",
// "input", "change") on an element matching `on`; until then Next reads "Skip", after it the card shows `done` (html, or a function of
// the event) and Next becomes the primary button. Build bodies with `tourText({ look, act })`: what you are looking at, then your move.
// A step with no target is shown centred. The last step may carry `actions: [{ label, run, ghost }]` in place of Next
// (e.g. "Go to Decisions"). A tour is remembered as seen under its id; `tourSeen(id)` / `resetTours()` manage that.
const KEY = "deathstrain.tours.v1";
const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { return {}; } };
export const tourSeen = (id) => !!read()[id];
export const resetTours = () => { try { localStorage.removeItem(KEY); } catch {} };
/** Show this tour again next time, e.g. because a new game has started. */
export const forgetTour = (id) => { try { const t = read(); delete t[id]; localStorage.setItem(KEY, JSON.stringify(t)); } catch {} };
const markSeen = (id) => { try { localStorage.setItem(KEY, JSON.stringify({ ...read(), [id]: true })); } catch {} };

/** The shape every step follows: what you are looking at, then what to do. `act` may be a string or a list (shown numbered). */
export function tourText({ look, act, note, extra = "" }) {
  const list = Array.isArray(act) ? `<ol>${act.map((x) => `<li>${x}</li>`).join("")}</ol>` : act ? `<p>${act}</p>` : "";
  return `<div class="t-sec"><span class="t-tag">What you are seeing</span><p>${look}</p></div>`
    + (act ? `<div class="t-sec"><span class="t-tag">Your move</span>${list}</div>` : "")
    + (note ? `<p class="note">${note}</p>` : "") + extra;
}

let active = null;

let afterEnd = null;
/** Run `fn` once the current tour ends by itself (finished or skipped), not when the page changes under it. Runs at once if none is open. */
export const afterTour = (fn) => { if (active) afterEnd = fn; else fn(); };
export function stopTour() { active?.end(false, true); }
export const tourActive = () => !!active;
export const relayoutTour = () => active?.layout();

export function startTour({ id, steps, onEnd }) {
  stopTour();
  const root = Object.assign(document.createElement("div"), { id: "tour" });
  root.innerHTML = `<div class="tour-block"></div><div class="tour-block"></div><div class="tour-block"></div><div class="tour-block"></div><div class="tour-spot"></div>
    <div class="tour-pop" role="dialog" aria-modal="true" aria-live="polite"><div class="tour-step note"></div><h3></h3><div class="tour-body"></div><div class="tour-task" hidden></div><div class="tour-btns"></div></div>`;
  document.body.append(root);
  const spot = root.querySelector(".tour-spot"), pop = root.querySelector(".tour-pop"), btns = root.querySelector(".tour-btns");
  const blocks = [...root.querySelectorAll(".tour-block")];
  let i = 0, lockY = 0, offTask = null, shifted = false;

  const end = (finished, stopped = false) => {
    if (active !== api) return;
    active = null; markSeen(id);
    drawerWatch?.disconnect(); document.body.classList.remove("touring");
    offTask?.(); window.removeEventListener("resize", layout); document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("scroll", hold); document.removeEventListener("wheel", noScroll, { capture: true }); document.removeEventListener("touchmove", noScroll, { capture: true });
    root.remove(); onEnd?.(finished);
    const next = afterEnd; afterEnd = null; if (!stopped) next?.();
  };
  const go = (n) => { i = Math.max(0, Math.min(steps.length - 1, n)); render(); };

  // the explainer drawer on the right takes space the card must not sit under
  const drawer = document.getElementById("drawer");
  const drawerWatch = drawer && new MutationObserver(() => layout());
  drawerWatch?.observe(drawer, { attributes: true, attributeFilter: ["hidden"] });
  document.body.classList.add("touring");

  function layout() {
    const width = innerWidth - (drawer && !drawer.hidden ? drawer.offsetWidth : 0);
    const s = steps[i], el = s.target ? document.querySelector(s.target) : null;
    const rect = (b, l, t, w, h) => Object.assign(b.style, { left: l + "px", top: t + "px", width: w + "px", height: h + "px" });
    if (!el || el.offsetParent === null) { pop.style.maxHeight = ""; rect(blocks[0], 0, 0, innerWidth, innerHeight); blocks.slice(1).forEach((b) => rect(b, 0, 0, 0, 0)); spot.hidden = true; pop.style.left = "50%"; pop.style.top = "50%"; pop.style.transform = "translate(-50%,-50%)"; return; }
    pop.style.transform = ""; pop.style.maxHeight = "";
    const pad = s.pad ?? 8, r = el.getBoundingClientRect();
    const x0 = Math.max(4, r.left - pad), y0 = Math.max(4, r.top - pad), x1 = Math.min(innerWidth - 4, r.right + pad), y1 = Math.min(innerHeight - 4, r.bottom + pad);
    Object.assign(spot.style, { left: x0 + "px", top: y0 + "px", width: x1 - x0 + "px", height: y1 - y0 + "px" }); spot.hidden = false;
    // four panels around the hole: they stop clicks and hover on everything except the spotlit element
    rect(blocks[0], 0, 0, innerWidth, y0); rect(blocks[1], 0, y1, innerWidth, innerHeight - y1); rect(blocks[2], 0, y0, x0, y1 - y0); rect(blocks[3], x1, y0, innerWidth - x1, y1 - y0);
    const bar = parseFloat(document.documentElement.style.getPropertyValue("--moneybar-h")) || 0; // the money bar covers the top of the page
    const pw = pop.offsetWidth, ph = pop.offsetHeight, gap = 14, clampX = (x) => Math.max(12, Math.min(x, width - pw - 12));
    // neither above nor below has room for the whole card: scroll the target up so the card fits under it, rather than letting the card scroll
    if (!s.place && !shifted && y1 + gap + ph > innerHeight - 8 && y0 - gap - ph < 8 && (y1 - y0) + gap + ph + 24 <= innerHeight && x1 - x0 > pw * 0.6) {
      shifted = true; const before = scrollY; scrollBy(0, y0 - bar - 12); lockY = scrollY; if (scrollY !== before) return layout();
    }
    let left, top;
    if (s.place === "right") { left = clampX(x1 + gap); top = Math.max(12, Math.min(y0, innerHeight - ph - 12)); } // beside a tall target, clear of its read-out
    else if (y1 + gap + ph <= innerHeight - 8) { top = y1 + gap; left = clampX(x0); }       // below
    else if (y0 - gap - ph >= 8) { top = y0 - gap - ph; left = clampX(x0); }               // above
    else if (x1 + gap + pw <= width - 8) { left = x1 + gap; top = Math.max(12, Math.min(y0, innerHeight - ph - 12)); } // right
    else if (x0 - gap - pw >= 8) { left = x0 - gap - pw; top = Math.max(12, Math.min(y0, innerHeight - ph - 12)); }       // left
    else {
      // no side has room for the whole card: use the roomier of above/below and let the card scroll, so it never covers the spotlit element
      const below = innerHeight - y1 - gap - 8, above = y0 - gap - 8, useBelow = below >= above, room = Math.max(below, above);
      if (room >= 160) { pop.style.maxHeight = room + "px"; left = clampX(x0); top = useBelow ? y1 + gap : y0 - gap - room; if (!useBelow) top = Math.max(8, y0 - gap - Math.min(ph, room)); }
      else { left = clampX(x0); top = Math.max(12, innerHeight - ph - 12); }                 // over the bottom of a tall target
    }
    pop.style.left = left + "px"; pop.style.top = top + "px";
  }

  function render() {
    const s = steps[i], last = i === steps.length - 1;
    shifted = false;
    if (drawer) drawer.hidden = true; // an open explainer would cover what this step points at
    s.before?.(); // e.g. open a tab or a section so the target exists
    offTask?.(); offTask = null;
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
    else primary = add(s.task ? "Skip" : last ? "Finish" : "Next", s.task ? "ghost" : "", () => (last ? end(true) : go(i + 1)));
    const task = pop.querySelector(".tour-task");
    task.hidden = !s.task;
    if (s.task) {
      task.innerHTML = `<span class="t-tag">Try it</span><p>${s.task.text}</p><div class="tour-done" hidden></div>`;
      const fire = (e) => {
        if (!e.target.closest?.(s.task.on)) return;
        document.removeEventListener(s.task.event ?? "click", fire, true); offTask = null;
        const d = task.querySelector(".tour-done"); d.innerHTML = "✓ " + (typeof s.task.done === "function" ? s.task.done(e) : s.task.done ?? "Nice."); d.hidden = false;
        primary.textContent = last ? "Finish" : "Next"; primary.classList.remove("ghost");
        // let the page react to the click first, then re-fit the card around its new height
        setTimeout(layout, 0);
      };
      document.addEventListener(s.task.event ?? "click", fire, true);
      offTask = () => document.removeEventListener(s.task.event ?? "click", fire, true);
    }
    const el = s.target ? document.querySelector(s.target) : null;
    el?.scrollIntoView({ block: "center", behavior: "instant" });
    // a tall target would start underneath the money bar: bring its top just below it
    const under = el && !el.closest("#money-bar") ? (document.querySelector("#money-bar:not([hidden])")?.offsetHeight ?? 0) + 12 - el.getBoundingClientRect().top : 0;
    if (under > 0) scrollBy(0, -under);
    lockY = scrollY;
    layout(); primary?.focus({ preventScroll: true });
  }

  const noScroll = (e) => { if (!pop.contains(e.target) && !drawer?.contains(e.target)) e.preventDefault(); };
  const hold = () => { if (scrollY !== lockY) scrollTo(scrollX, lockY); };
  const onKey = (e) => {
    const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName ?? "");
    if (!typing && [" ", "PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown"].includes(e.key)) { if (!(e.key === " " && document.activeElement?.tagName === "BUTTON")) e.preventDefault(); }
    if (e.key === "Escape") { e.preventDefault(); end(false); }
    else if (typing) return;
    else if (e.key === "ArrowRight" && i < steps.length - 1) { e.preventDefault(); go(i + 1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); go(i - 1); }
  };
  const api = { end, layout };
  active = api;
  window.addEventListener("resize", layout); document.addEventListener("keydown", onKey, true);
  window.addEventListener("scroll", hold); document.addEventListener("wheel", noScroll, { capture: true, passive: false }); document.addEventListener("touchmove", noScroll, { capture: true, passive: false });
  render();
  return api;
}
