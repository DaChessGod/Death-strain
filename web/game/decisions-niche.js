// Claude-written. Niche targeting (Devon, 13 Dec): a price multiplier for each age band (Pricing tab) and marketing aimed at an age band
// (Marketing tab). The bands are the market heatmap's, so a niche found there can be priced and marketed here. Engine: game_state.AGE_BANDS,
// ProductDecision price list (price_age_scale in game_api), Decisions.marketing_age, operations.marketing_factor_by_age.
import { $, N, P, R } from "./ui.js";
import { q, tip } from "./decisions-help.js";
import { aidButton } from "./decisions-aids.js";

export const bandLabel = ([lo, hi]) => `${lo}-${hi === 66 ? 65 : hi - 1}`;
const num = (id, d = 0) => { const x = parseFloat($(id)?.value); return isFinite(x) ? x : d; };
const reach = (v, m, share) => { const o = v.ops_info, a = o.adstock_keep * o.adstock + (1 - o.adstock_keep) * m / o.price_index; return 1 - Math.exp(-(a * v.age_bands.length * share) / (o.marketing_m0 * o.crowding)); };

const PRICE_HELP = `<b>Price by age band</b><p>Multiplies your rate card for one band of entry ages, on top of the premium level above. Under 1 is cheaper and wins more of that band; over 1 earns more per policy but sells less. Rivals can do the same, and some already price older or younger ages differently.</p><p class='note'>Only new policies are affected: in-force premiums stay as sold.</p>`;
const AIM_HELP = `<b>Aim your marketing</b><p>Your budget is spread evenly over the age bands unless you aim it. Aiming at one band raises its reach and cuts the others. Marketing only changes direct reach: brokers reach everyone alike.</p>`;

export function nichePriceBlock(v, line) {
  const rates = line.band_rates;
  return `<details class="grp" id="grp-niche"><summary>Price by age band <span class="note">go after a niche</span></summary>
    <p class="note" style="margin:.4rem 0">Multiply the rate card for one band of entry ages. Under 1 wins more of that band; over 1 earns more per policy but sells less. ${q(PRICE_HELP)}</p>
    <table class="cmp niche"><thead><tr><th>Entry age</th><th>Multiplier</th><th>Rate now</th><th>Rate with this</th><th>Rival average</th></tr></thead><tbody>
      ${v.age_bands.map((b, i) => `<tr><td>${bandLabel(b)}</td><td><span class="inp"><input id="p-age-${i}" type="number" step="0.01" min="0.5" max="2" value="1" style="width:5rem"><em>× rate card</em></span></td>
        <td>${rates[i].toFixed(2)}</td><td id="p-age-eff-${i}"></td><td id="p-age-riv-${i}" class="note">–</td></tr>`).join("")}</tbody></table>
    <div class="note" id="niche-note"></div>
    <div class="note">Rate per R1,000 for a man on a 20-year term, at the middle of each band. The impact preview shows how your share of new sales moves. The market heatmap shows which bands are under-served.</div>${aidButton("heat", "🗺️ Show the market heatmap")}</details>`;
}

/** Fill the "rate with this" column from the multipliers and, when rivals are known, their average at the band's middle age. */
export function syncNichePrice(v, mk, code) {
  if (!$("grp-niche")) return;
  const rates = v.products[code].band_rates, scale = num("p-scale", 1);
  let any = false;
  v.age_bands.forEach((b, i) => {
    const f = num(`p-age-${i}`, 1); if (Math.abs(f - 1) > 1e-9) any = true;
    $(`p-age-eff-${i}`).innerHTML = `<b>${(rates[i] * f * scale).toFixed(2)}</b>`;
    // rivals publish band rates for level term only
    const riv = code === "level_term" ? Object.values(mk?.rivals ?? {}).map((r) => r.band_rates?.[i]).filter((x) => x != null) : [];
    if (riv.length) $(`p-age-riv-${i}`).textContent = (riv.reduce((a, b) => a + b, 0) / riv.length).toFixed(2);
  });
  $("niche-note").textContent = any ? "These multipliers apply to new policies when the price change takes effect." : "";
}

export function priceAgeScale(v) {
  const f = v.age_bands.map((_, i) => num(`p-age-${i}`, 1));
  return f.some((x) => Math.abs(x - 1) > 1e-9) ? f : null;
}

// ---------- marketing aim ----------
/** Aim = focus band + share of the budget put on it; the rest is split evenly over the other bands. */
export function aimShares(v, focus, f) {
  const n = v.age_bands.length;
  return v.age_bands.map((_, i) => (focus < 0 ? 1 / n : i === focus ? f : (1 - f) / (n - 1)));
}
function currentAim(v) {
  const n = v.age_bands.length, a = v.marketing_age, top = a.indexOf(Math.max(...a));
  return Math.abs(a[top] - 1 / n) < 1e-9 ? { focus: -1, f: 0.6 } : { focus: top, f: a[top] };
}

export function marketingAimBlock(v) {
  const { focus, f } = currentAim(v);
  return `<div class="card inner" id="aim-card" style="margin-top:.8rem"><div class="hd"><h3>Aim your marketing</h3><span class="note">at an age band</span></div>
    <p class="note" style="margin-top:0">Your budget is spread evenly over the age bands unless you aim it: the focus band gets more reach, the others less. ${q(AIM_HELP)}</p>
    <div class="grid"><label><span>Focus on</span> <select id="aim-band"><option value="-1" ${focus < 0 ? "selected" : ""}>No aim: spread evenly</option>${v.age_bands.map((b, i) => `<option value="${i}" ${focus === i ? "selected" : ""}>Ages ${bandLabel(b)}</option>`).join("")}</select></label>
      <label><span>Share of the budget on it</span> <span class="inp"><input id="aim-share" type="number" min="25" max="100" step="5" value="${Math.round(f * 100)}" style="width:5rem"><em>%</em></span></label></div>
    <div id="aim-table"></div></div>`;
}

export function syncAim(v) {
  if (!$("aim-card")) return;
  const focus = parseInt($("aim-band").value, 10), f = Math.min(1, Math.max(0.25, num("aim-share", 60) / 100)), m = num("m-budget", v.marketing_budget);
  $("aim-share").disabled = focus < 0;
  const sh = aimShares(v, focus, f), adults = v.ops_info.pool.age_band_adults;
  $("aim-table").innerHTML = `<table class="cmp"><thead><tr><th>Ages</th><th>Budget</th><th>Direct reach</th><th>Uninsured adults</th></tr></thead><tbody>
    ${v.age_bands.map((b, i) => `<tr${i === focus ? ' style="background:rgba(34,184,196,.1)"' : ""}><td>${bandLabel(b)}</td><td>${R(m * sh[i])}</td><td><b>${P(reach(v, m, sh[i]), 0)}</b> <span class="note">(even: ${P(reach(v, m, 1 / v.age_bands.length), 0)})</span></td><td>${adults ? N(adults[i]) : "–"}</td></tr>`).join("")}</tbody></table>
    <p class="note">Reach has diminishing returns, so aiming pays when a band is under-served and the others matter less to you. It does not make people buy: price still decides who they pick.</p>`;
}

export function marketingAim(v) {
  const focus = parseInt($("aim-band")?.value ?? "-1", 10), f = Math.min(1, Math.max(0.25, num("aim-share", 60) / 100));
  const sh = aimShares(v, focus, f);
  return sh.every((x, i) => Math.abs(x - v.marketing_age[i]) < 1e-9) ? null : sh;
}
