// Claude-written. Hand-rolled SVG charts (no library, so the site works offline): line, waterfall, donut, sparkline.
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
const narrow = () => typeof matchMedia === "function" && matchMedia("(max-width: 768px)").matches;
export const COLORS = { you: "#e0414f", industry: "#8e9bb8", blue: "#4f8cf0", teal: "#22b8c4", good: "#2fbf8a", warn: "#e5a93a", bad: "#e0414f", grid: "#223050" };

function nice(lo, hi, n = 4) {
  if (hi === lo) { hi = lo + 1; }
  const raw = (hi - lo) / n, p = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / p;
  const step = (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
  const a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step, t = [];
  for (let v = a; v <= b + step / 2; v += step) t.push(v);
  return t;
}

const ticksLen = (series, fmt) => { const v = series.flatMap((s) => s.values).filter((x) => x != null && isFinite(x)); return v.length ? [String(fmt(Math.min(...v))).length, String(fmt(Math.max(...v))).length] : [4]; };

/** series: [{name, color, values (null = gap), dashed, fill}]; labels: x labels; markers: [{i, label}] vertical event lines. */
export function lineChart({ series, labels, fmt = (v) => v, height = 200, markers = [], title = "", width = narrow() ? 360 : 620, xTitle = "", yTitle = "" }) {
  const W = width, H = height, L = Math.max(52, 6.5 * Math.max(...ticksLen(series, fmt)) + 10) + (yTitle ? 16 : 0), Rr = 12, T = 10, B = 24 + (xTitle ? 15 : 0);
  const all = series.flatMap((s) => s.values).filter((v) => v != null && isFinite(v));
  if (!all.length || labels.length < 2) return `<p class="note">Needs two or more quarters of play.</p>`;
  const ticks = nice(Math.min(...all), Math.max(...all)), lo = ticks[0], hi = ticks.at(-1);
  const x = (i) => L + (i / (labels.length - 1)) * (W - L - Rr), y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const grid = ticks.map((t) => `<line x1="${L}" x2="${W - Rr}" y1="${y(t)}" y2="${y(t)}" stroke="${COLORS.grid}"/><text x="${L - 6}" y="${y(t) + 4}" text-anchor="end">${esc(fmt(t))}</text>`).join("");
  const every = Math.max(1, Math.ceil(labels.length / 8));
  const xl = labels.map((l, i) => (i % every === 0 || i === labels.length - 1 ? `<text x="${x(i)}" y="${H - 6 - (xTitle ? 15 : 0)}" text-anchor="${i === labels.length - 1 ? "end" : i === 0 ? "start" : "middle"}">${esc(l)}</text>` : "")).join("");
  const mk = markers.map((m) => `<g><line x1="${x(m.i)}" x2="${x(m.i)}" y1="${T}" y2="${H - B}" stroke="${COLORS.warn}" stroke-dasharray="3 3" stroke-opacity=".7"/><circle cx="${x(m.i)}" cy="${T + 3}" r="4" fill="${COLORS.warn}"><title>${esc(m.label)}</title></circle></g>`).join("");
  const lines = series.map((s) => {
    const pts = s.values.map((v, i) => (v == null || !isFinite(v) ? null : [x(i), y(v)]));
    const d = pts.map((p, i) => (p ? (i === 0 || !pts[i - 1] ? "M" : "L") + p[0].toFixed(1) + " " + p[1].toFixed(1) : "")).join(" ");
    const area = s.fill && pts.every(Boolean) ? `<path d="${d} L${x(labels.length - 1)} ${y(lo)} L${x(0)} ${y(lo)} Z" fill="${s.color}" fill-opacity=".1"/>` : "";
    const dots = pts.map((p, i) => (p && labels.length <= 24 ? `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3" fill="${s.color}"><title>${esc(s.name)}, ${esc(labels[i])}: ${esc(fmt(s.values[i]))}</title></circle>` : "")).join("");
    return `${area}<path d="${d}" fill="none" stroke="${s.color}" stroke-width="2" ${s.dashed ? 'stroke-dasharray="5 4"' : ""}/>${dots}`;
  }).join("");
  const legend = `<div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("")}${markers.length ? `<span><i style="background:${COLORS.warn}"></i>your decisions (hover)</span>` : ""}</div>`;
  const ax = (xTitle ? `<text x="${(L + W - Rr) / 2}" y="${H - 3}" text-anchor="middle" font-weight="600">${esc(xTitle)}</text>` : "") + (yTitle ? `<text transform="translate(11 ${(T + H - B) / 2}) rotate(-90)" text-anchor="middle" font-weight="600">${esc(yTitle)}</text>` : "");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(title)}">${grid}${xl}${mk}${lines}${ax}</svg>${legend}`;
}

