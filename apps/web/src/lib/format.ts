import {
  formatDate,
  formatDateTime,
  formatNumber,
  formatPercent,
  formatRelative,
  type Locale,
  localizeDigits,
} from "@resana/ui/format";

/** One object with every display formatter for a locale (Persian digits, Jalali dates, Toman). */
export function formatter(locale: string) {
  const l: Locale = locale === "en" ? "en" : "fa";
  const inToman = (money: { amount: number } | number) => (typeof money === "number" ? money : money.amount) / 10;
  return {
    locale: l,
    number: (value: number) => formatNumber(value, l),
    percent: (ratio: number | null | undefined, digits = 0) => (ratio == null ? "—" : formatPercent(ratio, l, digits)),
    /** Rials (the API's integer money) → "۱۵٬۰۰۰٬۰۰۰ تومان". */
    money: (money: { amount: number } | number | null | undefined) =>
      money == null ? "—" : `${formatNumber(inToman(money), l)} ${l === "fa" ? "تومان" : "Toman"}`,
    /** Rials → a short figure and its unit for KPI tiles ("۲۵٫۵" + "میلیون تومان"), so big sums fit. */
    moneyStat: (money: { amount: number } | number | null | undefined): { value: string; unit?: string } => {
      if (money == null) return { value: "—" };
      const toman = inToman(money);
      const [scale, fa, en] =
        Math.abs(toman) >= 1e9
          ? [1e9, "میلیارد تومان", "billion Toman"]
          : Math.abs(toman) >= 1e6
            ? [1e6, "میلیون تومان", "million Toman"]
            : [1, "تومان", "Toman"];
      return {
        value: formatNumber(toman / scale, l, { maximumFractionDigits: 1 }),
        unit: l === "fa" ? fa : en,
      };
    },
    date: (iso: string | null | undefined) => (iso ? formatDate(iso, l) : "—"),
    dateLong: (iso: string | null | undefined) => (iso ? formatDate(iso, l, "long") : "—"),
    dateTime: (iso: string | null | undefined) => (iso ? formatDateTime(iso, l) : "—"),
    relative: (iso: string | null | undefined) => (iso ? formatRelative(iso, l) : "—"),
    digits: (value: string | number) => localizeDigits(value, l),
    /** A decimal from the API ("2.00", "1.50") → "۲", "۱٫۵". */
    factor: (value: string | number) => formatNumber(Number(value), l, { maximumFractionDigits: 2 }),
    days: (value: number | null | undefined) => (value == null ? "—" : formatNumber(Math.round(value), l)),
  };
}

export type Formatter = ReturnType<typeof formatter>;
