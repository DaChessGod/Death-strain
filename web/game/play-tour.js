// Claude-written. The year-long guided tour (Devon, 13 Dec): after each of the first four quarters a short spotlight tour on the Play page
// points at what changed, with observations made from the player's own numbers, plus a History tour. Built on tour.js.
//   quarter 1: value, premium and profit, the book, solvency, then on to History
//   quarter 2: what changed since quarter 1, why A/E is noise, value against rivals
//   quarter 3: capital cover and the profit trend, then the profit test
//   quarter 4: the year in review (the debrief card), value over the year, then History
import { startTour, tourActive, tourSeen, tourText } from "./tour.js";
import { guideOff } from "./guide.js";
import { solvency } from "./play.js";
import { COLORS, lineChart } from "./charts.js";
import { F2, N, P, Rm, TABLE_NAME, place } from "./ui.js";

const sum = (a) => (a ?? []).reduce((s, v) => s + (v ?? 0), 0);
const go = (screen) => () => document.dispatchEvent(new CustomEvent("goto", { detail: { screen } }));
const arrow = (now, before, f = (x) => x) => (before == null || now == null || !isFinite(now) || !isFinite(before) ? "" : now === before ? " (no change)" : ` (${now > before ? "up" : "down"} from ${f(before)})`);
const kept = (steps) => steps.filter((s) => !s.target || document.querySelector(s.target)); // skip a step whose element is not on the page

