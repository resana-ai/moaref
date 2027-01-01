import { Alert } from "@resana/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { BarList, ColumnChart, Donut, Funnel } from "@resana/ui/chart";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Building2, ChartColumn, UserRoundCheck, Users } from "lucide-react";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink, crumbLink } from "@/components/app-link";
import { ExportButton } from "@/components/export-button";
import { PageExplain } from "@/components/page-ai";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { daysAgoIso, todayIso } from "@/lib/dates";
import { formatter } from "@/lib/format";
import { RangePicker } from "./range-picker";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string; name: string }>; searchParams: Promise<Search> };
const NAMES = ["overview", "funnel", "channels", "members", "rewards", "campaigns", "fairness"] as const;
type Name = (typeof NAMES)[number];
const EXPORTABLE = new Set(["overview", "funnel", "members", "rewards", "channels"]);

export async function generateMetadata({ params }: Props) {
  const { locale, name } = await params;
  const t = await getTranslations({ locale, namespace: "reportsPage" });
  return { title: t.has(`names.${name}`) ? t(`names.${name}`) : t("title") };
}

/** "Explain this" for the report, answered from the same numbers the page shows. */
async function Explain({ name, days, locale }: { name: Name; days: number; locale: string }) {
  await connection();
  const t = await getTranslations("reportsPage");
  const client = await api();
  const query = { from: daysAgoIso(days), to: todayIso() };
  const { data } =
    name === "campaigns"
      ? await client.GET("/v1/reports/campaigns")
      : await client.GET(`/v1/reports/${name}` as "/v1/reports/overview", { params: { query } });
  if (!data) return null;
  return (
    <div className="mb-4">
      <PageExplain
        locale={locale}
        surface={`reports.${name}`}
        title={t(`names.${name}`)}
        instruction="Explain what this referral-program report shows and what stands out, for an HR lead."
        context={{
          about: t(`hints.${name}`),
          period_days: days,
          ...(Array.isArray(data) ? { rows: data } : (data as Record<string, unknown>)),
        }}
      />
    </div>
  );
}

