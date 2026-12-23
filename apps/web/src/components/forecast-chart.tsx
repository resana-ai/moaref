import { cn } from "@resana/ui/cn";
import { useLocale, useTranslations } from "next-intl";
import { formatter } from "@/lib/format";
import { axisOf, type ForecastMonth, monthName, monthToman, peakMonth, SERIES, type Series } from "@/lib/forecast";

/**
 * What each part of a column looks like. Payments already made are context, so they are a quiet
 * gray; the money that comes due is the subject and wears the one accent; what a hold stops is the
 * caution colour. The three were checked together for colour-blind separation and for contrast
 * against the card in both themes; text never wears them.
 */
const FILL: Record<Series, string> = {
  paid: "bg-[#7f8798]",
  expected: "bg-[#6d28d9] dark:bg-[#8b5cf6]",
  on_hold: "bg-[#c2410c] dark:bg-[#dd6f24]",
};

/** Height of the plot: gridlines and columns share it, the month names sit under it. */
const PLOT = 208;

/**
 * Reward money by Jalali month as stacked columns: paid, expected and on hold. Each column can be
 * hovered or focused for its figures, the tallest month still to come carries its total, and the
 * page's table gives every value as text.
 */
export function ForecastChart({ months }: { months: ForecastMonth[] }) {
  const t = useTranslations("forecast");
  const f = formatter(useLocale());
  const axis = axisOf(months);
  const peak = peakMonth(months);
  const short = (toman: number) => f.number(Math.round((toman / axis.divisor) * 10) / 10);
  return (
    <figure className="flex flex-col gap-3">
      <figcaption className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          {SERIES.map((series) => (
            <li key={series} className="flex items-center gap-1.5">
              <span aria-hidden className={cn("size-2.5 rounded-[3px]", FILL[series])} />
              {t(`series.${series}`)}
            </li>
          ))}
        </ul>
        <span className="text-xs text-muted">{t(`unit.${axis.unit}`)}</span>
      </figcaption>
      <div className="overflow-x-auto">
        {/* a column needs 20px on a phone; a long window scrolls sideways there and fits elsewhere */}
        <div className="pt-2" style={{ minWidth: `${months.length * 1.25 + 2.75}rem` }}>
          <div className="relative" style={{ height: PLOT }}>
            <div aria-hidden className="absolute inset-0">
              {axis.ticks.map((tick) => (
                <div
                  key={tick}
                  className="absolute inset-x-0 flex translate-y-1/2 items-center gap-2"
                  style={{ bottom: `${(tick / axis.top) * 100}%` }}
                >
                  <span className="tabular w-9 shrink-0 text-end text-[0.6875rem] leading-none text-muted">
                    {short(tick)}
                  </span>
                  <span className="h-px flex-1 bg-line" />
                </div>
              ))}
            </div>
            <ol className="absolute inset-y-0 start-11 end-0 flex items-end gap-1">
              {months.map((month, index) => {
                const total = monthToman(month);
                const height = (total / axis.top) * 100;
                const parts = SERIES.filter((series) => month[series].amount.amount > 0);
                const name = `${monthName(month.month, f.locale)} ${f.digits(month.month.slice(0, 4))}`;
                const lines = SERIES.map(
                  (series) =>
                    `${t(`series.${series}`)}: ${f.money(month[series].amount)} (${t("rewards", { count: month[series].count })})`,
                );
                return (
                  <li
                    key={month.month}
                    data-month={month.month}
                    tabIndex={0}
                    aria-label={`${name} — ${lines.join("؛ ")}`}
                    className="group relative flex h-full min-w-0 flex-1 items-end justify-center rounded-sm outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    {peak?.month === month.month ? (
                      <span
                        aria-hidden
                        className="tabular absolute text-[0.6875rem] font-medium leading-none text-fg"
                        style={{ bottom: `calc(${height}% + 6px)` }}
                      >
                        {short(total)}
                      </span>
                    ) : null}
                    <div
                      aria-hidden
                      className="flex w-4 max-w-full flex-col-reverse gap-0.5 opacity-90 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100 sm:w-6"
                      style={{ height: `${height}%` }}
                    >
                      {parts.map((series, part) => (
                        <span
                          key={series}
                          data-series={series}
                          className={cn("min-h-0.5", FILL[series], part === parts.length - 1 && "rounded-t-[4px]")}
                          style={{ flexGrow: month[series].amount.amount, flexBasis: 0 }}
                        />
                      ))}
                    </div>
                    {/* beside the column, towards the middle of the chart, so it never leaves the plot */}
                    <div
                      role="tooltip"
                      className={cn(
                        "pointer-events-none absolute top-1 z-10 hidden w-max max-w-56 flex-col gap-1.5 rounded-control border border-line bg-surface p-2.5 text-xs shadow-[var(--elev-pop)]",
                        "group-hover:flex group-focus-visible:flex",
                        index < months.length / 2 ? "start-[calc(50%+1.25rem)]" : "end-[calc(50%+1.25rem)]",
                      )}
                    >
                      <p className="font-semibold text-fg">
                        {name}
                        {month.current ? <span className="font-normal text-muted"> · {t("thisMonth")}</span> : null}
                      </p>
                      {SERIES.map((series) => (
                        <p key={series} className="flex items-center gap-1.5 text-muted">
                          <span aria-hidden className={cn("size-2 shrink-0 rounded-[2px]", FILL[series])} />
                          <span className="flex-1">{t(`series.${series}`)}</span>
                          <span className="tabular text-fg">{f.money(month[series].amount)}</span>
                        </p>
                      ))}
                    </div>
                  </li>
                );
              })}
            </ol>
          </div>
          <ol aria-hidden className="mt-2 flex gap-1 ps-11">
            {months.map((month, index) => (
              <li
                key={month.month}
                title={`${monthName(month.month, f.locale)} ${f.digits(month.month.slice(0, 4))}`}
                className={cn(
                  "flex min-w-0 flex-1 flex-col items-center text-xs",
                  month.current ? "font-semibold text-fg" : "text-muted",
                )}
              >
                {/* a phone has room for the month's number only */}
                <span className="tabular sm:hidden">{f.digits(Number(month.month.slice(5, 7)))}</span>
                <span className="hidden max-w-full truncate sm:block">{monthName(month.month, f.locale)}</span>
                {/* the year under the first column and wherever a new year begins */}
                <span className="tabular h-4 text-[0.6875rem] font-normal text-muted">
                  {index === 0 || month.month.endsWith("-01") ? f.digits(month.month.slice(0, 4)) : ""}
                </span>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </figure>
  );
}
