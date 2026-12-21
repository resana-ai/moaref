import { ResultBar } from "@/components/result-bar";
import { Badge } from "@resana/ui/badge";
import { Button } from "@resana/ui/button";
import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Plus, Upload } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { cache, Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { DirectoryWait } from "@/components/directory-wait";
import { checkDirectory, DirectoryLimit, onlyDirectoryLimit } from "@/lib/directory-limit";
import { DirectoryFilters } from "@/components/directory-filters";
import { FormDialog } from "@/components/form-dialog";
import { DirectoryRecovery, Pager, param } from "@/components/pager";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { everyPage } from "@/lib/pages";
import { optional, unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { isProgramAdmin } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { createJob } from "./actions";
import { JOBS_FORM, JobsBulkBar } from "./bulk-bar";
import { PageDraft } from "@/components/page-ai";
import { JobFields } from "./job-fields";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "jobs" });
  return { title: t("title") };
}

const getPrograms = cache(async () => {
  const me = await getMe();
  if (!me || !isProgramAdmin(me)) return [];
  const client = await api();
  return everyPage(async (cursor) => {
    const page = optional(
      await client.GET("/v1/programs", { params: { query: { limit: 100, cursor } } }).then(checkDirectory),
    );
    return page ?? { items: [] };
  });
});

async function Actions() {
  const t = await getTranslations("jobs");
  const me = await getMe();
  if (!me || !isProgramAdmin(me)) return null;
  const locale = await getLocale();
  const programs = await getPrograms();
  return (
    <>
      <Button asChild variant="outline">
        <AppLink href="/jobs/import">
          <Upload /> {t("import")}
        </AppLink>
      </Button>
      <FormDialog
        trigger={
          <>
            <Plus /> {t("create")}
          </>
        }
        triggerVariant="primary"
        title={t("create")}
        description={t("createHint")}
        key={JSON.stringify([me.org_id, me.id, [...me.roles].sort(), [...me.scopes].sort()])}
        action={createJob}
        recovery={{
          unconfirmed: t("saveUnconfirmed"),
          changed: t("saveChanged"),
          review: t("checkJobs"),
          separate: t("newAttempt"),
          href: locale === "en" ? "/en/jobs" : "/jobs",
        }}
        submitLabel={t("create")}
        size="lg"
      >
        <JobFields
          draft={
            <PageDraft
              locale={locale}
              target="summary"
              surface="job_summary"
              label={locale === "fa" ? "نوشتن خلاصه با هوش مصنوعی" : "Write the summary with AI"}
              instruction="Write two or three plain sentences that tell an employee why a friend might want this job, from the title, department, city and type in the form. No salary, no promises, no superlatives."
            />
          }
          programs={programs.filter((p) => p.status !== "archived").map((p) => ({ id: p.id, name: p.name }))}
        />
      </FormDialog>
    </>
  );
}