/** steps: [{label, value, total?}]; positive green, negative red; total bars start from zero. */
export function waterfall({ steps, fmt = (v) => v, height = 240 }) {
  const W = narrow() ? 380 : 620, H = height, L = 14, T = 22, B = 30;
  let run = 0; const bars = [];
  for (const s of steps) {
    if (s.total) { bars.push({ ...s, a: 0, b: s.value }); run = s.value; }
    else { bars.push({ ...s, a: run, b: run + s.value }); run += s.value; }
  }
  const lo = Math.min(0, ...bars.map((b) => Math.min(b.a, b.b))), hi = Math.max(...bars.map((b) => Math.max(b.a, b.b)), 1e-9);
  const y = (v) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B), bw = (W - L * 2) / bars.length;
  const g = bars.map((b, i) => {
    const x0 = L + i * bw + bw * 0.18, w = bw * 0.64, top = y(Math.max(b.a, b.b)), h = Math.max(1.5, Math.abs(y(b.a) - y(b.b)));
    const col = b.total ? (b.value >= 0 ? COLORS.good : COLORS.bad) : b.value >= 0 ? COLORS.good : COLORS.bad;
    const lab = b.value < 0 ? `(${fmt(-b.value)})` : fmt(b.value);
    return `<rect x="${x0}" y="${top}" width="${w}" height="${h}" rx="2" fill="${col}" fill-opacity="${b.total ? 1 : .85}"><title>${esc(b.label)}: ${esc(lab)}</title></rect>
      <text x="${x0 + w / 2}" y="${top - 5}" text-anchor="middle" style="fill:var(--fg)">${esc(lab)}</text>
      <text x="${x0 + w / 2}" y="${H - 10}" text-anchor="middle">${esc(b.label)}</text>`;
  }).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Waterfall"><line x1="${L}" x2="${W - L}" y1="${y(0)}" y2="${y(0)}" stroke="${COLORS.grid}"/>${g}</svg>`;
}

export function donut(frac, color = COLORS.you, size = 84) {
  const r = 34, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, frac || 0));
  return `<svg viewBox="0 0 90 90" width="${size}" height="${size}" role="img" aria-label="${(f * 100).toFixed(1)}%"><circle cx="45" cy="45" r="${r}" fill="none" stroke="${COLORS.grid}" stroke-width="12"/>
    <circle cx="45" cy="45" r="${r}" fill="none" stroke="${color}" stroke-width="12" stroke-dasharray="${(c * f).toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 45 45)" stroke-linecap="butt"/></svg>`;
}

export function sparkline(values, color = COLORS.you, w = 120, h = 34) {
  const v = values.filter((x) => x != null && isFinite(x));
  if (v.length < 2) return "";
  const lo = Math.min(...v), hi = Math.max(...v), s = hi - lo || 1;
  const pts = v.map((a, i) => `${((i / (v.length - 1)) * (w - 4) + 2).toFixed(1)},${(h - 3 - ((a - lo) / s) * (h - 6)).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.8"/></svg>`;
}
