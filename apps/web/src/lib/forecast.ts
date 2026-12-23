import { JALALI_MONTHS_EN, JALALI_MONTHS_FA } from "@resana/ui/jalali";

/** How many rewards and how much money (Rials, as the API sends it). */
export interface Sum {
  count: number;
  amount: { amount: number };
}

export interface ForecastMonth {
  /** Jalali month: `1405-08`. */
  month: string;
  starts_on: string;
  ends_on: string;
  current: boolean;
  paid: Sum;
  expected: Sum;
  on_hold: Sum;
}

/** The three parts of a month's column, from the baseline up. */
export const SERIES = ["paid", "expected", "on_hold"] as const;
export type Series = (typeof SERIES)[number];

export type AxisUnit = "toman" | "thousand" | "million" | "billion";

/** Toman of one month, the three parts together. */
export function monthToman(month: ForecastMonth): number {
  return SERIES.reduce((sum, series) => sum + Math.trunc(month[series].amount.amount / 10), 0);
}

/** A round figure at or above `value`: 1, 2, 2.5 or 5 times a power of ten, so the axis ends on a clean tick. */
export function niceCeil(value: number): number {
  if (!(value > 0)) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 2.5, 5]) {
    if (value <= step * power) return step * power;
  }
  return 10 * power;
}

/** What the axis counts in, so its ticks stay short: ۰ · ۲۵ · ۵۰ (million Toman). */
export function axisScale(topToman: number): { divisor: number; unit: AxisUnit } {
  if (topToman >= 1e9) return { divisor: 1e9, unit: "billion" };
  if (topToman >= 1e6) return { divisor: 1e6, unit: "million" };
  if (topToman >= 1e3) return { divisor: 1e3, unit: "thousand" };
  return { divisor: 1, unit: "toman" };
}

/** The axis of a set of months: its top, the unit and three ticks from the baseline up. */
export function axisOf(months: readonly ForecastMonth[]) {
  const top = niceCeil(Math.max(0, ...months.map(monthToman)));
  return { top, ...axisScale(top), ticks: [0, top / 2, top] };
}

/** `1405-08` → "آبان" / "Aban". */
export function monthName(month: string, locale: "fa" | "en"): string {
  const index = Number(month.slice(5, 7)) - 1;
  return (locale === "fa" ? JALALI_MONTHS_FA : JALALI_MONTHS_EN)[index] ?? month;
}

/** The month whose column is tallest among those still to come (this month included), if any has money. */
export function peakMonth(months: readonly ForecastMonth[]): ForecastMonth | null {
  const start = months.findIndex((month) => month.current);
  const coming = start < 0 ? months : months.slice(start);
  const peak = coming.reduce<ForecastMonth | null>(
    (best, month) => (monthToman(month) > (best ? monthToman(best) : 0) ? month : best),
    null,
  );
  return peak;
}

/** `?ahead=` of the page: 3, 6 or 12 months; anything else is 6. */
export function parseAhead(value: string | string[] | undefined): 3 | 6 | 12 {
  const asked = Number(Array.isArray(value) ? value[0] : value);
  return asked === 3 || asked === 12 ? asked : 6;
}