/** Steps for the tour after quarter n (1 to 4; later quarters reuse the quarter 2 "what changed" tour). */
function quarterSteps(n, rows, report) {
  const a = rows.at(-1), b = rows.at(-2), sv = solvency({ ...a, status: a.status });
  const lost = a.lost_sales ?? 0, deaths = sum(report?.deaths);
  const hover = (sel, what) => ({ text: `Point at a dot on the chart: ${what}.`, on: sel + " circle", event: "mouseover", done: "Each dot is one quarter's figure." });
  const end = (extra = []) => ({ target: null, title: "That is this quarter", body: tourText({ look: "You have seen what changed. The next quarter has its own short tour.", act: n === 1 ? ["<b>Open History</b> to see your first record.", "Then go to <b>Decisions</b> for your next move."] : "Go and make your next decisions.", note: "Replay this tour any time from the Quarter tour button." }),
    actions: [...extra, { label: "Go to Decisions →", run: go("decisions") }, { label: "Stay here", ghost: true }] });
  if (n === 1) return [
    { target: null, title: "Your first quarter is in", body: tourText({ look: `You sold <b>${N(a.new_business)}</b> new policies and now hold <b>${N(a.in_force)}</b>.`, act: "Let us look at what that did to the company: its value, its money, its book and its capital.", note: "You get a short tour like this after each quarter of your first year." }) },
    { target: "#pl-hero", title: "Your value", body: tourText({ look: `Market cap <b>${Rm(a.market_cap)}</b>. ${a.rank == null ? "You are <b>not ranked until your first sale</b>." : `You are <b>${place(a)}</b> ${TABLE_NAME[a.table]}.`} The score is shareholder value: market cap, plus dividends, less capital raised.`, note: "It starts near the capital you put in, and moves as the book earns or loses money." }) },
    { target: "#pl-tiles", title: "Premium and profit", body: tourText({
      look: `Premium <b>${Rm(a.premiums)}</b>, profit <b>${Rm(a.profit)}</b>.
        <ul><li>Premium is small because policies sold during the quarter earn only part of a quarter's premium.</li><li>Expenses run in full from day one.</li>${a.profit < 0 ? "<li><b>A loss this early is normal.</b></li>" : ""}</ul>`,
      note: "From next quarter each tile shows its change since the last one." }) },
    { target: "#pl-report", title: "What happened to the book", body: tourText({
      look: `<b>${N(a.in_force)}</b> policies in force after <b>${N(a.new_business)}</b> sales and ${N(deaths)} deaths.`,
      act: lost > 0 ? `You turned away <b>${N(lost)}</b> applicants for lack of underwriter time. That is lost value: <b>hire underwriters</b> on Decisions.` : "No applicants were turned away: your team coped. Check this line every quarter." }) },
    { target: "#pl-solv", title: "Solvency", body: tourText({ look: `<b>${sv.word}</b>: SCR cover <b>${F2(a.cover_ratio)}</b>.`,
      note: (a.cover_ratio >= 10 ? "<b>This is very high only because your book is tiny.</b> " : "") + "As the book grows, the capital you must hold (SCR) grows too, but your capital does not. Below 1.5 is under target; below 1.0 is a shortfall." }) },
    end([{ label: "Open History →", run: go("history") }]),
  ];
  if (n === 3) return [
    { target: null, title: "Quarter 3 is in", body: tourText({ look: `In force <b>${N(a.in_force)}</b>, profit <b>${Rm(a.profit)}</b>, cover <b>${F2(a.cover_ratio)}</b>.`, act: "Two things matter this quarter: your capital, and whether profit is improving." }) },
    { target: "#pl-solv", title: "Capital cover", body: tourText({
      look: `Cover is <b>${F2(a.cover_ratio)}</b>${arrow(a.cover_ratio, b?.cover_ratio, F2)}. <b>${sv.word}.</b>`,
      note: a.cover_ratio < 1.5 ? "Under the 1.5 target: new products are blocked and loans cost more. Slow growth, add capital or reinsure." : "Comfortably above target: you have room to grow faster." }) },
    { target: "#pl-profit", title: "The profit trend", body: tourText({
      look: `Operating profit each quarter, against the <b>industry average</b>. ${b && a.profit > b.profit ? "It is <b>improving</b>: premium is building faster than costs." : "It is <b>not improving yet</b>: compare expenses with the size of the book."}`,
      note: "Each quarter's new policies cost money now and pay back over years." }),
      task: hover("#pl-profit", "that quarter's profit") },
    { target: null, title: "Price on value", body: tourText({ look: "Before you change your price, see what one policy earns over its whole life.", act: "Open the <b>Profit test</b>: it shows margin, NPV and IRR for a model policy." }),
      actions: [{ label: "Open Profit test →", run: go("profit") }, { label: "Go to Decisions", run: go("decisions"), ghost: true }, { label: "Stay here", ghost: true }] },
  ];
  if (n === 4) {
    const sold = sum(rows.slice(0, 4).map((r) => r.new_business)), prof = sum(rows.slice(0, 4).map((r) => r.profit));
    return [
      { target: null, title: "Year one is done", body: tourText({ look: `You sold <b>${N(sold)}</b> policies, hold <b>${N(a.in_force)}</b>, and made <b>${Rm(prof)}</b> operating profit over the year.`, act: "Here is your year in review." }) },
      { target: "#debrief", title: "The year in review", body: tourText({ look: "Quarter 1 beside quarter 4, with a plain explanation of why each number moved.", act: ["Read the table on the left.", "Read the notes on the right: they tell you what to fix first."] }) },
      { target: "#pl-cap", title: "Your value over the year", body: tourText({ look: `Market cap <b>${Rm(a.market_cap)}</b>${a.rank == null ? "" : `, <b>${place(a)}</b> ${TABLE_NAME[a.table]}`}. The dashed lines are the industry average and the top rival.` }),
        task: hover("#pl-cap", "that quarter's market cap") },
      end([{ label: "Open History →", run: go("history") }]),
    ];
  }
  // quarter 2, and any later quarter replayed from the button
  const dIn = b ? a.in_force - b.in_force : 0;
  return [
    { target: null, title: `Quarter ${rows.length} is in`, body: tourText({ look: `In force <b>${N(a.in_force)}</b>${arrow(a.in_force, b?.in_force, N)}, market share <b>${P(a.market_share)}</b>${arrow(a.market_share, b?.market_share, (x) => P(x))}.`, act: "Let us see what changed since last quarter." }) },
    { target: "#pl-tiles", title: "What changed", body: tourText({
      look: `Each tile shows its change since last quarter.
        <ul><li>Policies <b>${dIn >= 0 ? "up" : "down"} ${N(Math.abs(dIn))}</b>.</li><li>Premium <b>${Rm(a.premiums)}</b>${arrow(a.premiums, b?.premiums, Rm)}.</li><li>Profit <b>${Rm(a.profit)}</b>${arrow(a.profit, b?.profit, Rm)}.</li></ul>`,
      note: a.market_share < a.industry_share ? "Your share is below the industry average: rivals have bigger books. Check price and reach on the Market page." : "Your share is above the industry average. Keep an eye on capital as you grow." }) },
    { target: "#t-ae_count", title: "A/E is mostly noise", body: tourText({
      look: `A/E by count is <b>${a.ae_count == null ? "not defined yet" : F2(a.ae_count)}</b>. It compares actual deaths with the deaths your table expected.`,
      note: "With so few deaths it swings wildly. Do not reprice on it yet: trust grows with experience." }) },
    { target: "#pl-cap", title: "Value against rivals", body: tourText({ look: "Your market cap against the <b>industry average</b> and the <b>top rival</b>." }), task: hover("#pl-cap", "that quarter's market cap") },
    end(),
  ];
}

let pending = null;
/** Start (or replay) the quarter tour. `auto` only starts it when the guide is on and this quarter's tour has not been seen. */
export function quarterTour(summary, rows, report, auto) {
  const n = summary.played_steps;
  if (!rows.length || n < 1) return;
  const id = `year-q${Math.min(n, 4)}${n > 4 ? "-replay" : ""}`;
  if (auto && (guideOff() || n > 4 || tourSeen(id))) return;
  startTour({ id, steps: kept(quarterSteps(n > 4 ? 2 : n, rows, report)) });
}

