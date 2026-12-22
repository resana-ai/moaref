import { AppLink } from "@/components/app-link";
import { Button } from "@resana/ui/button";
import { Gift } from "lucide-react";
import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ExportButton } from "@/components/export-button";
import { FilterBar } from "@/components/filter-bar";
import { Pager, param } from "@/components/pager";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { isApprover } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { RewardsBulk } from "./bulk";
import { RewardsTable } from "./rewards-table";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };
const STATUSES = ["pending_probation", "eligible", "approved", "rejected", "exported", "paid", "void"] as const;

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "rewards" });
  return { title: t("title") };
}

async function Summary() {
  const t = await getTranslations("rewards");
  const f = formatter(await getLocale());
  const report = optional(await (await api()).GET("/v1/reports/rewards"));
  if (!report) return null;
  const counts = report.counts as Record<string, number>;
  return (
    <section aria-label={t("summary")} className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat label={t("paidThisYear")} {...f.moneyStat(report.paid_this_year)} />
      <Stat label={t("costPerHire")} {...f.moneyStat(report.cost_per_hire)} goodWhen="down" />
      <Stat label={t("upcomingDue")} value={f.number(report.upcoming_due)} />
      <Stat label={t("awaitingApproval")} value={f.number(counts.eligible ?? 0)} />
    </section>
  );
}

async function List({ search }: { search: Search }) {
  const t = await getTranslations("rewards");
  const f = formatter(await getLocale());
  const me = await getMe();
  const status = param(search, "status");
  const page = unwrap(
    await (
      await api()
    ).GET("/v1/rewards", {
      params: {
        query: {
          status,
          on_hold: param(search, "hold") === "1" ? true : undefined,
          cursor: param(search, "cursor"),
          limit: 25,
        },
      },
    }),
  );
  if (page.items.length === 0) {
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
              <AppLink href="/programs">
                <Gift aria-hidden /> {t("emptyAction")}
              </AppLink>
            </Button>
          }
        />
      </Card>
    );
  }
  const approve = me && isApprover(me) && status === "eligible";
  return (
    <>
      {approve ? <RewardsBulk id="bulk-approve" kind="approve" /> : null}
      <RewardsTable rewards={page.items} selectForm={approve ? "bulk-approve" : undefined} />
      <Pager path="/rewards" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function RewardsPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("rewards");
  const s = await getTranslations("status.reward");
  const search = await searchParams;
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} actions={<ExportButton kind="rewards" />} />
      <Suspense fallback={null}>
        <Summary />
      </Suspense>
      <FilterBar
        selects={[
          { name: "status", label: t("allStatuses"), options: STATUSES.map((v) => ({ value: v, label: s(v) })) },
          { name: "hold", label: t("anyHold"), options: [{ value: "1", label: t("onHold") }] },
        ]}
      />
      <Suspense key={JSON.stringify(search)} fallback={<SkeletonTable rows={8} columns={5} label={t("loading")} />}>
        <List search={search} />
      </Suspense>
    </>
  );
}
