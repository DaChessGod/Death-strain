// Claude-written. Profit test tour (Devon, 13 Dec): the page after Decisions. "Do the prices you just set make money?"
// Short and interactive like the Market tour; ends by sending the player back to Run quarter on Decisions.
import { startTour, tourSeen, tourText } from "./tour.js";
import { guideOff } from "./guide.js";

const go = (screen) => () => document.dispatchEvent(new CustomEvent("goto", { detail: { screen } }));
const kept = (steps) => steps.filter((s) => !s.target || document.querySelector(s.target));

export function profitTour(auto) {
  const id = "profit";
  if (auto && (guideOff() || tourSeen(id))) return;
  const steps = kept([
    { target: "#profit > .card", title: "Does a policy make money?", body: tourText({
      look: "The profit test follows <b>one model policy</b> from the day it is sold to the day it ends: premiums in, claims, expenses and commission out, tax at the end.",
      act: "It uses <b>your current rates</b>, so this is the check on the prices you just set.", note: "Change the age, term or sum to test a different customer." }),
      task: { text: "Change the <b>entry age</b>, then press <b>Run profit test</b>.", on: "#pt-run", event: "click", done: "That is the test run for your customer." } },
    { target: "#pt-out .card", place: "right", title: "The profit breakdown", body: tourText({
      look: "Read it left to right: <b>premiums</b> at the start, then what the policy pays out, and what is <b>left as profit</b> at the end.",
      act: "Claims are the big bar. If they eat most of the premium the margin is thin.", note: "These are undiscounted rand over the whole life of one policy." }) },
    { target: "#pt-out .cols-main .card:last-child", place: "left", title: "Key metrics", body: tourText({
      look: "The <b>claims ratio</b> and rate per R1,000 are free. <b>NPV, IRR and margin</b> unlock with the first model upgrade.",
      act: "NPV above zero means the policy earns more than your required return.", note: "Hover a metric name for what it means." }) },
    { target: "#pt-out .tabs", title: "More views", body: tourText({
      look: "<b>Cash flow</b> by policy year, <b>Stress tests</b> (worse mortality, lapses, expenses, interest), <b>New business</b> (what you really sold last quarter) and <b>Model upgrades</b>.",
      act: "Open <b>Model upgrades</b> to see what each level unlocks." }),
      task: { text: "Click the <b>Model upgrades</b> tab.", on: "[data-tab=upgrades]", event: "click", done: "Upgrades are actuary projects, planned on Decisions." } },
    { target: null, title: "Now run the quarter", body: tourText({
      look: "If the numbers look healthy, your prices are sound. If not, change them.", act: ["Go back to <b>Decisions</b>.", "Adjust the rates if you need to.", "Press <b>Run quarter</b>."], note: "Replay this tour from the button at the top of the page." }),
      actions: [{ label: "Go to Decisions →", run: go("decisions") }, { label: "Stay here", ghost: true }] },
  ]);
  startTour({ id, steps });
}
