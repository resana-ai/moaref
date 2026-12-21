import { ResultBar } from "@/components/result-bar";
import { workflowsUrl } from "@/lib/copilot";
import { isRecruiter } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { Button } from "@resana/ui/button";
import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { CollectionIntro, CollectionReview } from "@/components/product-scene";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { BriefcaseBusiness, Columns3 } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { FilterBar } from "@/components/filter-bar";
import { DirectoryRecovery, Pager, param } from "@/components/pager";
import { FlagBadges, StatusBadge } from "@/components/status";
import { ExportButton } from "@/components/export-button";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { BULK_FORM, BulkBar } from "./bulk-bar";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

const STATUSES = [
  "pending_candidate",
  "submitted",
  "in_review",
  "interviewing",
  "offer",
  "hired",
  "not_selected",
  "withdrawn",
  "declined",
  "expired",
  "duplicate",
] as const;
const RELATIONSHIPS = ["former_colleague", "friend", "classmate", "family", "acquaintance", "other"] as const;
type Status = (typeof STATUSES)[number];
type Relationship = (typeof RELATIONSHIPS)[number];

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "referrals" });
  return { title: t("title") };
}

async function List({ search }: { search: Search }) {
  const t = await getTranslations("referrals");
  const relation = await getTranslations("status.relationship");
  const f = formatter(await getLocale());
  const status = param(search, "status");
  const relationship = param(search, "relationship");
  const response = await (
    await api()
  ).GET("/v1/referrals", {
    params: {
      query: {
        limit: 25,
        cursor: param(search, "cursor"),
        q: param(search, "q"),
        status: status ? [status as Status] : undefined,
        relationship: relationship ? (relationship as Relationship) : undefined,
        flag: param(search, "flag"),
        duplicate_state: param(search, "duplicate_state"),
        review_owner: param(search, "review_owner"),
        sync_state: param(search, "sync_state"),
        job_id: param(search, "job_id"),
        campaign_id: param(search, "campaign_id"),
        referrer_member_id: param(search, "member_id"),
        sort: param(search, "sort"),
      },
    },
  });
  if (response.response.status === 422) {
    return <DirectoryRecovery path="/referrals" params={search} fa={f.locale === "fa"} invalidFilters />;
  }
  if (param(search, "cursor") && (response.response.status === 400 || response.data?.items.length === 0)) {
    return <DirectoryRecovery path="/referrals" params={search} fa={f.locale === "fa"} />;
  }
  const page = unwrap(response);
  if (page.items.length === 0) {
    return (
      <Card>
        {Object.values(search).some(Boolean) && (
          <div className="p-4 text-sm" role="status">
            {f.locale === "fa" ? "معرفی مطابقی پیدا نشد." : "No referrals match these filters."}{" "}
            <AppLink href="/referrals" className="underline">
              {f.locale === "fa" ? "حذف همهٔ فیلترها" : "Reset filters"}
            </AppLink>
          </div>
        )}
        <EmptyState
          art="inbox"
          product={BRAND_ID}
          locale={f.locale}
          title={t("emptyTitle")}
          description={t("emptyBody")}
          actions={
            <Button asChild>
              <AppLink href="/jobs">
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
      <ResultBar params={search} total={page.total} fa={f.locale === "fa"} />
      <BulkBar />
      <Card className="overflow-hidden">
        <Table aria-label={t("title")}>
          <THead>
            <TR>
              <TH className="w-10">
                <span className="sr-only">{t("select")}</span>
              </TH>
              <TH>{t("candidate")}</TH>
              <TH>{t("job")}</TH>
              <TH>{t("referrer")}</TH>
              <TH>{t("status")}</TH>
              <TH>{t("sync")}</TH>
              <TH>{t("daysInStatus")}</TH>
              <TH>{t("referredAt")}</TH>
            </TR>
          </THead>
          <TBody>
            {page.items.map((r) => {
              const candidate = r.candidate as { name?: string | null };
              const ref = r.referrer as { name?: string } | null;
              const rel = r.relationship as { kind?: string | null; candidate_flagged?: boolean } | null;
              const ats = r.ats as { state?: string | null } | null;
              return (
                <TR key={r.id}>
                  <TD mobileLabel={t("select")}>
                    <label className="inline-flex size-11 items-center max-sm:justify-center sm:size-auto">
                      <input
                        type="checkbox"
                        name="referral_ids"
                        value={r.id}
                        form={BULK_FORM}
                        aria-label={t("selectRow", { name: candidate.name ?? r.id })}
                        className="size-4 accent-[var(--product)]"
                      />
                    </label>
                  </TD>
                  <TD mobileLabel={t("candidate")}>
                    <AppLink
                      href={`/referrals/${r.id}`}
                      className="inline-flex items-center font-medium hover:underline max-sm:min-h-11"
                    >
                      {candidate.name ?? t("anonymous")}
                    </AppLink>
                    <div className="mt-1 flex flex-wrap gap-1">
                      <FlagBadges flags={r.flags} />
                      {r.duplicate_state === "suggested" ? <StatusBadge kind="referral" value="duplicate" /> : null}
                    </div>
                  </TD>
                  <TD mobileLabel={t("job")}>{r.job.title}</TD>
                  <TD mobileLabel={t("referrer")}>
                    {ref?.name ?? "—"}
                    {rel?.kind ? (
                      <span className="block text-xs text-muted">
                        {relation.has(rel.kind) ? relation(rel.kind) : rel.kind}
                        {rel.candidate_flagged ? ` · ${t("flaggedByCandidate")}` : ""}
                      </span>
                    ) : null}
                  </TD>
                  <TD mobileLabel={t("status")}>
                    <StatusBadge kind="referral" value={r.status} />
                  </TD>
                  <TD mobileLabel={t("sync")}>
                    {ats?.state ? <StatusBadge kind="delivery" value={ats.state} /> : "—"}
                  </TD>
                  <TD mobileLabel={t("daysInStatus")} className="tabular">
                    {f.number(r.days_in_status)}
                  </TD>
                  <TD mobileLabel={t("referredAt")} className="text-muted">
                    {f.date(r.referred_at)}
                  </TD>
                </TR>
              );
            })}
          </TBody>
        </Table>
      </Card>
      <Pager path="/referrals" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function ReferralsPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("referrals");
  const s = await getTranslations("status.referral");
  const relation = await getTranslations("status.relationship");
  const flags = await getTranslations("status.flag");
  const search = await searchParams;
  const endpoint = workflowsUrl();
  const me = await getMe();
  const searchable = Boolean(me && isRecruiter(me));
  const coreOrg =
    endpoint && me?.org_id && me.orgs.some(({ id }) => id === me.org_id) && isRecruiter(me) ? me.org_id : null;
  const fa = locale === "fa";
  return (
    <>
      <CollectionIntro>
        <PageHeader
          className="collection-title"
          title={t("title")}
          description={t("description")}
          actions={
            <>
              <CollectionReview endpoint={endpoint} org={coreOrg} locale={locale} />
              <ExportButton kind="referrals" />
              <Button asChild variant="outline">
                <AppLink href="/referrals/board">
                  <Columns3 /> {t("board")}
                </AppLink>
              </Button>
            </>
          }
        />
      </CollectionIntro>
      <FilterBar
        search={searchable ? t("searchPlaceholder") : undefined}
        selects={[
          { name: "status", label: t("allStatuses"), options: STATUSES.map((v) => ({ value: v, label: s(v) })) },
          {
            name: "relationship",
            label: t("allRelationships"),
            options: RELATIONSHIPS.map((v) => ({ value: v, label: relation(v) })),
          },
          {
            name: "flag",
            label: t("allFlags"),
            options: ["family", "hiring_manager", "same_team"].map((v) => ({ value: v, label: flags(v) })),
          },
          {
            name: "review_owner",
            label: fa ? "همهٔ مسئولان بررسی" : "Any reviewer",
            options: [
              { value: "me", label: fa ? "واگذارشده به من" : "Assigned to me" },
              { value: "none", label: fa ? "بدون مسئول" : "Unassigned" },
            ],
          },
          {
            name: "duplicate_state",
            label: fa ? "وضعیت تکراری بودن" : "Duplicate review",
            options: [
              { value: "none", label: fa ? "بدون مورد تکراری" : "No duplicate" },
              { value: "suggested", label: fa ? "احتمال تکراری بودن" : "Possible duplicate" },
              { value: "decided", label: fa ? "بررسی‌شده" : "Decision recorded" },
            ],
          },
          {
            name: "sync_state",
            label: fa ? "وضعیت انتقال" : "ATS delivery",
            options: [
              { value: "board", label: fa ? "تابلوی داخلی" : "Internal board" },
              { value: "pending", label: fa ? "در انتظار انتقال" : "Delivery pending" },
              { value: "delivered", label: fa ? "منتقل‌شده" : "Delivered" },
              { value: "failed", label: fa ? "انتقال ناموفق" : "Delivery failed" },
            ],
          },
          { name: "sort", label: t("sortNewest"), options: [{ value: "days_in_status", label: t("sortStale") }] },
        ]}
      />
      {searchable && <p className="-mt-2 mb-4 text-xs text-muted">{t("searchHint")}</p>}
      <Suspense key={JSON.stringify(search)} fallback={<SkeletonTable rows={8} columns={7} label={t("loading")} />}>
        <List search={search} />
      </Suspense>
    </>
  );
}
