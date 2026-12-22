import { PlatformIcon } from "@resana/ui/platform-icon";
import { PageTitle } from "@resana/ui/page-art";
import { Alert } from "@resana/ui/alert";
import { Badge } from "@resana/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { ExternalLink, Link2 } from "lucide-react";
import { notFound } from "next/navigation";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { AppLink } from "@/components/app-link";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { everyPage } from "@/lib/pages";
import { revokeShareLink } from "../../actions";
import { GetLinkButton } from "../../link-button";
import { SharePanel } from "./share-panel";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.share" });
  return { title: t("title") };
}

async function Job({ id }: { id: string }) {
  const t = await getTranslations("portal.share");
  const jobs = await getTranslations("portal.jobs");
  const f = formatter(await getLocale());
  const client = await api();
  const [mine, links] = await Promise.all([
    everyPage((cursor) => client.GET("/v1/me/jobs", { params: { query: { limit: 100, cursor } } }).then(unwrap)),
    client.GET("/v1/me/share-links").then(unwrap),
  ]);
  const job = mine.find((j) => j.job_id === id);
  const listed = links.find((l) => l.job_id === id && !l.revoked_at);
  if (!job && !listed) notFound();
  const link = listed
    ? unwrap(await client.GET("/v1/me/share-links/{link_id}", { params: { path: { link_id: listed.id } } }))
    : null;
  const stats = link?.stats;
  return (
    <div className="flex flex-col gap-5">
      <div>
        <AppLink href="/me" className="text-sm text-accent">
          {t("back")}
        </AppLink>
        <PageTitle className="mt-2 text-2xl font-bold" device="board">
          {job?.title ?? link?.job_title}
        </PageTitle>
        {job ? (
          <p className="text-sm text-muted">
            {[job.department, job.city, job.remote ? jobs("remote") : null].filter(Boolean).join(" · ")}
          </p>
        ) : null}
      </div>
      {job ? (
        <Card>
          <CardContent className="flex flex-col gap-3 pt-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-xs text-muted">{jobs("reward")}</p>
                <p className="tabular text-2xl font-bold text-product-fg">{f.money(job.reward)}</p>
              </div>
              {job.campaign ? (
                <Badge tone="flow">
                  {job.campaign.name} · {jobs("until", { date: f.date(job.campaign.ends_at) })}
                </Badge>
              ) : null}
            </div>
            <p className="text-xs text-muted">{t("rewardHint")}</p>
            {job.summary ? <p className="text-sm">{job.summary}</p> : null}
            {job.details_url ? (
              <a
                href={job.details_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-sm text-accent"
              >
                {t("details")} <ExternalLink className="size-3.5" aria-hidden />
              </a>
            ) : null}
          </CardContent>
        </Card>
      ) : (
        <Alert tone="warning" title={t("closedTitle")}>
          {t("closedBody")}
        </Alert>
      )}
      {link ? (
        <>
          <Card>
            <CardHeader>
              <CardTitle icon={<Link2 aria-hidden />}>{t("yourLink")}</CardTitle>
              <CardDescription>{link.show_name ? t("withName") : t("withoutName")}</CardDescription>
            </CardHeader>
            <CardContent>
              <SharePanel
                url={link.url}
                text={link.share_text_fa}
                intents={link.share_intents as Record<string, string>}
                cards={link.card_urls as { square?: string; story?: string }}
                logos={{
                  bale: <PlatformIcon name="bale" size={22} />,
                  telegram: <PlatformIcon name="telegram" size={22} />,
                  whatsapp: <PlatformIcon name="whatsapp" size={22} />,
                }}
              />
            </CardContent>
          </Card>
          {stats ? (
            <section aria-label={t("stats")} className="grid grid-cols-2 gap-3">
              <Stat label={t("visitors")} value={f.number(stats.unique_visitors)} />
              <Stat label={t("referrals")} value={f.number(stats.referrals)} />
              <Stat label={t("formStarts")} value={f.number(stats.form_starts)} />
              <Stat label={t("hires")} value={f.number(stats.hires)} />
            </section>
          ) : null}
          <div className="flex flex-col items-center gap-2 text-center">
            {/* eslint-disable-next-line @next/next/no-img-element -- QR from moaref-share */}
            <img
              src={link.qr_url}
              alt={t("qrAlt")}
              width={160}
              height={160}
              className="rounded-control border border-line bg-white p-2"
            />
            <p className="text-xs text-muted">{t("qrHint")}</p>
          </div>
          <ActionButton
            action={revokeShareLink}
            fields={{ link_id: link.id }}
            variant="danger-ghost"
            size="sm"
            className="self-center"
            confirm={{ title: t("revokeTitle"), description: t("revokeHint"), label: t("revoke"), tone: "danger" }}
          >
            {t("revoke")}
          </ActionButton>
        </>
      ) : job ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-3 pt-6 text-center">
            <p className="text-sm text-muted">{t("noLink")}</p>
            <GetLinkButton jobId={job.job_id} campaignId={job.campaign?.id} />
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

export default async function MyJobPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Job id={id} />
    </Suspense>
  );
}
