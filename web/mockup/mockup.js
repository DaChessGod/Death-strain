// Claude-written. Death Strain gameplay MOCKUP.
// ---------------------------------------------------------------------------------------------
// EVERYTHING HERE IS FAKE. Numbers come from hand-tuned toy curves and seeded random jitter so the
// screens look alive. There is deliberately NO actuarial maths in this file: no mortality tables,
// no annuities, no equivalence principle, no real reserves or credibility formulas. The real
// engine (engine/deathstrain/) is written by Devon; the real UI will call it through the Pyodide
// worker in ../lib/. Only the layout and interaction ideas here are meant to be reused.
// ---------------------------------------------------------------------------------------------
"use strict";

const $ = (id) => document.getElementById(id);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

// ---------- seeded randomness (so the same seed replays the same mockup) ----------
let rng = Math.random;
function seeded(a) {
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function randn() { let u = 0; while (!u) u = rng(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * rng()); }
const wobble = (sd) => Math.max(0.05, 1 + sd * randn());
const noisyCount = (lam) => Math.max(0, Math.round(lam + Math.sqrt(Math.max(lam, 0)) * randn()));
const pick = (arr) => arr[Math.floor(rng() * arr.length)];

// ---------- formatting ----------
function fmtR(v, dp) {
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  if (a >= 1e9) return `${s}R${(a / 1e9).toFixed(dp ?? 2)}bn`;
  if (a >= 1e6) return `${s}R${(a / 1e6).toFixed(dp ?? 1)}m`;
  if (a >= 1e4) return `${s}R${(a / 1e3).toFixed(dp ?? 0)}k`;
  return `${s}R${a.toLocaleString("en-ZA", { maximumFractionDigits: 0 })}`;
}
const fmtN = (v) => Math.round(v).toLocaleString("en-ZA");
const pct = (v, d = 1) => `${(v * 100).toFixed(d)}%`;
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// ---------- presets for the custom start ----------
const PRESETS = {
  startup: { label: "🚀 Start-up", desc: "R150m capital, R12m overhead, no book. Every policy is new and overhead bites hard.", capital: 150, overhead: 12, warmup: 0, name: "Ubuntu Life" },
  mid: { label: "🏢 Mid-size", desc: "R300m capital, R45m overhead, a 5-year book inherited from a naive manager.", capital: 300, overhead: 45, warmup: 5, name: "Highveld Assurance" },
  big: { label: "🏛️ Big incumbent", desc: "R1.2bn capital, R110m overhead, a 15-year book. Lots of data, lots of legacy pricing.", capital: 1200, overhead: 110, warmup: 15, name: "Jacaranda Mutual" },
  custom: { label: "🛠️ Custom", desc: "Set your own capital, overhead and inherited book below." },
};

// Fake "table level" factors so switching table visibly changes things. Not real table ratios.
const BASIS = { light: { name: "SA85-90 light", f: 1.0 }, heavy: { name: "SA85-90 heavy", f: 1.3 }, am92: { name: "AM92", f: 0.72 } };
// Hidden "truth" for the mockup: how much worse than SA85-90 light the people you sell to really are.
const TRUTH = { broker: 1.03, direct: 1.28 };
const BASE_Q = 0.0027; // fake average yearly death rate of a policyholder on SA85-90 light
const ANTI = { "Mild (default)": 0.6, Moderate: 1.4, Strong: 2.6 };

// ---------- game state ----------
let G = null; // the whole mockup game

function defaultProduct() {
  return { term: 15, sa: 1_000_000, basis: "light", m: 1.0, i: 0.075, I: 1500, e: 420, f: 1200, c0: 0.45, cr: 0.03, lambda: 0.06, age: 35, sex: "Male" };
}

// Fake premium: a smooth toy curve shaped to look like term pricing. NOT the equivalence principle.
function fakeQ(age, sex, basis, m) { return 0.00045 * Math.exp(0.082 * (age - 20)) * (sex === "Female" ? 0.62 : 1) * BASIS[basis].f * m; }
function fakePremium(p, age = p.age, sex = p.sex) {
  const q = fakeQ(age + p.term * 0.45, sex, p.basis, p.m);
  const disc = clamp(1 - (p.i - 0.075) * 2.5, 0.7, 1.3);
  const claims = p.sa * q * disc;
  const expenses = p.e + p.I / (p.term * 0.55) + p.f * q;
  const commRate = p.c0 / (p.term * 0.55) + p.cr;
  // rivals' rate tables have their own shape (fake), so who is cheapest differs by age and term
  const tilt = p.tilt ? 1 + (age - 37) * p.tilt[0] + (p.term - 15) * p.tilt[1] : 1;
  const G = ((claims + expenses) / Math.max(0.08, 1 - p.lambda - commRate)) * tilt * (p.manualFactor || 1);
  return { G, claims: claims * tilt, expenses: expenses * tilt, comm: G * commRate, margin: G - (claims + expenses) * tilt - G * commRate };
}
const commCap = (term) => Math.min(0.0325 * term, 0.85); // spec §4.3, to verify (A-COM-01)

// ---------- operations: start from scratch and grow (docs/growth.md; FAKE game-scale numbers) ----------
const ROLES = {
  uw: { name: "Underwriter", icon: "🩺", salary: 550000, cap: 300, unit: "applications a quarter" },
  ops: { name: "Operations (admin + claims)", icon: "🗂️", salary: 320000, cap: 1500, unit: "policies in force" },
  aval: { name: "Actuary: valuation", icon: "📐", salary: 1400000, cap: 1, unit: "project a quarter (any kind in Q1–Q3; the year-end valuation in Q4)", team: true },
  apri: { name: "Actuary: pricing", icon: "🏷️", salary: 1400000, cap: 1, unit: "pricing project a quarter (reprice, new basis)", team: true },
  aprod: { name: "Actuary: product development", icon: "🧩", salary: 1400000, cap: 1, unit: "product project a quarter (a launch takes 2)", team: true },
};
const ACT = ["aval", "apri", "aprod"];
const MIN_STAFF = { aval: 1 };
const UW_LEVELS = {
  full: { name: "Full medical", time: 1, fee: 600, mort: 1.0, decl: 0.06, note: "sees smoker, BMI, conditions, HIV, occupation; declines the worst" },
  simple: { name: "Simplified", time: 0.25, fee: 100, mort: 1.15, decl: 0.03, note: "questionnaire only: no HIV test, no BMI" },
  none: { name: "None (guaranteed issue)", time: 0, fee: 0, mort: 1.6, decl: 0, note: "everyone accepted, including other insurers' declines" },
};
const BUY_PRICE = [0, 5e6, 12e6, 28e6], PRIME = 0.1075; // SA prime, Nov 2026 (repo 7.25% + 3.5%)
const OFFICES = [
  { name: "Small", desks: 6, move: 0, rent: 3000 },
  { name: "Medium", desks: 15, move: 6e5, rent: 2800 },
  { name: "Large", desks: 40, move: 1.5e6, rent: 2500 },
  { name: "Head office building", desks: 100, move: 4e6, rent: 2200 },
];
const HEAD_OFFICE = 1.5e6, HO_DESKS = 2, M0 = 250000, MEDICAL = 600, OUTSOURCE = 100, BROKER_FEE = 5e5;
const RESEARCH = {
  stats: { name: "Industry statistics", fee: 150000, what: "Insured share and average price by age band × income band" },
  mort: { name: "Industry mortality study", fee: 300000, what: "Pooled A/E of the whole market against SA85-90, by age band" },
  lapse: { name: "Industry lapse study", fee: 150000, what: "Lapse rates by channel and policy year across the market" },
  exps: { name: "Industry expense survey", fee: 100000, what: "Incumbents' unit costs (initial, renewal, claim) by size" },
};
function newOps() {
  return { staff: { uw: 1, ops: 1, aval: 1, apri: 0, aprod: 0 }, pending: { uw: 0, ops: 0, aval: 0, apri: 0, aprod: 0 }, office: 0, officeMove: null, marketing: 250000,
    uwLevel: { broker: "full", direct: "full" }, owned: false, building: 0, buyOnMove: false, mortgage: 0, mortQ: 0, sub: 0, subQ: 0, subRate: 0, covenant: false, facility: 0,
    broker: "none", research: {}, projects: 0, projectLog: [], oneOff: [], ledger: [], planned: 5000 };
}
const desksUsed = (o = G.ops) => HO_DESKS + Object.keys(ROLES).reduce((t, k) => t + o.staff[k] + o.pending[k], 0);
const reachMult = (M) => 1 - Math.exp(-M / M0);
// one actuarial project per actuary per quarter; repricing uses one
const pricingCap = (o = G.ops) => o.staff.apri + (G.q < 4 ? o.staff.aval : 0);
function useProject(what) {
  const o = G.ops;
  if (o.projectLog.includes(what)) return true;
  o.projectLog.push(what); o.projects += 1;
  return o.projects <= pricingCap(o);
}
// borrowing and owned buildings (growth.md §4.7): deductions in the supervision test
const deductions = (scr) => (G && G.ops ? 0.5 * G.ops.building + G.ops.mortgage + Math.max(0, G.ops.sub - 0.5 * scr) : 0);
const freeOf = (V, scr) => G.assets - V - scr - deductions(scr);
// loan price depends on health (growth.md §4.7.1 B)
const coverNow = () => snapshot().cover;
const subSpread = () => { const c = coverNow(); return c >= 2 ? 0.03 : c >= 1.5 ? 0.05 : 0.07; };
// standby facility (§4.7.1 C): drawn automatically as subordinated debt when free assets go negative
function opsFacility() {
  const o = G.ops;
  if (!o.facility || o.sub || statusOf() !== "sup") return;
  o.sub = o.facility; o.subRate = PRIME + 0.05; o.subQ = G.history.length * 4 + G.q - 1 + 20; G.assets += o.sub; o.facility = 0;
  addNews(`🛟 Standby facility drawn: ${fmtR(o.sub)} of subordinated debt keeps you writing business.`, true);
}
// apply hires, office moves and broker agreements that arrive at the start of a quarter
function opsArrivals() {
  const o = G.ops;
  const hired = Object.keys(ROLES).filter((k) => o.pending[k] > 0).map((k) => `${o.pending[k]} × ${ROLES[k].name.toLowerCase()}`);
  Object.keys(ROLES).forEach((k) => { o.staff[k] += o.pending[k]; o.pending[k] = 0; });
  if (hired.length) addNews(`👋 New staff start work: ${hired.join(", ")}.`);
  if (o.officeMove != null) {
    if (o.owned) { G.assets -= o.building * 0.05; o.building = 0; o.owned = false; } // sell the old building, 5% costs
    o.office = o.officeMove; o.officeMove = null;
    if (o.buyOnMove) { o.owned = true; o.building = BUY_PRICE[o.office]; }
    addNews(`🏢 You move into a ${OFFICES[o.office].name.toLowerCase()} office (${OFFICES[o.office].desks} desks, ${o.owned ? "owned" : "rented"}).`, true);
  }
  if (o.building) o.building *= Math.pow(1.05, 0.25); // property grows about 5% a year (§4.7.1 E)
  if (o.sub > 0 && !o.covenant && coverNow() < 1.2) { o.covenant = true; o.subRate += 0.03; addNews(`⚠️ Loan covenant breached (cover ratio under 1.2): your subordinated loan rate rises to ${pct(o.subRate, 1)}.`, true); }
  if (o.sub > 0 && G.history.length * 4 + G.q - 1 >= o.subQ) { o.covenant = false; G.assets -= o.sub; addNews(`🏦 Subordinated loan of ${fmtR(o.sub)} repaid.`, true); o.sub = 0; }
  if (o.broker === "pending") { o.broker = "live"; G.channels.broker = true; addNews("🤝 Broker agreements are live. Brokers start sending you applications.", true); }
  o.projects = 0; o.projectLog = [];
}
// this quarter's expense ledger; split = shares to [initial, renewal, claim, overhead, one-off]
function opsLedger(h, assessed, inF, nNew, nClaims, nbD, lost, label) {
  const o = G.ops, q = h / 0.25, off = OFFICES[o.office];
  const rentPerDesk = off.rent * 12 * h;
  const nAct = ACT.reduce((t, k) => t + o.staff[k], 0);
  const free = off.desks - HO_DESKS - o.staff.uw - o.staff.ops - nAct;
  const rentPD = o.owned ? 0 : rentPerDesk;
  // loans: interest is overhead; mortgage principal repaid as a 40-quarter annuity (not an expense)
  const rq = (PRIME + 0.015) * h, mortInt = o.mortgage * rq, subInt = o.sub * o.subRate * h;
  if (o.mortgage > 0) { const pay = o.mortgage * rq / (1 - Math.pow(1 + rq, -Math.max(1, o.mortQ))); const princ = Math.min(o.mortgage, pay - mortInt); o.mortgage -= princ; G.assets -= princ; o.mortQ = Math.max(1, o.mortQ - 1); }
  const lines = [
    ["Underwriter salaries", o.staff.uw * ROLES.uw.salary * h, [1, 0, 0, 0, 0]],
    ["Medical evidence", assessed, [1, 0, 0, 0, 0]],
    ["Marketing", o.marketing * q, [1, 0, 0, 0, 0]],
    ["Operations salaries", o.staff.ops * ROLES.ops.salary * h, [0, 0.95, 0.05, 0, 0]],
    ["Outsourced admin", Math.max(0, inF - o.staff.ops * ROLES.ops.cap) * OUTSOURCE * q, [0, 0.95, 0.05, 0, 0]],
    ["Actuarial salaries", nAct * ROLES.aval.salary * h, [0, 0, 0, 1, 0]],
    ["Head office", HEAD_OFFICE * h, [0, 0, 0, 1, 0]],
    ["Rent: underwriting desks", o.staff.uw * rentPD, [1, 0, 0, 0, 0]],
    ["Rent: operations desks", o.staff.ops * rentPD, [0, 0.95, 0.05, 0, 0]],
    ["Rent: other desks", (HO_DESKS + nAct + Math.max(0, free)) * rentPD, [0, 0, 0, 1, 0]],
    ["Building maintenance", o.building * 0.015 * h, [0, 0, 0, 1, 0]],
    ["Mortgage interest", mortInt, [0, 0, 0, 1, 0]],
    ["Subordinated loan interest", subInt, [0, 0, 0, 1, 0]],
    ["Standby facility fee", o.facility * 0.005 * h, [0, 0, 0, 1, 0]],
    ...o.oneOff.map(([n, a, kind]) => [n, a, kind === "research" ? [0, 0, 0, 1, 0] : [0, 0, 0, 0, 1]]),
  ];
  o.oneOff = [];
  const by = [0, 0, 0, 0, 0];
  lines.forEach(([, a, sp]) => sp.forEach((w, k) => (by[k] += a * w)));
  const rec = { label, h, lines, by, nNew, inF, nClaims, nbD, lost, assessed,
    use: { uw: G.uwLoad / Math.max(1, o.staff.uw * ROLES.uw.cap * q), ops: inF / Math.max(1, o.staff.ops * ROLES.ops.cap), aval: G.q === 4 ? 1 : o.projects / Math.max(1, pricingCap(o)), apri: o.projects / Math.max(1, pricingCap(o)), aprod: 0 } };
  o.ledger.push(rec); o.ledger = o.ledger.slice(-8);
  return rec;
}
// trailing-year expense analysis: unit costs and the expense result against the pricing assumptions
function expenseAnalysis() {
  const L = G.ops.ledger.slice(-4);
  if (!L.length) return null;
  const sum = (f) => L.reduce((t, r) => t + f(r), 0);
  const yrs = sum((r) => r.h), by = [0, 1, 2, 3, 4].map((k) => sum((r) => r.by[k]));
  const nNew = sum((r) => r.nNew), nClaims = sum((r) => r.nClaims), inF = sum((r) => r.inF) / L.length;
  const I = nNew >= 1 ? by[0] / nNew : NaN, e = inF >= 1 ? by[1] / (inF * yrs) : NaN, f = nClaims >= 1 ? by[2] / nClaims : NaN; // NaN = no data yet
  const ohYear = by[3] / Math.max(yrs, 1e-9);
  const p = G.product;
  const result = (p.I * nNew - by[0]) + (p.e * inF * yrs - by[1]) + (p.f * nClaims - by[2]) - by[3] - by[4];
  return { L, yrs, by, nNew, nClaims, inF, I, e, f, ohYear, ohPerPol: ohYear / Math.max(inF, 1), ohPlanned: ohYear / Math.max(G.ops.planned, 1),
    mktPerDirect: sum((r) => r.lines[2][1]) / Math.max(sum((r) => r.nbD), 1), lost: sum((r) => r.lost), result };
}

function newGame(cfg) {
  rng = seeded(Number(cfg.seed) || 1);
  G = {
    cfg,
    product: defaultProduct(),
    channels: { broker: false, direct: true },
    ops: newOps(),
    year: 1, q: 1, over: false, ruined: false,
    assets: cfg.capital * 1e6,
    pols: { broker: 0, direct: 0 },
    avgDur: 0,
    truthBook: { broker: TRUTH.broker, direct: TRUTH.direct },
    cum: { broker: zeroExp(), direct: zeroExp() },
    history: [], cur: null,
    rivals: makeRivals(cfg.rivals || ["naive", "cred"], cfg.rivalTypes || []),
    shareHist: [],
    rate: 0.075, rateHist: [], brand: 0, scandalQ: 0, heatQ: 0,
    news: [], appliedM: null,
    debt: 0, dividends: 0, shares: 10e6, repo: 0.0725, mix: { cash: 20, sb: 40, lb: 30, eq: 10 }, cirFit: null,
    defRes: 0, bookM: 1, cumExpLight: 0, downgradeQ: 0, wasSup: false, ownership: 1, raised: 0,
  };
  initDots();
  // Inherited book: a naive manager runs the company for `warmup` years before you take over.
  if (cfg.warmup > 0) {
    const realAssets = G.assets;
    for (let y = 0; y < cfg.warmup; y++) { for (let k = 0; k < 4; k++) step(0.25, true); }
    G.history.forEach((h) => (h.inherited = true));
    G.assets = realAssets + reservesTotal();
    G.year = 1; G.q = 1;
    G.rivals.forEach((r) => { r.capital = 3.5e8; r.status = "Active"; });
    syncDots();
    addNews(`You take over ${cfg.name} with ${fmtN(totalPols())} policies written by the previous (naive) manager.`);
  } else {
    addNews(`${cfg.name} opens its doors with ${fmtR(G.assets)} of capital and no customers.`);
  }
  addNews(`Rivals: ${G.rivals.map((r) => `${r.name} (${STRATS[r.key].label.toLowerCase()})`).join(", ")}.`);
}
// rival bot strategies (all fake behaviour)
const STRATS = {
  naive: { label: "Naive", bot: "Naive bot: SA85-90 light forever, 10% margin", m: 1.0, lambda: 0.10 },
  cred: { label: "Credibility", bot: "Credibility bot: blends its own A/E into its basis with limited-fluctuation credibility", m: 1.0, lambda: 0.08 },
  over: { label: "Overreactor", bot: "Overreactor: sets next year's basis to last year's A/E, noise and all", m: 1.0, lambda: 0.08 },
  volume: { label: "Volume chaser", bot: "Volume chaser: 5% under the cheapest rival, every channel", m: 0.95, lambda: 0.03 },
  fortress: { label: "Fortress", bot: "Fortress: heavy basis, 15% margin, broker only", m: 1.3, lambda: 0.15, reach: 0.6 },
  rl: { label: "RL bot (v1.1)", bot: "Reinforcement-learning bot (v1.1 teaser): explores prices, learns from profit", m: 1.1, lambda: 0.08 },
};
const RIVAL_NAMES = { naive: "Naive Mutual", cred: "Credo Life", over: "Jumpy Assurance", volume: "Bulk Life", fortress: "Bastion Life", rl: "Nimbus AI Life" };
const RIVAL_COLS = ["#3b6ea8", "#3f8f6b", "#8e5ea2", "#c2410c", "#64748b", "#0e7490"];
function makeRivals(strats, types = []) {
  const seen = {};
  return strats.map((k, i) => ({ key: k, name: RIVAL_NAMES[k] + ((seen[k] = (seen[k] || 0) + 1) > 1 ? ` ${["", "", "II", "III", "IV", "V", "VI"][seen[k]]}` : ""), ...STRATS[k], bot: STRATS[k].bot, color: RIVAL_COLS[i], cumA: 0, cumE: 0, status: "Active", ...(types[i] === "start" ? { startup: true, pols: 0, capital: 3e7 } : { pols: 6000 + ((i * 2731) % 5) * 900, capital: 3.5e8 }),
    tilt: [((i * 37) % 7 - 3) * 0.004, ((i * 53) % 5 - 2) * 0.006], lastAE: 1 }));
}
const rcol = (r) => r.color; // rivals store plain colours
function zeroExp() { return { A: 0, E: 0, Aamt: 0, Eamt: 0 }; }
const totalPols = () => G.pols.broker + G.pols.direct;
const reservePer = () => fakePremium(G.product, 38, "Male").G * 0.32 * clamp(G.avgDur / 6, 0.1, 1) * (G.product.term / 15);
const reservesTotal = () => totalPols() * reservePer() + (G.defRes || 0);

// ---------- one turn of fake simulation (h = 0.25 for a quarter, 1 for a year) ----------
function step(h, warm = false) {
  const p = warm ? { ...defaultProduct(), lambda: 0.1 } : G.product;
  const ch = warm ? { broker: true, direct: true } : G.channels;
  if (!G.cur) G.cur = blankYear();
  const cur = G.cur;
  const before = warm ? null : snapshot();
  const qLabel = `Q${G.q} · Year ${G.year}`;
  const heatOn = G.heatQ > 0, scandalOn = G.scandalQ > 0;
  if (!warm && G.ops) opsArrivals();

  // events (v1.1 teasers) and the fake short rate
  const theta = 0.075, a = 0.23;
  G.rate = Math.max(0.005, G.rate + a * (theta - G.rate) * h + 0.035 * Math.sqrt(G.rate) * Math.sqrt(h) * randn() * 0.4);
  const heat = G.heatQ > 0 ? 1 + 0.6 * Math.min(1, 0.25 / h) * Math.min(1, h / 0.25) : 1;
  if (G.heatQ > 0) G.heatQ = Math.max(0, G.heatQ - h / 0.25);
  const brand = (G.scandalQ > 0 ? -1.1 : 0) + (G.downgradeQ > 0 ? -0.6 : 0);
  if (G.downgradeQ > 0) G.downgradeQ = Math.max(0, G.downgradeQ - h / 0.25);
  if (G.scandalQ > 0) G.scandalQ = Math.max(0, G.scandalQ - h / 0.25);

  // market: who buys from whom (toy logit-looking share, not the spec's demand model)
  const myG = fakePremium(p, 38, "Male").G;
  const rivalG = G.rivals.map((r) => fakePremium({ ...defaultProduct(), m: r.m, lambda: r.lambda, tilt: r.tilt }, 38, "Male").G);
  const ref = rivalG[0];
  const insured = totalPols() + G.rivals.reduce((s, r) => s + r.pols, 0);
  const shoppers = Math.max(0, G.cfg.lives * 0.9 - insured) * 0.08 * h * 0.4; // fake market scaled so a start-up's volumes fit growth.md capacities
  const supervised = !warm && statusOf() === "sup";
  const mkt = warm || !G.ops ? 1 : reachMult(G.ops.marketing); // marketing budget scales direct reach (growth.md §4.3)
  const reach = supervised ? 0 : (ch.broker ? 0.62 : 0) + (ch.direct ? 0.48 * mkt : 0);
  const util = [reach * Math.exp(-7 * Math.log(myG / ref) + brand), ...rivalG.map((g, k) => (G.rivals[k].status === "Ruined" ? 0 : 1.1 * (G.rivals[k].reach || 1) * (G.rivals[k].startup ? 0.35 : 1)) * Math.exp(-7 * Math.log(g / ref)))];
  const denom = 1.7 + util.reduce((s, u) => s + u, 0);
  const nb = util.map((u) => shoppers * (u / denom) * wobble(0.04));
  let nbB = ch.broker ? (nb[0] * 0.62) / Math.max(reach, 1e-9) : 0;
  let nbD = nb[0] - nbB;
  // underwriting capacity (growth.md §4.1): applications above capacity are declined as lost sales
  let lost = 0, assessed = nbB + nbD;
  const lvl = (c) => UW_LEVELS[warm || !G.ops ? "full" : G.ops.uwLevel[c]];
  if (!warm && G.ops) {
    // underwriting levels (growth.md §4.6): time per application, fees, declines
    const load = nbB * lvl("broker").time + nbD * lvl("direct").time;
    const cap = G.ops.staff.uw * ROLES.uw.cap * (h / 0.25);
    if (load > cap) { const sc = cap / load; lost = (nbB + nbD) * (1 - sc); nbB *= sc; nbD *= sc; nb[0] *= sc; }
    G.uwLoad = Math.min(load, cap);
    G.medical = nbB * lvl("broker").fee + nbD * lvl("direct").fee;
    nbB *= 1 - lvl("broker").decl; nbD *= 1 - lvl("direct").decl; nb[0] = nbB + nbD;
    assessed = nbB + nbD;
  }

  // anti-selection: cheaper than the market → you attract a worse mix (fake nudge)
  const cheap = clamp((ref - myG) / ref, -0.3, 0.3);
  const anti = ANTI[G.cfg.anti] ?? 0.6;
  const blend = (old, oldN, add, addN) => (old * oldN + add * addN) / Math.max(oldN + addN, 1);
  G.truthBook.broker = blend(G.truthBook.broker, G.pols.broker, TRUTH.broker * (1 + anti * cheap * 0.5) * lvl("broker").mort, nbB);
  G.truthBook.direct = blend(G.truthBook.direct, G.pols.direct, TRUTH.direct * (1 + anti * cheap * 0.5) * lvl("direct").mort, nbD);
  G.bookM = blend(G.bookM, totalPols(), BASIS[p.basis].f * p.m, nbB + nbD); // level the in-force book was priced at

  const V0 = reservesTotal();
  let A = { broker: 0, direct: 0 }, E = { broker: 0, direct: 0 }, Aamt = {}, Eamt = {}, lapses = {}, expiries = {};
  for (const c of ["broker", "direct"]) {
    G.pols[c] += c === "broker" ? nbB : nbD;
    const n = G.pols[c];
    E[c] = n * BASE_Q * BASIS[p.basis].f * p.m * h;
    A[c] = noisyCount(n * BASE_Q * G.truthBook[c] * heat * h);
    G.cumExpLight += n * BASE_Q * h;
    const avgS = p.sa * (c === "broker" ? 1.15 : 0.85);
    Eamt[c] = E[c] * avgS;
    Aamt[c] = A[c] * avgS * wobble(0.5 / Math.sqrt(Math.max(A[c], 1)));
    lapses[c] = Math.round((n - A[c]) * (c === "broker" ? 0.1 : 0.17) * h * wobble(0.08));
    const elapsed = (G.history.length + (G.q - 1) / 4);
    expiries[c] = elapsed > p.term ? Math.round(n * (h / p.term) * 0.6) : 0;
    G.pols[c] = Math.max(0, n - A[c] - lapses[c] - expiries[c]);
    cur.nb[c] += c === "broker" ? nbB : nbD;
    cur.A[c] += A[c]; cur.E[c] += E[c]; cur.Aamt[c] += Aamt[c]; cur.Eamt[c] += Eamt[c];
    cur.lapses[c] += lapses[c]; cur.expiries[c] += expiries[c];
    G.cum[c].A += A[c]; G.cum[c].E += E[c]; G.cum[c].Aamt += Aamt[c]; G.cum[c].Eamt += Eamt[c];
  }
  G.avgDur = (G.avgDur + h) * (totalPols() / Math.max(totalPols() + nbB + nbD, 1)) + 0.5 * h;

  // money (toy revenue account)
  const inF = totalPols();
  const premiums = (inF + (nbB + nbD) / 2) * myG * h;
  const commission = nbB * myG * p.c0 + premiums * (G.pols.broker / Math.max(inF, 1)) * p.cr;
  const claims = Aamt.broker + Aamt.direct;
  let expenses, overhead, led = null;
  if (warm || !G.ops) {
    expenses = (nbB + nbD) * p.I + inF * p.e * h + (A.broker + A.direct) * p.f + nbD * myG * 0.3;
    overhead = G.cfg.overhead * 1e6 * h + (G.debt || 0) * 0.11 * h;
  } else {
    // the engine pays the actual ledger, not the pricing assumptions I, e, f (growth.md §6.1)
    led = opsLedger(h, G.medical, inF, nbB + nbD, A.broker + A.direct, nbD, lost, qLabel);
    expenses = led.by[0] + led.by[1] + led.by[2];
    overhead = led.by[3] + led.by[4] + (G.debt || 0) * 0.11 * h; // debt interest rides on overhead
    if (lost >= 1) addNews(`📋 ${fmtN(lost)} applications turned away: not enough underwriters to assess them.`, lost > 50);
  }
  const V1 = reservesTotal();
  const interest = (G.assets + premiums - commission - expenses - overhead) * (Math.pow(1 + G.rate, h) - 1);
  G.assets += premiums - commission - expenses - overhead + interest - claims;
  Object.assign(cur, {
    premiums: cur.premiums + premiums, commission: cur.commission + commission, expenses: cur.expenses + expenses,
    overhead: cur.overhead + overhead, claims: cur.claims + claims, interest: cur.interest + interest, dV: cur.dV + (V1 - V0),
  });

  // rivals (very rough)
  G.rivals.forEach((r, k) => {
    r.pols = Math.max(0, r.pols + nb[k + 1] - r.pols * 0.12 * h - r.pols * BASE_Q * 1.2 * h);
    const a = noisyCount(r.pols * BASE_Q * 1.22 * h), e = r.pols * BASE_Q * r.m * h;
    r.cumA += a; r.cumE += e;
    r.capital += r.pols * rivalG[k] * h * (0.05 - 0.9 * (1.22 / r.m - 1)) - (r.startup ? 3e6 * h : 0); // scripted: underpricing bleeds capital; start-ups pay running costs
    r.nbYear = (r.nbYear || 0) + nb[k + 1];
    if (r.capital < 0 && r.status !== "Ruined") { r.status = "Ruined"; if (!warm) addNews(`💀 ${r.name} is ruined. Its policyholders are moved to a run-off administrator.`, true); }
  });
  cur.nbAll = (cur.nbAll || nb.map(() => 0)).map((v, k) => v + nb[k]);

  if (!warm) moveDots(nbB, nbD, nb, A, lapses, expiries);

  if (!warm) {
    const repo = Math.round(G.rate * 400) / 4 / 100 - 0.0025;
    if (Math.abs(repo - G.repo) >= 0.0025) addNews(`🏛️ SARB MPC ${repo > G.repo ? "raises" : "cuts"} the repo rate by ${Math.round(Math.abs(repo - G.repo) * 10000)} bp to ${pct(repo, 2)}.`, true);
    else if (rng() < 0.4) addNews(`🏛️ SARB MPC keeps the repo rate at ${pct(G.repo, 2)}.`);
    G.repo = repo;
    const rivalMoves = quarterRivalMoves();
    const q = {
      label: qLabel, h, before, after: snapshot(), heatOn, scandalOn, rivalMoves,
      nb: { broker: nbB, direct: nbD }, ages: { broker: ageSplit(nbB, AGE_W.broker), direct: ageSplit(nbD, AGE_W.direct) },
      incs: { broker: ageSplit(nbB, INC_W.broker), direct: ageSplit(nbD, INC_W.direct) },
      A, E, Aamt, lapses, expiries, premiums, commission, expenses, overhead, claims, interest, V0, V1, lost, led,
      claimsList: fakeClaims(A, p), myG, nbShare: nb[0] / Math.max(nb.reduce((s, v) => s + v, 0), 1),
    };
    q.profit = premiums + interest - claims - commission - expenses - overhead - (V1 - V0);
    q.prev = cur.quarters.length ? cur.quarters[cur.quarters.length - 1] : G.lastQ;
    q.headlines = quarterHeadlines(q);
    cur.quarters.push(q);
    G.lastQ = q;
  }

  // clock
  G.q += h * 4;
  if (G.q > 4) closeYear(warm, myG, rivalG);
  G.rateHist.push([G.history.length + (G.q - 1) / 4, G.rate]);
}

// Fake SCR proxy with four parts, all toy formulas ("Not SAM: a teaching proxy")
function scrParts() {
  const n = totalPols(), sa = G.product.sa, Gp = fakePremium(G.product, 38, "Male").G;
  const mort = 2.576 * Math.sqrt(Math.max(n * BASE_Q * 1.2, 1)) * sa * 1.05;
  const cat = n * 0.0015 * sa;                       // catastrophe: +1.5 deaths per 1,000 lives
  const lapse = 0.4 * n * Gp * 0.55 * clamp(1 - G.avgDur / 6, 0.15, 1); // mass lapse: unrecouped strain
  const exp = 0.1 * (G.cfg.overhead * 1e6 + n * G.product.e);   // expense shock
  const total = Math.sqrt(mort * mort + cat * cat) + lapse + exp;
  return { mort, cat, lapse, exp, total };
}
const scrNow = () => scrParts().total;
function snapshot() {
  const V = reservesTotal(), scr = scrNow();
  const cA = G.cum.broker.A + G.cum.direct.A, cE = G.cum.broker.E + G.cum.direct.E;
  return { assets: G.assets, V, scr, free: freeOf(V, scr), cover: (G.assets - V - deductions(scr)) / Math.max(scr, 1), pols: totalPols(), cumA: cA, cumAE: cA / Math.max(cE, 1e-9), rate: G.rate };
}
// fake age mix of new sales: direct skews younger
const AGE_BANDS = ["18–29", "30–39", "40–49", "50–64"];
const AGE_W = { broker: [0.14, 0.34, 0.33, 0.19], direct: [0.31, 0.37, 0.22, 0.10] };
function ageSplit(n, w) { const j = w.map((x) => x * wobble(0.12)); const t = j.reduce((a, b) => a + b, 0); return j.map((x) => Math.round((n * x) / t)); }
// fake individual death claims so the report can name notable ones
const CAUSES = ["natural causes", "heart attack", "stroke", "cancer", "road accident", "respiratory illness", "diabetes complications", "TB", "assault", "unknown (awaiting death certificate)"];
const PLACES = ["Soweto", "Sandton", "Pretoria East", "Tembisa", "Benoni", "Roodepoort", "Centurion", "Alexandra", "Midrand", "Germiston", "Randburg", "Mamelodi"];
function fakeClaims(A, p) {
  const out = [];
  for (const c of ["broker", "direct"]) {
    for (let k = 0; k < Math.min(A[c], 60); k++) {
      const age = 25 + Math.floor(39 * Math.sqrt(rng()));
      const S = Math.round((p.sa * (c === "broker" ? 1.15 : 0.85) * Math.exp(0.55 * randn() - 0.15)) / 50000) * 50000;
      out.push({ c, age, sex: rng() < 0.62 ? "M" : "F", S: Math.max(100000, S), months: 1 + Math.floor(rng() * Math.max(6, G.avgDur * 24)), cause: pick(CAUSES), where: pick(PLACES) });
    }
  }
  return out.sort((a, b) => b.S - a.S);
}
function quarterRivalMoves() {
  const moves = [];
  const live = G.rivals.filter((r) => r.status !== "Ruined");
  const nv = live.length ? pick(live) : null;
  if (nv && rng() < 0.25 && nv.key !== "fortress") {
    const cut = rng() < 0.6;
    const d = 0.01 + Math.floor(rng() * 3) / 100;
    nv.lambda = clamp(nv.lambda + (cut ? -d : d), 0.02, 0.2);
    moves.push(`${nv.name} ${cut ? "cut" : "raised"} premiums by about ${Math.round(d * 100 * 1.3)}%.`);
  }
  if (live.length && rng() < 0.15) { const r = pick(live); moves.push(pick([`${r.name} signed an exclusive deal with a large broker network.`, `${r.name} hired a new head of pricing.`, `${r.name}'s billboard campaign goes up along the N1.`, `${r.name} published its embedded value: up 6%.`])); }
  const rl = G.rivals.find((r) => r.key === "rl" && r.status !== "Ruined");
  if (rl) { const old = rl.m; rl.m = clamp(rl.m * (1 + (rng() - 0.5) * 0.12), 0.85, 1.5); moves.push(`${rl.name} (RL bot) is exploring: basis ${old.toFixed(2)} → ${rl.m.toFixed(2)}.`); }
  moves.forEach((m) => addNews(m));
  return moves;
}
function quarterHeadlines(q) {
  const s = (o) => o.broker + o.direct;
  const A = s(q.A), E = s(q.E), ae = A / Math.max(E, 1e-9), nbTot = s(q.nb);
  const hl = [];
  if (q.heatOn) hl.push(`🌡️ Heatwave quarter: ${fmtN(A)} deaths against ${fmtN(E)} expected.`);
  if (q.scandalOn) hl.push(`📰 Scandal hangover: new business share down to ${pct(q.nbShare, 0)}.`);
  if (q.after.free < 0 && q.before.free >= 0) hl.push("⚠️ Free assets went negative. The regulator has stopped new business.");
  if (ae > 1.3 && A >= 5) hl.push(`Heavy claims quarter: A/E ${ae.toFixed(2)}. Bad luck, or a basis that's too light?`);
  else if (ae < 0.75 && E >= 5) hl.push(`Light claims quarter: A/E ${ae.toFixed(2)}. Don't celebrate too early.`);
  const top = q.claimsList[0];
  if (top) hl.push(`Largest claim: ${fmtR(top.S)} for a ${top.age}-year-old ${top.sex === "M" ? "man" : "woman"} from ${top.where} (${top.cause}).`);
  const prevNb = q.prev ? s(q.prev.nb) : null;
  if (prevNb && Math.abs(nbTot / prevNb - 1) > 0.12) hl.push(`New sales ${nbTot > prevNb ? "up" : "down"} ${pct(Math.abs(nbTot / prevNb - 1), 0)} on last quarter.`);
  const early = q.claimsList.filter((c) => c.months <= 6).length;
  if (early >= 2) hl.push(`${early} claims came from policies less than 6 months old. Anti-selection, or chance?`);
  if (q.lost >= 1) hl.push(`📋 ${fmtN(q.lost)} applications declined for lack of underwriters. Hire on the Operations tab.`);
  if (q.profit < 0 && q.before.pols > 0) hl.push(`Quarter loss of ${fmtR(-q.profit)}.`);
  return hl.length ? hl : ["A quiet quarter. Nothing unusual in the data."];
}

function blankYear() {
  const z = () => ({ broker: 0, direct: 0 });
  return { start: totalPols(), nb: z(), A: z(), E: z(), Aamt: z(), Eamt: z(), lapses: z(), expiries: z(),
    premiums: 0, commission: 0, expenses: 0, overhead: 0, claims: 0, interest: 0, dV: 0, quarters: [] };
}

function closeYear(warm, myG, rivalG) {
  const c = G.cur;
  const p = G.product;
  // Loss recognition (fake): if the data says the book is heavier than it was priced, post a deficiency reserve now
  const cumA0 = G.cum.broker.A + G.cum.direct.A;
  const Z0 = 1 - Math.exp(-cumA0 / 450);
  const lvl = cumA0 / Math.max(G.cumExpLight, 1e-9);
  const best = Z0 * lvl + (1 - Z0) * G.bookM;
  const gap = best / G.bookM - 1;
  const remaining = Math.max(1, p.term - G.avgDur);
  const need = gap > 0.03 ? totalPols() * BASE_Q * G.bookM * gap * p.sa * remaining * 0.65 : 0;
  const lossRec = need - G.defRes;
  G.defRes = need;
  const V = reservesTotal(), vPer = reservePer();
  const avgS = { broker: p.sa * 1.15, direct: p.sa * 0.85 };
  const eds = {}, ads = {};
  for (const k of ["broker", "direct"]) { eds[k] = c.E[k] * (avgS[k] - vPer); ads[k] = c.Aamt[k] - c.A[k] * vPer; }
  const dsar = G.pols.broker * avgS.broker + G.pols.direct * avgS.direct - V;
  const scr = scrNow();
  const cumA = G.cum.broker.A + G.cum.direct.A;
  const Z = 1 - Math.exp(-cumA / 450); // FAKE credibility curve, just to make the meter move
  const rec = {
    year: warm ? G.history.length + 1 - G.cfg.warmup : G.year, inherited: warm, ...c,
    end: totalPols(), reserves: V, assets: G.assets, scr, scrP: scrParts(), free: freeOf(V, scr), dsar, eds, ads,
    defRes: G.defRes, lossRec, best, bookM: G.bookM,
    mp: { broker: eds.broker - ads.broker, direct: eds.direct - ads.direct },
    cum: JSON.parse(JSON.stringify(G.cum)), Z, m: p.m, basis: p.basis, G: myG, rivalG,
    rivals: G.rivals.map((r) => ({ name: r.name, pols: r.pols, ae: r.cumA / Math.max(r.cumE, 1), m: r.m, status: r.status })),
  };
  rec.profit = rec.premiums + rec.interest - rec.claims - rec.commission - rec.expenses - rec.overhead - rec.dV - lossRec;
  // company tax (growth.md §4.8): 27% of taxable profit; losses carried forward, set-off capped at max(R1m, 80% of the year's profit)
  rec.pbt = rec.profit;
  G.assessedLoss = G.assessedLoss || 0;
  if (rec.pbt <= 0) { G.assessedLoss -= rec.pbt; rec.tax = 0; rec.lossUsed = 0; }
  else { rec.lossUsed = Math.min(G.assessedLoss, Math.max(1e6, 0.8 * rec.pbt)); G.assessedLoss -= rec.lossUsed; rec.tax = 0.27 * (rec.pbt - rec.lossUsed); }
  rec.lossCF = G.assessedLoss;
  if (!warm) G.assets -= rec.tax;
  rec.profit = rec.pbt - rec.tax;
  G.history.push(rec);
  const tot = c.nbAll.reduce((s, v) => s + v, 0) || 1;
  G.shareHist.push(c.nbAll.map((v) => v / tot));
  // rival bots react once a year
  for (const r of G.rivals) {
    if (r.status === "Ruined") continue;
    const oldM = r.m;
    if (r.key === "cred") { const zr = 1 - Math.exp(-r.cumA / 450); r.m = r.m * (1 - zr * 0.5) + 1.22 * wobble(0.03) * zr * 0.5; }
    if (r.key === "over") r.m = clamp(1.22 * wobble(0.12), 0.8, 1.6); // chases last year's noisy A/E
    if (r.key === "volume") { const others = G.rivals.filter((o) => o !== r && o.status !== "Ruined"); if (others.length) r.m = clamp(Math.min(...others.map((o) => o.m)) * 0.95, 0.7, 1.5); }
    if (!warm && Math.abs(r.m - oldM) > 0.02) addNews(`${r.name} ${r.m > oldM ? "raised" : "cut"} its prices after its experience review (basis multiplier ${oldM.toFixed(2)} → ${r.m.toFixed(2)}).`);
  }
  G.rivals.forEach((r) => (r.nbYear = 0));
  G.cur = null;
  G.q = 1;
  if (warm) return;
  G.year += 1;
  const ae = (c.A.broker + c.A.direct) / Math.max(c.E.broker + c.E.direct, 1);
  addNews(`Year ${rec.year} closed: ${fmtN(c.A.broker + c.A.direct)} deaths vs ${fmtN(c.E.broker + c.E.direct)} expected (A/E ${ae.toFixed(2)}). Profit ${fmtR(rec.profit)}.`, true);
  if (G.appliedM != null) G.appliedM = null;
  const newsMin = Math.max(5e6, 0.15 * Math.abs(G.defRes));
  if (lossRec > newsMin) addNews(`📉 Your appointed actuary strengthened reserves by ${fmtR(lossRec)}. Your credibility-weighted best estimate for the book is ${best.toFixed(2)}× SA85-90 light, but it was priced at ${G.bookM.toFixed(2)}×, so the future losses are booked now.`, true);
  else if (lossRec < -newsMin) addNews(`📈 Deficiency reserve released: ${fmtR(-lossRec)}. The book's pricing has caught up with experience.`, true);
}

function statusOf() {
  if (!G) return "ok";
  if (G.ruined) return "ruin";
  const V = reservesTotal();
  const last = G.history[G.history.length - 1];
  const scr = last ? last.scr : 0;
  if (G.assets - (G.ops ? G.ops.mortgage : 0) < V) return "ruin";
  if (freeOf(V, scr) < 0) return "sup";
  return "ok";
}

// ---------- news ----------
function addNews(text, important) {
  if (!G) return;
  const when = `Y${Math.min(G.year, G.cfg.horizon)}${G.cfg.dt < 1 ? " Q" + Math.min(G.q, 4) : ""}`;
  G.news.unshift({ when, text, important });
  G.news = G.news.slice(0, 40);
}
const RANDOM_NEWS = [
  "Stats SA releases mid-year population estimates for Gauteng.",
  "Broker association asks insurers to keep commission inside the regulated cap.",
  "A big employer in Ekurhuleni announces retrenchments. Lapses may tick up.",
  "A rival launches a TV campaign: \"Cover from R99 a month!\"",
  "The Actuarial Society publishes a new mortality investigation for group schemes.",
  "Reinsurers say they are watching South African term mortality closely.",
];

// ---------- turn buttons ----------
function play(quarters) {
  if (!G || G.over) return;
  const h = G.cfg.dt;
  const steps = h === 1 ? 1 : quarters;
  const yearBefore = G.year;
  const snap0 = snapshot(), news0 = G.news.length ? G.news[0] : null;
  for (let k = 0; k < steps; k++) {
    step(h);
    if (G.ops) opsFacility();
    if (rng() < 0.12) addNews(pick(RANDOM_NEWS));
    const st = statusOf();
    if (st === "ruin") { G.ruined = true; break; }
    if (st === "sup" && !G.wasSup) { G.downgradeQ = 6; addNews(`⬇️ Rating agency downgrades ${G.cfg.name} after it breached its capital requirement. Brokers start steering clients elsewhere.`, true); }
    G.wasSup = st === "sup";
    if (G.year > G.cfg.horizon) break;
  }
  G.ticker = tickerItems(snap0, snapshot(), news0, steps === 1 && h < 1 ? "quarter" : "turn");
  renderAll();
  if (G.ruined) { flashDeaths(); return showRuin(false); }
  if (G.year > G.cfg.horizon) { G.over = true; renderAll(); return showGameOver(); }
  flashDeaths();
  if (h < 1 && steps === 1) return showQuarter(G.lastQ, G.year > yearBefore);
  if (G.year > yearBefore) showYearEnd(G.history[G.history.length - 1]);
}

// ---------- "since last turn" ticker ----------
function tickerItems(a, b, news0, what) {
  const arrow = (x, y) => (y > x ? "▲" : y < x ? "▼" : "•");
  const items = [];
  const dp = b.pols - a.pols;
  items.push({ t: `Policies ${dp >= 0 ? "+" : "−"}${fmtN(Math.abs(dp))}`, good: dp >= 0 });
  items.push({ t: `${fmtN(b.cumA - a.cumA)} deaths` });
  items.push({ t: `Cum. A/E ${a.cumAE ? a.cumAE.toFixed(2) : "—"} → ${b.cumAE.toFixed(2)}`, good: b.cumAE <= a.cumAE || !a.cumAE });
  items.push({ t: `Assets ${arrow(a.assets, b.assets)} ${fmtR(Math.abs(b.assets - a.assets))}`, good: b.assets >= a.assets });
  items.push({ t: `Cover ratio ${a.cover.toFixed(2)}× → ${b.cover.toFixed(2)}×`, good: b.cover >= a.cover });
  if (Math.abs(b.rate - a.rate) > 0.0005) items.push({ t: `Short rate ${pct(a.rate, 2)} → ${pct(b.rate, 2)}` });
  const fresh = []; for (const n of G.news) { if (n === news0) break; fresh.push(n); }
  fresh.filter((n) => !n.text.startsWith("Year ")).slice(0, 2).forEach((n) => items.push({ t: n.text.replace(/\.$/, "") }));
  return { what, items };
}
function renderTicker() {
  const el = $("ticker");
  if (!G.ticker) { el.innerHTML = `<b>Since last ${G.cfg.dt < 1 ? "quarter" : "year"}:</b> nothing yet. Press Next ${G.cfg.dt < 1 ? "quarter" : "year"}.`; return; }
  el.innerHTML = `<b>Since last ${G.ticker.what}:</b> ` + G.ticker.items.map((i) => `<span class="${i.good === true ? "up" : i.good === false ? "down" : ""}">${i.t}</span>`).join(`<i>·</i>`);
}

// ---------- quarterly report ----------
function showQuarter(q, yearClosed) {
  const s = (o) => o.broker + o.direct;
  const A = s(q.A), E = s(q.E), nbT = s(q.nb), prev = q.prev;
  const tile = (label, val, sub, cls = "") => `<div class="qt ${cls}"><small>${label}</small><b>${val}</b><span>${sub ?? ""}</span></div>`;
  const vs = (now, then, f) => (then == null ? "" : `${now >= then ? "▲" : "▼"} ${f(Math.abs(now - then))} vs last quarter`);
  const top = q.claimsList.slice(0, 4);
  const earliest = q.claimsList.slice().sort((a, b) => a.months - b.months)[0];
  const youngest = q.claimsList.slice().sort((a, b) => a.age - b.age)[0];
  const row = (l, v, cls = "") => `<tr class="${cls}"><td>${l}</td><td class="${v < 0 ? "neg" : ""}">${fmtR(v)}</td></tr>`;
  const netCash = q.premiums + q.interest - q.claims - q.commission - q.expenses - q.overhead;
  modal(`<h2>📊 ${q.label} report</h2>
    <div class="headline">${q.headlines.slice(0, 3).map((h) => `<div>${h}</div>`).join("")}</div>
    <div class="qtiles">
      ${tile("New policies", fmtN(nbT), vs(nbT, prev && s(prev.nb), fmtN))}
      ${tile("Deaths", fmtN(A), `${fmtN(E)} expected · A/E ${(A / Math.max(E, 1e-9)).toFixed(2)}`, A > E * 1.2 ? "bad" : "")}
      ${tile("Claims paid", fmtR(q.claims), vs(q.claims, prev && prev.claims, fmtR))}
      ${tile("Quarter profit", fmtR(q.profit), vs(q.profit, prev && prev.profit, fmtR), q.profit < 0 ? "bad" : "good")}
      ${tile("Cover ratio", `${q.after.cover.toFixed(2)}×`, `was ${q.before.cover.toFixed(2)}× · (assets − reserves) ÷ SCR`, q.after.cover < q.before.cover ? "bad" : "good")}
      ${tile("Your NB market share", pct(q.nbShare, 0), `premium ${fmtR(q.myG)}/yr (age 38, R1m)`)}
    </div>
    <div class="rp-grid">
      <div class="card"><h3>New sales by age</h3><table class="fin">
        <tr><th>Age</th><th>Broker</th><th>Direct</th><th>Total</th></tr>
        ${AGE_BANDS.map((b, k) => `<tr><td>${b}</td><td>${fmtN(q.ages.broker[k])}</td><td>${fmtN(q.ages.direct[k])}</td><td>${fmtN(q.ages.broker[k] + q.ages.direct[k])}</td></tr>`).join("")}
        <tr class="tot"><td>Total</td><td>${fmtN(q.nb.broker)}</td><td>${fmtN(q.nb.direct)}</td><td>${fmtN(nbT)}</td></tr></table>
        <h3 style="margin-top:.8rem">New sales by income band</h3><div class="mixbar">${[0, 1, 2, 3, 4].map((k) => { const v = q.incs.broker[k] + q.incs.direct[k]; return `<div style="flex:${v};background:${BAND_COL[k]}" title="Band ${k + 1}: ${fmtN(v)}">${v / Math.max(nbT, 1) > 0.1 ? `B${k + 1} ${fmtN(v)}` : ""}</div>`; }).join("")}</div>
        <p class="note">Direct buyers skew younger and poorer, and the ones who seek cover out are the ones who worry about their health.</p></div>
      <div class="card"><h3>Policy movements</h3><table class="fin">
        <tr><td>In force at start</td><td>${fmtN(q.before.pols)}</td></tr>
        <tr><td>+ New business</td><td>${fmtN(nbT)}</td></tr>
        <tr><td>− Deaths</td><td>${fmtN(A)}</td></tr>
        <tr><td>− Lapses (broker ${fmtN(q.lapses.broker)}, direct ${fmtN(q.lapses.direct)})</td><td>${fmtN(s(q.lapses))}</td></tr>
        <tr><td>− Expiries</td><td>${fmtN(s(q.expiries))}</td></tr>
        <tr class="tot"><td>In force at end</td><td>${fmtN(q.after.pols)}</td></tr></table></div>
      <div class="card"><h3>Cash flow</h3><table class="fin">
        ${row("Premiums received", q.premiums)}${row("Investment income", q.interest)}${row("Death claims paid", -q.claims)}${row("Commission", -q.commission)}${row("Expenses", -q.expenses)}${row("Overhead", -q.overhead)}
        ${row("Net cash flow", netCash, "tot")}</table></div>
      <div class="card"><h3>Reserves and capital</h3><table class="fin">
        ${row("Reserves at start", q.V0)}${row("Reserves at end", q.V1)}${row("Reserve increase (strain on profit)", -(q.V1 - q.V0))}
        ${row("Free assets at start", q.before.free)}${row("Free assets at end", q.after.free, "tot")}</table>
        <p class="note">Not SAM or IFRS 17: a teaching proxy.</p></div>
    </div>
    <div class="rp-grid">
      <div class="card"><h3>Notable claims</h3>${top.length ? `<table class="fin claims">
        <tr><th>Sum assured</th><th>Who</th><th>Channel</th><th>Policy age</th></tr>
        ${top.map((c) => `<tr><td>${fmtR(c.S)}</td><td>${c.age}${c.sex}, ${c.where}<br><small class="note">${c.cause}</small></td><td>${c.c}</td><td>${c.months} mo</td></tr>`).join("")}</table>
        <p class="note">${earliest && earliest.months <= 12 ? `Earliest claim: ${earliest.months} month${earliest.months > 1 ? "s" : ""} after the policy started. ` : ""}${youngest ? `Youngest claimant: ${youngest.age}.` : ""}</p>` : `<p class="note">No death claims this quarter.</p>`}</div>
      <div class="card"><h3>Market and world</h3><ul class="news">
        ${q.rivalMoves.map((m) => `<li>${m}</li>`).join("") || "<li>No rival moves this quarter.</li>"}
        <li>Short rate ${pct(q.before.rate, 2)} → ${pct(q.after.rate, 2)}</li>
        ${q.heatOn ? "<li>🌡️ Heatwave this quarter</li>" : ""}${q.scandalOn ? "<li>📰 Your brand is still recovering from the scandal</li>" : ""}
      </ul></div>
    </div>
    <p class="note warn">Mockup: every number here is fake. In the real game this report comes from the engine's quarterly Report.</p>
    <p>${yearClosed ? `<button id="q-year">Open the year-end report →</button>` : G.over || G.ruined ? "" : `<button id="q-next">Next quarter ▸</button>`} <button class="ghost" id="q-close">Close</button></p>`);
  $("q-close").addEventListener("click", closeModal);
  if ($("q-next")) $("q-next").addEventListener("click", () => { closeModal(); play(1); });
  if ($("q-year")) $("q-year").addEventListener("click", () => showYearEnd(G.history[G.history.length - 1]));
}

// ---------- start screen ----------
let chosen = "startup";
function renderPresets() {
  $("presets").innerHTML = Object.entries(PRESETS).map(([k, v]) => `<button class="preset ${k === chosen ? "on" : ""}" data-k="${k}"><b>${v.label}</b><span>${v.desc}</span></button>`).join("");
  $$(".preset").forEach((b) => b.addEventListener("click", () => {
    chosen = b.dataset.k; const v = PRESETS[chosen];
    if (v.capital != null) { $("cfg-capital").value = v.capital; $("cfg-overhead").value = v.overhead; $("cfg-warmup").value = v.warmup; $("cfg-name").value = v.name; }
    renderPresets();
  }));
}
function startUI() {
  // from scratch is the only start now (growth.md); the 11 Dec presets and inherited book are gone
  const outs = () => { $("cfg-lives-out").textContent = fmtN($("cfg-lives").value); $("cfg-horizon-out").textContent = `${$("cfg-horizon").value} yrs`; };
  ["cfg-lives", "cfg-horizon"].forEach((id) => $(id).addEventListener("input", outs)); outs();
  const DEF_STRATS = ["naive", "cred", "over", "volume", "fortress", "rl"];
  let rivalStrats = DEF_STRATS.slice(0, 2), rivalTypes = ["inc", "start"];
  const drawRivals = () => {
    const n = +$("cfg-nriv").value;
    while (rivalStrats.length < n) rivalStrats.push(DEF_STRATS[rivalStrats.length]);
    rivalStrats = rivalStrats.slice(0, n);
    while (rivalTypes.length < n) rivalTypes.push(rivalTypes.length % 2 ? "start" : "inc");
    rivalTypes = rivalTypes.slice(0, n);
    $("cfg-rivals").innerHTML = rivalStrats.map((k, i) => `<div class="rv" style="border-left-color:${RIVAL_COLS[i]}"><b>Rival ${i + 1}</b><select data-i="${i}">${Object.entries(STRATS).map(([kk, v]) => `<option value="${kk}" ${kk === k ? "selected" : ""}>${v.label}</option>`).join("")}</select>
      <select data-t="${i}"><option value="inc" ${rivalTypes[i] === "inc" ? "selected" : ""}>🏛️ Established incumbent</option><option value="start" ${rivalTypes[i] === "start" ? "selected" : ""}>🚀 Start-up (opens with you)</option></select><small>${STRATS[k].bot}</small></div>`).join("");
    $$("#cfg-rivals select[data-t]").forEach((sel) => sel.addEventListener("change", () => { rivalTypes[+sel.dataset.t] = sel.value; }));
    $$("#cfg-rivals select[data-i]").forEach((sel) => sel.addEventListener("change", () => { rivalStrats[+sel.dataset.i] = sel.value; drawRivals(); }));
  };
  $("cfg-nriv").addEventListener("change", drawRivals); drawRivals();
  $("btn-start").addEventListener("click", () => {
    newGame({
      name: $("cfg-name").value || "Ubuntu Life", capital: +$("cfg-capital").value, overhead: HEAD_OFFICE / 1e6,
      warmup: 0, lives: +$("cfg-lives").value, horizon: +$("cfg-horizon").value,
      dt: +$("cfg-dt").value, anti: $("cfg-anti").value, seed: $("cfg-seed").value, rivals: rivalStrats.slice(), rivalTypes: rivalTypes.slice(),
    });
    $("start").classList.add("hidden"); $("game").classList.remove("hidden");
    bindProduct(); showTab("dash");
    window.scrollTo(0, 0);
  });
}

// ---------- tabs ----------
let tab = "dash";
function showTab(t) {
  tab = t;
  $$("#tabs button[data-tab]").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  $$(".pane").forEach((p) => p.classList.toggle("hidden", p.dataset.pane !== t));
  renderAll();
}

function renderAll() {
  if (!G) return;
  renderTop();
  ({ dash: renderDash, lab: renderLab, ops: renderOps, market: renderMarket, report: renderReport, exp: renderExp, dots: renderDots, events: renderEvents, invest: renderInvest, holders: renderHolders, forecast: renderForecast }[tab])();
}

function renderTop() {
  renderTicker();
  $("tb-name").textContent = G.cfg.name;
  const y = Math.min(G.year, G.cfg.horizon);
  $("tb-clock").textContent = G.over ? `Game over · ${G.cfg.horizon} years` : `Year ${y} of ${G.cfg.horizon}${G.cfg.dt < 1 ? ` · Q${G.q}` : ""}`;
  $("tb-progress").firstElementChild.style.width = pct((G.history.filter((h) => !h.inherited).length + (G.q - 1) / 4) / G.cfg.horizon, 2);
  const V = reservesTotal(), last = G.history[G.history.length - 1];
  $("tb-assets").textContent = fmtR(G.assets);
  $("tb-free").textContent = fmtR(freeOf(V, last ? last.scr : 0));
  $("tb-pols").textContent = fmtN(totalPols());
  const st = statusOf();
  $("tb-status").textContent = { ok: "Active", sup: "Under supervision", ruin: "Ruined" }[st];
  $("tb-status").className = `pill ${st === "ok" ? "" : st}`;
  $("btn-q").classList.toggle("hidden", G.cfg.dt === 1);
  $("btn-q").disabled = $("btn-y").disabled = G.over || G.ruined;
  $("btn-y").textContent = G.cfg.dt === 1 ? "Next year ▸" : G.q === 1 ? "Next year ▸▸" : `Finish year ▸▸`;
}

const played = () => G.history.filter((h) => !h.inherited);

// ---------- dashboard ----------
function renderDash() {
  const last = G.history[G.history.length - 1];
  const st = statusOf();
  let head;
  if (!last) head = "Welcome. Set your price in the <b>Product lab</b>, pick channels in the <b>Market</b>, then press <b>Next quarter</b>.";
  else {
    const ae = (last.A.broker + last.A.direct) / Math.max(last.E.broker + last.E.direct, 1);
    const worst = last.mp.direct < last.mp.broker ? "Direct" : "Broker";
    const wc = worst.toLowerCase();
    const extra = last.A[wc] - last.E[wc];
    head = `Year ${last.year}${last.inherited ? " (inherited)" : ""}: ${worst} channel had <b>${fmtN(Math.abs(extra))} ${extra >= 0 ? "more" : "fewer"} deaths than expected</b>, ${extra >= 0 ? "costing" : "saving"} ${fmtR(Math.abs(last.mp[wc]))}. Overall A/E ${ae.toFixed(2)}, profit ${fmtR(last.profit)}.`;
  }
  if (st === "sup") {
    const s0 = snapshot(), need = Math.max(50e6, Math.ceil((-s0.free * 1.4) / 10e6) * 10e6);
    const d = clamp((need / (need + Math.max(G.assets - s0.V, 1e6))) * 1.25, 0.05, 0.8);
    G.raiseOffer = { need, d };
    head = `⚠️ <b>Under supervision.</b> Free assets are ${fmtR(s0.free)}, so you may not write new business until you recover. <button id="btn-raise" class="small">Raise ${fmtR(need)} from shareholders (gives away ${pct(d, 0)} of the company)</button><br>` + head;
  }
  $("dash-headline").innerHTML = head;
  if ($("btn-raise")) $("btn-raise").addEventListener("click", () => {
    const { need, d } = G.raiseOffer;
    G.assets += need; G.raised += need; G.ownership *= 1 - d;
    addNews(`💰 Rights issue: ${fmtR(need)} raised. The original owners now hold ${pct(G.ownership, 0)} of ${G.cfg.name}.`, true);
    renderAll();
  });
  const prev = G.history[G.history.length - 2];
  const card = (label, val, d) => `<div class="card stat"><small>${label}</small><b>${val}</b>${d ?? ""}</div>`;
  const delta = (a, b, f) => (b == null ? "" : `<span class="delta ${a >= b ? "up" : "down"}">${a >= b ? "▲" : "▼"} ${f(Math.abs(a - b))} vs last year</span>`);
  $("dash-cards").innerHTML = [
    card("Policies in force", fmtN(totalPols()), last && delta(last.end, prev?.end, fmtN)),
    card("Your premium (age 38, R1m)", `${fmtR(fakePremium(G.product, 38, "Male").G)}/yr`),
    card("Last year's profit", last ? fmtR(last.profit) : "—", last && delta(last.profit, prev?.profit, fmtR)),
    card("Mortality profit", last ? fmtR(last.mp.broker + last.mp.direct) : "—"),
    card("Credibility Z", last ? pct(last.Z, 0) : "0%"),
    card("Short rate", pct(G.rate, 2)),
  ].join("");
  const hs = G.history;
  lineChart($("ch-assets"), {
    series: [
      { name: "Assets", color: css("--fg"), pts: hs.map((h, k) => [k + 1, h.assets]) },
      { name: "Reserves", color: css("--rivA"), pts: hs.map((h, k) => [k + 1, h.reserves]) },
      { name: "Reserves + SCR", color: css("--amber"), dash: "4 3", pts: hs.map((h, k) => [k + 1, h.reserves + h.scr]) },
    ], yfmt: (v) => fmtR(v, 0), xlab: hs, legend: true,
  });
  aeChart($("ch-ae-mini"), "count", "all", "cum", false);
  $("news").innerHTML = G.news.map((n) => `<li${n.important ? ' style="font-weight:600"' : ""}><b>${n.when}</b>${n.text}</li>`).join("");
}

// ---------- product lab ----------
const PFIELDS = [["p-term", "term", Number], ["p-sa", "sa", Number], ["p-basis", "basis", String], ["p-m", "m", Number], ["p-i", "i", Number], ["p-I", "I", Number], ["p-e", "e", Number], ["p-f", "f", Number], ["p-c0", "c0", Number], ["p-cr", "cr", Number], ["p-l", "lambda", Number], ["p-age", "age", Number], ["p-sex", "sex", String]];
let bound = false;
function bindProduct() {
  PFIELDS.forEach(([id, key]) => ($(id).value = G.product[key]));
  if (bound) return; bound = true;
  PFIELDS.forEach(([id, key, cast]) => $(id).addEventListener("input", () => {
    let v = cast($(id).value);
    if (key === "c0") v = Math.min(v, commCap(G.product.term));
    G.product[key] = v;
    if (key === "c0") $(id).value = v;
    if (!["age", "sex"].includes(key)) useProject("Reprice level term");
    renderAll();
  }));
  $("ch-broker").addEventListener("change", (e) => {
    if (G.ops.broker !== "live") { e.target.checked = false; showTab("ops"); return; }
    G.channels.broker = e.target.checked; renderAll();
  });
  $("ch-direct").addEventListener("change", (e) => { G.channels.direct = e.target.checked; renderAll(); });
}
function renderLab() {
  const p = G.product;
  const o = G.ops, pcap = pricingCap(o), over = o.projects > pcap;
  $("p-proj").innerHTML = `🏷️ Pricing projects this quarter: <b>${o.projects} of ${pcap}</b> used${o.projectLog.length ? ` (${o.projectLog.join(", ")})` : ""}. Changing a price or basis uses one. Capacity = pricing actuaries${G.q < 4 ? " + valuation actuaries (generalists in Q1–Q3)" : " only: it's Q4, so your valuation actuaries are busy with the year-end valuation"}.` +
    (over ? ` <b class="warnc">Over capacity: in the real game this change would wait until next quarter. Hire a pricing actuary on the Operations tab.</b>` : "");
  $("p-m-out").textContent = p.m.toFixed(2); $("p-i-out").textContent = pct(p.i, 2);
  $("p-c0-out").textContent = pct(p.c0, 0); $("p-cr-out").textContent = pct(p.cr, 1); $("p-l-out").textContent = pct(p.lambda, 0);
  $("p-age-out").textContent = p.age;
  const cap = commCap(p.term);
  $("p-cap").classList.toggle("hidden", p.c0 < cap - 1e-9);
  $("p-cap").textContent = `Initial commission is capped at ${pct(cap, 1)} of the annual premium for a ${p.term}-year term (2018 regulations, to verify).`;
  const r = fakePremium(p);
  $("p-G").textContent = fmtR(r.G);
  $("p-Gm").textContent = `  ≈ ${fmtR(r.G / 12)} a month for ${fmtR(p.sa)} cover`;
  const parts = [["Expected claims", r.claims, "--rivA"], ["Commission", r.comm, "--broker"], ["Expenses", r.expenses, "--muted"], ["Margin", r.margin, "--rivB"]];
  $("p-bar").innerHTML = parts.map(([n, v, c]) => `<div style="flex-grow:${v};background:var(${c})" title="${n}: ${fmtR(v)}"></div>`).join("");
  $("p-bar-legend").innerHTML = parts.map(([n, v, c]) => `<span><i style="background:var(${c})"></i>${n} ${fmtR(v)} (${pct(v / r.G, 0)})</span>`).join("");
  const ages = []; for (let a = 20; a <= 50; a++) ages.push(a);
  lineChart($("ch-prem-age"), {
    series: [
      { name: "You", color: css("--you"), width: 2.5, pts: ages.map((a) => [a, fakePremium(p, a).G]) },
      ...G.rivals.map((rv) => ({ name: rv.name, color: rv.color, pts: ages.map((a) => [a, fakePremium({ ...defaultProduct(), sa: p.sa, term: p.term, sex: p.sex, m: rv.m, lambda: rv.lambda, tilt: rv.tilt }, a).G]) })),
    ], yfmt: (v) => fmtR(v, 0), xfmt: (v) => v, marker: p.age, legend: true,
  });  renderWorkbench();
  renderLabSummary(p, r);
  renderLevers(p); renderGuessRival(p);
  renderShelf();
  if (labType !== "level") renderV2();
}
let labStep = "design", labType = "level";
// ---------- product shelf (v2 preview; every number is a fake toy curve) ----------
const PTYPES = {
  level: { icon: "🛡️", name: "Level term", sub: "the demo product", live: true },
  dec: { icon: "🏠", name: "Bond cover", sub: "decreasing term" },
  funeral: { icon: "⚱️", name: "Funeral cover", sub: "family, small SA" },
  endow: { icon: "🎓", name: "Endowment", sub: "death or maturity" },
  wl: { icon: "♾️", name: "Whole life", sub: "cover for life" },
  ul: { icon: "📈", name: "Unit-linked", sub: "endowment with a fund" },
  annuity: { icon: "👵", name: "Annuity", sub: "income for life", later: true },
  portfolio: { icon: "📊", name: "Portfolio", sub: "all your products" },
};
const shelfOn = { level: true, dec: false, funeral: false, endow: false, wl: false, ul: false, annuity: false };
const v2in = { dec: { loan: 1500000, rate: 0.115, term: 20 }, funeral: { sa: 30000, spouse: 1, kids: 2, parents: 0 }, endow: { sa: 500000, term: 15 }, wl: { sa: 1000000 }, ul: { prem: 1500, alloc: 0.98, bo: 0.05, amc: 0.0125, growth: 0.09, term: 20, sa: 300000 }, annuity: { price: 2000000, age: 65, esc: 0.05 } };
function renderShelf() {
  $("shelf").innerHTML = Object.entries(PTYPES).map(([k, t]) => `<button data-ptype="${k}" class="${k === labType ? "on" : ""}">${t.icon} <b>${t.name}</b>${t.live ? '<em class="live">demo</em>' : k === "portfolio" ? "<em>v2</em>" : t.later ? "<em>v2+</em>" : "<em>v2</em>"}<small>${t.sub}</small></button>`).join("");
  $$("#shelf button").forEach((b) => b.addEventListener("click", () => { labType = b.dataset.ptype; renderLab(); }));
  const lvl = labType === "level";
  $("lab-v2").classList.toggle("hidden", lvl);
  $("lab-steps").classList.toggle("hidden", !lvl); $("lab-sum").classList.toggle("hidden", !lvl);
  $$(".lab-step").forEach((d) => d.classList.toggle("hidden", !lvl || d.dataset.step !== labStep));
}
const sl = (id, label, min, max, step, val, fmt) => `<label class="row">${label} <span><input type="range" data-v2="${id}" min="${min}" max="${max}" step="${step}" value="${val}"> <b>${fmt(val)}</b></span></label>`;
function barChart(svg, bars, yfmt, labs) {
  const W = svg.clientWidth || 600, H = svg.clientHeight || 220, m = { l: 58, r: 10, t: 10, b: 24 };
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const lo = Math.min(0, ...bars.map((b) => b.v)), hi = Math.max(0, ...bars.map((b) => b.v)) || 1;
  const Y = (v) => H - m.b - ((v - lo) / (hi - lo)) * (H - m.t - m.b), bw = (W - m.l - m.r) / bars.length;
  let g = `<g class="grid">`; for (let k = 0; k <= 4; k++) { const v = lo + ((hi - lo) * k) / 4; g += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${m.l - 6}" y="${Y(v) + 4}" text-anchor="end">${yfmt(v)}</text>`; } g += "</g>";
  bars.forEach((b, k) => { const y0 = Y(0), y1 = Y(b.v); g += `<rect x="${m.l + k * bw + bw * 0.15}" y="${Math.min(y0, y1)}" width="${bw * 0.7}" height="${Math.abs(y1 - y0)}" fill="${b.c}" rx="2"><title>${b.t || ""}</title></rect>`; if (labs && (k % Math.ceil(bars.length / 12) === 0)) g += `<text x="${m.l + k * bw + bw / 2}" y="${H - m.b + 15}" text-anchor="middle">${labs(k)}</text>`; });
  svg.innerHTML = g;
}
function renderV2() {
  const t = PTYPES[labType], el = $("lab-v2");
  if (labType === "portfolio") return renderPortfolio();
  const v = v2in[labType], R0 = (x) => fmtR(x), lvl = fakePremium({ ...G.product, manualFactor: 1 }, 38, "Male");
  const head = `<div class="v2-banner">🔭 <b>${t.name}</b> is a <b>${t.later ? "v2+" : "v2"}</b> preview. The demo engine sells level term only, so nothing here changes the game. <label style="float:right"><input type="checkbox" id="v2-shelf" ${shelfOn[labType] ? "checked" : ""}> Put on my shelf</label></div>`;
  let ins = "", out = "", chart = "", note = "", extra = "";
  if (labType === "dec") {
    ins = sl("loan", "Home loan", 300000, 5000000, 50000, v.loan, R0) + sl("rate", "Bond rate", 0.08, 0.16, 0.0025, v.rate, (x) => pct(x, 2)) + sl("term", "Term", 5, 30, 1, v.term, (x) => `${x} yrs`);
    const Gd = lvl.G * (v.loan / G.product.sa) * 0.58 * (v.term / 15) ** 0.3;
    out = `<div class="premium"><small>Annual premium (age 38)</small><b>${R0(Gd)}</b><span class="note"> vs ${R0(lvl.G * v.loan / G.product.sa)} for level cover of the same amount</span></div>`;
    note = "The sum assured follows the outstanding loan, so the bank is paid off if you die. Cheaper than level term because the cover shrinks just as mortality rises. Key risk: banks sell it with the loan, so commission and the bank's own rates squeeze your margin.";
    chart = "Outstanding loan = sum assured";
  } else if (labType === "funeral") {
    ins = sl("sa", "Cover per main member", 5000, 100000, 5000, v.sa, R0) + sl("spouse", "Spouses", 0, 1, 1, v.spouse, (x) => x) + sl("kids", "Children", 0, 6, 1, v.kids, (x) => x) + sl("parents", "Parents / extended", 0, 4, 1, v.parents, (x) => x);
    const pm = (v.sa / 1000) * (2.6 + 1.6 * v.spouse + 0.35 * v.kids + 4.2 * v.parents);
    out = `<div class="premium"><small>Monthly premium</small><b>${R0(pm)}</b><span class="note"> · 6-month waiting period for natural deaths</span></div>`;
    note = "South Africa's biggest life market by policy count. Small sums, monthly cash premiums, high lapses, and the extended family members (parents) are where the anti-selection hides. Expenses per policy matter more than mortality.";
    chart = "Claims by member type (fake)";
  } else if (labType === "endow") {
    ins = sl("sa", "Sum assured (death or maturity)", 100000, 2000000, 50000, v.sa, R0) + sl("term", "Term", 5, 30, 1, v.term, (x) => `${x} yrs`);
    const Ge = v.sa / (v.term * 0.86) * (1 - G.product.i * v.term * 0.03) + lvl.G * v.sa / G.product.sa * 0.3;
    out = `<div class="premium"><small>Annual premium (age 38)</small><b>${R0(Ge)}</b><span class="note"> mostly savings, a little cover</span></div>`;
    note = "Pays the sum assured at death or at maturity, so the reserve climbs all the way to the sum assured. Interest is now the big assumption, not mortality, and surrender values become a promise you must manage.";
    chart = "Reserve per policy (rises to the sum assured)";
  } else if (labType === "wl") {
    ins = sl("sa", "Sum assured", 100000, 5000000, 50000, v.sa, R0);
    const Gw = lvl.G * (v.sa / G.product.sa) * 2.9;
    out = `<div class="premium"><small>Annual premium (age 38, payable for life)</small><b>${R0(Gw)}</b></div>`;
    note = "Cover for life: every policy that stays in force becomes a claim. Pricing depends on lapse rates: if fewer people lapse than you assumed, you pay out more (lapse-supported pricing).";
    chart = "Reserve per policy";
  } else if (labType === "annuity") {
    ins = sl("price", "Purchase price", 500000, 10000000, 100000, v.price, R0) + sl("age", "Age at purchase", 55, 80, 1, v.age, (x) => x) + sl("esc", "Yearly increase", 0, 0.08, 0.01, v.esc, (x) => pct(x, 0));
    const inc = v.price / (13.5 - (v.age - 65) * 0.42) * (1 - v.esc * 4.2) / 12;
    out = `<div class="premium"><small>Monthly income</small><b>${R0(inc)}</b><span class="note"> for life</span></div>`;
    note = "The mirror image of term cover: here you lose money when people live LONGER. Selling annuities alongside term assurance is a natural hedge against a mortality-level surprise.";
    chart = "Survivors out of 1 000 annuitants";
  } else if (labType === "ul") {
    ins = sl("prem", "Premium per month", 300, 10000, 100, v.prem, R0) + sl("alloc", "Allocation rate", 0.85, 1.02, 0.01, v.alloc, (x) => pct(x, 0)) + sl("bo", "Bid-offer spread", 0, 0.06, 0.005, v.bo, (x) => pct(x, 1)) + sl("amc", "Annual management charge", 0.0025, 0.03, 0.0025, v.amc, (x) => pct(x, 2)) + sl("growth", "Expected fund growth", 0.04, 0.14, 0.005, v.growth, (x) => pct(x, 1)) + sl("sa", "Minimum death benefit", 0, 1000000, 50000, v.sa, R0) + sl("term", "Term", 5, 30, 1, v.term, (x) => `${x} yrs`);
    chart = "Unit fund per policy: 5–95% and median";
    note = "The policyholder carries the investment risk in the unit fund. You live off the charges in the non-unit fund: allocation, bid-offer and the AMC, minus your expenses and the extra death cost when the minimum death benefit exceeds the fund.";
  }
  el.innerHTML = head + `<div class="grid2"><div class="card"><h3>${t.icon} ${t.name}: pricing card</h3>${ins}${out}<p class="note">${note}</p></div><div class="card"><h3>${chart}</h3><svg id="ch-v2" class="chart"></svg><div id="v2-extra"></div></div></div>` + (labType === "ul" ? `<div class="grid2"><div class="card"><h3>Non-unit fund cash flows per policy</h3><svg id="ch-nu" class="chart short"></svg><p class="note">Charges taken from the units minus expenses minus the cost of death benefits above the fund value. Red years are a strain (year 1: commission and set-up), green years pay it back. Hover a bar for the charges.</p></div><div class="card"><h3>Profit signature</h3><svg id="ch-ps" class="chart short"></svg><div id="ul-kpi"></div></div></div>` : "");
  $$("[data-v2]").forEach((inp) => inp.addEventListener("input", () => { v[inp.dataset.v2] = +inp.value; renderV2(); }));
  $("v2-shelf").addEventListener("change", (e) => { shelfOn[labType] = e.target.checked; renderShelf(); });
  const ch = $("ch-v2");
  if (labType === "dec") { const pts = []; for (let t2 = 0; t2 <= v.term; t2++) { const i = v.rate, n = v.term; pts.push([t2, v.loan * (1 - Math.pow(1 + i, t2 - n)) / (1 - Math.pow(1 + i, -n))]); } lineChart(ch, { series: [{ name: "Sum assured", color: css("--rivA"), width: 2.5, pts }, { name: "Level term", color: css("--muted"), dash: "4 3", pts: pts.map(([x]) => [x, v.loan]) }], yfmt: (x) => fmtR(x, 0), ymin: 0, xfmt: (x) => `t=${Math.round(x)}`, legend: true }); }
  if (labType === "funeral") barChart(ch, [["Main member", 1, "--rivA"], ["Spouse", 0.8 * v.spouse, "--rivB"], ["Children", 0.15 * v.kids, "--amber"], ["Parents", 1.9 * v.parents, "--accent"]].map(([n, w, cl]) => ({ v: w * v.sa * 0.012, c: css(cl), t: n })), (x) => fmtR(x, 0), (k) => ["Main", "Spouse", "Kids", "Parents"][k]);
  if (labType === "endow" || labType === "wl") { const n = labType === "endow" ? v.term : 62, pts = []; for (let t2 = 0; t2 <= n; t2++) pts.push([t2, labType === "endow" ? v.sa * Math.pow(t2 / n, 1.25) : v.sa * Math.pow(t2 / n, 1.6) * 0.92]); lineChart(ch, { series: [{ name: "Reserve", color: css("--rivA"), width: 2.5, pts }], yfmt: (x) => fmtR(x, 0), ymin: 0, xfmt: (x) => `t=${Math.round(x)}` }); }
  if (labType === "annuity") { const pts = []; let l = 1000; for (let t2 = 0; t2 <= 40; t2++) { pts.push([v.age + t2, l]); l *= 1 - Math.min(1, 0.006 * Math.exp(0.1 * (v.age + t2 - 60))); } lineChart(ch, { series: [{ name: "Expected", color: css("--rivA"), width: 2.5, pts }, { name: "If mortality improves 2%/yr", color: css("--accent"), dash: "4 3", pts: pts.map(([x, y], k) => [x, Math.min(1000, y * Math.pow(1.02, k * 0.9))]) }], yfmt: (x) => Math.round(x), ymin: 0, xfmt: (x) => Math.round(x), legend: true }); }
  if (labType === "ul") renderUL(v);
}
function renderUL(v) {
  const rr = seeded(4242), n = v.term, P = v.prem * 12, paths = [];
  for (let k = 0; k < 200; k++) { let f = 0; const p = [[0, 0]]; for (let t2 = 1; t2 <= n; t2++) { const g = v.growth + 0.15 * ((rr() + rr() + rr() - 1.5) * 1.4); f = (f + P * v.alloc * (1 - v.bo)) * (1 + g) * (1 - v.amc); p.push([t2, Math.max(0, f)]); } paths.push(p); }
  const qt = (t2, pc) => { const a = paths.map((p) => p[t2][1]).sort((x, y) => x - y); return a[Math.floor(pc * (a.length - 1))]; };
  const med = [], band = []; for (let t2 = 0; t2 <= n; t2++) { med.push([t2, qt(t2, 0.5)]); band.push([t2, qt(t2, 0.05), qt(t2, 0.95)]); }
  lineChart($("ch-v2"), { series: [{ name: "Median fund", color: css("--you"), width: 2.5, pts: med, band }, { name: "Premiums paid", color: css("--muted"), dash: "4 3", pts: med.map(([t2]) => [t2, P * t2]) }, { name: "Min death benefit", color: css("--accent"), dash: "2 3", pts: med.map(([t2]) => [t2, v.sa]) }], yfmt: (x) => fmtR(x, 0), ymin: 0, xfmt: (x) => `t=${Math.round(x)}`, legend: true });
  // deterministic non-unit fund on the expected growth path
  let f = 0, inf = 1; const nu = [], chg = [], ps = []; let npv = 0;
  for (let t2 = 1; t2 <= n; t2++) {
    const allocCh = P * (1 - v.alloc), boCh = P * v.alloc * v.bo;
    const fBefore = (f + P * v.alloc * (1 - v.bo)) * (1 + v.growth); const amcCh = fBefore * v.amc; f = fBefore - amcCh;
    const q = 0.0012 * Math.exp(0.085 * (38 + t2 - 40));
    const exp = (t2 === 1 ? 2500 + P * 0.6 * 0.5 : 450 * Math.pow(1.05, t2)) ;
    const deathCost = q * Math.max(0, v.sa - f);
    const cf = allocCh + boCh + amcCh - exp - deathCost;
    chg.push(allocCh + boCh + amcCh); nu.push(cf);
    const ip = inf * cf; ps.push(ip); npv += ip / Math.pow(1.12, t2); inf *= (1 - q) * (1 - (t2 < 4 ? 0.12 : 0.05));
  }
  barChart($("ch-nu"), nu.map((x, k) => ({ v: x, c: css(x < 0 ? "--accent" : "--ok"), t: `charges ${fmtR(chg[k])}, net ${fmtR(x)}` })), (x) => fmtR(x, 0), (k) => `t=${k + 1}`);
  const svg = $("ch-nu"); const W = svg.clientWidth || 600, H = svg.clientHeight || 170;
  lineChart($("ch-ps"), { series: [{ name: "Profit signature", color: css("--rivA"), width: 2.5, pts: ps.map((x, k) => [k + 1, x]) }], yfmt: (x) => fmtR(x, 0), xfmt: (x) => `t=${Math.round(x)}`, refY: 0, dots: true });
  const pay = ps.reduce((a, x, k) => (a.done ? a : { s: a.s + x, k, done: a.s + x > 0 }), { s: 0, k: 0, done: false });
  $("ul-kpi").innerHTML = `<div class="grid2"><div class="qt ${npv < 0 ? "bad" : "good"}"><small>NPV at 12% RDR</small><b>${fmtR(npv)}</b></div><div class="qt"><small>Year-1 strain</small><b>${fmtR(ps[0])}</b></div></div><p class="note">A big first-year strain (commission, set-up) paid back by charges later: the classic unit-linked profit signature. Raise the allocation rate above 100% and watch the strain grow.</p>`;
  void W; void H;
  $("v2-extra").innerHTML = `<p class="note">Median fund at maturity ${fmtR(qt(n, 0.5))} vs ${fmtR(P * n)} paid in. 5–95%: ${fmtR(qt(n, 0.05))} to ${fmtR(qt(n, 0.95))}. Reduction in yield from charges ≈ ${pct(v.amc + v.bo / n * 2 + (1 - v.alloc) / n * 2, 2)} a year.</p>`;
}
function renderPortfolio() {
  const rr = seeded(777), base = Math.max(totalPols(), 3000), lvlG = fakePremium(G.product, 38, "Male").G;
  const rows = Object.keys(shelfOn).filter((k) => shelfOn[k]).map((k) => {
    const sc = { level: [1, lvlG, 0.06, 1], dec: [0.6, lvlG * 0.8, 0.07, 0.7], funeral: [3.5, 2400, 0.12, 0.25], endow: [0.25, 38000, 0.03, 1.6], wl: [0.15, lvlG * 2.9, 0.05, 2.2], ul: [0.3, 18000, 0.04, 0.6], annuity: [0.05, 2000000 / 14, 0.025, 3] }[k];
    const pols = Math.round(base * sc[0] * (0.8 + 0.4 * rr())), prem = pols * sc[1];
    return { k, pols, prem, margin: sc[2] * (0.7 + 0.6 * rr()), cap: prem * sc[3] * 0.3 };
  });
  const tot = rows.reduce((a, r) => a + r.prem, 0) || 1, cols = ["--you", "--rivA", "--rivB", "--amber", "--broker", "--accent", "--muted"];
  const hasAnn = shelfOn.annuity, hasTerm = shelfOn.level || shelfOn.dec || shelfOn.funeral;
  $("lab-v2").innerHTML = `<div class="v2-banner">📊 <b>Portfolio</b> is a <b>v2</b> preview: tick "Put on my shelf" on any product card to add it here. Fake numbers.</div>
    <div class="card"><h3>Premium income by product</h3><div class="pf-bar">${rows.map((r, i) => `<div style="flex-grow:${r.prem};background:var(${cols[i % cols.length]})" title="${PTYPES[r.k].name}"></div>`).join("")}</div>
    <div class="legend">${rows.map((r, i) => `<span><i style="background:var(${cols[i % cols.length]})"></i>${PTYPES[r.k].name} ${pct(r.prem / tot, 0)}</span>`).join("")}</div>
    <div class="pt-wrap"><table class="fin"><tr><th>Product</th><th>Policies</th><th>Premium income</th><th>Profit margin</th><th>Capital used</th></tr>${rows.map((r) => `<tr><td>${PTYPES[r.k].icon} ${PTYPES[r.k].name}</td><td>${fmtN(r.pols)}</td><td>${fmtR(r.prem)}</td><td>${pct(r.margin, 1)}</td><td>${fmtR(r.cap)}</td></tr>`).join("")}</table></div>
    <p class="note">${rows.length < 2 ? "Only level term on the shelf so far. Add products to see diversification." : hasAnn && hasTerm ? "✅ You sell both term cover and annuities: if mortality turns out lighter than expected, annuity losses are partly offset by term profits (a natural hedge), so your capital requirement is lower than the sum of the parts." : "Your products all lose money if people die sooner than expected. An annuity book would offset some of that mortality risk."}</p></div>`;
}
function goalSeek(kind) {
  const p = G.product, mkt = G_rivalsAt({ ...p, age: 38, sex: "Male" }).sort((a, b) => a - b);
  let target = null;
  if (kind === "1") target = mkt[0] - 1; else if (kind === "2") target = mkt.length > 1 ? (mkt[0] + mkt[1]) / 2 : mkt[0] + 1; else if (kind === "avg") target = mkt.reduce((a, b) => a + b, 0) / mkt.length;
  let lam;
  if (kind === "be") lam = 0; else { let lo = -0.3, hi = 0.4; for (let k = 0; k < 40; k++) { const mid = (lo + hi) / 2; if (fakePremium({ ...p, lambda: mid, manualFactor: 1 }, 38, "Male").G < target) lo = mid; else hi = mid; } lam = (lo + hi) / 2; }
  const ok = lam >= 0;
  p.lambda = clamp(lam, 0, 0.3); p.manualOn = false; p.manualFactor = 1; $("p-l").value = p.lambda;
  $("gs-out").innerHTML = ok ? `Done: λ = ${pct(lam, 1)} gets you ${kind === "be" ? "a zero margin" : kind === "avg" ? "the market average" : kind === "1" ? "the cheapest price" : "2nd place"} at ${fmtR(fakePremium(p, 38, "Male").G)} a year.` : `⚠️ You'd need λ = ${pct(lam, 1)}, a negative margin: on your basis you can't get there without losing money on every policy. Set to λ = 0.`;
  renderLab();
}
function renderLevers(p) {
  const fee = +$("lv-fee").value || 0, Gm = fakePremium(p, 38, "Male").G / 12, rate = Math.max(0, (Gm - fee) / (p.sa / 1000));
  $("lv-table").innerHTML = `<tr><th>Sum assured</th><th>Monthly premium</th><th>Per R1 000</th></tr>` + [250000, 500000, 1000000, 3000000].map((sa) => { const pm = fee + rate * sa / 1000; return `<tr><td>${fmtR(sa)}</td><td>${fmtR(pm)}</td><td>R${(pm / (sa / 1000)).toFixed(2)}</td></tr>`; }).join("") + `<tr><td colspan="3" class="note">Rate R${rate.toFixed(3)} per R1 000 + R${fee} fee. The fee covers per-policy expenses, so small policies pay more per R1 000.</td></tr>`;
  const b = +$("lv-broker").value, d = +$("lv-direct").value;
  $("lv-broker-out").textContent = `${b > 0 ? "+" : ""}${b}%`; $("lv-direct-out").textContent = `−${d}%`;
  const reach = clamp(p.c0 / 0.6, 0.05, 1);
  $("lv-reach").innerHTML = `<small class="note">Broker reach from commission c₀ = ${pct(p.c0, 0)}</small><div class="reach"><i style="width:${reach * 100}%"></i></div><p class="note">Higher commission makes brokers push your product (more volume, wealthier clients) but costs margin. Direct is cheaper to sell but reaches a riskier, lower-income crowd.</p>`;
}
function renderGuessRival(p) {
  const live = G.rivals.filter((r) => r.status !== "Ruined");
  if (!$("gr-who").options.length || $("gr-who").options.length !== live.length) $("gr-who").innerHTML = live.map((r, k) => `<option value="${k}">${r.name}</option>`).join("");
  const rv = live[+$("gr-who").value || 0]; if (!rv) return;
  const gm = +$("gr-m").value, gl = +$("gr-l").value; $("gr-m-out").textContent = gm.toFixed(2); $("gr-l-out").textContent = pct(gl, 1);
  const ages = [25, 30, 35, 40, 45, 50], nz = seeded(31 + rv.name.length);
  const obs = ages.map((a) => [a, fakePremium({ ...defaultProduct(), sa: p.sa, term: p.term, sex: p.sex, m: rv.m, lambda: rv.lambda, tilt: rv.tilt }, a).G * (1 + 0.02 * (nz() - 0.5))]);
  const fitA = []; for (let a = 22; a <= 52; a++) fitA.push([a, fakePremium({ ...defaultProduct(), sa: p.sa, term: p.term, sex: p.sex, m: gm, lambda: gl }, a).G]);
  const err = Math.sqrt(obs.reduce((s2, [a, g]) => s2 + Math.pow(fakePremium({ ...defaultProduct(), sa: p.sa, term: p.term, sex: p.sex, m: gm, lambda: gl }, a).G / g - 1, 2), 0) / obs.length);
  lineChart($("ch-gr"), { series: [{ name: `${rv.name} quotes`, color: rv.color, width: 0.01, pts: obs }, { name: "Your guess", color: css("--you"), width: 2, dash: "5 3", pts: fitA }], yfmt: (x) => fmtR(x, 0), xfmt: (x) => x, dots: true, legend: true });
  $("gr-out").innerHTML = `<div class="qt ${err < 0.03 ? "good" : ""}"><small>Fit error</small><b>${pct(err, 1)}</b><span>${err < 0.03 ? "Close fit." : "Keep adjusting."} ${G.over ? `True: m = ${rv.m.toFixed(2)}, λ = ${pct(rv.lambda, 1)}` : "True values revealed when the game ends."}</span></div>`;
}
function renderLabSummary(p, r) {
  const p38 = { ...p, age: 38, sex: "Male" }, G38 = fakePremium(p38).G;
  const rank = rankOf(p38, G38), n = G.rivals.filter((x) => x.status !== "Ruined").length + 1;
  const be = breakEvenM(p, fakePremium(p, 38, "Male").G), ae = experienceAE();
  const box = (l, v, cls = "") => `<div class="${cls}"><small>${l}</small><b>${v}</b></div>`;
  $("lab-sum").innerHTML = box("Premium (38, male)", `${fmtR(G38 / 12)}/m`) + box("Market rank", `${ord(rank)} of ${n}`, rank === 1 ? "good" : rank === n ? "bad" : "") +
    box("Margin λ", pct(p.manualOn ? r.margin / r.G : p.lambda, 1), (p.manualOn ? r.margin / r.G : p.lambda) < 0.02 ? "bad" : "") +
    box("Break-even m", be.toFixed(2), ae && be < ae.ae ? "bad" : "good");
}
function showLabStep(st) {
  labStep = st; labType = "level";
  $$("#lab-steps button").forEach((b) => b.classList.toggle("on", b.dataset.step === st));
  $$(".lab-step").forEach((d) => d.classList.toggle("hidden", d.dataset.step !== st));
  renderLab();
}

// ---------- Actuarial Workbench (fake numbers shaped like the real thing) ----------
const fakeV = (G, t, n) => G * 0.45 * Math.sin((Math.PI * t) / n) * (n / 15); // placeholder reserve hump, NOT a reserve calculation
// fake income model: band ranges (R per month) and toy mortality relativities, for display only
const INC_BANDS = [[2500, 8000], [8000, 15000], [15000, 28000], [28000, 55000], [55000, 160000]];
const INC_REL = [1.45, 1.18, 0.98, 0.78, 0.58];
const INC_W = { broker: [0.03, 0.08, 0.17, 0.32, 0.40], direct: [0.12, 0.22, 0.27, 0.24, 0.15] };
const BAND_COL = ["#d7301f", "#fc8d59", "#e0b04a", "#74add1", "#4575b4"];
const incomeOf = (i) => { const [lo, hi] = INC_BANDS[dots.inc[i] - 1]; const u = ((i * 2654435761) >>> 0) / 4294967296; return Math.round((lo * Math.pow(hi / lo, u)) / 100) * 100; };
const fakeAnnuity = (n) => n * (0.8 - 0.013 * n); // placeholder for ä(x:n), NOT a real annuity
const sens = { mort: 0, int: 0, exp: 0 };
function stressed(p, mort, di, ex) { return { ...p, m: p.m * (1 + mort), i: p.i + di, I: p.I * (1 + ex), e: p.e * (1 + ex), f: p.f * (1 + ex) }; }
function rankOf(p, G) {
  const prices = [G, ...G_rivalsAt(p)].sort((a, b) => a - b);
  return prices.indexOf(G) + 1;
}
function G_rivalsAt(p) { return G.rivals.filter((r) => r.status !== "Ruined").map((r) => fakePremium({ ...defaultProduct(), sa: p.sa, term: p.term, age: p.age, sex: p.sex, m: r.m, lambda: r.lambda, tilt: r.tilt }).G); }
const W = (t) => `<div class="work">${t}</div>`;
const ord = (k) => ["1st", "2nd", "3rd"][k - 1] || `${k}th`;

function renderWhoBuys(p, r) {
  const rivals = G_rivalsAt(p), ref = Math.min(...rivals);
  const cheap = clamp((ref - r.G) / ref, -0.3, 0.3);
  const ch = G.channels, wB = ch.broker ? 0.56 : 0, wD = ch.direct ? 0.44 : 0, tot = wB + wD || 1;
  const inc = [0, 1, 2, 3, 4].map((k) => (wB * INC_W.broker[k] + wD * INC_W.direct[k]) / tot * (1 + cheap * (2 - k) * 0.6));
  const incT = inc.reduce((a, b) => a + b, 0); const incS = inc.map((v) => v / incT);
  const age = [0, 1, 2, 3].map((k) => (wB * AGE_W.broker[k] + wD * AGE_W.direct[k]) / tot * (1 + (k - 1.5) * cheap * 0.5));
  const ageT = age.reduce((a, b) => a + b, 0); const ageS = age.map((v) => v / ageT);
  const relMort = incS.reduce((s, v, k) => s + v * INC_REL[k], 0) * (wD / tot * 1.12 + wB / tot * 0.97) * (1 + Math.max(0, cheap) * 0.5);
  const anti = ANTI[G.cfg.anti] ?? 0.6;
  const mix = (shares, labels, cols) => `<div class="mixbar">${shares.map((v, k) => `<div style="flex:${v};background:${cols[k]}" title="${labels[k]}: ${pct(v, 0)}">${v > 0.09 ? labels[k] : ""}</div>`).join("")}</div>`;
  $("wb-who").innerHTML = `<div class="who">
    <h4>Income band</h4>${mix(incS, ["Band 1", "Band 2", "Band 3", "Band 4", "Band 5"], BAND_COL)}
    <h4>Age</h4>${mix(ageS, AGE_BANDS, ["#9ecae1", "#6baed6", "#3182bd", "#08519c"])}
    <h4>Channel</h4>${mix([wB / tot, wD / tot], ["Broker", "Direct"], [css("--broker"), css("--direct")])}
    <h4>True mortality of these buyers vs the market average</h4>
    <div class="bigstat ${relMort > 1.05 ? "down" : relMort < 0.95 ? "up" : ""}">${relMort.toFixed(2)}×</div>
    <p class="note">${cheap > 0.02 ? `You're ${pct(cheap, 0)} cheaper than the cheapest rival, so you pull in more low-income and older buyers, who are the riskier ones (anti-selection strength: ${G.cfg.anti.toLowerCase()}).` : cheap < -0.02 ? `You're ${pct(-cheap, 0)} dearer than the cheapest rival, so only the keenest buyers come to you: fewer sales, slightly better lives.` : "You're priced with the market, so your mix follows your channels."}</p></div>`
    + W(`relative mortality = Σ_b share_b × M_inc(b) × channel selection × anti-selection(price gap ${pct(cheap, 1)}, κ = ${anti})`);
}
function renderRateCard(p) {
  const ages = [20, 25, 30, 35, 40, 45, 50, 55], terms = [10, 15, 20];
  $("wb-rc-sub").textContent = `(${p.sex.toLowerCase()}, ${fmtR(p.sa)}, R per month)`;
  $("wb-rc").innerHTML = `<tr><th>Age</th>${terms.map((t) => `<th>${t} yrs</th>`).join("")}</tr>` + ages.map((a) => `<tr><th>${a}</th>${terms.map((t) => {
    if (a + t > 65) return `<td style="background:var(--line);color:var(--muted)">—</td>`;
    const pp = { ...p, term: t, age: a }, mine = fakePremium(pp).G;
    const others = G.rivals.filter((r) => r.status !== "Ruined").map((r) => fakePremium({ ...defaultProduct(), sa: p.sa, term: t, age: a, sex: p.sex, m: r.m, lambda: r.lambda, tilt: r.tilt }).G);
    const rank = others.filter((o) => o < mine).length;
    const col = rank === 0 ? "--ok" : rank === others.length ? "--accent" : "--amber";
    return `<td style="background:var(${col})" title="you ${fmtR(mine / 12)} · rivals ${others.map((o) => fmtR(o / 12)).join(", ")}">${Math.round(mine / 12).toLocaleString("en-ZA")}</td>`;
  }).join("")}</tr>`).join("");
}
function renderReserveProfile(p, r) {
  const n = p.term, pts = [], ds = [];
  for (let t = 0; t <= n; t++) { const V = fakeV(r.G, t, n); pts.push([t, V]); ds.push([t, p.sa - V]); }
  $("wb-rv-sub").textContent = `(per policy, age ${p.age} at entry, ${n} yrs)`;
  lineChart($("ch-resv"), { series: [{ name: "ₜV", color: css("--rivA"), width: 2.5, pts }], yfmt: (v) => fmtR(v, 0), ymin: 0, xfmt: (v) => `t=${Math.round(v)}`, dots: true });
  lineChart($("ch-dsar"), { series: [{ name: "S − ₜV", color: css("--accent"), width: 2.5, pts: ds }], yfmt: (v) => fmtR(v, 2), ymin: p.sa * 0.98, ymax: p.sa, xfmt: (v) => `t=${Math.round(v)}` });
}

function autoPremium(p, age = 38, sex = "Male") { return fakePremium({ ...p, manualFactor: 1 }, age, sex); }
function breakEvenM(p, Gtarget) { // m at which the zero-margin premium equals Gtarget (bisection on the fake curve)
  let lo = 0.2, hi = 4;
  for (let k = 0; k < 40; k++) { const mid = (lo + hi) / 2; if (autoPremium({ ...p, m: mid, lambda: 0 }).G < Gtarget) lo = mid; else hi = mid; }
  return (lo + hi) / 2;
}
function experienceAE() {
  const A = G.cum.broker.A + G.cum.direct.A, E = G.cum.broker.E + G.cum.direct.E;
  if (A < 1) return null;
  const ae = A / E, w = 1.96 * Math.sqrt(A) / E, Z = 1 - Math.exp(-A / 450);
  return { A, E, ae, lo: Math.max(0.3, ae - w), hi: ae + w, Z };
}
function renderPricingDesk(p) {
  const auto = autoPremium(p), manual = !!p.manualFactor && p.manualFactor !== 1;
  $("pd-manual").checked = !!p.manualOn;
  $("pd-G").disabled = !p.manualOn;
  if (document.activeElement !== $("pd-G")) $("pd-G").value = Math.round(fakePremium(p, 38, "Male").G);
  const Gnow = fakePremium(p, 38, "Male").G;
  const cost = auto.claims + auto.expenses;
  const commRate = auto.comm / auto.G;
  const margin = (Gnow - cost - Gnow * commRate) / Gnow;
  const beM = breakEvenM(p, Gnow);
  const kpi = (l, v, cls = "") => `<div class="qt ${cls}"><small>${l}</small><b>${v}</b></div>`;
  $("pd-out").innerHTML = `<div class="grid2">${kpi("Implied profit margin", pct(margin, 1), margin < 0 ? "bad" : "good")}${kpi("Break-even basis multiplier", `m = ${beM.toFixed(2)}`, beM < p.m ? "bad" : "good")}</div>
    <p class="note">${p.manualOn ? `At ${fmtR(Gnow)} you break even if true mortality is ${beM.toFixed(2)}× ${BASIS[p.basis].name}. ` : "Tick the box to type your own premium instead of using the equivalence principle. "}${beM < p.m ? "That's below your own basis: you're pricing at a loss even if your basis is right." : ""}</p>`
    + W(`margin = (G − claims − expenses − commission) ÷ G; break-even m solves G<sub>λ=0</sub>(m) = ${fmtR(Gnow)}`);
  const ex = experienceAE();
  const nPol = Math.max(totalPols(), 2000);
  const p95 = auto.G * (1 + 1.645 * Math.sqrt(1 / Math.max(nPol * BASE_Q, 1)) * 1.4);
  const mkt = G_rivalsAt({ ...p, age: 38, sex: "Male" });
  const avg = mkt.reduce((a, b) => a + b, 0) / Math.max(mkt.length, 1);
  const sugg = [
    ["Equivalence principle (your basis + λ)", auto.G, "PV premiums = PV benefits + expenses + margin"],
    ["95% portfolio percentile", p95, `covers claims in 19 years out of 20 for a book of ${fmtN(nPol)}`],
    ["Market average", avg, `${mkt.length} rivals`],
    ...(ex ? [["Credibility-adjusted basis", autoPremium({ ...p, m: p.m * (ex.Z * ex.ae + 1 - ex.Z) }).G, `m = ${(p.m * (ex.Z * ex.ae + 1 - ex.Z)).toFixed(2)} from your data`]] : []),
  ];
  $("pd-sugg").innerHTML = sugg.map(([l, g, note], k) => `<tr><td>${l}<br><small class="note">${note}</small></td><td>${fmtR(g)}</td><td><button class="ghost small" data-sugg="${Math.round(g)}">Use</button></td></tr>`).join("");
  $$("[data-sugg]").forEach((b) => b.addEventListener("click", () => setManual(+b.dataset.sugg)));
  if (!ex) { $("pd-ae").innerHTML = `<p class="note">No deaths yet: play a year to get an A/E interval.</p>`; }
  else {
    const rows = [["Bottom of interval", ex.lo], ["Point estimate", ex.ae], ["Top of interval", ex.hi], ["Credibility blend", ex.Z * ex.ae + 1 - ex.Z]];
    const gs = rows.map(([, f]) => autoPremium({ ...p, m: p.m * f }).G), mx = Math.max(...gs);
    $("pd-ae").innerHTML = `<p>Cumulative A/E <b>${ex.ae.toFixed(2)}</b> (95%: ${ex.lo.toFixed(2)}–${ex.hi.toFixed(2)}) from ${fmtN(ex.A)} deaths.</p>` +
      rows.map(([l, f], k) => `<div class="aeband"><span>${l} <small class="note">m = ${(p.m * f).toFixed(2)}</small></span><div class="bar" style="width:${30 + (70 * (gs[k] - Math.min(...gs))) / Math.max(mx - Math.min(...gs), 1)}%;background:${["#74add1", "var(--you)", "#d7301f", "var(--rivB)"][k]}"></div><span>${fmtR(gs[k])}</span></div>`).join("") +
      `<p class="note">The gap between the top and bottom rows (${fmtR(gs[2] - gs[0])} a year) is the price of not knowing. It narrows as deaths accumulate.</p>`;
  }
  const pts = [], par = [], lvl = ex ? (ex.hi - ex.lo) / 3.92 : 0.06;
  for (let lg = 3; lg <= 6.01; lg += 0.1) { const n = Math.pow(10, lg); pts.push([lg, 1 / Math.sqrt(n * BASE_Q * 1.1)]); par.push([lg, Math.max(0.02, lvl)]); }
  lineChart($("ch-ppr"), { series: [{ name: "Process risk (sd of A/E)", color: css("--rivA"), width: 2.5, pts }, { name: "Parameter risk", color: css("--accent"), width: 2.5, dash: "6 4", pts: par }], yfmt: (v) => pct(v, 0), ymin: 0, xfmt: (v) => { const n = Math.pow(10, v); return n >= 1e6 ? `${(n / 1e6).toFixed(1)}m` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : fmtN(n); }, marker: Math.log10(Math.max(totalPols(), 1000)), legend: true });
}
function setManual(Gtarget) {
  const p = G.product;
  p.manualOn = true;
  p.manualFactor = Gtarget / autoPremium(p).G;
  addNews(`You set your premium by hand: ${fmtR(Gtarget)} a year for the age-38 example.`);
  renderAll();
}

function renderWorkbench() {
  const p = G.product, r = fakePremium(p), n = p.term, x = p.age, a = fakeAnnuity(n);
  renderPricingDesk(p);
  renderWhoBuys(p, r); renderRateCard(p); renderReserveProfile(p, r);
  const sub = `${x}:${n}`;
  $("wb-pv-sub").textContent = `(age ${x} ${p.sex.toLowerCase()}, ${n} yrs, ${fmtR(p.sa)})`;
  const pv = { prem: r.G * a, ben: r.claims * a, exp: r.expenses * a, comm: r.comm * a, marg: r.margin * a };
  const parts = [["Benefits", pv.ben, "--rivA"], ["Expenses", pv.exp, "--muted"], ["Commission", pv.comm, "--broker"], ["Margin", pv.marg, "--rivB"]];
  $("wb-pv").innerHTML =
    `<div class="pvrow"><b>PV premiums</b><div class="pvstack"><div style="flex:1;background:var(--you)"></div></div><span>${fmtR(pv.prem)}</span></div>` +
    W(`= G · ä<sub>${sub}</sub> = ${fmtR(r.G)} × ${a.toFixed(3)} ▢`) +
    `<div class="pvrow"><b>PV outgo + margin</b><div class="pvstack">${parts.map(([nm, v, c]) => `<div title="${nm} ${fmtR(v)}" style="flex-grow:${v};background:var(${c})"></div>`).join("")}</div><span>${fmtR(pv.ben + pv.exp + pv.comm + pv.marg)}</span></div>` +
    parts.map(([nm, v, c]) => `<div class="pvrow"><span style="text-align:left"><i class="sw" style="background:var(${c})"></i>${nm}</span><span></span><span>${fmtR(v)}</span></div>` +
      W({ Benefits: `= S · A¹<sub>${sub}</sub> = ${fmtR(p.sa)} × ▢`, Expenses: `= I + e(ä − 1) + f · A¹ = ${p.I} + ${p.e} × (${a.toFixed(3)} − 1) + ${p.f} × ▢`, Commission: `= c₀G + cᵣG(ä − 1) = ${pct(p.c0, 0)} × G + ${pct(p.cr, 1)} × G × ${(a - 1).toFixed(3)}`, Margin: `= λ · G · ä = ${pct(p.lambda, 0)} × ${fmtR(pv.prem)}` }[nm])).join("");
  const num = pv.ben + pv.exp, den = num / r.G;
  $("wb-deriv").innerHTML = `
    <li>PV of the death benefit: S · A¹<sub>${sub}</sub> = <b>${fmtR(pv.ben)}</b>${W(`A¹<sub>${sub}</sub> = Σ v<sup>k+1</sup> · ₖpₓ · q<sub>x+k</sub>, k = 0 … ${n - 1}, on ${BASIS[p.basis].name} × ${p.m.toFixed(2)} at i = ${pct(p.i, 2)}`)}</li>
    <li>Add the PV of expenses: I + e(ä − 1) + f · A¹ = <b>${fmtR(pv.exp)}</b>${W(`ä<sub>${sub}</sub> = Σ vᵏ · ₖpₓ = ${a.toFixed(3)} (placeholder)`)}</li>
    <li>Numerator = <b>${fmtR(num)}</b></li>
    <li>Denominator: ä(1 − λ) − c₀ − cᵣ(ä − 1) = <b>${den.toFixed(3)}</b>${W(`the premium-related loadings come off the annuity, so G appears on both sides and we solve for it`)}</li>
    <li>G = numerator ÷ denominator = <b>${fmtR(r.G)}</b> a year, or ${fmtR(r.G / 12)} a month</li>`;

  // sensitivity
  $("sv-mort-out").textContent = `${sens.mort >= 0 ? "+" : ""}${sens.mort}%`;
  $("sv-int-out").textContent = `${sens.int >= 0 ? "+" : ""}${sens.int} pp`;
  $("sv-exp-out").textContent = `${sens.exp >= 0 ? "+" : ""}${sens.exp}%`;
  const q = stressed(p, sens.mort / 100, sens.int / 100, sens.exp / 100), rs = fakePremium(q);
  const keepMargin = (r.G - rs.claims - rs.expenses - r.comm) / r.G;
  const rankBase = rankOf(p, r.G), rankNew = rankOf(p, rs.G);
  const book = 10000;
  $("sv-table").innerHTML = `<tr><th></th><th>Base</th><th>Scenario</th></tr>
    <tr><td>Premium if you reprice</td><td>${fmtR(r.G)}</td><td>${fmtR(rs.G)} <small class="${rs.G > r.G ? "down" : "up"}">${rs.G >= r.G ? "+" : "−"}${pct(Math.abs(rs.G / r.G - 1), 1)}</small></td></tr>
    <tr><td>Market rank if you reprice</td><td>${ord(rankBase)} of ${G_rivalsAt(p).length + 1}</td><td class="${rankNew > rankBase ? "neg" : ""}">${ord(rankNew)} of ${G_rivalsAt(p).length + 1}</td></tr>
    <tr><td>Profit margin if you keep your price</td><td>${pct(p.lambda, 1)}</td><td class="${keepMargin < 0 ? "neg" : ""}">${pct(keepMargin, 1)}</td></tr>
    <tr class="tot"><td>Profit a year per ${fmtN(book)} policies (keep price)</td><td>${fmtR(p.lambda * r.G * book)}</td><td class="${keepMargin < 0 ? "neg" : ""}">${fmtR(keepMargin * r.G * book)}</td></tr>`
    + `<tr><td colspan="3">${W(`scenario basis: m = ${q.m.toFixed(2)}, i = ${pct(q.i, 2)}, I/e/f × ${(1 + sens.exp / 100).toFixed(2)}; margin = (G − claims′ − expenses′ − commission) ÷ G`)}</td></tr>`;
  const tor = [
    ["Mortality ±10%", fakePremium(stressed(p, -0.1, 0, 0)).G, fakePremium(stressed(p, 0.1, 0, 0)).G],
    ["Interest ∓1pp", fakePremium(stressed(p, 0, 0.01, 0)).G, fakePremium(stressed(p, 0, -0.01, 0)).G],
    ["Expenses ±10%", fakePremium(stressed(p, 0, 0, -0.1)).G, fakePremium(stressed(p, 0, 0, 0.1)).G],
    ["Margin λ ±2pp", fakePremium({ ...p, lambda: Math.max(0, p.lambda - 0.02) }).G, fakePremium({ ...p, lambda: p.lambda + 0.02 }).G],
  ].sort((A, B) => Math.abs(B[2] - B[1]) - Math.abs(A[2] - A[1]));
  const mx = Math.max(...tor.map((t) => Math.max(Math.abs(t[1] - r.G), Math.abs(t[2] - r.G)))) || 1;
  $("sv-tornado").innerHTML = tor.map(([nm, lo, hi]) => {
    const l = 50 - (Math.abs(r.G - lo) / mx) * 48, w = 50 - l, w2 = (Math.abs(hi - r.G) / mx) * 48;
    return `<div class="tor"><span>${nm}</span><div class="track"><i style="left:${l}%;width:${w}%;background:var(--rivB)"></i><i style="left:50%;width:${w2}%;background:var(--accent)"></i><span class="mid"></span></div></div>` + W(`${fmtR(lo)} ← ${fmtR(r.G)} → ${fmtR(hi)}`);
  }).join("");

  // profit test (toy cash flows; shape only)
  const rdr = +$("pt-rdr").value; $("pt-rdr-out").textContent = pct(rdr, 1);
  let inforce = 1, npv = 0, pvPrem = 0, cum = 0, breakeven = null, Vprev = 0;
  const rows = [];
  for (let t = 1; t <= n; t++) {
    const qt = Math.min(0.5, fakeQ(x + t - 1, p.sex, p.basis, p.m));
    const lapse = t === 1 ? 0.12 : t === 2 ? 0.09 : 0.06;
    const V = fakeV(r.G, t, n); // fake reserve hump
    const exp = t === 1 ? p.I : p.e, comm = (t === 1 ? p.c0 : p.cr) * r.G;
    const interest = (Vprev + r.G - exp - comm) * p.i;
    const claims = qt * (p.sa + p.f);
    const dV = (1 - qt) * (1 - lapse) * V - Vprev;
    const profit = r.G - exp - comm + interest - claims - dV;
    const disc = Math.pow(1 + rdr, -t);
    const pv_ = profit * inforce * disc;
    npv += pv_; pvPrem += r.G * inforce * Math.pow(1 + rdr, -(t - 1)); cum += pv_;
    if (breakeven == null && cum >= 0) breakeven = t;
    rows.push({ t, prem: r.G, exp: exp + comm, claims, interest, dV, profit, inforce, pv_ });
    inforce *= (1 - qt) * (1 - lapse); Vprev = V;
  }
  const kpi = (l, v, cls = "") => `<div class="qt ${cls}"><small>${l}</small><b>${v}</b></div>`;
  $("pt-kpis").innerHTML = kpi("NPV per policy", fmtR(npv), npv < 0 ? "bad" : "good") + kpi("Profit margin (NPV ÷ PV premiums)", pct(npv / pvPrem, 1), npv < 0 ? "bad" : "good") + kpi("Discounted payback", breakeven ? `year ${breakeven}` : "never", breakeven ? "" : "bad") + kpi("New business strain (yr 1)", fmtR(rows[0].profit), "bad");
  $("pt-table").innerHTML = `<tr><th>Year</th><th>Premium</th><th>Expenses + comm.</th><th>Exp. claims</th><th>Interest</th><th>Reserve incr.</th><th>Profit / policy</th><th>In force ₜ₋₁p</th><th>PV profit</th></tr>` +
    rows.map((o) => `<tr><td>${o.t}</td><td>${fmtR(o.prem)}</td><td>${fmtR(-o.exp)}</td><td>${fmtR(-o.claims)}</td><td>${fmtR(o.interest)}</td><td>${fmtR(-o.dV)}</td><td class="${o.profit < 0 ? "neg" : ""}">${fmtR(o.profit)}</td><td>${o.inforce.toFixed(3)}</td><td class="${o.pv_ < 0 ? "neg" : ""}">${fmtR(o.pv_)}</td></tr>`).join("") +
    `<tr><td colspan="9">${W(`profit₁ = P − I − c₀P + i(P − I − c₀P) − q·(S + f) − (p·₁V − ₀V) = ${fmtR(rows[0].prem)} − ${fmtR(rows[0].exp)} + ${fmtR(rows[0].interest)} − ${fmtR(rows[0].claims)} − ${fmtR(rows[0].dV)} = ${fmtR(rows[0].profit)}; NPV = Σ profitₜ · ₜ₋₁p · (1 + RDR)⁻ᵗ`)}</td></tr>`;
}

function showMaths() {
  const p = G.product, r = fakePremium(p), n = p.term, x = p.age;
  const N = (v) => `<span class="num">${v}</span>`;
  const sub = `${x}:${n}`;
  modal(`<h2>Show me the maths</h2>
  <p class="note warn">In the real game every number below comes from Devon's engine (A213 notation, your inputs substituted). In this mockup the EPVs are blank boxes ▢ and the premium is a fake curve.</p>
  <h3>Equivalence principle, gross premium</h3>
  <div class="maths">
    G · ä<sub>${sub}</sub> = S · A¹<sub>${sub}</sub> + I + e · (ä<sub>${sub}</sub> − 1) + c₀ · G + cᵣ · G · (ä<sub>${sub}</sub> − 1) + f · A¹<sub>${sub}</sub> + λ · G · ä<sub>${sub}</sub><br>
    with S = ${N(fmtR(p.sa))}, I = ${N("R" + p.I)}, e = ${N("R" + p.e)}, f = ${N("R" + p.f)}, c₀ = ${N(pct(p.c0, 0))}, cᵣ = ${N(pct(p.cr, 1))}, λ = ${N(pct(p.lambda, 0))}<br>
    ä<sub>${sub}</sub> = ▢ &nbsp; A¹<sub>${sub}</sub> = ▢ &nbsp; on ${BASIS[p.basis].name} × ${N(p.m.toFixed(2))} at i = ${N(pct(p.i, 2))}<br>
    ⇒ G = ${N(fmtR(r.G))} <small>(fake)</small>
  </div>
  <h3>Where it comes from</h3>
  <p>Premiums in = claims + expenses + commission + profit out, in expected present value terms. The annuity ä values the stream of premiums; A¹ values the death benefit. A step-by-step derivation, with each EPV expanded as a sum over ₖpₓ · qₓ₊ₖ · vᵏ⁺¹, would sit here.</p>`);
}

// ---------- market ----------
function renderMarket() {
  $("ch-broker").disabled = G.ops.broker !== "live";
  $("ch-broker").parentElement.title = G.ops.broker === "live" ? "" : "Sign broker agreements on the Operations tab first";
  $("ch-broker").checked = G.channels.broker; $("ch-direct").checked = G.channels.direct;
  const p = G.product;
  $("mk-age").textContent = `(age ${p.age} ${p.sex.toLowerCase()}, ${fmtR(p.sa)}, ${p.term} yrs)`;
  const rows = [{ name: G.cfg.name + " (you)", g: fakePremium(p).G, c: "--you" }, ...G.rivals.map((r) => ({ name: r.name, g: fakePremium({ ...defaultProduct(), sa: p.sa, term: p.term, age: p.age, sex: p.sex, m: r.m, lambda: r.lambda, tilt: r.tilt }).G, c: r.color }))];
  const mx = Math.max(...rows.map((r) => r.g));
  const cheapest = Math.min(...rows.map((r) => r.g));
  $("mk-prices").innerHTML = rows.map((r) => `<div class="hb"><b>${r.name}</b><div style="width:${(r.g / mx) * 100}%;background:${r.c.startsWith("--") ? `var(${r.c})` : r.c}"></div><span>${fmtR(r.g)}${r.g === cheapest ? " ✓" : ""}</span></div>`).join("");
  const last = G.history[G.history.length - 1];
  const sh = G.shareHist[G.shareHist.length - 1] || [0, 0, 0];
  const myAE = (G.cum.broker.A + G.cum.direct.A) / Math.max(G.cum.broker.E + G.cum.direct.E, 1);
  $("mk-table").innerHTML = `<tr><th>Insurer</th><th>Strategy</th><th>Policies</th><th>NB share last yr</th><th>Cum. A/E</th><th>Status</th></tr>` +
    `<tr><td><b>${G.cfg.name}</b></td><td style="text-align:left">You</td><td>${fmtN(totalPols())}</td><td>${pct(sh[0] ?? 0, 0)}</td><td>${last ? myAE.toFixed(2) : "—"}</td><td>${{ ok: "Active", sup: "Supervision", ruin: "Ruined" }[statusOf()]}</td></tr>` +
    G.rivals.map((r, k) => `<tr><td>${r.name}${r.startup ? " 🚀" : ""}</td><td style="text-align:left" class="note">${r.bot}</td><td>${fmtN(r.pols)}</td><td>${pct(sh[k + 1] ?? 0, 0)}</td><td>${r.cumE > 50 ? (r.cumA / r.cumE).toFixed(2) : "—"}</td><td>${r.status}</td></tr>`).join("");
  const colors = [css("--you"), ...G.rivals.map((r) => r.color)];
  lineChart($("ch-share"), {
    series: [G.cfg.name, ...G.rivals.map((r) => r.name)].map((name, k) => ({ name, color: colors[k], width: k ? 1.5 : 2.5, pts: G.shareHist.map((s, y) => [y + 1, s[k]]) })),
    yfmt: (v) => pct(v, 0), ymin: 0, xlab: G.history, legend: true,
  });
}

// ---------- year-end report ----------
let reportYear = null;
function renderReport() {
  const hs = G.history;
  $("rp-empty").classList.toggle("hidden", hs.length > 0);
  const sel = $("rp-year");
  sel.innerHTML = hs.map((h, k) => `<option value="${k}">Year ${yearLabel(k)}</option>`).join("");
  if (!hs.length) { $("rp-body").innerHTML = ""; return; }
  if (reportYear == null || reportYear >= hs.length) reportYear = hs.length - 1;
  sel.value = reportYear;
  $("rp-body").innerHTML = reportHTML(hs[reportYear]);
  bindReportMaths();
}
function yearLabel(k) {
  const inh = G.history.filter((h) => h.inherited).length;
  return k < inh ? `${k - inh + 1} (inherited)` : `${k - inh + 1}`;
}
function reportHTML(r) {
  const s = (o) => o.broker + o.direct;
  const row = (l, v, cls = "") => `<tr class="${cls}"><td class="${cls === "sub" ? "sub" : ""}">${l}</td><td class="${v < 0 ? "neg" : ""}">${typeof v === "number" ? fmtR(v) : v}</td></tr>`;
  const ae = s(r.A) / Math.max(s(r.E), 1);
  const k = G.history.indexOf(r);
  return `
  <div class="headline">Annual report of <b>${G.cfg.name}</b>, year ${yearLabel(k)}. Profit <b>${fmtR(r.profit)}</b>; ${fmtN(s(r.A))} death claims against ${fmtN(s(r.E))} expected on your basis (A/E ${ae.toFixed(2)}).</div>
  <div class="rp-grid">
    <div class="card"><h3>Policies</h3><table class="fin">
      <tr><th></th><th>Broker</th><th>Direct</th><th>Total</th></tr>
      <tr><td>In force at start</td><td colspan="2"></td><td>${fmtN(r.start)}</td></tr>
      <tr><td>New business</td><td>${fmtN(r.nb.broker)}</td><td>${fmtN(r.nb.direct)}</td><td>${fmtN(s(r.nb))}</td></tr>
      <tr><td>Deaths</td><td>${fmtN(r.A.broker)}</td><td>${fmtN(r.A.direct)}</td><td>${fmtN(s(r.A))}</td></tr>
      <tr><td>Lapses</td><td>${fmtN(r.lapses.broker)}</td><td>${fmtN(r.lapses.direct)}</td><td>${fmtN(s(r.lapses))}</td></tr>
      <tr><td>Expiries</td><td>${fmtN(r.expiries.broker)}</td><td>${fmtN(r.expiries.direct)}</td><td>${fmtN(s(r.expiries))}</td></tr>
      <tr class="tot"><td>In force at end</td><td colspan="2"></td><td>${fmtN(r.end)}</td></tr></table></div>
    <div class="card"><h3>Revenue account</h3><table class="fin">
      ${row("Premiums", r.premiums)}${row("Investment income", r.interest)}${row("Death claims", -r.claims)}${row("Commission", -r.commission)}
      ${row("Expenses (initial, renewal, claim, marketing)", -r.expenses)}${row("Fixed overhead", -r.overhead)}${row("Increase in reserves", -r.dV)}${r.lossRec ? row("Loss recognition (deficiency reserve)", -r.lossRec) : ""}
      ${r.pbt != null ? row("Profit before tax", r.pbt) + row(`Tax at 27%${r.lossUsed ? ` (after using ${fmtR(r.lossUsed)} of past losses)` : ""}`, -r.tax) : ""}
      ${row("Profit for the year", r.profit, "tot")}</table>
      ${r.lossCF ? `<p class="note">Assessed loss carried forward: ${fmtR(r.lossCF)}. Early losses from new business strain shield future profits from tax, but only up to 80% of each year's profit (or R1m if more).</p>` : ""}</div>
    <div class="card"><h3>Balance sheet (end of year)</h3><table class="fin">
      ${row("Assets", r.assets)}${row("Net premium reserves", -(r.reserves - (r.defRes || 0)))}${r.defRes ? row("Deficiency reserve (loss recognition)", -r.defRes) : ""}${row("Capital requirement (SCR proxy, 1-in-200)", -r.scr)}
      ${r.scrP ? `<tr><td class="sub">mortality volatility ${fmtR(r.scrP.mort)} · catastrophe ${fmtR(r.scrP.cat)} · mass lapse ${fmtR(r.scrP.lapse)} · expenses ${fmtR(r.scrP.exp)}</td><td></td></tr>` : ""}
      ${row("Free assets", r.free, "tot")}</table>
      <p class="note"><b>Not SAM or IFRS 17: a teaching proxy.</b></p></div>
    <div class="card"><h3>Death strain <button class="ghost small" id="rp-maths">∑ maths</button></h3><table class="fin">
      <tr><th></th><th>Broker</th><th>Direct</th><th>Total</th></tr>
      <tr><td>Expected death strain (EDS)</td><td>${fmtR(r.eds.broker)}</td><td>${fmtR(r.eds.direct)}</td><td>${fmtR(s(r.eds))}</td></tr>
      <tr><td>Actual death strain (ADS)</td><td>${fmtR(r.ads.broker)}</td><td>${fmtR(r.ads.direct)}</td><td>${fmtR(s(r.ads))}</td></tr>
      <tr class="tot"><td>Mortality profit</td><td class="${r.mp.broker < 0 ? "neg" : ""}">${fmtR(r.mp.broker)}</td><td class="${r.mp.direct < 0 ? "neg" : ""}">${fmtR(r.mp.direct)}</td><td class="${s(r.mp) < 0 ? "neg" : ""}">${fmtR(s(r.mp))}</td></tr>
      </table>
      <p>Death strain at risk (DSAR) at year end: <b>${fmtR(r.dsar)}</b></p>
      <p class="note">DSAR = what you'd lose if everyone died tomorrow, over and above reserves. Mortality profit = expected minus actual death strain.</p></div>
  </div>
  ${r.quarters && r.quarters.length > 1 ? `<div class="card"><h3>Quarter by quarter</h3><table class="fin">
    <tr><th>Quarter</th><th>New policies</th><th>Deaths</th><th>A/E</th><th>Claims</th><th>Lapses</th><th>Profit</th><th>Cover ratio</th></tr>
    ${r.quarters.map((q) => `<tr><td>${q.label.split(" · ")[0]}</td><td>${fmtN(s(q.nb))}</td><td>${fmtN(s(q.A))}</td><td>${(s(q.A) / Math.max(s(q.E), 1e-9)).toFixed(2)}</td><td>${fmtR(q.claims)}</td><td>${fmtN(s(q.lapses))}</td><td class="${q.profit < 0 ? "neg" : ""}">${fmtR(q.profit)}</td><td>${q.after.cover.toFixed(2)}×</td></tr>`).join("")}
  </table><p class="note">Quarterly A/E is noisy: a handful of deaths either way swings it. That's why the Experience lab uses cumulative data.</p></div>` : ""}`;
}
function bindReportMaths() {
  const b = $("rp-maths"); if (!b) return;
  b.addEventListener("click", () => {
    const r = G.history[reportYear];
    modal(`<h2>Show me the maths: mortality profit</h2>
      <p class="note warn">Mockup: the formulas are what the real screen will show; the numbers are fake.</p>
      <div class="maths">
        DSAR<sub>t</sub> = Σ (S − ₜ₊₁V) over policies in force<br>
        EDS = Σ q<sub>x+t</sub> · (S − ₜ₊₁V) &nbsp;&nbsp; (q from <i>your</i> basis)<br>
        ADS = Σ over deaths (S − ₜ₊₁V)<br>
        Mortality profit = EDS − ADS = <span class="num">${fmtR(r.eds.broker + r.eds.direct)}</span> − <span class="num">${fmtR(r.ads.broker + r.ads.direct)}</span> = <span class="num">${fmtR(r.mp.broker + r.mp.direct)}</span>
      </div>
      <p>A negative mortality profit means more death strain than your basis allowed for: either bad luck, or your basis is too light. The Experience lab helps you tell which.</p>`);
  });
}
function showYearEnd(r) {
  reportYear = G.history.indexOf(r);
  modal(`<h2>📒 Year ${yearLabel(reportYear)} complete</h2>${reportHTML(r)}<p><button id="ye-exp">Go to the Experience lab →</button> <button class="ghost" id="ye-close">Keep playing</button></p>`);
  bindReportMaths();
  $("ye-exp").addEventListener("click", () => { closeModal(); showTab("exp"); });
  $("ye-close").addEventListener("click", closeModal);
}

// ---------- experience lab ----------
const ex = { basis: "count", ch: "all", cum: "cum" };
function aeSeries(basis, ch, mode) {
  return G.history.map((h, k) => {
    const pickCh = (o) => (ch === "all" ? o.broker + o.direct : o[ch]);
    let A, E;
    if (mode === "cum") {
      const c = h.cum; const get = (f) => (ch === "all" ? c.broker[f] + c.direct[f] : c[ch][f]);
      A = get(basis === "count" ? "A" : "Aamt"); E = get(basis === "count" ? "E" : "Eamt"); var deaths = get("A");
    } else {
      A = pickCh(basis === "count" ? h.A : h.Aamt); E = pickCh(basis === "count" ? h.E : h.Eamt); var deaths = pickCh(h.A);
    }
    const ae = A / Math.max(E, 1e-9);
    const w = (1.96 / Math.sqrt(Math.max(deaths, 1))) * ae * (basis === "amount" ? 1.4 : 1); // fake band width
    return { x: k + 1, ae, lo: Math.max(0, ae - w), hi: ae + w, inherited: h.inherited };
  });
}
function aeChart(svg, basis, ch, mode, big) {
  const s = aeSeries(basis, ch, mode);
  lineChart(svg, {
    series: [{ name: "A/E", color: css("--you"), width: 2.5, pts: s.map((p) => [p.x, p.ae]), band: s.map((p) => [p.x, p.lo, p.hi]) }],
    yfmt: (v) => v.toFixed(2), refY: 1, xlab: G.history, ymin: 0.4, ymax: 2.0, dots: big,
  });
}
// ---------- export / upload / graduation tests (fake) ----------
function download(name, text) {
  const blob = new Blob([text], { type: "text/csv" }), url = URL.createObjectURL(blob), el = document.createElement("a");
  el.href = url; el.download = name; document.body.appendChild(el); el.click(); el.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const qLabel = (k) => `${2027 + Math.floor(k / 4)}Q${(k % 4) + 1}`;
function fakePolicyCSV() {
  const rr = seeded(G.history.length * 31 + 7); // separate stream: exporting never changes the game
  const nowQ = G.history.filter((x) => !x.inherited).length * 4 + G.q - 1;
  const deaths = G.cum.broker.A + G.cum.direct.A;
  const n = Math.min(5000, Math.round(totalPols() + deaths * 3 + 10));
  const pDeath = Math.min(0.5, deaths / Math.max(n, 1)), rows = ["policy_id,sex,entry_age,income_band,channel,sum_assured,entry_quarter,exit_quarter,exit_reason"];
  for (let k = 0; k < n; k++) {
    const entry = Math.floor(rr() * Math.max(nowQ, 1)), age = 20 + Math.floor(rr() * 36), ch = rr() < 0.56 ? "broker" : "direct";
    const band = 1 + Math.min(4, Math.floor(rr() * 5 * (ch === "broker" ? 0.6 : 1) + (ch === "broker" ? 2 : 0)));
    const u = rr();
    let reason = "in_force", exit = "";
    if (u < pDeath) { reason = "death"; exit = qLabel(entry + Math.floor(rr() * Math.max(nowQ - entry, 1))); }
    else if (u < pDeath + 0.22) { reason = "lapse"; exit = qLabel(entry + 1 + Math.floor(rr() * Math.max(nowQ - entry - 1, 1))); }
    else if (entry + G.product.term * 4 < nowQ) { reason = "expiry"; exit = qLabel(entry + G.product.term * 4); }
    rows.push([`P${String(100000 + k)}`, rr() < 0.55 ? "M" : "F", age, band, ch, Math.round(G.product.sa * Math.exp(0.5 * (rr() - 0.5)) / 50000) * 50000, qLabel(entry), exit, reason].join(","));
  }
  return rows.join("\n");
}
const DATA_DICT = `field,meaning
policy_id,anonymous policy number
sex,M or F
entry_age,age last birthday when the policy started
income_band,1 (lowest) to 5 (highest)
channel,broker or direct
sum_assured,rand paid on death
entry_quarter,quarter the policy started (cover from the start of the quarter)
exit_quarter,quarter the policy left (blank if still in force)
exit_reason,death / lapse / expiry / in_force (censored at the valuation date)`;
let uploaded = null;
function parseTable(text) {
  const checks = [], lines = text.trim().split(/\r?\n/);
  const head = lines[0].toLowerCase().replace(/\s/g, "");
  const ok = (good, msg) => checks.push([good, msg]);
  ok(/^age,q(x)?$/.test(head), `Header is "age,qx" (found "${lines[0].slice(0, 30)}")`);
  const rows = lines.slice(1).map((l) => l.split(",").map(Number)).filter((r) => r.length >= 2 && !isNaN(r[0]));
  ok(rows.length > 0, `${rows.length} rows read`);
  const ages = rows.map((r) => r[0]), qs = rows.map((r) => r[1]);
  ok(qs.every((q) => q >= 0 && q <= 1), "Every qx is between 0 and 1");
  ok(Math.min(...ages) <= 18 && Math.max(...ages) >= 65, `Covers the game's ages 18–65 (yours: ${Math.min(...ages)}–${Math.max(...ages)})`);
  ok(ages.every((a, k) => k === 0 || a === ages[k - 1] + 1), "Ages are whole numbers with no gaps");
  const dips = qs.filter((q, k) => k > 0 && ages[k] > 30 && q < qs[k - 1]).length;
  checks.push([dips === 0 ? true : "warn", dips === 0 ? "qx rises with age after 30" : `qx falls with age in ${dips} place(s) after 30: is that real?`]);
  return { rows, checks, valid: checks.every((c) => c[0] !== false) };
}
function sampleTable() {
  const rows = ["age,qx"]; for (let a = 15; a <= 70; a++) rows.push(`${a},${(0.0006 * Math.exp(0.085 * (a - 20)) * 1.1).toFixed(6)}`); return rows.join("\n");
}
function showUpload(text, name) {
  uploaded = parseTable(text); uploaded.name = name;
  $("up-checks").innerHTML = uploaded.checks.map(([g, m]) => `<li>${g === true ? "✅" : g === "warn" ? "⚠️" : "❌"} ${m}</li>`).join("") + `<li class="note">${uploaded.valid ? `${name} passed validation.` : "Fix the ❌ items and upload again."}</li>`;
  $("up-actions").classList.toggle("hidden", !uploaded.valid);
  $("grad-card").classList.toggle("hidden", !uploaded.valid);
  if (uploaded.valid) renderGradTests();
}
function renderGradTests() {
  const rr = seeded(uploaded.rows.length * 101 + G.history.length);
  const ages = []; for (let a = 20; a <= 64; a++) ages.push(a);
  const zs = ages.map(() => (rr() + rr() + rr() - 1.5) * 1.9 + (rr() < 0.1 ? 1.2 : 0));
  const T = (name, stat, pval, plain) => [name, stat, pval, plain];
  const pass = (p) => p > 0.05;
  const tests = [
    T("χ² goodness of fit", `χ² = ${(ages.length * (0.85 + rr() * 0.6)).toFixed(1)}, df = ${ages.length - 3}`, rr() * 0.6 + 0.02, "Overall, are the deviations too big for chance?"),
    T("Individual standardised deviations", `${zs.filter((z) => Math.abs(z) > 2).length} of ${ages.length} beyond ±2 (expect ~${Math.round(ages.length * 0.046)})`, rr() * 0.7 + 0.03, "Any single age badly off?"),
    T("Signs test", `${zs.filter((z) => z > 0).length} positive of ${ages.length}`, rr() * 0.8 + 0.1, "Is the table too high or too low overall?"),
    T("Cumulative deviations", `z = ${((rr() - 0.5) * 3).toFixed(2)}`, rr() * 0.8 + 0.05, "Does it reproduce the total number of deaths?"),
    T("Grouping of signs", `${2 + Math.floor(rr() * 8)} positive runs`, rr() * 0.5 + 0.01, "Long runs above or below: wrong shape over an age range?"),
    T("Serial correlation", `r₁ = ${((rr() - 0.4) * 0.6).toFixed(2)}`, rr() * 0.6 + 0.02, "Are neighbouring deviations linked (too smooth / not smooth enough)?"),
  ];
  $("grad-table").innerHTML = `<tr><th>Test</th><th>Statistic</th><th>p-value</th><th>Verdict</th></tr>` + tests.map(([n, st, pv, plain]) =>
    `<tr><td>${n}<br><small class="note">${plain}</small></td><td>${st}</td><td>${pv.toFixed(3)}</td><td class="${pass(pv) ? "verdict-ok" : "verdict-bad"}">${pass(pv) ? "Pass" : "Fail"}</td></tr>`).join("")
    + `<tr><td colspan="4" class="note">${tests.filter((t) => pass(t[2])).length} of 6 passed. ${tests.every((t) => pass(t[2])) ? "Your table is consistent with your data." : "Look at the failing tests: they say how the table is wrong, not just that it is."}</td></tr>`;
  const svg = $("ch-zx"), Wd = svg.clientWidth || 500, Hd = 220, m = 28, bw = (Wd - m * 2) / ages.length;
  svg.setAttribute("viewBox", `0 0 ${Wd} ${Hd}`);
  const Y = (z) => Hd / 2 - (clamp(z, -3.5, 3.5) / 3.5) * (Hd / 2 - 14);
  svg.innerHTML = [-2, 0, 2].map((z) => `<line x1="${m}" x2="${Wd - m}" y1="${Y(z)}" y2="${Y(z)}" stroke="${css("--line")}" ${z ? 'stroke-dasharray="4 3"' : ""}/><text x="${m - 4}" y="${Y(z) + 4}" text-anchor="end">${z}</text>`).join("")
    + zs.map((z, k) => `<rect x="${m + k * bw + 1}" y="${Math.min(Y(z), Y(0))}" width="${Math.max(1, bw - 2)}" height="${Math.abs(Y(z) - Y(0))}" fill="${z > 0 ? css("--accent") : css("--rivA")}" opacity="${Math.abs(z) > 2 ? 1 : 0.6}"/>`).join("")
    + [20, 30, 40, 50, 60].map((a) => `<text x="${m + (a - 20 + 0.5) * bw}" y="${Hd - 2}" text-anchor="middle">${a}</text>`).join("");
}

function renderIncomeAE() {
  const cA = G.cum.broker.A + G.cum.direct.A, cE = G.cum.broker.E + G.cum.direct.E;
  if (cA < 1) { $("ex-inc").innerHTML = `<p class="note">No deaths yet.</p>`; return; }
  const counts = [0, 0, 0, 0, 0]; for (let i = 0; i < dots.n; i++) if (dots.code[i] === 1 || dots.code[i] === 2 || dots.code[i] === 5) counts[dots.inc[i] - 1]++;
  const tot = counts.reduce((a, b) => a + b, 0) || 1, mix = counts.map((c) => c / tot);
  const meanRel = mix.reduce((s, v, k) => s + v * INC_REL[k], 0);
  const ae = cA / cE, rr = seeded(G.history.length * 7919 + 13); // separate stream: rendering never changes the game
  const rows = mix.map((m, k) => {
    const E = cE * m, trueAE = (ae * INC_REL[k]) / meanRel, A = Math.max(0, Math.round(trueAE * E + Math.sqrt(trueAE * E) * (rr() - 0.5) * 2));
    const est = A / Math.max(E, 1e-9), w = 1.96 * Math.sqrt(Math.max(A, 1)) / Math.max(E, 1e-9);
    return { k, m, A, E, est, lo: Math.max(0, est - w), hi: est + w };
  });
  const sc = (v) => clamp((v / 2.2) * 100, 0, 100);
  $("ex-inc").innerHTML = rows.map((o) => `<div class="incrow"><span><i class="sw" style="background:${BAND_COL[o.k]}"></i>Band ${o.k + 1} <small class="note">${pct(o.m, 0)}</small></span>
    <div class="bar"><i style="width:${sc(o.est)}%;background:${BAND_COL[o.k]};opacity:.75"></i><span class="ci" style="left:${sc(o.lo)}%;width:${sc(o.hi) - sc(o.lo)}%"></span><span class="one" style="left:${sc(1)}%"></span></div>
    <span>${o.E < 3 ? "—" : o.est.toFixed(2)} <small class="note">${fmtN(o.A)}/${fmtN(o.E)}</small></span></div>`).join("")
    + `<p class="note">Band share of your book, A/E with 95% interval (fake band), deaths actual/expected. The grey tick marks A/E = 1.</p>`;
}
function renderExp() {
  aeChart($("ch-ae"), ex.basis, ex.ch, ex.cum, true);
  renderIncomeAE();
  const last = G.history[G.history.length - 1];
  const inh = G.history.filter((h) => h.inherited).length;
  $("ex-note").textContent = (inh ? `Years ≤ 0 are the inherited book. ` : "") + (ex.basis === "amount" ? "By amount is noisier: a few big policies swing it, so the interval is wider than a simple Poisson one." : "The band narrows as deaths pile up. If the whole band sits above 1, your basis is probably too light.") + " (Fake band in this mockup.)";
  const Z = last ? last.Z : 0;
  $("ex-z").style.width = pct(Z, 1);
  const deaths = G.cum.broker.A + G.cum.direct.A;
  $("ex-z-text").innerHTML = `Z = <b>${pct(Z, 0)}</b> from ${fmtN(deaths)} deaths so far. Full credibility needs about 1,082 deaths (90% probability of being within 5%).`;
  const ae = deaths ? (G.cum.broker.A + G.cum.direct.A) / Math.max(G.cum.broker.E + G.cum.direct.E, 1) : 1;
  const suggest = clamp(G.product.m * (Z * ae + (1 - Z)), 0.6, 1.8);
  $("ex-suggest").innerHTML = last ? `Your data says A/E = <b>${ae.toFixed(2)}</b>. Blending it with your current basis using Z gives a suggested multiplier of <b>${suggest.toFixed(2)}</b> (now ${G.product.m.toFixed(2)}).` : "Play a year first.";
  if (document.activeElement !== $("ex-m")) $("ex-m").value = last ? suggest.toFixed(2) : G.product.m;
  $("ex-m-out").textContent = (+$("ex-m").value).toFixed(2);
  $("ex-applied").textContent = G.appliedM != null ? `Applied m = ${G.appliedM.toFixed(2)}.` : "";
}

// ---------- v1.1 previews: investments, shareholders, forecasting (all fake) ----------
const ASSETS = { cash: { d: 0.1, sp: 0, vol: 0.005 }, sb: { d: 3, sp: 0.008, vol: 0.03 }, lb: { d: 12, sp: 0.016, vol: 0.09 }, eq: { d: 0, sp: 0.045, vol: 0.18 } };
function renderInvest() {
  const mx = G.mix, tot = mx.cash + mx.sb + mx.lb + mx.eq || 1, w = {};
  for (const k of Object.keys(ASSETS)) { w[k] = mx[k] / tot; $(`iv-${k}-out`).textContent = pct(w[k], 0); }
  const A = G.assets, V = reservesTotal();
  const dA = Object.keys(ASSETS).reduce((s, k) => s + w[k] * ASSETS[k].d, 0);
  const dL = Math.max(0.5, (G.product.term - G.avgDur) * 0.45);
  const ret = G.rate + Object.keys(ASSETS).reduce((s, k) => s + w[k] * ASSETS[k].sp, 0);
  const vol = Math.sqrt(Object.keys(ASSETS).reduce((s, k) => s + Math.pow(w[k] * ASSETS[k].vol, 2), 0));
  const kpi = (l, v, cls = "") => `<div class="qt ${cls}"><small>${l}</small><b>${v}</b></div>`;
  $("iv-kpis").innerHTML = kpi("Asset duration", `${dA.toFixed(1)} yrs`) + kpi("Liability duration", `${dL.toFixed(1)} yrs`) + kpi("Duration gap (A × D_A − V × D_L)", fmtR(A * dA - V * dL), Math.abs(A * dA - V * dL) > A * 2 ? "bad" : "good") + kpi("Expected return / volatility", `${pct(ret, 1)} / ${pct(vol, 1)}`);
  $("iv-shock").innerHTML = `<tr><th>Rate move</th><th>Assets</th><th>Liabilities</th><th>Net worth</th></tr>` + [-0.02, -0.01, 0.01, 0.02].map((dr) => {
    const da = -A * dA * dr, dl = -V * dL * dr, net = da - dl;
    return `<tr><td>${dr > 0 ? "+" : "−"}${Math.abs(dr * 10000)} bp</td><td class="${da < 0 ? "neg" : ""}">${fmtR(da)}</td><td>${fmtR(dl)}</td><td class="${net < 0 ? "neg" : ""}">${fmtR(net)}</td></tr>`;
  }).join("");
}
function renderHolders() {
  const hs = played();
  const eq0 = G.cfg.capital * 1e6;
  const price = (h) => Math.max(0.05, ((h.assets - h.reserves - (G.debt || 0)) * 1.1) / G.shares);
  const last = hs[hs.length - 1];
  const kpi = (l, v, sub = "") => `<div class="card stat"><small>${l}</small><b>${v}</b><span class="delta">${sub}</span></div>`;
  $("sh-kpis").innerHTML = kpi("Share price", last ? `R${price(last).toFixed(2)}` : `R${((eq0 * 1.1) / G.shares).toFixed(2)}`, `${fmtN(G.shares / 1e6)}m shares`) + kpi("Original owners hold", pct(G.ownership, 0)) + kpi("Debt / dividends paid", `${fmtR(G.debt || 0)} / ${fmtR(G.dividends || 0)}`);
  lineChart($("ch-shp"), { series: [{ name: "Share price", color: css("--you"), width: 2.5, pts: hs.map((h, k) => [k + 1, price(h)]) }], yfmt: (v) => `R${v.toFixed(2)}`, ymin: 0 });
  let eq = eq0;
  const roe = hs.map((h, k) => { const r = h.profit / Math.max(eq, 1); eq = Math.max(1, h.assets - h.reserves); return [k + 1, r]; });
  lineChart($("ch-roe"), { series: [{ name: "ROE", color: css("--rivA"), width: 2.5, pts: roe }], yfmt: (v) => pct(v, 0), refY: 0.14, dots: true });
  const div = last ? Math.max(0, last.profit * 0.3) : 0;
  $("sh-div").textContent = div > 0 ? `Pay a dividend of ${fmtR(div)} (30% of last year's profit)` : "No profit to pay a dividend from";
  $("sh-div").disabled = !(div > 0) || G.paidDivYear === hs.length;
}
function shareAction(kind) {
  const hs = played(), last = hs[hs.length - 1];
  if (kind === "div" && last) { const d = Math.max(0, last.profit * 0.3); G.assets -= d; G.dividends += d; G.paidDivYear = hs.length; addNews(`💸 Dividend of ${fmtR(d)} paid to shareholders.`, true); $("sh-note").textContent = "Dividends reward shareholders but leave less capital to grow with."; }
  if (kind === "debt") { G.debt += 100e6; G.assets += 100e6; addNews(`🏦 ${G.cfg.name} issues R100m of subordinated debt at 11%.`, true); $("sh-note").textContent = "Debt adds capital without dilution, but the 11% interest is a fixed cost every year."; }
  if (kind === "eq") { const nw = Math.max(G.assets - reservesTotal() - G.debt, 10e6), d = 100e6 / (100e6 + nw); G.assets += 100e6; G.ownership *= 1 - d; G.shares *= 1 / (1 - d); addNews(`💰 New shares issued: R100m raised. Original owners now hold ${pct(G.ownership, 0)}.`, true); $("sh-note").textContent = "New equity is permanent capital, but every rand of future profit is now shared more widely."; }
  renderAll();
}
const CIR_TRUE = { a: 0.23, theta: 0.075, sigma: 0.014 };
function renderForecast() {
  const rr = seeded(G.rateHist.length * 13 + 5);
  const n = Math.max(G.rateHist.length, 4);
  if (G.cirFit) {
    const f = G.cirFit, r0 = G.rate, paths = [];
    for (let k = 0; k < 300; k++) { let r = r0; const p = []; for (let q = 0; q <= 20; q++) { if (q) r = Math.max(0.002, r + f.a * (f.theta - r) * 0.25 + f.sigma * Math.sqrt(r) * 0.5 * ((rr() + rr() + rr() - 1.5) * 2)); p.push(r); } paths.push(p); }
    const qt = (q, pc) => { const v = paths.map((p) => p[q]).sort((x, y) => x - y); return v[Math.floor(pc * (v.length - 1))]; };
    const t0 = G.rateHist.length ? G.rateHist[G.rateHist.length - 1][0] : 0;
    const hist = G.rateHist.slice(-40);
    const fan = []; for (let q = 0; q <= 20; q++) fan.push(t0 + q / 4);
    lineChart($("ch-fan"), { series: [
      { name: "History", color: css("--fg"), width: 2, pts: hist },
      { name: "Median forecast", color: css("--accent"), width: 2, dash: "5 3", pts: fan.map((t, q) => [t, qt(q, 0.5)]), band: fan.map((t, q) => [t, qt(q, 0.05), qt(q, 0.95)]) },
      { name: "25–75%", color: css("--accent"), width: 0.1, pts: fan.map((t, q) => [t, qt(q, 0.5)]), band: fan.map((t, q) => [t, qt(q, 0.25), qt(q, 0.75)]) },
    ], yfmt: (v) => pct(v, 1), ymin: 0, xfmt: (v) => `Y${Math.floor(v) - G.history.filter((x) => x.inherited).length + 1}`, legend: true });
    const reveal = G.over;
    $("fc-params").innerHTML = `<tr><th>Parameter</th><th>Your fit</th><th>True</th></tr>
      <tr><td>Mean reversion a <small class="note">(half-life ${(Math.LN2 / f.a).toFixed(1)} yrs)</small></td><td>${f.a.toFixed(3)}</td><td>${reveal ? CIR_TRUE.a.toFixed(3) : "🔒"}</td></tr>
      <tr><td>Long-run rate θ</td><td>${pct(f.theta, 2)}</td><td>${reveal ? pct(CIR_TRUE.theta, 2) : "🔒"}</td></tr>
      <tr><td>Volatility σ</td><td>${f.sigma.toFixed(4)}</td><td>${reveal ? CIR_TRUE.sigma.toFixed(4) : "🔒"}</td></tr>
      <tr><td colspan="3" class="note">Fitted on ${n} quarters. More history, tighter estimates. Mockup: the "fit" is the truth plus noise.</td></tr>`;
  } else {
    $("ch-fan").innerHTML = `<text x="20" y="40">Press "Fit CIR" to estimate the model and draw a forecast fan.</text>`;
    $("fc-params").innerHTML = "";
  }
  const yrs = [], pts = [];
  const nowY = 2026 + played().length;
  const tr = seeded(99);
  for (let y = 2010; y <= nowY; y++) { yrs.push(y); pts.push([y, 0.0092 * Math.exp(-0.014 * (y - 2010)) * (1 + 0.06 * (tr() - 0.5) * 2) * (y === 2021 ? 1.35 : y === 2020 ? 1.15 : 1)]); }
  const imp = 0.014 * (1 + 0.25 * (tr() - 0.5)), base0 = 0.0092;
  const fit = []; for (let y = 2010; y <= nowY + 10; y++) fit.push([y, base0 * Math.exp(-imp * (y - 2010))]);
  lineChart($("ch-trend"), { series: [
    { name: "Crude rate (ages 45–54)", color: css("--fg"), width: 0.5, pts, },
    { name: "Fitted trend + projection", color: css("--rivB"), width: 2, dash: "5 3", pts: fit, band: fit.map(([y, v]) => [y, v * (1 - 0.01 * Math.max(0, y - nowY)), v * (1 + 0.012 * Math.max(0, y - nowY))]) },
  ], yfmt: (v) => `${(v * 1000).toFixed(1)}‰`, xfmt: (v) => Math.round(v), dots: true, legend: true });
  $("fc-trend").innerHTML = `<tr><th></th><th>Your fit</th><th>True</th></tr>
    <tr><td>Yearly improvement</td><td>${pct(imp, 2)}</td><td>${G.over ? "1.40%" : "🔒"}</td></tr>
    <tr><td>Rate in 10 years (vs today)</td><td>${pct(Math.exp(-imp * 10) - 1, 1)}</td><td>${G.over ? pct(Math.exp(-0.14) - 1, 1) : "🔒"}</td></tr>
    <tr><td colspan="3" class="note">2020–21 are COVID years: leave them in and your trend is distorted. Excluding outliers is a judgement call you'd have to justify.</td></tr>`;
}

// ---------- events (v1.1 teaser) ----------
function renderEvents() {
  lineChart($("ch-rate"), { series: [{ name: "Short rate", color: css("--accent"), width: 2, pts: G.rateHist }], yfmt: (v) => pct(v, 1), refY: 0.075, ymin: 0, xfmt: (v) => `Y${Math.floor(v) - G.history.filter((h) => h.inherited).length + 1}` });
}
function trigger(ev) {
  if (ev === "war") { G.rate += 0.045; addNews("⚔️ Conflict abroad: the rand slides and short rates jump 4.5 points. Expect them to drift back.", true); }
  if (ev === "heat") { G.heatQ = 1; addNews("🌡️ Heatwave across Gauteng. Hospitals report a spike in deaths among the elderly.", true); }
  if (ev === "scandal") { G.scandalQ = 3; addNews(`📰 Scandal: ${G.cfg.name} accused of mis-selling. Your brand takes a hit for three quarters.`, true); }
  renderAll();
}

// ---------- dot grid ----------
// codes: 0 uninsured, 1 you-broker, 2 you-direct, 3 rival A, 4 rival B, 5 died just now, 6 died earlier
let dots = null, recentDeaths = [];
function initDots() {
  const n = Math.round(G.cfg.lives / 50);
  dots = { n, code: new Uint8Array(n), age: new Uint8Array(n), sex: new Uint8Array(n), inc: new Uint8Array(n), smoke: new Uint8Array(n) };
  for (let i = 0; i < n; i++) { dots.age[i] = 18 + Math.floor(rng() * 47); dots.sex[i] = rng() < 0.5 ? 1 : 0; dots.inc[i] = 1 + Math.floor(rng() * 5); dots.smoke[i] = rng() < 0.2 ? 1 : 0; }
}
function flip(from, to, count) {
  let k = Math.round(count / 50 + (rng() - 0.5));
  if (k <= 0) return [];
  const idx = [];
  for (let tries = 0; tries < dots.n * 6 && idx.length < k; tries++) {
    const i = Math.floor(rng() * dots.n);
    if (!from.includes(dots.code[i])) continue;
    if ((to === 1 || to === 2) && rng() > INC_W[to === 1 ? "broker" : "direct"][dots.inc[i] - 1] / 0.4) continue; // brokers reach the rich, direct skews poorer
    dots.code[i] = to; idx.push(i);
  }
  return idx;
}
function moveDots(nbB, nbD, nb, A, lapses, expiries) {
  for (let i = 0; i < dots.n; i++) if (dots.code[i] === 5) dots.code[i] = 6;
  flip([0], 1, nbB); flip([0], 2, nbD); flip([0], 3, nb.slice(1).reduce((a, b) => a + b, 0));
  recentDeaths.push(...flip([1], 5, A.broker), ...flip([2], 5, A.direct), ...flip([0, 3, 4], 5, (A.broker + A.direct) * 3));
  flip([1], 0, lapses.broker + expiries.broker); flip([2], 0, lapses.direct + expiries.direct);
  syncDots();
}
// keep the dot counts in line with the book sizes (1 dot = 50 lives)
function syncDots() {
  const target = [0, G.pols.broker, G.pols.direct, G.rivals.reduce((s, r) => s + r.pols, 0), 0].map((v) => Math.round(v / 50));
  for (let c = 1; c <= 4; c++) {
    let have = 0; for (let i = 0; i < dots.n; i++) if (dots.code[i] === c) have++;
    if (have < target[c]) flip([0], c, (target[c] - have) * 50);
    else if (have > target[c]) flip([c], 0, (have - target[c]) * 50);
  }
}
const DOTC = () => [css("--unins"), css("--broker"), css("--direct"), css("--rivA"), css("--rivB"), "#ff2d2d", css("--muted")];
let dotMode = "status";
const AGE_COL = (a) => { const t = (a - 18) / 46; return `hsl(${200 - t * 170}, 60%, ${62 - t * 22}%)`; };
function renderDots() {
  const cv = $("dots"), ctx = cv.getContext("2d");
  const cols = Math.ceil(Math.sqrt(dots.n)), cell = cv.width / cols, r = Math.max(1, cell * 0.36);
  if (dotMode !== "status") return renderDotsBy(ctx, cv, cols, cell, r);
  const C = DOTC();
  ctx.clearRect(0, 0, cv.width, cv.height);
  for (let i = 0; i < dots.n; i++) {
    const c = dots.code[i];
    ctx.fillStyle = C[c];
    ctx.globalAlpha = c === 6 ? 0.35 : 1;
    ctx.beginPath(); ctx.arc((i % cols) * cell + cell / 2, Math.floor(i / cols) * cell + cell / 2, c === 6 ? r * 0.5 : r, 0, 7); ctx.fill();
  }
  ctx.globalAlpha = 1;
  const counts = [0, 0, 0, 0, 0, 0, 0]; for (let i = 0; i < dots.n; i++) counts[dots.code[i]]++;
  const names = ["Uninsured", "You · broker", "You · direct", `Rivals (${G.rivals.length})`, "", "Died this turn", "Died earlier"];
  $("dots-legend").innerHTML = names.map((n, k) => !n ? "" : `<span><i style="background:${C[k]}"></i>${n}: ${fmtN(counts[k])} dots</span>`).join("");
  $("dots-sub").textContent = `${fmtN(G.cfg.lives)} simulated adults in Gauteng · 1 dot = 50 lives`;
}
function renderDotsBy(ctx, cv, cols, cell, r) {
  ctx.clearRect(0, 0, cv.width, cv.height);
  for (let i = 0; i < dots.n; i++) {
    const c = dots.code[i], insured = c >= 1 && c <= 4, mine = c === 1 || c === 2;
    ctx.fillStyle = dotMode === "income" ? BAND_COL[dots.inc[i] - 1] : AGE_COL(dots.age[i]);
    ctx.globalAlpha = c >= 5 ? 0.15 : mine ? 1 : insured ? 0.55 : 0.28;
    ctx.beginPath(); ctx.arc((i % cols) * cell + cell / 2, Math.floor(i / cols) * cell + cell / 2, mine ? r * 1.15 : r * 0.8, 0, 7); ctx.fill();
  }
  ctx.globalAlpha = 1;
  if (dotMode === "income") {
    const all = [0, 0, 0, 0, 0], mineC = [0, 0, 0, 0, 0];
    for (let i = 0; i < dots.n; i++) { if (dots.code[i] >= 5) continue; all[dots.inc[i] - 1]++; if (dots.code[i] === 1 || dots.code[i] === 2) mineC[dots.inc[i] - 1]++; }
    const ta = all.reduce((a, b) => a + b, 0) || 1, tm = mineC.reduce((a, b) => a + b, 0) || 1;
    $("dots-legend").innerHTML = BAND_COL.map((c, k) => `<span><i style="background:${c}"></i>Band ${k + 1} (R${(INC_BANDS[k][0] / 1000).toFixed(0)}k–${(INC_BANDS[k][1] / 1000).toFixed(0)}k pm): ${pct(all[k] / ta, 0)} of adults, ${pct(mineC[k] / tm, 0)} of your book</span>`).join("") + `<span class="note">Bright, larger dots are your policyholders; faint dots are everyone else.</span>`;
  } else {
    $("dots-legend").innerHTML = [18, 30, 40, 50, 64].map((a) => `<span><i style="background:${AGE_COL(a)}"></i>Age ${a}</span>`).join("") + `<span class="note">Bright, larger dots are your policyholders.</span>`;
  }
}
function flashDeaths() {
  if (tab !== "dots" || !recentDeaths.length) { recentDeaths = []; return; }
  const cv = $("dots"), ctx = cv.getContext("2d"), cols = Math.ceil(Math.sqrt(dots.n)), cell = cv.width / cols;
  const list = recentDeaths; recentDeaths = [];
  let f = 0;
  const tick = () => {
    renderDots();
    ctx.strokeStyle = "#ff2d2d"; ctx.lineWidth = 2;
    for (const i of list) { ctx.beginPath(); ctx.arc((i % cols) * cell + cell / 2, Math.floor(i / cols) * cell + cell / 2, cell * (0.5 + f / 6), 0, 7); ctx.globalAlpha = 1 - f / 12; ctx.stroke(); }
    ctx.globalAlpha = 1;
    if (++f < 12) requestAnimationFrame(tick); else renderDots();
  };
  tick();
}
function dotTip(e) {
  const cv = $("dots"), rect = cv.getBoundingClientRect();
  const cols = Math.ceil(Math.sqrt(dots.n));
  const cx = Math.floor(((e.clientX - rect.left) / rect.width) * cols), cy = Math.floor(((e.clientY - rect.top) / rect.height) * cols);
  const i = cy * cols + cx; if (i < 0 || i >= dots.n) return;
  const c = dots.code[i];
  const who = ["No cover", `Insured with you (broker), cover ${fmtR(G.product.sa * 1.15)}`, `Insured with you (direct), cover ${fmtR(G.product.sa * 0.85)}`, "Insured with a rival", "Insured with a rival", "Died this turn", "Died"][c];
  $("dots-tip").innerHTML = `<b>Life #${(i * 50 + 17).toLocaleString("en-ZA")}</b><br>Age ${dots.age[i]}, ${dots.sex[i] ? "female" : "male"}, earns ${fmtR(incomeOf(i))} a month (band ${dots.inc[i]}), ${dots.smoke[i] ? "smoker" : "non-smoker"}<br>${who}<br>True mortality: <b>🔒 hidden</b> (frailty is never shown)`;
}

// ---------- ruin and game over ----------
function showRuin(preview) {
  const hs = played();
  const badMP = hs.filter((h) => h.mp.broker + h.mp.direct < 0).length;
  const ae = (G.cum.broker.A + G.cum.direct.A) / Math.max(G.cum.broker.E + G.cum.direct.E, 1);
  modal(`<div class="skull">💀</div><h2>${G.cfg.name} is ruined${preview ? " (preview)" : ""}</h2>
    <p>Assets fell below reserves in year ${Math.min(G.year, G.cfg.horizon)}. The regulator has placed the company in run-off. Your policyholders are moved to another insurer.</p>
    <h3>Post-mortem</h3>
    <ul>
      <li>Your cumulative A/E was <b>${ae.toFixed(2)}</b>: ${ae > 1.05 ? "your basis was too light. People died faster than you priced for." : "mortality was roughly in line. Look at expenses and overhead instead."}</li>
      <li>You had negative mortality profit in <b>${badMP} of ${hs.length}</b> years.</li>
      ${G.defRes > 0 ? `<li>Loss recognition: a deficiency reserve of <b>${fmtR(G.defRes)}</b> was holding the future losses on your underpriced book.</li>` : ""}
      ${G.raised > 0 ? `<li>You raised ${fmtR(G.raised)} from shareholders along the way; they've lost it.</li>` : ""}
      <li>Fixed overhead of ${fmtR(G.cfg.overhead * 1e6)} a year over ${fmtN(totalPols())} policies is ${fmtR((G.cfg.overhead * 1e6) / Math.max(totalPols(), 1))} per policy.</li>
      <li>Direct business was ${G.truthBook.direct > G.truthBook.broker * 1.1 ? "much" : "a bit"} worse than broker business: the hidden truth below shows why.</li>
    </ul>
    ${revealHTML()}
    <p><button id="ruin-new">Start a new company</button> ${preview ? '<button class="ghost" id="ruin-back">Back to the game</button>' : ""}</p>`, true);
  $("ruin-new").addEventListener("click", () => { closeModal(); restart(); });
  if (preview) $("ruin-back").addEventListener("click", closeModal);
}
function revealHTML() {
  const p = G.product, mine = BASIS[p.basis].f * p.m;
  return `<h3>🔓 The hidden truth</h3><table><tr><th>Channel</th><th>True mortality vs SA85-90 light</th><th>Your basis</th><th>Verdict</th></tr>
    ${["broker", "direct"].map((c) => { const t = G.truthBook[c]; return `<tr><td>${c[0].toUpperCase() + c.slice(1)}</td><td>${t.toFixed(2)}×</td><td>${mine.toFixed(2)}×</td><td>${t > mine * 1.05 ? "Underpriced" : t < mine * 0.95 ? "Overpriced" : "About right"}</td></tr>`; }).join("")}</table>
    <p class="note">In the real game the truth comes from UN SA mortality × Gauteng calibration × sex, income and smoker multipliers × gamma frailty, plus selection by channel.</p>`;
}
function showGameOver() {
  const hs = played();
  const total = hs.reduce((s, h) => s + h.profit, 0);
  modal(`<h2>🏁 ${G.cfg.horizon} years complete</h2>
    <p>${G.cfg.name} survived. Total profit over the game: <b>${fmtR(total)}</b>. Final assets ${fmtR(G.assets)}, ${fmtN(totalPols())} policies in force.</p>
    ${valuationHTML()}
    ${revealHTML()}
    <p><button id="go-new">Play again</button> <button class="ghost" id="go-close">Look around</button></p>`);
  $("go-new").addEventListener("click", () => { closeModal(); restart(); });
  $("go-close").addEventListener("click", closeModal);
}
function valuationHTML() {
  const p = G.product, s0 = snapshot();
  const remaining = Math.max(0, p.term - G.avgDur);
  const lvl = (G.cum.broker.A + G.cum.direct.A) / Math.max(G.cumExpLight, 1e-9);
  const gap = lvl / G.bookM - 1;
  let vif = totalPols() * fakePremium(p, 38, "Male").G * remaining * 0.55 * (p.lambda - Math.max(0, gap) * 0.7);
  if (G.defRes > 0) vif = Math.max(vif, 0); // future losses already sit in the deficiency reserve
  const netWorth = G.assets - s0.V - (G.debt || 0), ev = netWorth + vif, mine = ev * G.ownership, start = G.cfg.capital * 1e6;
  const ratio = mine / start;
  const verdict = ratio > 1.6 ? ["🏆", "Outstanding. The board extends your contract and names a building after you."] : ratio > 1.1 ? ["👍", "Solid. You created value for the shareholders."] : ratio > 0.7 ? ["😬", "You kept the lights on but destroyed shareholder value. The board is 'reviewing leadership'."] : ["🚪", "Fired. The company is worth far less than the capital it started with."];
  return `<h3>End-of-game valuation <small>(fake numbers)</small></h3><table class="fin">
    <tr><td>Net worth (assets − reserves, incl. deficiency reserve)</td><td>${fmtR(netWorth)}</td></tr>
    <tr><td>Value of in-force book (PV of future profits on ${fmtN(totalPols())} policies)</td><td class="${vif < 0 ? "neg" : ""}">${fmtR(vif)}</td></tr>
    <tr class="tot"><td>Embedded value</td><td>${fmtR(ev)}</td></tr>
    <tr><td>Original owners' share${G.ownership < 1 ? ` (diluted by capital raises)` : ""}</td><td>${pct(G.ownership, 0)} → ${fmtR(mine)}</td></tr>
    <tr><td>Starting capital</td><td>${fmtR(start)}</td></tr></table>
    <p class="headline">${verdict[0]} <b>Board verdict:</b> ${verdict[1]} (${ratio.toFixed(2)}× the starting capital)</p>
    <p class="note">Mispricing that hasn't produced claims yet still counts here, through the deficiency reserve and the value of the in-force book.</p>`;
}
function restart() { G = null; $("game").classList.add("hidden"); $("start").classList.remove("hidden"); window.scrollTo(0, 0); }

// ---------- modal ----------
function modal(html, ruined = false) {
  $("modal-body").innerHTML = html;
  $("modal").querySelector(".sheet").classList.toggle("ruined", ruined);
  $("modal").classList.remove("hidden");
  $("modal").scrollTop = 0;
}
function closeModal() { $("modal").classList.add("hidden"); renderAll(); }

// ---------- tiny SVG line chart ----------
function lineChart(svg, o) {
  const W = svg.clientWidth || 600, H = svg.clientHeight || 220;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const m = { l: 58, r: 12, t: 10, b: o.legend ? 40 : 24 };
  const all = o.series.flatMap((s) => [...s.pts.map((p) => p[1]), ...(s.band || []).flatMap((b) => [b[1], b[2]])]);
  const xs = o.series.flatMap((s) => s.pts.map((p) => p[0]));
  if (!xs.length) { svg.innerHTML = `<text x="${W / 2}" y="${H / 2}" text-anchor="middle">No data yet. Play a year.</text>`; return; }
  let y0 = o.ymin ?? Math.min(...all, o.refY ?? Infinity), y1 = Math.max(...all, o.refY ?? -Infinity);
  if (o.ymax != null) y1 = Math.max(o.ymax, Math.min(y1, o.ymax * 1.5));
  if (o.ymin == null) y0 = Math.min(y0, 0);
  if (y1 - y0 < 1e-9) y1 = y0 + 1;
  const x0 = Math.min(...xs), x1 = Math.max(...xs, x0 + 1);
  const X = (v) => m.l + ((v - x0) / (x1 - x0)) * (W - m.l - m.r), Y = (v) => H - m.b - ((clamp(v, y0, y1) - y0) / (y1 - y0)) * (H - m.t - m.b);
  let g = `<g class="grid">`;
  for (let k = 0; k <= 4; k++) { const v = y0 + ((y1 - y0) * k) / 4; g += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${m.l - 6}" y="${Y(v) + 4}" text-anchor="end">${o.yfmt(v)}</text>`; }
  g += `</g>`;
  const ticks = Math.min(10, Math.round(x1 - x0));
  for (let k = 0; k <= ticks; k++) {
    const v = x0 + ((x1 - x0) * k) / Math.max(ticks, 1);
    const lab = o.xfmt ? o.xfmt(v) : o.xlab ? yearLabel(Math.round(v) - 1).replace(" (inherited)", "") : v.toFixed(0);
    g += `<text x="${X(v)}" y="${H - m.b + 15}" text-anchor="middle">${lab}</text>`;
  }
  if (o.refY != null) g += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(o.refY)}" y2="${Y(o.refY)}" stroke="${css("--muted")}" stroke-dasharray="5 4"/>`;
  if (o.marker != null) g += `<line x1="${X(o.marker)}" x2="${X(o.marker)}" y1="${m.t}" y2="${H - m.b}" stroke="${css("--muted")}" stroke-dasharray="2 3"/>`;
  for (const s of o.series) {
    if (s.band && s.band.length) {
      const up = s.band.map((b) => `${X(b[0])},${Y(b[2])}`).join(" "), dn = s.band.slice().reverse().map((b) => `${X(b[0])},${Y(b[1])}`).join(" ");
      g += `<polygon points="${up} ${dn}" fill="${s.color}" opacity=".15"/>`;
    }
    g += `<polyline fill="none" stroke="${s.color}" stroke-width="${s.width || 1.5}" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""} points="${s.pts.map((p) => `${X(p[0])},${Y(p[1])}`).join(" ")}"/>`;
    if (o.dots || s.pts.length === 1) g += s.pts.map((p) => `<circle cx="${X(p[0])}" cy="${Y(p[1])}" r="3" fill="${s.color}"/>`).join("");
  }
  if (o.legend) {
    let lx = m.l;
    for (const s of o.series) { g += `<rect x="${lx}" y="${H - 14}" width="10" height="10" rx="2" fill="${s.color}"/><text x="${lx + 14}" y="${H - 5}">${s.name}</text>`; lx += 24 + s.name.length * 6.2; }
  }
  // shade inherited years
  if (o.xlab && G.history.some((h) => h.inherited)) {
    const inh = G.history.filter((h) => h.inherited).length;
    if (inh >= x0) g = `<rect x="${m.l}" y="${m.t}" width="${Math.max(0, X(inh + 0.5) - m.l)}" height="${H - m.t - m.b}" fill="${css("--line")}" opacity=".45"/>` + g;
  }
  svg.innerHTML = g;
}

// ---------- wiring ----------
function wire() {
  $$("#tabs button[data-tab]").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  $("btn-q").addEventListener("click", () => play(1));
  $("btn-y").addEventListener("click", () => play(5 - G.q));
  $("btn-maths").addEventListener("click", showMaths);
  $("pd-manual").addEventListener("change", (e) => {
    if (e.target.checked) setManual(Math.round(fakePremium(G.product, 38, "Male").G));
    else { G.product.manualOn = false; G.product.manualFactor = 1; renderAll(); }
  });
  $("pd-G").addEventListener("change", (e) => { if (G.product.manualOn && +e.target.value > 0) setManual(+e.target.value); });
  $("analyst").addEventListener("change", (e) => document.body.classList.toggle("analyst", e.target.checked));
  for (const k of ["mort", "int", "exp"]) $(`sv-${k}`).addEventListener("input", (e) => { sens[k] = +e.target.value; renderWorkbench(); });
  $("pt-rdr").addEventListener("input", renderWorkbench);
  $("btn-ruin").addEventListener("click", () => showRuin(true));
  $("btn-restart").addEventListener("click", restart);
  $("modal-x").addEventListener("click", closeModal);
  $("modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });
  $("rp-year").addEventListener("change", (e) => { reportYear = +e.target.value; renderReport(); });
  for (const [id, key] of [["ex-basis-seg", "basis"], ["ex-ch-seg", "ch"], ["ex-cum-seg", "cum"]]) {
    $$(`#${id} button`).forEach((b) => b.addEventListener("click", () => { ex[key] = b.dataset.v; $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x === b)); renderExp(); }));
  }
  $("ex-m").addEventListener("input", () => ($("ex-m-out").textContent = (+$("ex-m").value).toFixed(2)));
  $("btn-apply").addEventListener("click", () => {
    G.product.m = +$("ex-m").value; G.appliedM = G.product.m; $("p-m").value = G.product.m;
    addNews(`You updated your pricing basis: multiplier now ${G.product.m.toFixed(2)} on ${BASIS[G.product.basis].name}.`, true);
    renderAll();
  });
  for (const k of ["cash", "sb", "lb", "eq"]) $(`iv-${k}`).addEventListener("input", (e) => { G.mix[k] = +e.target.value; renderInvest(); });
  $("sh-div").addEventListener("click", () => shareAction("div"));
  $("sh-debt").addEventListener("click", () => shareAction("debt"));
  $("sh-eq").addEventListener("click", () => shareAction("eq"));
  $("fc-fit").addEventListener("click", () => {
    const n = Math.max(G.rateHist.length, 4), rr = seeded(n * 17 + 3), e = 1.5 / Math.sqrt(n);
    G.cirFit = { a: CIR_TRUE.a * (1 + e * (rr() - 0.5) * 2), theta: CIR_TRUE.theta * (1 + e * 0.3 * (rr() - 0.5) * 2), sigma: CIR_TRUE.sigma * (1 + e * 0.5 * (rr() - 0.5) * 2) };
    renderForecast();
  });
  $$("[data-gs]").forEach((b) => b.addEventListener("click", () => goalSeek(b.dataset.gs)));
  for (const id of ["lv-fee", "lv-broker", "lv-direct"]) $(id).addEventListener("input", () => renderLevers(G.product));
  for (const id of ["gr-who", "gr-m", "gr-l"]) $(id).addEventListener("input", () => renderGuessRival(G.product));
  // keep the lab summary bar just under whatever is sticky above it
  const stick = () => { const b = $("lab-sum"); if (!b) return; const els = [".fake-banner", ".topbar", ".ticker"].map((q) => document.querySelector(q)).filter((e) => e && getComputedStyle(e).position === "sticky"); b.style.top = Math.max(0, ...els.map((e) => e.offsetHeight + parseFloat(getComputedStyle(e).top || 0))) + "px"; };
  addEventListener("resize", stick); setTimeout(stick, 50);
  $$("#lab-steps button").forEach((b) => b.addEventListener("click", () => showLabStep(b.dataset.step)));
  $$("[data-goto]").forEach((b) => b.addEventListener("click", () => { showLabStep(b.dataset.goto); $("lab-steps").scrollIntoView({ behavior: "smooth" }); }));
  $$("[data-ev]").forEach((b) => b.addEventListener("click", () => {
    trigger(b.dataset.ev); b.textContent = "Triggered: see News and play on"; b.disabled = true;
    setTimeout(() => { b.textContent = "Trigger now"; b.disabled = false; }, 2500);
  }));
  $("dots").addEventListener("mousemove", dotTip);
  $("btn-dl-pol").addEventListener("click", () => download(`${G.cfg.name.replace(/\W+/g, "_")}_policy_records_${qLabel(Math.max(0, G.history.filter((x) => !x.inherited).length * 4 + G.q - 2))}.csv`, fakePolicyCSV()));
  $("btn-dl-dict").addEventListener("click", () => download("data_dictionary.csv", DATA_DICT));
  $("up-file").addEventListener("change", (e) => { const f = e.target.files[0]; if (!f) return; f.text().then((t) => showUpload(t, f.name)); });
  $("up-sample").addEventListener("click", () => showUpload(sampleTable(), "sample_table.csv"));
  $("up-use").addEventListener("click", () => { $("up-used").textContent = `${uploaded.name} is now your pricing basis (mockup: premiums unchanged).`; addNews(`You switched your pricing basis to your own graduated table (${uploaded.name}).`, true); });
  $$("#dots-seg button").forEach((b) => b.addEventListener("click", () => { dotMode = b.dataset.v; $$("#dots-seg button").forEach((x) => x.classList.toggle("on", x === b)); renderDots(); }));
  window.addEventListener("resize", () => renderAll());
  wireOps();
  startUI();
}
// ---------- operations tab (growth.md; FAKE numbers) ----------
const SPLIT_NAMES = ["Initial", "Renewal", "Claim", "Overhead", "One-off"];
function researchResult(k) {
  const y = G.ops.research[k];
  const t = (rows) => `<table class="fin">${rows}</table>`;
  if (k === "stats") return t(`<tr><th>Age band</th>${["Band 1", "2", "3", "4", "Band 5"].map((b) => `<th>${b}</th>`).join("")}</tr>` +
    AGE_BANDS.map((a, i) => `<tr><td>${a}</td>${[0, 1, 2, 3, 4].map((b) => { const sh = clamp(0.04 + 0.07 * b + 0.03 * i - 0.02 * Math.abs(b - 3) + 0.01 * Math.sin(3 * i + b + y), 0.02, 0.6); return `<td${sh < 0.12 && b >= 2 ? ' class="neg"' : ""}>${pct(sh, 0)}</td>`; }).join("")}</tr>`).join("")) +
    `<p class="note">Insured share by segment (fake). Red = under-served segments worth a look in the niche finder.</p>`;
  if (k === "mort") return t(`<tr><th>Age band</th><th>Industry A/E vs SA85-90 light</th><th>95% interval</th></tr>` +
    AGE_BANDS.map((a, i) => { const ae = [1.08, 1.12, 1.17, 1.21][i] + 0.02 * Math.sin(y + i); return `<tr><td>${a}</td><td>${ae.toFixed(2)}</td><td>${(ae - 0.06).toFixed(2)}–${(ae + 0.06).toFixed(2)}</td></tr>`; }).join("")) +
    `<p class="note">Use this as the complement in your credibility blend: m = Z·(your A/E) + (1 − Z)·(industry A/E). With no data of your own, Z = 0 and you lean on this.</p>`;
  if (k === "lapse") return t(`<tr><th>Channel</th><th>Year 1</th><th>Year 2</th><th>Year 3+</th></tr><tr><td>Broker</td><td>14%</td><td>10%</td><td>6%</td></tr><tr><td>Direct</td><td>24%</td><td>15%</td><td>8%</td></tr>`) + `<p class="note">Market-wide lapse rates (fake). Feed them into lapse-supported pricing.</p>`;
  if (k === "exps") return t(`<tr><th>Insurer size</th><th>Initial per policy</th><th>Renewal per policy a year</th><th>Claim</th></tr><tr><td>Under 5,000 policies</td><td>R2,900</td><td>R780</td><td>R4,100</td></tr><tr><td>5,000–20,000</td><td>R1,900</td><td>R520</td><td>R2,600</td></tr><tr><td>Over 20,000</td><td>R1,400</td><td>R390</td><td>R1,900</td></tr>`) + `<p class="note">Economies of scale in one table (fake): the incumbents' unit costs are lower because their overhead is spread wider.</p>`;
  return "";
}
function renderOps() {
  const o = G.ops, off = OFFICES[o.office], used = desksUsed(), last = o.ledger[o.ledger.length - 1];
  const ea = expenseAnalysis(), p = G.product;
  const capNow = (k) => k === "uw" ? `${fmtN(o.staff.uw * ROLES.uw.cap)} full-medical applications a quarter` : k === "ops" ? `${fmtN(o.staff.ops * ROLES.ops.cap)} policies` : `${o.staff[k]} project${o.staff[k] === 1 ? "" : "s"} a quarter`;
  const useBar = (u) => `<span class="usebar"><i style="width:${clamp(u, 0, 1) * 100}%;background:var(${u > 1 ? "--accent" : u > 0.85 ? "--amber" : "--ok"})"></i></span> ${pct(u, 0)}`;
  const team = Object.entries(ROLES).map(([k, r]) => `<tr><td style="text-align:left">${r.icon} <b>${r.name}</b><br><small class="note">${fmtR(r.salary)} a year · each handles ${fmtN(r.cap)} ${r.unit}</small></td>
    <td>${o.staff[k]}${o.pending[k] ? ` <small class="note">+${o.pending[k]} starting next quarter</small>` : ""}</td><td>${capNow(k)}</td><td>${last ? useBar(last.use[k]) : "—"}</td>
    <td><button class="small" data-hire="${k}" ${used >= off.desks ? "disabled title='No free desks: move to a bigger office'" : ""}>Hire (${fmtR(0.15 * r.salary)} fee)</button>
    <button class="small ghost" data-fire="${k}" ${o.staff[k] <= (MIN_STAFF[k] || 0) ? "disabled" : ""}>Let go</button></td></tr>`).join("");
  const nextOff = OFFICES[o.office + 1];
  const research = Object.entries(RESEARCH).map(([k, r]) => `<div class="rs"><b>${r.name}</b> <small class="note">${fmtR(r.fee)}</small><br><small>${r.what}</small><br>
    ${o.research[k] ? `<details open><summary>Bought in year ${o.research[k]}</summary>${researchResult(k)}</details>` : `<button class="small" data-research="${k}">Buy report</button>`}</div>`).join("");
  const lineRows = last ? last.lines.filter(([, a]) => a > 0.5).map(([n, a, sp]) => `<tr><td style="text-align:left">${n}</td><td>${fmtR(a)}</td><td style="text-align:left" class="note">${sp.map((w, i) => (w ? `${SPLIT_NAMES[i]}${w < 1 ? ` ${pct(w, 0)}` : ""}` : "")).filter(Boolean).join(", ")}</td></tr>`).join("") +
    `<tr class="tot"><td style="text-align:left">Total</td><td>${fmtR(last.lines.reduce((t, l) => t + l[1], 0))}</td><td></td></tr>` : "";
  const cmp = (lab, ass, act, unit) => isNaN(act) ? `<tr><td style="text-align:left">${lab}</td><td>${fmtR(ass)}</td><td>—</td><td class="note">no data yet</td></tr>` : `<tr><td style="text-align:left">${lab}</td><td>${fmtR(ass)}${unit}</td><td>${fmtR(act)}${unit}</td><td class="${act > ass ? "neg" : ""}">${act > ass ? "▲ overrun" : "▼ under"} ${fmtR(Math.abs(act - ass))}</td></tr>`;
  $("ops-root").innerHTML = `
  <div class="headline">You built this from nothing. Every rand below lands in the <b>expense ledger</b>, and the ledger is how you set the expense assumptions in your prices. <small class="note">Mockup: fake, game-scale numbers. Design in <code>docs/growth.md</code>.</small></div>
  <div class="card"><h3>Team</h3>
    <table class="fin"><tr><th style="text-align:left">Role</th><th>Staff</th><th>Capacity</th><th>Used last quarter</th><th></th></tr>${team}
    <tr><td style="text-align:left">🏛️ <b>Head office</b><br><small class="note">CEO, compliance, audit, IT: fixed</small></td><td>${HO_DESKS} desks</td><td colspan="2">${fmtR(HEAD_OFFICE)} a year</td><td></td></tr></table>
    <p class="note">Hires start next quarter. Short of underwriters → applications are declined (lost sales${last && last.lost >= 1 ? `: <b>${fmtN(last.lost)} last quarter</b>` : ""}). Short of operations → admin is outsourced at about twice the cost. Actuaries work in <b>teams</b>, each actuary one project a quarter of the team's kind. Your valuation actuary is a generalist who can also reprice in Q1–Q3, but Q4 goes on the year-end valuation. The maths screens are always open. You can't let your last valuation actuary go: the regulator needs one.</p></div>
  <div class="grid2">
    <div class="card"><h3>Office</h3>
      <p><b>${off.name}</b>, rented: <b>${used} of ${off.desks}</b> desks used, ${fmtR(off.rent)} per desk a month.</p>
      <span class="usebar wide"><i style="width:${(used / off.desks) * 100}%;background:var(${used >= off.desks ? "--accent" : "--ok"})"></i></span>
      <p>${o.owned ? `🏠 <b>Owned</b>, worth ${fmtR(o.building)} (only half counts towards free assets; maintenance ${fmtR(o.building * 0.015)} a year).` : "🔑 Rented."}
        ${!o.owned && o.office > 0 && o.officeMove == null ? `<button class="small" data-buyhere="1">Buy this office (${fmtR(BUY_PRICE[o.office])})</button>` : ""}</p>
      ${o.officeMove != null ? `<p>Moving to a <b>${OFFICES[o.officeMove].name.toLowerCase()}</b> office next quarter (${o.buyOnMove ? "bought" : "rented"}).</p>` : nextOff ? `<p>Move to <b>${nextOff.name.toLowerCase()}</b> (${nextOff.desks} desks, ${fmtR(nextOff.move)} moving cost):
        <button class="small" data-move="rent">Rent (${fmtR(nextOff.rent)}/desk/month)</button> <button class="small" data-move="buy">Buy (${fmtR(BUY_PRICE[o.office + 1])})</button></p>` : "<p>Biggest office already.</p>"}
      <p class="note">Desks cap your headcount. Bigger offices are cheaper per desk. Buying saves rent but ties up capital: property is illiquid, so only 50% of its value counts towards free assets. A mortgage (below) spreads the cost.</p></div>
    <div class="card"><h3>Sales</h3>
      <label class="row">Marketing budget <span><input type="range" id="ops-mkt" min="0" max="1500000" step="50000" value="${o.marketing}"> <b>${fmtR(o.marketing)}</b> a quarter</span></label>
      <p class="note">Direct reach = full reach × (1 − e<sup>−M/R250k</sup>) = <b>${pct(reachMult(o.marketing), 0)}</b>. Diminishing returns: the second R250k buys much less than the first.${ea && ea.mktPerDirect ? ` Last year it cost you <b>${fmtR(ea.mktPerDirect)}</b> of marketing per direct policy sold.` : ""}</p>
      <p>${o.broker === "live" ? "🤝 <b>Broker agreements live.</b> You pay commission per policy (switch the channel on and off in the Market)." : o.broker === "pending" ? "🤝 Broker agreements signed: live next quarter." : `<button class="small" data-broker="1">Sign broker agreements (${fmtR(BROKER_FEE)} once)</button>`}</p>
      <p class="note">Marketing is a fixed budget you spend whether or not anything sells; broker commission is paid per policy sold. Fixed vs variable acquisition cost.</p></div>
  </div>
  <div class="grid2">
    <div class="card"><h3>Underwriting level <small>per channel</small></h3>
      ${["broker", "direct"].map((c) => `<label class="row">${c === "broker" ? "Broker" : "Direct"} <select data-uwlevel="${c}">${Object.entries(UW_LEVELS).map(([k, v]) => `<option value="${k}" ${o.uwLevel[c] === k ? "selected" : ""}>${v.name}</option>`).join("")}</select></label>
        <p class="note">${UW_LEVELS[o.uwLevel[c]].note}. Underwriter time ${UW_LEVELS[o.uwLevel[c]].time === 0 ? "none" : UW_LEVELS[o.uwLevel[c]].time === 1 ? "full" : "¼"}, ${fmtR(UW_LEVELS[o.uwLevel[c]].fee)} per application.</p>`).join("")}
      <p class="note">Less underwriting means more sales, fewer underwriters and no medical fees, but you keep the people other insurers decline. Their extra deaths are happening <b>now</b>, not in 20 years, so watch A/E in the first two policy years.${(() => { const L = G.history[G.history.length - 1]; return L ? ` Last year's A/E: <b>${((L.A.broker + L.A.direct) / Math.max(L.E.broker + L.E.direct, 1e-9)).toFixed(2)}</b>.` : ""; })()}</p></div>
    <div class="card"><h3>Borrowing <small>prime ${pct(PRIME, 1)} (game value)</small></h3>
      <p>🏠 <b>Mortgage:</b> ${o.mortgage > 0 ? `${fmtR(o.mortgage)} outstanding at ${pct(PRIME + 0.015, 1)}, ${o.mortQ} quarters left.` : o.owned ? `<button class="small" data-mortgage="1">Borrow ${fmtR(0.7 * o.building)} against your building (70%, 10 years, ${pct(PRIME + 0.015, 1)})</button>` : "needs an owned building."}</p>
      <p>🏦 <b>Subordinated loan:</b> ${o.sub > 0 ? `${fmtR(o.sub)} at ${pct(o.subRate, 1)}${o.covenant ? " (covenant breached)" : ""}, repaid in one go in ${Math.max(0, o.subQ - (G.history.length * 4 + G.q - 1))} quarters.` : statusOf() === "sup" ? "refused: banks won't lend to an insurer under supervision. Borrow before you need it." : (() => { const amt = Math.max(1e6, Math.round((0.5 * scrNow()) / 1e6) * 1e6); return `<button class="small" data-sub="${amt}">Borrow ${fmtR(amt)} (50% of SCR, 5 years, ${pct(PRIME + subSpread(), 1)})</button>`; })()}</p>
      <p class="note">Rate = prime + 3% at a cover ratio of 2 or more, +5% from 1.5, +7% below 1.5 (yours now: ${coverNow().toFixed(2)}). Covenant: below 1.2 the rate rises another 3%.</p>
      <p>🛟 <b>Standby facility:</b> ${o.facility ? `${fmtR(o.facility)} arranged (fee ${fmtR(o.facility * 0.005)} a year). Drawn automatically if free assets go negative.` : o.sub ? "not available while a subordinated loan is out." : statusOf() === "sup" ? "too late: arrange it while healthy." : (() => { const amt = Math.max(1e6, Math.round((0.5 * scrNow()) / 1e6) * 1e6); return `<button class="small" data-facility="${amt}">Arrange ${fmtR(amt)} (0.5% a year fee)</button>`; })()}</p>
      ${(() => { const L = G.history[G.history.length - 1]; if (!L) return ""; const own = G.assets - reservesTotal() - o.mortgage - o.sub; const roc = L.profit / Math.max(own, 1); return `<p>📊 Return on your own capital last year: <b>${pct(roc, 1)}</b> against a borrowing rate of ${pct(PRIME + subSpread(), 1)}. ${roc > PRIME + subSpread() ? "Your business earns more than debt costs, so borrowing to grow adds value." : "Debt costs more than your business earns right now: borrowing only buys time."}</p>`; })()}
      <p class="note">A plain loan adds cash and an equal debt, so free assets don't move. A subordinated loan ranks <b>behind policyholders</b>, so up to 50% of the SCR it counts as capital: it lifts free assets now, costs about 15% a year, and must be repaid in five years whether or not the growth came. Interest goes in the ledger as overhead.</p></div>
  </div>
  <div class="card"><h3>Research <small>external statistics you pay for · your own data is always free</small></h3><div class="rgrid">${research}</div>
    <p class="note"><em>After the demo: hire a research analyst who produces a report a quarter (research funded through wages).</em></p></div>
  <div class="grid2">
    <div class="card"><h3>Expense ledger <small>${last ? last.label : "after your first quarter"}</small></h3>
      ${last ? `<table class="fin"><tr><th style="text-align:left">Line</th><th>Amount</th><th style="text-align:left">Allocated to</th></tr>${lineRows}</table>` : `<p class="note">Press Next quarter to see where the money goes.</p>`}</div>
    <div class="card"><h3>Expense analysis <small>trailing ${ea ? ea.L.length : 0} quarter${ea && ea.L.length === 1 ? "" : "s"}</small></h3>
      ${ea ? `<table class="fin"><tr><th style="text-align:left">Unit cost</th><th>Your assumption</th><th>Actual</th><th></th></tr>
        ${cmp("Initial I per new policy", p.I, ea.I, "")}${cmp("Renewal e per policy a year", p.e, ea.e, "")}${cmp("Claim f per claim", p.f, ea.f, "")}</table>
        <p class="note">Î = initial costs ÷ new policies = ${fmtR(ea.by[0])} ÷ ${fmtN(ea.nNew)} = ${fmtR(ea.I)}<br>ê = renewal costs ÷ (average in force × years) = ${fmtR(ea.by[1])} ÷ (${fmtN(ea.inF)} × ${ea.yrs.toFixed(2)}) = ${fmtR(ea.e)}<br>
        Overhead ${fmtR(ea.ohYear)} a year = ${fmtR(ea.ohPerPol)} per policy today, or ${fmtR(ea.ohPlanned)} spread over a planned
        <input type="number" id="ops-planned" value="${o.planned}" step="500" min="500" style="width:6rem"> policies.</p>
        <p>Expense result: <b class="${ea.result < 0 ? "warnc" : ""}">${ea.result < 0 ? "overrun" : "surplus"} ${fmtR(Math.abs(ea.result))}</b> <small class="note">= (I − Î)·new + (e − ê)·in force·years + (f − f̂)·claims − overhead − one-offs</small></p>
        <button data-useexp="1">Use my expense analysis in pricing</button>
        <p class="note">Sets I = Î, e = ê + overhead over your planned volume, f = f̂ in the Product lab (uses an actuarial project). Spread overhead over today's small book and you're too dear to sell; over the volume you hope for and you under-charge if it doesn't come.</p>`
        : `<p class="note">After your first quarter you'll see unit costs here and how they compare with the I, e, f you priced with.</p>`}</div>
  </div>`;
}
function wireOps() {
  const root = $("ops-root");
  root.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || !G) return;
    const o = G.ops;
    if (b.dataset.hire) { const k = b.dataset.hire; if (desksUsed() >= OFFICES[o.office].desks) return; o.pending[k] += 1; o.oneOff.push([`Recruitment: ${ROLES[k].name.toLowerCase()}`, 0.15 * ROLES[k].salary]); }
    if (b.dataset.fire) { const k = b.dataset.fire; if (o.staff[k] <= (MIN_STAFF[k] || 0)) return; o.staff[k] -= 1; o.oneOff.push([`Severance: ${ROLES[k].name.toLowerCase()}`, ROLES[k].salary / 12]); }
    if (b.dataset.move && o.officeMove == null && o.office < OFFICES.length - 1) {
      if (o.mortgage > 0 && o.owned) { G.assets -= o.mortgage; o.mortgage = 0; } // selling the old building repays its mortgage
      o.officeMove = o.office + 1; o.buyOnMove = b.dataset.move === "buy"; o.oneOff.push([`Office move to ${OFFICES[o.officeMove].name.toLowerCase()}`, OFFICES[o.officeMove].move]);
    }
    if (b.dataset.buyhere && !o.owned && o.office > 0) { o.owned = true; o.building = BUY_PRICE[o.office]; addNews(`🏠 You buy your ${OFFICES[o.office].name.toLowerCase()} office for ${fmtR(o.building)}.`, true); }
    if (b.dataset.mortgage && o.owned && !o.mortgage) { o.mortgage = 0.7 * o.building; o.mortQ = 40; G.assets += o.mortgage; addNews(`🏠 Mortgage of ${fmtR(o.mortgage)} taken out over 10 years.`, true); }
    if (b.dataset.facility && !o.facility) { o.facility = +b.dataset.facility; addNews(`🛟 Standby credit facility of ${fmtR(o.facility)} arranged.`); }
    if (b.dataset.sub && !o.sub && statusOf() !== "sup") { o.subRate = PRIME + subSpread(); o.sub = +b.dataset.sub; o.subQ = G.history.length * 4 + G.q - 1 + 20; G.assets += o.sub; addNews(`🏦 Subordinated loan of ${fmtR(o.sub)} at ${pct(o.subRate, 1)}, repayable in 5 years.`, true); }
    if (b.dataset.broker && o.broker === "none") { o.broker = "pending"; o.oneOff.push(["Broker agreements", BROKER_FEE]); }
    if (b.dataset.research) { const k = b.dataset.research; o.research[k] = Math.min(G.year, G.cfg.horizon); o.oneOff.push([`Research: ${RESEARCH[k].name.toLowerCase()}`, RESEARCH[k].fee, "research"]); }
    if (b.dataset.useexp) { const ea = expenseAnalysis(); if (ea && !isNaN(ea.I + ea.e + ea.f)) { G.product.I = Math.round(ea.I / 10) * 10; G.product.e = Math.round((ea.e + ea.ohPlanned) / 10) * 10; G.product.f = Math.round(ea.f / 10) * 10; useProject("Reprice level term"); bindProduct(); addNews(`📐 Expense basis updated from your own expense analysis: I = ${fmtR(G.product.I)}, e = ${fmtR(G.product.e)}, f = ${fmtR(G.product.f)}.`, true); } }
    renderAll();
  });
  root.addEventListener("change", (e) => {
    if (!G) return;
    if (e.target.id === "ops-mkt") { G.ops.marketing = +e.target.value; renderAll(); }
    if (e.target.dataset.uwlevel) { G.ops.uwLevel[e.target.dataset.uwlevel] = e.target.value; addNews(`🩺 ${e.target.dataset.uwlevel === "broker" ? "Broker" : "Direct"} underwriting set to ${UW_LEVELS[e.target.value].name.toLowerCase()}.`); renderAll(); }
    if (e.target.id === "ops-planned") { G.ops.planned = Math.max(500, +e.target.value || 5000); renderAll(); }
  });
  root.addEventListener("input", (e) => { if (e.target.id === "ops-mkt") e.target.nextElementSibling.textContent = fmtR(+e.target.value); });
}

wire();