async function Report({ name, days }: { name: Name; days: number }) {
  await connection();
  const t = await getTranslations("reportsPage");
  const steps = await getTranslations("reports.steps");
  const channel = await getTranslations("channels");
  const reward = await getTranslations("status.reward");
  const f = formatter(await getLocale());
  const client = await api();
  const range = { from: daysAgoIso(days), to: todayIso() };
  switch (name) {
    case "overview": {
      const o = unwrap(await client.GET("/v1/reports/overview", { params: { query: range } }));
      const dashboard = await getTranslations("dashboard");
      return (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label={t("referrals")} value={f.number(o.referrals)} />
          <Stat label={t("confirmed")} value={f.number(o.confirmed)} />
          <Stat label={t("inProgress")} value={f.number(o.in_progress)} />
          <Stat label={t("hires")} value={f.number(o.hires)} />
          <Stat label={t("share")} value={f.percent(o.referral_share_of_hires)} />
          {o.participation == null ? (
            <Stat
              label={t("participation")}
              value={f.number(o.referring_members)}
              unit={dashboard("people")}
              hint={dashboard("participationSmall", { members: f.number(o.active_members) })}
            />
          ) : (
            <Stat label={t("participation")} value={f.percent(o.participation)} />
          )}
          <Stat label={t("daysToHire")} value={f.days(o.median_days_to_hire)} goodWhen="down" />
          <Stat label={t("costPerHire")} {...f.moneyStat(o.cost_per_hire)} goodWhen="down" />
        </div>
      );
    }
    case "funnel": {
      const r = unwrap(await client.GET("/v1/reports/funnel", { params: { query: range } }));
      const modes = Object.entries(r.by_mode as Record<string, number>);
      return (
        <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
          <Card>
            <CardContent className="pt-6">
              <Funnel
                caption={t("names.funnel")}
                stages={r.steps.map((s) => ({ label: steps(s.step), value: s.count, display: f.number(s.count) }))}
                conversionLabel={(ratio) => f.percent(ratio)}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle icon={<ChartColumn aria-hidden />}>{t("byMode")}</CardTitle>
            </CardHeader>
            <CardContent>
              <Donut
                caption={t("byMode")}
                data={modes.map(([mode, value]) => ({ label: t(`modes.${mode}`), value, display: f.number(value) }))}
                center={f.number(modes.reduce((sum, [, v]) => sum + v, 0))}
              />
            </CardContent>
          </Card>
        </div>
      );
    }
    case "channels": {
      const r = unwrap(await client.GET("/v1/reports/channels", { params: { query: range } }));
      return (
        <Card>
          <CardContent className="pt-6">
            <Table>
              <THead>
                <TR>
                  <TH>{t("channel")}</TH>
                  <TH>{steps("clicks")}</TH>
                  <TH>{steps("referrals")}</TH>
                  <TH>{steps("hired")}</TH>
                  <TH>{t("conversion")}</TH>
                </TR>
              </THead>
              <TBody>
                {r.rows.map((row) => (
                  <TR key={row.channel}>
                    <TD>{channel.has(row.channel) ? channel(row.channel) : row.channel}</TD>
                    <TD className="tabular">{f.number(row.clicks)}</TD>
                    <TD className="tabular">{f.number(row.referrals)}</TD>
                    <TD className="tabular">{f.number(row.hires)}</TD>
                    <TD className="tabular">{row.clicks ? f.percent(row.referrals / row.clicks, 1) : "—"}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardContent>
        </Card>
      );
    }
    case "members": {
      const r = unwrap(await client.GET("/v1/reports/members", { params: { query: range } }));
      return (
        <div className="flex flex-col gap-4">
          {r.hidden_groups ? (
            <Alert tone="info" title={t("hiddenGroups", { count: f.number(r.hidden_groups) })}>
              {t("minGroup")}
            </Alert>
          ) : null}
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle icon={<Building2 aria-hidden />}>{t("participationByDepartment")}</CardTitle>
              </CardHeader>
              <CardContent>
                <BarList
                  caption={t("participationByDepartment")}
                  max={1}
                  data={r.rows.map((row) => ({
                    label: row.department,
                    value: row.members ? row.referring_members / row.members : 0,
                    display: f.percent(row.members ? row.referring_members / row.members : 0),
                    hint: t("departmentRow", {
                      referring: f.number(row.referring_members),
                      members: f.number(row.members),
                    }),
                  }))}
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle icon={<UserRoundCheck aria-hidden />}>{t("hiresByDepartment")}</CardTitle>
              </CardHeader>
              <CardContent>
                <ColumnChart
                  caption={t("hiresByDepartment")}
                  data={r.rows.map((row) => ({
                    label: row.department,
                    value: row.hires,
                    display: f.number(row.hires),
                  }))}
                />
              </CardContent>
            </Card>
          </div>
        </div>
      );
    }
    case "rewards": {
      const r = unwrap(await client.GET("/v1/reports/rewards", { params: { query: range } }));
      const byStatus = Object.entries(r.by_status as Record<string, { amount: number } | number>);
      const counts = r.counts as Record<string, number>;
      return (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label={t("paidThisYear")} {...f.moneyStat(r.paid_this_year)} />
            <Stat label={t("costPerHire")} {...f.moneyStat(r.cost_per_hire)} goodWhen="down" />
            <Stat label={t("upcomingDue")} value={f.number(r.upcoming_due)} />
            <Stat label={t("rewardsCount")} value={f.number(Object.values(counts).reduce((a, b) => a + b, 0))} />
          </div>
          <Card>
            <CardHeader>
              <CardTitle icon={<ChartColumn aria-hidden />}>{t("byStatus")}</CardTitle>
            </CardHeader>
            <CardContent>
              <BarList
                caption={t("byStatus")}
                colorByIndex
                data={byStatus.map(([status, money]) => {
                  const amount = typeof money === "number" ? money : money.amount;
                  return {
                    label: reward.has(status) ? reward(status) : status,
                    value: amount,
                    display: f.money(amount),
                    hint: t("countHint", { count: f.number(counts[status] ?? 0) }),
                  };
                })}
              />
            </CardContent>
          </Card>
        </div>
      );
    }
    case "campaigns": {
      const rows = unwrap(await client.GET("/v1/reports/campaigns")) as {
        campaign: { id: string; name: string; status: string };
        stats: { links: number; referrals: number; hires: number; extra_reward_per_hire: { amount: number } | null };
      }[];
      return (
        <Card>
          <CardContent className="pt-6">
            <Table>
              <THead>
                <TR>
                  <TH>{t("campaign")}</TH>
                  <TH>{t("links")}</TH>
                  <TH>{steps("referrals")}</TH>
                  <TH>{steps("hired")}</TH>
                  <TH>{t("extraCost")}</TH>
                </TR>
              </THead>
              <TBody>
                {rows.map(({ campaign, stats }) => (
                  <TR key={campaign.id}>
                    <TD>
                      <AppLink href={`/campaigns/${campaign.id}`} className="hover:underline">
                        {campaign.name}
                      </AppLink>
                    </TD>
                    <TD className="tabular">{f.number(stats.links)}</TD>
                    <TD className="tabular">{f.number(stats.referrals)}</TD>
                    <TD className="tabular">{f.number(stats.hires)}</TD>
                    <TD className="tabular">{f.money(stats.extra_reward_per_hire)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardContent>
        </Card>
      );
    }
    case "fairness": {
      const r = unwrap(await client.GET("/v1/reports/fairness", { params: { query: range } }));
      const shares = r.team_shares as {
        team: string;
        hires: number;
        referral_hires: number;
        share: number;
        warning: boolean;
      }[];
      return (
        <div className="flex flex-col gap-6">
          <Alert tone="info" title={t("fairnessTitle")}>
            {t("fairnessBody")}
          </Alert>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
            <Stat label={t("familyShare")} value={f.percent(r.family_share)} goodWhen="down" />
            <Stat
              label={t("concentration")}
              value={f.percent(r.top_decile_concentration)}
              goodWhen="down"
              hint={t("concentrationHint")}
            />
          </div>
          {shares.length ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<Users aria-hidden />}>{t("teamShares")}</CardTitle>
              </CardHeader>
              <CardContent>
                <Table>
                  <THead>
                    <TR>
                      <TH>{t("team")}</TH>
                      <TH>{t("teamHires")}</TH>
                      <TH>{t("teamReferralHires")}</TH>
                      <TH>{t("shareOfReferralHires")}</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {shares.map((s) => (
                      <TR key={s.team}>
                        <TD>
                          {s.team}
                          {s.warning ? <span className="ms-2 text-xs text-warning-fg">{t("gap")}</span> : null}
                        </TD>
                        <TD className="tabular">{f.number(s.hires)}</TD>
                        <TD className="tabular">{f.number(s.referral_hires)}</TD>
                        <TD className="tabular">{f.percent(s.share)}</TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              </CardContent>
            </Card>
          ) : null}
          {r.notes.length ? (
            <ul className="ms-5 list-disc text-sm text-muted">
              {r.notes.map((n) => (
                <li key={n}>{t.has(`notes.${n}`) ? t(`notes.${n}`) : n}</li>
              ))}
            </ul>
          ) : null}
        </div>
      );
    }
  }
}

export default async function ReportPage({ params, searchParams }: Props) {
  const { locale, name } = await params;
  setRequestLocale(locale);
  if (!NAMES.includes(name as Name)) notFound();
  const t = await getTranslations("reportsPage");
  const search = await searchParams;
  await connection();
  const days = Number(search.days ?? 90) || 90;
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/reports" }, { label: t(`names.${name}`) }]}
        title={t(`names.${name}`)}
        description={t(`hints.${name}`)}
        actions={
          <>
            {name !== "campaigns" ? <RangePicker days={days} /> : null}
            {EXPORTABLE.has(name) ? (
              <ExportButton
                kind="report"
                report={name as "overview" | "funnel" | "members" | "rewards" | "channels"}
                filters={{ from: daysAgoIso(days), to: todayIso() }}
              />
            ) : null}
          </>
        }
      />
      <Suspense key={`explain-${name}-${days}`} fallback={null}>
        <Explain name={name as Name} days={days} locale={locale} />
      </Suspense>
      <Suspense key={`${name}-${days}`} fallback={<Skeleton className="h-80" />}>
        <Report name={name as Name} days={days} />
      </Suspense>
    </>
  );
}
