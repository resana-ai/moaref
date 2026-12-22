import { Button } from "@resana/ui/button";
import { BriefcaseBusiness } from "lucide-react";
import { PageTitle } from "@resana/ui/page-art";
import { Badge } from "@resana/ui/badge";
import { Card, CardContent } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { SkeletonCards } from "@resana/ui/skeleton";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { Pager, param } from "@/components/pager";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.referrals" });
  return { title: t("title") };
}

async function List({ search }: { search: Search }) {
  const t = await getTranslations("portal.referrals");
  const f = formatter(await getLocale());
  const page = unwrap(
    await (await api()).GET("/v1/me/referrals", { params: { query: { cursor: param(search, "cursor"), limit: 20 } } }),
  );
  if (!page.items.length) {
    return (
      <Card>
        <EmptyState
          art="inbox"
          product={BRAND_ID}
          locale={f.locale}
          title={t("emptyTitle")}
          description={t("emptyBody")}
          actions={
            <Button asChild>
              <AppLink href="/me">
                <BriefcaseBusiness aria-hidden /> {t("emptyAction")}
              </AppLink>
            </Button>
          }
        />
      </Card>
    );
  }
  return (
    <>
      <ul className="flex flex-col gap-3">
        {page.items.map((r) => (
          <li key={r.id}>
            <AppLink href={`/me/referrals/${r.id}`}>
              <Card interactive>
                <CardContent className="flex flex-col gap-2 pt-5">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="font-bold">{r.candidate_display_name ?? t("someone")}</p>
                      <p className="text-sm text-muted">{r.job.title}</p>
                    </div>
                    <StatusBadge kind="coarse" value={r.coarse_status} />
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span>{f.date(r.referred_at)}</span>
                    {r.points ? <Badge tone="product">{t("points", { points: f.number(r.points) })}</Badge> : null}
                    {r.needs_relationship ? <Badge tone="warning">{t("needsRelationship")}</Badge> : null}
                    {r.credit === "secondary" ? <Badge tone="neutral">{t("creditOther")}</Badge> : null}
                  </div>
                </CardContent>
              </Card>
            </AppLink>
          </li>
        ))}
      </ul>
      <Pager path="/me/referrals" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function MyReferralsPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("portal.referrals");
  const search = await searchParams;
  return (
    <>
      <PageTitle className="mb-1 text-2xl font-bold" device="people">
        {t("title")}
      </PageTitle>
      <p className="mb-4 text-sm text-muted">{t("subtitle")}</p>
      <Suspense fallback={<SkeletonCards count={3} label={t("loading")} />}>
        <List search={search} />
      </Suspense>
    </>
  );
}
