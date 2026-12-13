// Claude-written. Niche finder and market overview screen.
const $ = (id) => document.getElementById(id);
const pc = (x) => (x == null ? "–" : (x * 100).toFixed(1) + "%");
const n0 = (x) => Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " ");

export async function showMarket(py) {
  $("mkt").innerHTML = "Loading…";
  const m = await py.game("market_view", 5);
  const bands = [...new Set(m.segments.map((s) => s.age_band))];
  const prods = [...new Set(m.segments.map((s) => s.product))];
  const maxShare = Math.max(0.0001, ...m.segments.map((s) => s.insured_share ?? 0));
  const cell = (s) => {
    const sh = s?.insured_share ?? 0, a = 0.1 + 0.8 * (sh / maxShare);
    return `<td class="${s?.under_served ? "niche" : ""}" style="background:rgba(40,110,160,${a.toFixed(2)})" title="${s ? `${n0(s.adults)} adults, ${n0(s.insured)} insured, average price ${s.avg_price == null ? "none yet" : s.avg_price.toFixed(2)} per R1,000` : ""}">${pc(sh)}</td>`;
  };
  const heat = prods.map((code) => `<h4>${code.replaceAll("_", " ")}: share of adults insured (outlined = under-served)</h4>
    <table class="heat"><thead><tr><th>Age band</th>${[1, 2, 3, 4, 5].map((i) => `<th>Income ${i}</th>`).join("")}</tr></thead><tbody>
    ${bands.map((b) => `<tr><td>${b}</td>${[1, 2, 3, 4, 5].map((i) => cell(m.segments.find((s) => s.age_band === b && s.income_band === i && s.product === code))).join("")}</tr>`).join("")}
    </tbody></table>`).join("");
  const riv = Object.entries(m.rivals).sort((a, b) => b[1].in_force - a[1].in_force).map(([n, r]) =>
    `<tr><td>${n}</td><td>${r.products.join(", ")}</td><td>${Object.entries(r.channels).filter(([, on]) => on).map(([c]) => c).join(" + ") || "none"}</td>
     <td>${n0(r.in_force)}</td><td>${pc(r.market_share)}</td>
     <td>${Object.values(r.rates)[0]?.map((x) => x.toFixed(2)).join(" / ") ?? "–"}</td></tr>`).join("");
  const nich = m.under_served.length
    ? `<ol>${m.under_served.map((s) => `<li>Ages ${s.age_band}, income band ${s.income_band}: ${pc(s.insured_share)} insured (market ${pc(m.overall_insured_share)}), ${n0(s.adults)} adults</li>`).join("")}</ol>`
    : `<p class="note">No segment is clearly under-served yet. Rivals have thin books early on; check again after a few quarters.</p>`;
  $("mkt").innerHTML = `<h3>Niche finder</h3>${nich}${heat}
    <h3>Rivals</h3><table><thead><tr><th>Insurer</th><th>Products</th><th>Channels</th><th>Policies</th><th>Share</th><th>Rate per R1,000, ages ${m.rate_ages.join(" / ")}, 20 years</th></tr></thead><tbody>${riv}</tbody></table>
    <p class="note">Only what the market can see: published rates, channels and policy counts. Hidden risk is never shown.</p>`;
}
