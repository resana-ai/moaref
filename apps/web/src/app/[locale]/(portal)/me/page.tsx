import { PageTitle } from "@resana/ui/page-art";
import { Badge } from "@resana/ui/badge";
import { Card, CardContent } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { SkeletonCards } from "@resana/ui/skeleton";
import { ArrowLeft, MapPin } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { FilterBar } from "@/components/filter-bar";
import { Pager, param } from "@/components/pager";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { getMe } from "@/lib/session";
import { GetLinkButton } from "./link-button";
import { TermsGate } from "./terms-gate";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.jobs" });
  return { title: t("title") };
}

async function Jobs({ search }: { search: Search }) {
  const t = await getTranslations("portal.jobs");
  const f = formatter(await getLocale());
  const me = await getMe();
  const page = unwrap(
    await (
      await api()
    ).GET("/v1/me/jobs", {
      params: {
        query: {
          q: param(search, "q"),
          campaign_only: param(search, "campaign") === "1",
          cursor: param(search, "cursor"),
          limit: 20,
        },
      },
    }),
  );
  return (
    <>
      {me ? <TermsGate me={me} /> : null}
      {page.items.length === 0 ? (
        <Card>
          <EmptyState
            art="inbox"
            product={BRAND_ID}
            locale={f.locale}
            title={t("emptyTitle")}
            description={t("emptyBody")}
          />
        </Card>
      ) : (
        <ul className="flex flex-col gap-3">
          {page.items.map((job) => (
            <li key={job.job_id}>
              <Card className={job.campaign ? "border-product" : undefined}>
                <CardContent className="flex flex-col gap-3 pt-5">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <AppLink href={`/me/jobs/${job.job_id}`} className="text-base font-bold hover:underline">
                        {job.title}
                      </AppLink>
                      <p className="mt-0.5 flex items-center gap-1 text-sm text-muted">
                        {job.city ? <MapPin aria-hidden className="size-3.5" /> : null}
                        {[job.department, job.city, job.remote ? t("remote") : null].filter(Boolean).join(" · ")}
                      </p>
                    </div>
                    {job.campaign ? (
                      <Badge tone="flow">
                        {job.campaign.multiplier
                          ? t("multiplier", { x: f.factor(job.campaign.multiplier) })
                          : t("bonus")}
                      </Badge>
                    ) : null}
                  </div>
                  {job.summary ? <p className="line-clamp-2 text-sm text-muted">{job.summary}</p> : null}
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="text-xs text-muted">{t("reward")}</p>
                      <p className="tabular text-lg font-bold text-product-fg">{f.money(job.reward)}</p>
                      {job.campaign ? (
                        <p className="text-xs text-muted">{t("until", { date: f.date(job.campaign.ends_at) })}</p>
                      ) : null}
                    </div>
                    {job.my_link ? (
                      <AppLink
                        href={`/me/jobs/${job.job_id}`}
                        className="inline-flex items-center gap-1 text-sm font-medium text-accent"
                      >
                        {t("myLink")} <ArrowLeft aria-hidden className="size-4 ltr:rotate-180" />
                      </AppLink>
                    ) : (
                      <GetLinkButton jobId={job.job_id} campaignId={job.campaign?.id} />
                    )}
                  </div>
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
      <Pager path="/me" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function MyJobsPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("portal.jobs");
  const search = await searchParams;
  return (
    <>
      <PageTitle className="mb-1 text-2xl font-bold" device="board">
        {t("title")}
      </PageTitle>
      <p className="mb-4 text-sm text-muted">{t("subtitle")}</p>
      <FilterBar
        search={t("search")}
        selects={[{ name: "campaign", label: t("allJobs"), options: [{ value: "1", label: t("campaignOnly") }] }]}
      />
      <Suspense key={JSON.stringify(search)} fallback={<SkeletonCards count={3} label={t("loading")} />}>
        <Jobs search={search} />
      </Suspense>
    </>
  );
}