async function Jobs({ search }: { search: Search }) {
  const t = await getTranslations("jobs");
  const f = formatter(await getLocale());
  const me = await getMe();
  const admin = me ? isProgramAdmin(me) : false;
  const response = await (
    await api()
  )
    .GET("/v1/jobs", {
      params: {
        query: {
          q: param(search, "q"),
          status: param(search, "status"),
          city: param(search, "city"),
          department: param(search, "department"),
          program_id: param(search, "program_id"),
          cursor: param(search, "cursor"),
          limit: 25,
        },
      },
    })
    .then(checkDirectory)
    .catch(onlyDirectoryLimit);
  if (response instanceof DirectoryLimit) {
    return <DirectoryWait key={response.request} seconds={response.seconds} />;
  }
  if (response.response.status === 422) {
    return <DirectoryRecovery path="/jobs" params={search} fa={f.locale === "fa"} invalidFilters />;
  }
  if (param(search, "cursor") && (response.response.status === 400 || response.data?.items.length === 0)) {
    return <DirectoryRecovery path="/jobs" params={search} fa={f.locale === "fa"} />;
  }
  const page = unwrap(response);
  const bar = <ResultBar params={search} total={page.total} fa={f.locale === "fa"} />;
  if (page.items.length === 0) {
    if (Object.values(search).some(Boolean)) return bar;
    return (
      <>
        {bar}
        <Card>
          <EmptyState
            art="plane"
            product={BRAND_ID}
            locale={f.locale}
            title={t("emptyTitle")}
            description={t("emptyBody")}
            actions={
              admin ? (
                <Button asChild>
                  <AppLink href="/jobs/import">
                    <Upload aria-hidden /> {t("emptyAction")}
                  </AppLink>
                </Button>
              ) : undefined
            }
          />
        </Card>
      </>
    );
  }
  return (
    <>
      {bar}
      {admin ? <JobsBulkBar /> : null}
      <Card className="overflow-hidden">
        <Table aria-label={t("title")}>
          <THead>
            <TR>
              {admin ? (
                <TH className="w-10">
                  <span className="sr-only">{t("select")}</span>
                </TH>
              ) : null}
              <TH>{t("job")}</TH>
              <TH>{t("status")}</TH>
              <TH>{t("reward")}</TH>
              <TH>{t("links")}</TH>
              <TH>{t("openReferrals")}</TH>
              <TH>{t("source")}</TH>
            </TR>
          </THead>
          <TBody>
            {page.items.map((job) => (
              <TR key={job.id}>
                {admin ? (
                  <TD mobileLabel={t("select")}>
                    <label className="inline-flex size-11 items-center max-sm:justify-center sm:size-auto">
                      <input
                        type="checkbox"
                        name="job_ids"
                        value={job.id}
                        form={JOBS_FORM}
                        aria-label={t("selectRow", { title: job.title })}
                        className="size-4 accent-[var(--product)]"
                      />
                    </label>
                  </TD>
                ) : null}
                <TD mobileLabel={t("job")}>
                  <AppLink
                    href={`/jobs/${job.id}`}
                    className="inline-flex items-center font-medium hover:underline max-sm:min-h-11"
                  >
                    {job.title}
                  </AppLink>
                  <span className="block text-xs text-muted">
                    {[job.department, job.city].filter(Boolean).join(" · ") || "—"}
                  </span>
                </TD>
                <TD mobileLabel={t("status")}>
                  <span className="flex flex-wrap gap-1">
                    <StatusBadge kind="job" value={job.status} />
                    {job.campaign_id ? <Badge tone="flow">{t("campaign")}</Badge> : null}
                  </span>
                </TD>
                <TD mobileLabel={t("reward")} className="tabular">
                  {f.money(job.reward)}
                </TD>
                <TD mobileLabel={t("links")} className="tabular">
                  {f.number(job.active_links ?? 0)}
                </TD>
                <TD mobileLabel={t("openReferrals")} className="tabular">
                  {f.number(job.open_referrals ?? 0)}
                </TD>
                <TD mobileLabel={t("source")} className="text-muted">
                  {t.has(`sources.${job.source}`) ? t(`sources.${job.source}`) : job.source}
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </Card>
      <Pager path="/jobs" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function JobsPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("jobs");
  const s = await getTranslations("status.job");
  const search = await searchParams;
  const programs = await getPrograms().catch(onlyDirectoryLimit);
  if (programs instanceof DirectoryLimit) {
    return (
      <>
        <PageHeader title={t("title")} description={t("description")} />
        <DirectoryWait key={programs.request} seconds={programs.seconds} />
      </>
    );
  }
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Suspense fallback={null}>
            <Actions />
          </Suspense>
        }
      />
      <DirectoryFilters
        search={t("searchPlaceholder")}
        fields={[
          { name: "department", label: t("form.department"), maxLength: 120 },
          { name: "city", label: t("form.city"), maxLength: 80 },
          ...(programs.length || search.program_id
            ? [
                {
                  name: "program_id",
                  label: t("form.program"),
                  options: programs.map((program) => ({ value: program.id, label: program.name })),
                },
              ]
            : []),
          {
            name: "status",
            label: t("allStatuses"),
            options: (["open", "draft", "paused", "closed"] as const).map((v) => ({ value: v, label: s(v) })),
          },
        ]}
      />
      <Suspense key={JSON.stringify(search)} fallback={<SkeletonTable rows={8} columns={6} label={t("loading")} />}>
        <Jobs search={search} />
      </Suspense>
    </>
  );
}
