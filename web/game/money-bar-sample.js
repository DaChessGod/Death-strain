// Claude-written. Made-up forecast in the shape of game_api.forecast (stage-3.md 3A.4), for looking at the money bar before the
// engine part exists. Only loaded with ?sample in the address. Marketing is the one setting it reacts to.
const row = (extra = 0, q = 1) => {
  const money_in = { premiums: 9_420_000 * q, investment: 890_000 * q, reinsurance: 0 };
  const money_out = { claims: 3_570_000 * q, commission: 1_610_000 * q, staff: 1_900_000 * q, marketing: 1_000_000 * q + extra * q, office: 300_000 * q, other: 490_000 * q, one_off: 0, reinsurance: 0 };
  money_in.total = money_in.premiums + money_in.investment;
  money_out.total = Object.values(money_out).reduce((a, b) => a + b, 0);
  const reserve_change = 20_000 * q, profit = money_in.total - money_out.total - reserve_change;
  const available = 23_100_000 - extra * q, scr = 16_710_000;
  return { money_in, money_out, reserve_change, profit, profit_low: profit - 2_600_000 * Math.sqrt(q), profit_high: profit + 2_600_000 * Math.sqrt(q),
    assets: 39_850_000 - extra * q, scr, available_capital: available, cover: (available + scr) / scr, sales: Math.round((481 + extra / 5000) * q), lost_sales: 0, in_force: 4334 };
};
const extraOf = (json) => { const d = JSON.parse(json); return d.marketing_budget === undefined ? 0 : d.marketing_budget - 1_000_000; };
const side = (extra, quarters) => ({ rows: Array.from({ length: quarters }, () => row(extra)), year: row(extra, quarters) });

export function forecast(json, quarters = 1) {
  const extra = extraOf(json);
  return { refused: null, quarters, before: side(0, quarters), after: side(extra, quarters),
    why: extra ? [{ key: "marketing", change: -extra, text: `Marketing costs R${(Math.abs(extra) / 1e6).toFixed(1)}m ${extra > 0 ? "more" : "less"}.` }] : [],
    notes: ["Assumes rivals keep today's prices"] };
}

export function forecast_split(json) {
  const extra = extraOf(json);
  return { items: extra ? [{ text: "Marketing budget", profit: -4 * extra, available_capital: -4 * extra }] : [] };
}
