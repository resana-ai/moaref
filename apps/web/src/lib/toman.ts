export type PayPeriod = "reward";
type Locale = "fa" | "en";

export const PAY_LIMITS: Record<PayPeriod, readonly [number, number]> = { reward: [50_000, 200_000_000] };

const PERIODS: Record<PayPeriod, Record<Locale, string>> = { reward: { fa: "برای هر استخدام", en: "for each hire" } };

const SCALES = [
  { size: 1_000_000_000, step: 10_000_000, fa: "میلیارد", en: "billion" },
  { size: 1_000_000, step: 10_000, fa: "میلیون", en: "million" },
  { size: 1_000, step: 1_000, fa: "هزار", en: "thousand" },
];

export function tomanToRials(text: string): number | null {
  const digits = text
    .trim()
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660));
  const parts = /^(\d+|\d{1,3}(?:[,٬\s]\d{3})+)(?:[.٫](\d)0*)?$/.exec(digits);
  if (!parts) return null;
  const rials = Number(parts[1]!.replace(/[,٬\s]/g, "") + (parts[2] ?? "0"));
  return Number.isSafeInteger(rials) && rials <= 100_000_000_000_000 ? rials : null;
}

export function readToman(text: string): number {
  return (tomanToRials(text) ?? 0) / 10;
}

function parts(amount: number, locale: Locale) {
  const scale = SCALES.find((s) => amount >= s.size && amount % s.step === 0);
  const number = new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-US", { maximumFractionDigits: 2 }).format(
    scale ? amount / scale.size : amount,
  );
  return { number, scale: scale ? scale[locale] : "" };
}

export function tomanWords(low: number, high: number, locale: Locale, period: PayPeriod = "reward"): string {
  if (!low && !high) return "";
  const fa = locale === "fa";
  const tail = [fa ? "تومان" : "toman", PERIODS[period][locale]];
  const from = parts(low, locale);
  const to = parts(high, locale);
  const words =
    low && high && low !== high
      ? [from.number, from.scale === to.scale ? "" : from.scale, fa ? "تا" : "to", to.number, to.scale]
      : low && high
        ? [from.number, from.scale]
        : low
          ? [fa ? "از" : "from", from.number, from.scale]
          : [fa ? "تا" : "up to", to.number, to.scale];
  return [...words, ...tail].filter(Boolean).join(" ");
}

export function payProblem(low: number, high: number, period: PayPeriod = "reward"): "order" | "low" | "high" | null {
  if (low && high && low > high) return "order";
  const [least, most] = PAY_LIMITS[period];
  const given = [low, high].filter(Boolean);
  if (given.some((v) => v < least)) return "low";
  return given.some((v) => v > most) ? "high" : null;
}
