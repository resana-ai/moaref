import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";
import en from "@/i18n/messages/en.json";
import fa from "@/i18n/messages/fa.json";
import type { ForecastMonth } from "@/lib/forecast";
import { ForecastChart } from "./forecast-chart";

const sum = (toman: number, count = toman ? 1 : 0) => ({ count, amount: { amount: toman * 10 } });
const month = (name: string, paid: number, expected: number, held: number, current = false): ForecastMonth => ({
  month: name,
  starts_on: "2026-10-23",
  ends_on: "2026-11-21",
  current,
  paid: sum(paid),
  expected: sum(expected),
  on_hold: sum(held),
});
const months = [
  month("1405-07", 10_000_000, 0, 0),
  month("1405-08", 5_000_000, 15_000_000, 0, true),
  month("1405-09", 0, 20_000_000, 20_000_000),
  month("1405-10", 0, 0, 0),
];

const show = (locale: "fa" | "en") =>
  render(
    <NextIntlClientProvider locale={locale} messages={locale === "fa" ? fa : en} timeZone="Asia/Tehran">
      <ForecastChart months={months} />
    </NextIntlClientProvider>,
  );

describe("reward forecast chart", () => {
  it("draws a column per month with its parts stacked from the baseline and a legend for all three", () => {
    const { container } = show("fa");
    const f = fa.forecast;
    const legend = container.querySelector("figcaption ul") as HTMLElement;
    expect(
      within(legend)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([f.series.paid, f.series.expected, f.series.on_hold]);
    expect(screen.getByText(f.unit.million)).toBeInTheDocument();

    const columns = [...container.querySelectorAll<HTMLElement>("li[data-month]")];
    expect(columns.map((column) => column.dataset.month)).toEqual(["1405-07", "1405-08", "1405-09", "1405-10"]);
    const parts = (column: HTMLElement) =>
      [...column.querySelectorAll<HTMLElement>("[data-series]")].map((part) => part.dataset.series);
    expect(parts(columns[0] as HTMLElement)).toEqual(["paid"]);
    expect(parts(columns[1] as HTMLElement)).toEqual(["paid", "expected"]);
    expect(parts(columns[2] as HTMLElement)).toEqual(["expected", "on_hold"]);
    expect(parts(columns[3] as HTMLElement)).toEqual([]);

    // the axis ends on 50 million; a column is as tall as its month's share of that
    const bar = (column: HTMLElement) => column.querySelector<HTMLElement>("div[aria-hidden]")?.style.height;
    expect(columns.map((column) => bar(column as HTMLElement))).toEqual(["20%", "40%", "80%", "0%"]);
    // only the topmost part has the rounded end; parts grow with their amounts
    const top = columns[2]?.querySelectorAll<HTMLElement>("[data-series]");
    expect(top?.[0]).not.toHaveClass("rounded-t-[4px]");
    expect(top?.[1]).toHaveClass("rounded-t-[4px]");
    expect(top?.[0]?.style.flexGrow).toBe(top?.[1]?.style.flexGrow);
  });

  it("gives every column its figures to keyboard and screen reader, and labels only the peak", () => {
    const { container } = show("fa");
    const columns = [...container.querySelectorAll<HTMLElement>("li[data-month]")];
    expect(columns.every((column) => column.tabIndex === 0)).toBe(true);
    expect(columns[1]).toHaveAccessibleName(
      "آبان ۱۴۰۵ — پرداخت‌شده: ۵٬۰۰۰٬۰۰۰ تومان (۱ پاداش)؛ در انتظار سررسید: ۱۵٬۰۰۰٬۰۰۰ تومان (۱ پاداش)؛ نگه‌داشته: ۰ تومان (بدون پاداش)",
    );
    const tips = within(columns[1] as HTMLElement).getByRole("tooltip", { hidden: true });
    expect(tips).toHaveTextContent("آبان ۱۴۰۵ · این ماه");
    expect(tips).toHaveTextContent("۱۵٬۰۰۰٬۰۰۰ تومان");
    // the tallest month still to come carries its total; no other column prints a number
    const labels = columns.map((column) => column.querySelector("span.absolute")?.textContent ?? null);
    expect(labels).toEqual([null, null, "۴۰", null]);
    // ticks: 0, 25 and 50 (million Toman)
    const ticks = [...container.querySelectorAll(".tabular.w-9")].map((tick) => tick.textContent);
    expect(ticks).toEqual(["۰", "۲۵", "۵۰"]);
    // month names under the columns, this month marked
    // under the columns: the month's number for a phone, its name elsewhere, the year where it starts
    const names = [...container.querySelectorAll("figure > div ol[aria-hidden] li")];
    expect(names.map((name) => [...name.querySelectorAll("span")].map((part) => part.textContent))).toEqual([
      ["۷", "مهر", "۱۴۰۵"],
      ["۸", "آبان", ""],
      ["۹", "آذر", ""],
      ["۱۰", "دی", ""],
    ]);
    expect(names[1]).toHaveClass("font-semibold");
    expect(names[2]).toHaveAttribute("title", "آذر ۱۴۰۵");
  });

  it("marks the year again where a new one begins", () => {
    const { container } = render(
      <NextIntlClientProvider locale="en" messages={en} timeZone="Asia/Tehran">
        <ForecastChart
          months={[month("1405-12", 0, 5, 0, true), month("1406-01", 0, 5, 0), month("1406-02", 0, 0, 0)]}
        />
      </NextIntlClientProvider>,
    );
    const years = [...container.querySelectorAll("ol[aria-hidden] li span:last-child")].map((year) => year.textContent);
    expect(years).toEqual(["1405", "1406", ""]);
    expect((container.querySelector("figure > div > div") as HTMLElement).style.minWidth).toBe("6.5rem");
  });

  it("reads in English", () => {
    const { container } = show("en");
    expect(screen.getByText(en.forecast.unit.million)).toBeInTheDocument();
    const column = container.querySelector<HTMLElement>('li[data-month="1405-09"]');
    expect(column).toHaveAccessibleName(
      "Azar 1405 — Paid: 0 Toman (no rewards)؛ Coming due: 20,000,000 Toman (1 reward)؛ On hold: 20,000,000 Toman (1 reward)",
    );
  });
});
