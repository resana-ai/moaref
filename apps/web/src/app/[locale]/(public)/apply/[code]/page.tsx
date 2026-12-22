import { PageTitle } from "@resana/ui/page-art";
import { Alert } from "@resana/ui/alert";
import { Badge } from "@resana/ui/badge";
import { Button } from "@resana/ui/button";
import { Card, CardContent } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { Briefcase, ExternalLink, FileText, KeyRound, MapPin } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { type Company, PublicFrame } from "@/components/public-frame";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { getMe, hasSession } from "@/lib/session";
import { CandidateForm } from "../../candidate-form";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string; code: string }>; searchParams: Promise<Search> };

interface PublicJob {
  id: string;
  title: string;
  department?: string | null;
  city?: string | null;
  remote?: boolean;
  employment_type?: string;
  summary?: string | null;
  details_url?: string | null;
}

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "public.apply" });
  return { title: t("title"), robots: { index: false } };
}

function JobCard({ job, jobs }: { job: PublicJob; jobs: (key: string) => string }) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-2 pt-5">
        <PageTitle className="text-2xl font-bold" device="board">
          {job.title}
        </PageTitle>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
          {job.department ? (
            <span className="inline-flex items-center gap-1">
              <Briefcase aria-hidden className="size-4" /> {job.department}
            </span>
          ) : null}
          {job.city ? (
            <span className="inline-flex items-center gap-1">
              <MapPin aria-hidden className="size-4" /> {job.city}
            </span>
          ) : null}
          {job.remote ? <Badge tone="info">{jobs("remote")}</Badge> : null}
        </p>
        {job.summary ? <p className="text-sm leading-7">{job.summary}</p> : null}
        {job.details_url ? (
          <a
            href={job.details_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-sm text-accent"
          >
            {jobs("details")} <ExternalLink aria-hidden className="size-3.5" />
          </a>
        ) : null}
      </CardContent>
    </Card>
  );
}

async function Landing({ code, search }: { code: string; search: Search }) {
  const t = await getTranslations("public.apply");
  const result = await (await api()).GET("/v1/public/apply/{code}", { params: { path: { code } } });
  if (result.response.status === 410) {
    return (
      <PublicFrame>
        <Alert tone="info" title={t("link_inactive.title")}>
          {t("link_inactive.body")}
        </Alert>
      </PublicFrame>
    );
  }
  const landing = unwrap(result);
  const company = landing.company as Company;
  const chosen = typeof search.job === "string" ? search.job : undefined;
  const alternatives = (landing.alternatives ?? []) as unknown as PublicJob[];
  const job =
    (chosen ? alternatives.find((a) => a.id === chosen) : undefined) ?? (landing.job as unknown as PublicJob | null);
  const channel = typeof search.s === "string" ? search.s : undefined;
  const open = landing.state === "open" || (landing.state === "job_closed" && Boolean(chosen && job));
  const signedIn = await hasSession();
  const me = signedIn ? await getMe() : null;
  const prefix = (await getLocale()) === "en" ? "/en" : "";
  const path = `/apply/${encodeURIComponent(code)}`;
  function applicationUrl(selected?: string) {
    const query = new URLSearchParams();
    if (selected) query.set("job", selected);
    if (channel) query.set("s", channel);
    return query.size ? `${path}?${query}` : path;
  }
  const returnTo = prefix + applicationUrl(chosen);
  return (
    <PublicFrame company={company}>
      <div className="flex flex-col gap-5">
        {company.welcome ? <p className="text-sm text-muted">{company.welcome}</p> : null}
        {landing.referrer_name ? (
          <p className="rounded-control bg-product-soft px-4 py-3 text-sm text-product-fg">
            {t("referredBy", { name: landing.referrer_name })}
          </p>
        ) : null}
        {landing.state === "program_paused" || landing.state === "link_inactive" ? (
          <Alert tone="info" title={t(`${landing.state}.title`)}>
            {t(`${landing.state}.body`)}
          </Alert>
        ) : null}
        {landing.state === "job_closed" && !chosen ? (
          <>
            <Alert tone="info" title={t("job_closed.title")}>
              {t("job_closed.body")}
            </Alert>
            {alternatives.length ? (
              <ul className="flex flex-col gap-2">
                {alternatives.map((alt) => (
                  <li key={alt.id}>
                    <AppLink href={applicationUrl(alt.id)}>
                      <Card interactive>
                        <CardContent className="py-4 pt-4">
                          <p className="font-bold">{alt.title}</p>
                          <p className="text-sm text-muted">{[alt.department, alt.city].filter(Boolean).join(" · ")}</p>
                        </CardContent>
                      </Card>
                    </AppLink>
                  </li>
                ))}
              </ul>
            ) : null}
          </>
        ) : null}
        {open && job ? (
          <>
            <JobCard job={job} jobs={(key) => t(`job.${key}`)} />
            {me ? (
              <Card>
                <CardContent className="pt-5">
                  <h2 className="mb-1 text-lg font-bold">
                    <FileText aria-hidden className="me-2 inline-block size-4 shrink-0 align-[-0.15em] text-muted" />
                    {t("formTitle")}
                  </h2>
                  <p className="mb-4 text-sm text-muted">{t("formHint")}</p>
                  <CandidateForm
                    via={{ code }}
                    defaultName={me.name}
                    resumeRequired={Boolean(landing.resume_required)}
                    jobId={chosen}
                    channel={channel}
                  />
                </CardContent>
              </Card>
            ) : (
              <Card>
                <CardContent className="flex flex-col gap-3 pt-5">
                  <h2 className="text-lg font-bold">
                    <KeyRound aria-hidden className="me-2 inline-block size-4 shrink-0 align-[-0.15em] text-muted" />
                    {t("signInTitle")}
                  </h2>
                  <p className="text-sm text-muted">{t("signInBody")}</p>
                  <Button asChild size="lg">
                    <a href={`/api/auth/login?returnTo=${encodeURIComponent(returnTo)}`}>{t("signIn")}</a>
                  </Button>
                  <p className="text-xs text-muted">{t("signInPrivacy")}</p>
                </CardContent>
              </Card>
            )}
          </>
        ) : null}
      </div>
    </PublicFrame>
  );
}

export default async function ApplyPage({ params, searchParams }: Props) {
  const { locale, code } = await params;
  setRequestLocale(locale);
  const search = await searchParams;
  return (
    <Suspense fallback={<Skeleton className="m-4 h-96" />}>
      <Landing code={code} search={search} />
    </Suspense>
  );
}
