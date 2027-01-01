import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { BarList, Funnel } from "@resana/ui/chart";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { Filter, Pause, Pencil, Play, XCircle } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton, ActionForm, SubmitButton } from "@/components/action-form";
import { AppLink, crumbLink } from "@/components/app-link";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { isProgramAdmin } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { setJobStatus, updateJob } from "../actions";
import { PageDraft } from "@/components/page-ai";
import { JobFields } from "../job-fields";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "jobs" });
  return { title: t("detailTitle") };
}

async function Detail({ id }: { id: string }) {
  const t = await getTranslations("jobs");
  const steps = await getTranslations("reports.steps");
  const channel = await getTranslations("channels");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const me = await getMe();
  const admin = me ? isProgramAdmin(me) : false;
  const client = await api();
  const path = { params: { path: { job_id: id } } };
  const [job, stats] = await Promise.all([
    client.GET("/v1/jobs/{job_id}", path).then(unwrap),
    client.GET("/v1/jobs/{job_id}/stats", path).then(optional),
  ]);
  const fields = { job_id: job.id, version: String(job.version) };
  const byChannel = Object.entries((stats?.by_channel ?? {}) as Record<string, number>);
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/jobs" }, { label: job.title }]}
        title={job.title}
        description={[job.department, job.city].filter(Boolean).join(" · ") || undefined}
        meta={<StatusBadge kind="job" value={job.status} />}
        actions={
          admin ? (
            <>
              {job.status === "open" ? (
                <ActionButton action={setJobStatus} fields={{ ...fields, status: "paused" }} variant="outline">
                  <Pause /> {t("pause")}
                </ActionButton>
              ) : null}
              {job.status !== "open" && job.status !== "closed" ? (
                <ActionButton action={setJobStatus} fields={{ ...fields, status: "open" }}>
                  <Play /> {t("open")}
                </ActionButton>
              ) : null}
              {job.status !== "closed" ? (
                <ActionButton
                  action={setJobStatus}
                  fields={{ ...fields, status: "closed" }}
                  variant="danger-ghost"
                  confirm={{ title: t("closeTitle"), description: t("closeHint"), label: t("close"), tone: "danger" }}
                >
                  <XCircle /> {t("close")}
                </ActionButton>
              ) : null}
            </>
          ) : null
        }
      />
      <section aria-label={t("stats")} className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label={t("reward")} {...f.moneyStat(job.reward)} />
        <Stat label={t("links")} value={f.number(job.active_links ?? 0)} />
        <Stat label={t("openReferrals")} value={f.number(job.open_referrals ?? 0)} />
        <Stat label={steps("hired")} value={f.number(stats?.hired ?? 0)} />
      </section>
      <div className="grid gap-6 lg:grid-cols-2">
        {stats ? (
          <Card>
            <CardHeader>
              <CardTitle icon={<Filter aria-hidden />}>{t("funnel")}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-6">
              <Funnel
                caption={t("funnel")}
                stages={[
                  { label: steps("clicks"), value: stats.unique_clicks },
                  { label: steps("form_starts"), value: stats.form_starts },
                  { label: steps("confirmed"), value: stats.confirmed },
                  { label: steps("interviewing"), value: stats.interviewing },
                  { label: steps("hired"), value: stats.hired },
                ].map((s) => ({ ...s, display: f.number(s.value) }))}
                conversionLabel={(ratio) => f.percent(ratio)}
              />
              {byChannel.length ? (
                <BarList
                  caption={t("channels")}
                  colorByIndex
                  data={byChannel.map(([name, value]) => ({
                    label: channel.has(name) ? channel(name) : name,
                    value,
                    display: f.number(value),
                  }))}
                />
              ) : null}
              <AppLink href={`/referrals?job_id=${job.id}`} className="text-sm text-accent hover:underline">
                {t("seeReferrals")}
              </AppLink>
            </CardContent>
          </Card>
        ) : null}
        {admin ? (
          <Card>
            <CardHeader>
              <CardTitle icon={<Pencil aria-hidden />}>{t("edit")}</CardTitle>
              <CardDescription>{t("editHint")}</CardDescription>
            </CardHeader>
            <CardContent>
              <ActionForm action={updateJob} className="flex flex-col gap-4">
                <input type="hidden" name="job_id" value={job.id} />
                <input type="hidden" name="version" value={job.version} />
                <JobFields
                  values={job}
                  draft={
                    <PageDraft
                      locale={f.locale}
                      target="summary"
                      surface="job_summary"
                      label={f.locale === "fa" ? "نوشتن خلاصه با هوش مصنوعی" : "Write the summary with AI"}
                      instruction="Write two or three plain sentences that tell an employee why a friend might want this job, from the title, department, city and type in the form. No salary, no promises, no superlatives."
                    />
                  }
                />
                <SubmitButton className="self-end">{common("save")}</SubmitButton>
              </ActionForm>
            </CardContent>
          </Card>
        ) : null}
      </div>
    </>
  );
}

export default async function JobPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Detail id={id} />
    </Suspense>
  );
}