/** The History tour: before there are charts (one quarter), then how to read them. */
export function historyTour(rows, auto) {
  const id = rows.length < 2 ? "history-first" : "history-charts";
  if (auto && (guideOff() || tourSeen(id))) return;
  const example = lineChart({ labels: ["Y1Q1", "Y1Q2", "Y1Q3", "Y1Q4"], fmt: Rm, height: 130, title: "Example market cap (illustration)", series: [{ name: "Example", color: COLORS.you, values: [10e6, 9.6e6, 10.4e6, 11.5e6] }] });
  const first = [
    { target: "#history-body table", title: "The totals", body: tourText({ look: "Everything so far added up: <b>premiums</b> in, <b>claims</b> and <b>expenses</b> out, and the policies you hold.", note: "It grows each quarter and becomes your post-mortem if things go wrong." }) },
    { target: "#history-body ul", title: "What to look at", body: tourText({ look: "When something looks off, the game points at it here, in plain words.", act: "Treat these as leads: check each against the Decisions page." }) },
    { target: "#hist-charts", title: "Charts come next", body: tourText({ look: "From the second quarter this page draws one chart per key number: value, profit, cover, share and more.", note: "An example, not your data:", extra: example }) },
    { target: null, title: "That is History", body: tourText({ look: "Come back after quarter 2 to see the charts start.", act: "Go on to your next decisions." }), actions: [{ label: "Go to Decisions →", run: go("decisions") }, { label: "Stay here", ghost: true }] },
  ];
  const charts = [
    { target: "#hist-charts", place: "left", title: "One chart per key number", body: tourText({ look: "Market cap, profit, premium and claims, free assets, cover, policies, share and A/E, quarter by quarter. Dashed lines are the industry average or a target." }),
      task: { text: "Point at a dot on any chart.", on: "#hist-charts circle", event: "mouseover", done: "Each dot is one quarter's figure." } },
    { target: "#hist-charts", place: "left", title: "Your decisions, on the charts", body: tourText({ look: "<b>Orange dots</b> at the top of a chart mark quarters where you changed something.", act: "Point at one to see what you changed. Then ask: did the line move afterwards?" }) },
    { target: null, title: "That is History", body: tourText({ look: "History is how you learn which decisions worked.", act: "Go on to your next decisions." }), actions: [{ label: "Go to Decisions →", run: go("decisions") }, { label: "Stay here", ghost: true }] },
  ];
  startTour({ id, steps: kept(rows.length < 2 ? first : charts) });
}

/** Short tour of the Decisions page after quarter n (first year): what changed since you last set it, and a nudge to visit History. */
export function decisionsChangeTour(rows) {
  const n = rows.length, a = rows.at(-1), b = rows.at(-2), lost = a?.lost_sales ?? 0;
  if (!a) return;
  const steps = kept([
    { target: ".card.guide", title: `Back on Decisions, after quarter ${n}`, body: tourText({
      look: `What changed since you last set these: <b>${N(a.new_business)}</b> sold, <b>${N(a.in_force)}</b> in force${b ? ` (${a.in_force >= b.in_force ? "up" : "down"} from ${N(b.in_force)})` : ""}, cover <b>${F2(a.cover_ratio)}</b>.`,
      act: lost > 0 ? `You turned away <b>${N(lost)}</b> applicants for lack of underwriter time. Look at staffing.` : "No applicants were turned away, so staffing coped.", note: "Hires you made arrive one quarter later." }) },
    { target: "#levers-card", title: "Your levers stay as you left them", body: tourText({
      look: "Nothing resets: price, marketing and the rest are what you chose last time. You only change what you want to.",
      act: "Change the margin and watch what happens in the preview." }),
      task: { text: "Change one of the three key levers.", on: "#levers-card input", event: "input", done: "The preview recalculates on your current book." } },
    { target: "#impact", place: "left", title: "The preview uses your new book", body: tourText({
      look: "Rates, share of new sales, profit per policy and capital: all recalculated from where you stand now.",
      note: "Expected values: the quarter still has random deaths." }) },
    { target: null, title: "One more stop: History", body: tourText({
      look: "History records every quarter and starts drawing charts from the second one.",
      act: "<b>Visit History</b> before you run the quarter, or any time later.", note: "Then press <b>Run quarter</b> here." }),
      actions: [{ label: "Open History →", run: go("history") }, { label: "Stay here", ghost: true }] },
  ]);
  startTour({ id: "decisions-after-q" + Math.min(n, 4), steps });
}
