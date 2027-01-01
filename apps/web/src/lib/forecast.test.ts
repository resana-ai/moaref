import { describe, expect, it } from "vitest";
import {
  axisOf,
  axisScale,
  type ForecastMonth,
  monthName,
  monthToman,
  niceCeil,
  parseAhead,
  peakMonth,
} from "./forecast";

const sum = (toman: number, count = toman ? 1 : 0) => ({ count, amount: { amount: toman * 10 } });
const month = (name: string, paid = 0, expected = 0, held = 0, current = false): ForecastMonth => ({
  month: name,
  starts_on: "2026-10-23",
  ends_on: "2026-11-21",
  current,
  paid: sum(paid),
  expected: sum(expected),
  on_hold: sum(held),
});

describe("reward forecast", () => {
  it("sums whole rials before comparing months with fractional toman", () => {
    const current = month("1405-07", 0.9, 0.8, 0.7, true);
    const next = month("1405-08", 2);
    expect(monthToman(current)).toBe(2.4);
    expect(peakMonth([current, next])).toBe(current);
    expect(axisOf([current, next]).top).toBe(2.5);
  });

  it("ends the axis on a round figure and counts it in a short unit", () => {
    expect([0, -5, Number.NaN].map(niceCeil)).toEqual([1, 1, 1]);
    expect([1, 1.2, 2.1, 2.6, 5.1, 9.9, 10].map(niceCeil)).toEqual([1, 2, 2.5, 5, 10, 10, 10]);
    expect(niceCeil(31_000_000)).toBe(50_000_000);
    expect(niceCeil(120_000_000)).toBe(200_000_000);
    expect(axisScale(2_500_000_000)).toEqual({ divisor: 1e9, unit: "billion" });
    expect(axisScale(50_000_000)).toEqual({ divisor: 1e6, unit: "million" });
    expect(axisScale(5_000)).toEqual({ divisor: 1e3, unit: "thousand" });
    expect(axisScale(500)).toEqual({ divisor: 1, unit: "toman" });
  });

  it("adds a month's three parts and builds the axis from the tallest month", () => {
    const months = [month("1405-07", 10_000_000), month("1405-08", 5_000_000, 20_000_000, 6_000_000, true)];
    expect(monthToman(months[1] as ForecastMonth)).toBe(31_000_000);
    expect(axisOf(months)).toEqual({
      top: 50_000_000,
      divisor: 1e6,
      unit: "million",
      ticks: [0, 25_000_000, 50_000_000],
    });
    expect(axisOf([])).toEqual({ top: 1, divisor: 1, unit: "toman", ticks: [0, 0.5, 1] });
  });

  it("names Jalali months and finds the tallest month still to come", () => {
    expect(monthName("1405-08", "fa")).toBe("آبان");
    expect(monthName("1405-01", "en")).toBe("Farvardin");
    expect(monthName("1405-13", "en")).toBe("1405-13");
    const months = [
      month("1405-07", 90_000_000),
      month("1405-08", 0, 10_000_000, 0, true),
      month("1405-09", 0, 20_000_000, 5_000_000),
      month("1405-10"),
    ];
    expect(peakMonth(months)?.month).toBe("1405-09");
    expect(peakMonth([month("1405-07", 90_000_000), month("1405-08", 0, 0, 0, true)])).toBeNull();
    expect(peakMonth([month("1405-07", 5), month("1405-08", 7)])?.month).toBe("1405-08");
  });

  it("reads the window from ?ahead=", () => {
    expect([parseAhead("3"), parseAhead("12"), parseAhead("6"), parseAhead("9"), parseAhead(undefined)]).toEqual([
      3, 12, 6, 6, 6,
    ]);
    expect(parseAhead(["12", "3"])).toBe(12);
  });
});
