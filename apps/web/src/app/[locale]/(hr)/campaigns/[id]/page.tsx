import { Alert } from "@resana/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { Briefcase, Megaphone, NotebookPen } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { AppLink, crumbLink } from "@/components/app-link";
import { TextareaField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { everyPage } from "@/lib/pages";
import { announceCampaign, deleteCampaign, endCampaign } from "../actions";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "campaigns" });
  return { title: t("detailTitle") };
}

/** Change against the weekly baseline before the campaign: "۲٫۱ برابر". */
function lift(value: number, weeks: number, baseline: number): number | null {
  if (weeks <= 0 || baseline <= 0) return null;
  return value / weeks / baseline;
}

async function Detail({ id }: { id: string }) {
  const t = await getTranslations("campaigns");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const client = await api();
  const path = { params: { path: { campaign_id: id } } };
  const c = unwrap(await client.GET("/v1/campaigns/{campaign_id}", path));
  const [stats, jobs] = await Promise.all([
    client.GET("/v1/campaigns/{campaign_id}/stats", path).then(optional),
    everyPage((cursor) =>
      client.GET("/v1/jobs", { params: { query: { program_id: c.program_id, limit: 100, cursor } } }).then(unwrap),
    ),
  ]);
  const titles = new Map(jobs.map((j) => [j.id, j.title]));
  const fields = { campaign_id: c.id };
  const linksLift = stats ? lift(stats.links, stats.weeks, stats.baseline_links_per_week) : null;
  const bonus = f.moneyStat(c.bonus);
  const referralsLift = stats ? lift(stats.referrals, stats.weeks, stats.baseline_referrals_per_week) : null;
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/campaigns" }, { label: c.name }]}
        title={c.name}
        description={`${f.date(c.starts_at)} – ${f.date(c.ends_at)}`}
        meta={<StatusBadge kind="campaign" value={c.status} />}
        actions={
          <>
            {c.status === "scheduled" ? (
              <ActionButton
                action={deleteCampaign}
                fields={fields}
                variant="danger-ghost"
                confirm={{ title: t("deleteTitle"), label: common("delete"), tone: "danger" }}
              >
                {common("delete")}
              </ActionButton>
            ) : null}
            {c.status === "active" ? (
              <FormDialog
                trigger={t("end")}
                title={t("end")}
                description={t("endHint")}
                action={endCampaign}
                fields={fields}
                submitLabel={t("end")}
                submitVariant="danger"
              >
                <TextareaField name="reason" label={common("reason")} required rows={2} />
              </FormDialog>
            ) : null}
            {c.status !== "ended" && c.status !== "cancelled" && !c.announced_at ? (
              <ActionButton
                action={announceCampaign}
                fields={fields}
                confirm={{ title: t("announceTitle"), description: t("announceHint"), label: t("announce") }}
              >
                <Megaphone /> {t("announce")}
              </ActionButton>
            ) : null}
          </>
        }
      />
      {c.overlaps?.length ? (
        <Alert tone="warning" title={t("overlapTitle")} className="mb-6">
          {t("overlapBody")}
        </Alert>
      ) : null}
      <section aria-label={t("impact")} className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label={t("boost")}
          value={c.multiplier ? `×${f.factor(c.multiplier)}` : `+${bonus.value}`}
          unit={c.multiplier ? undefined : bonus.unit}
        />
        <Stat
          label={t("links")}
          value={f.number(stats?.links ?? 0)}
          hint={linksLift ? t("lift", { x: f.digits(linksLift.toFixed(1)) }) : undefined}
        />
        <Stat
          label={t("referrals")}
          value={f.number(stats?.referrals ?? 0)}
          hint={referralsLift ? t("lift", { x: f.digits(referralsLift.toFixed(1)) }) : undefined}
        />
        <Stat
          label={t("hires")}
          value={f.number(stats?.hires ?? 0)}
          hint={
            stats?.extra_reward_per_hire ? t("extraCost", { amount: f.money(stats.extra_reward_per_hire) }) : undefined
          }
        />
      </section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle icon={<Briefcase aria-hidden />}>{t("jobs")}</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="flex flex-col gap-2 text-sm">
              {c.job_ids.map((jobId) => (
                <li key={jobId}>
                  <AppLink href={`/jobs/${jobId}`} className="hover:underline">
                    {titles.get(jobId) ?? jobId}
                  </AppLink>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle icon={<NotebookPen aria-hidden />}>{t("announcement")}</CardTitle>
            <CardDescription>
              {c.announced_at ? t("announcedAt", { at: f.dateTime(c.announced_at) }) : t("notAnnounced")}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <p className="whitespace-pre-wrap text-sm">{c.announcement ?? "—"}</p>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export default async function CampaignPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Detail id={id} />
    </Suspense>
  );
}
