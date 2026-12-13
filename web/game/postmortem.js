// Claude-written. History charts, and the post-mortem when the insurer is ruined or the game is over.
const $ = (id) => document.getElementById(id);
const R = (x) => "R" + Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " ");
const sum = (rows, k) => rows.reduce((s, r) => s + (r[k] ?? 0), 0);

function chart(rows, key, title, fmt) {
  const ys = rows.map((r) => r[key]).filter((v) => v != null && isFinite(v));
  if (ys.length < 2) return `<h4>${title}</h4><p class="note">Needs two or more quarters.</p>`;
  const W = 520, H = 140, lo = Math.min(0, ...ys), hi = Math.max(...ys), span = hi - lo || 1;
  const pts = rows.map((r, i) => [(i / (rows.length - 1)) * (W - 60) + 50, H - 20 - ((r[key] ?? lo) - lo) / span * (H - 40)]);
  const zero = H - 20 - (0 - lo) / span * (H - 40);
  return `<h4>${title}</h4><svg viewBox="0 0 ${W} ${H}" width="${W}" role="img" aria-label="${title}">
    <line x1="50" x2="${W - 10}" y1="${zero}" y2="${zero}" stroke="currentColor" stroke-opacity=".3"/>
    <polyline fill="none" stroke="#2b6a9c" stroke-width="2" points="${pts.map((p) => p.join(",")).join(" ")}"/>
    <text x="2" y="16" font-size="10" fill="currentColor">${fmt(hi)}</text><text x="2" y="${H - 6}" font-size="10" fill="currentColor">${fmt(lo)}</text>
    <text x="50" y="${H}" font-size="10" fill="currentColor">quarter 1</text><text x="${W - 70}" y="${H}" font-size="10" fill="currentColor">quarter ${rows.length}</text></svg>`;
}

export async function showHistory(py, summary) {
  const rows = await py.game("log");
  if (!rows.length) { $("history-body").innerHTML = "<p class='note'>No quarters played yet.</p>"; return; }
  const ruined = rows.find((r) => r.status === "ruined"), last = rows[rows.length - 1];
  const supervised = rows.find((r) => r.status !== "active");
  const prem = sum(rows, "premiums"), claims = sum(rows, "claims"), exp = sum(rows, "expenses");
  const notes = [];
  if (exp > prem) notes.push(`Expenses and overhead (${R(exp)}) exceeded premiums (${R(prem)}) over the whole game: the book was too small for the cost base. Check staff and office size against policies in force.`);
  if (claims > 0.7 * prem && prem > 0) notes.push(`Claims took ${(100 * claims / prem).toFixed(0)}% of premiums. Compare A/E and your price margin.`);
  const ae = last.ae_count;
  if (ae != null && ae > 1.15) notes.push(`A/E ended at ${ae.toFixed(2)}: deaths ran ahead of your reserving basis. Prices based on a lighter table than reality lose money here.`);
  if (rows.length >= 4 && last.in_force < rows[3].in_force) notes.push("The book shrank after year 1: lapses or a weak sales engine. Check marketing, channels and rate cards against rivals.");
  const head = ruined ? `<h3>Post-mortem: ruined in year ${ruined.year}, quarter ${ruined.q}</h3>`
    : supervised ? `<h3>Under supervision since year ${supervised.year}, quarter ${supervised.q}</h3>`
    : summary.game_over ? "<h3>Game over</h3>" : "<h3>History</h3>";
  $("history-body").innerHTML = `${head}
    <table><tbody><tr><td>Quarters played</td><td>${rows.length}</td></tr><tr><td>Premiums, whole game</td><td>${R(prem)}</td></tr>
    <tr><td>Claims paid</td><td>${R(claims)}</td></tr><tr><td>Expenses and overhead</td><td>${R(exp)}</td></tr>
    <tr><td>Policies in force now</td><td>${Math.round(last.in_force).toLocaleString("en-ZA")}</td></tr></tbody></table>
    ${notes.length ? "<h4>What to look at</h4><ul>" + notes.map((n) => `<li>${n}</li>`).join("") + "</ul>" : ""}
    ${chart(rows, "free_assets", "Free assets", (v) => R(v))}${chart(rows, "cover_ratio", "Cover ratio", (v) => v.toFixed(2))}
    ${chart(rows, "in_force", "Policies in force", (v) => Math.round(v).toLocaleString("en-ZA"))}`;
}
