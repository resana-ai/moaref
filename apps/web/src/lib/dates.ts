import { todayIsoInTehran } from "@resana/ui/jalali";

/** ISO date (YYYY-MM-DD) `days` before today in Tehran. */
export function daysAgoIso(days: number, now: Date = new Date()): string {
  const today = new Date(`${todayIsoInTehran(now)}T00:00:00Z`);
  today.setUTCDate(today.getUTCDate() - days);
  return today.toISOString().slice(0, 10);
}

export const todayIso = (now: Date = new Date()) => todayIsoInTehran(now);
