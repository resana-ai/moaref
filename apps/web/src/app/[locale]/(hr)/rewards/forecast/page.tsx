import { Badge } from "@resana/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { cn } from "@resana/ui/cn";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonCards } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { Table, TBody, TD, TH, THead, TR } from "@resana/ui/table";
import { ChartColumn, ChevronLeft, Columns3, Filter, TriangleAlert } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { ForecastChart } from "@/components/forecast-chart";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { monthName, parseAhead } from "@/lib/forecast";
import { formatter } from "@/lib/format";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

const WINDOWS = [3, 6, 12] as const;
/** Where each step of the pipeline is worked on. */
const NEXT = { eligible: "/rewards/due", approved: "/payroll", exported: "/payroll" } as const;

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "forecast" });
  return { title: t("title") };
}

async function Forecast({ searchParams }: { searchParams: Promise<Search> }) {
  const ahead = parseAhead((await searchParams).ahead);
  const t = await getTranslations("forecast");
  const f = formatter(await getLocale());
  const data = unwrap(await (await api()).GET("/v1/rewards/forecast", { params: { query: { ahead, back: 3 } } }));
  const owed = (["eligible", "approved", "exported"] as const).map((step) => ({
    step,
    ...(data.pipeline[step] ?? { count: 0, amount: { amount: 0 } }),
  }));
  const owedNow = owed.reduce((sum, row) => sum + row.amount.amount, 0);
  const rewards = (count: number) => t("rewards", { count });
  return (
    <div className="flex flex-col gap-6">
      <section aria-label={t("summary")} className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label={t("upcoming", { months: ahead })}
          {...f.moneyStat(data.upcoming.amount)}
          hint={rewards(data.upcoming.count)}
        />
        <Stat
          label={t("owedNow")}
          {...f.moneyStat(owedNow)}
          hint={rewards(owed.reduce((sum, row) => sum + row.count, 0))}
        />
        <Stat
          label={t("onHold")}
          {...f.moneyStat(data.on_hold.amount)}
          hint={rewards(data.on_hold.count)}
          goodWhen="down"
        />
        <Stat
          label={t("paidThisYear")}
          {...f.moneyStat(data.paid_this_year.amount)}
          hint={rewards(data.paid_this_year.count)}
        />
      </section>

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
          <CardTitle icon={<ChartColumn aria-hidden />}>{t("byMonth")}</CardTitle>
          <nav aria-label={t("window")}>
            <ul className="flex items-center gap-1 rounded-control bg-surface-2 p-1 text-sm">
              {WINDOWS.map((months) => (
                <li key={months}>
                  <AppLink
                    href={months === 6 ? "/rewards/forecast" : `/rewards/forecast?ahead=${months}`}
                    aria-current={months === ahead ? "true" : undefined}
                    className={cn(
                      "inline-flex h-7 items-center rounded-chip px-2.5 font-medium transition-colors",
                      months === ahead ? "bg-surface text-fg shadow-[var(--elev-card)]" : "text-muted hover:text-fg",
                    )}
                  >
                    {t("months", { count: months })}
                  </AppLink>
                </li>
              ))}
            </ul>
          </nav>
        </CardHeader>
        <CardContent>
          <ForecastChart months={data.months} />
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle icon={<Filter aria-hidden />}>{t("pipelineTitle")}</CardTitle>
            <p className="text-sm text-muted">{t("pipelineHint")}</p>
          </CardHeader>
          <CardContent className="pt-0">
            <ol className="divide-y divide-line">
              {owed.map((row) => (
                <li key={row.step} className="flex items-center gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">{t(`pipeline.${row.step}`)}</p>
                    <p className="text-xs text-muted">{t(`pipelineNext.${row.step}`)}</p>
                  </div>
                  <div className="text-end">
                    <p className="tabular text-sm font-semibold">{f.money(row.amount)}</p>
                    <p className="text-xs text-muted">{rewards(row.count)}</p>
                  </div>
                  <AppLink
                    href={NEXT[row.step]}
                    aria-label={t(`pipelineOpen.${row.step}`)}
                    className="grid size-8 shrink-0 place-items-center rounded-control text-muted hover:bg-surface-2 hover:text-fg"
                  >
                    <ChevronLeft aria-hidden className="size-4 ltr:rotate-180" />
                  </AppLink>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle icon={<TriangleAlert aria-hidden />}>{t("attentionTitle")}</CardTitle>
            <p className="text-sm text-muted">{t("attentionHint")}</p>
          </CardHeader>
          <CardContent className="pt-0">
            <ul className="divide-y divide-line">
              <li className="flex items-center gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">
                    <AppLink href="/rewards/due" className="hover:underline">
                      {t("overdue")}
                    </AppLink>
                  </p>
                  <p className="text-xs text-muted">{t("overdueHint")}</p>
                </div>
                {data.overdue.count > 0 ? <Badge tone="danger">{rewards(data.overdue.count)}</Badge> : null}
                <p className="tabular text-sm font-semibold">{f.money(data.overdue.amount)}</p>
              </li>
              <li className="flex items-center gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">
                    <AppLink href="/rewards?status=pending_probation&hold=1" className="hover:underline">
                      {t("held")}
                    </AppLink>
                  </p>
                  <p className="text-xs text-muted">{t("heldHint")}</p>
                </div>
                {data.on_hold.count > 0 ? <Badge tone="warning">{rewards(data.on_hold.count)}</Badge> : null}
                <p className="tabular text-sm font-semibold">{f.money(data.on_hold.amount)}</p>
              </li>
              <li className="flex items-center gap-3 py-3">
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{t("later", { months: ahead })}</p>
                  <p className="text-xs text-muted">{t("laterHint")}</p>
                </div>
                <p className="tabular text-sm font-semibold">{f.money(data.later.amount)}</p>
              </li>
            </ul>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle icon={<Columns3 aria-hidden />}>{t("tableTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <Table>
            <THead>
              <TR>
                <TH>{t("month")}</TH>
                <TH className="text-end">{t("series.paid")}</TH>
                <TH className="text-end">{t("series.expected")}</TH>
                <TH className="text-end">{t("series.on_hold")}</TH>
              </TR>
            </THead>
            <TBody>
              {data.months.map((month) => (
                <TR key={month.month} aria-current={month.current ? "true" : undefined}>
                  <TD>
                    <span className={cn(month.current && "font-semibold")}>
                      {monthName(month.month, f.locale)} {f.digits(month.month.slice(0, 4))}
                    </span>
                    {month.current ? (
                      <Badge tone="product" className="ms-2">
                        {t("thisMonth")}
                      </Badge>
                    ) : null}
                  </TD>
                  {(["paid", "expected", "on_hold"] as const).map((series) => (
                    <TD key={series} className="tabular text-end">
                      {month[series].count > 0 ? (
                        <>
                          {f.money(month[series].amount)}
                          <span className="ms-1.5 text-xs text-muted">({f.number(month[series].count)})</span>
                        </>
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </TD>
                  ))}
                </TR>
              ))}
            </TBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}

export default async function ForecastPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("forecast");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <Suspense fallback={<SkeletonCards count={4} label={t("loading")} />}>
        <Forecast searchParams={searchParams} />
      </Suspense>
    </>
  );
}
