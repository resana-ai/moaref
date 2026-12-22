import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { CircleDollarSign, Hourglass } from "lucide-react";
import { connection } from "next/server";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { everyPage } from "@/lib/pages";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { todayIso } from "@/lib/dates";
import { formatter } from "@/lib/format";
import { isApprover, isRecruiter } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { RewardsBulk } from "../bulk";
import { RewardsTable } from "../rewards-table";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "rewards" });
  return { title: t("dueTitle") };
}

async function Due() {
  await connection();
  const t = await getTranslations("rewards");
  const f = formatter(await getLocale());
  const me = await getMe();
  const client = await api();
  const today = todayIso();
  const [due, eligible] = await Promise.all([
    everyPage((cursor) =>
      client
        .GET("/v1/rewards", {
          params: { query: { status: "pending_probation", due_before: today, limit: 100, cursor } },
        })
        .then(unwrap),
    ),
    everyPage((cursor) =>
      client.GET("/v1/rewards", { params: { query: { status: "eligible", limit: 100, cursor } } }).then(unwrap),
    ),
  ]);
  const hr = me ? isRecruiter(me) : false;
  const approver = me ? isApprover(me) : false;
  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="due-confirm">
        <h2 id="due-confirm" className="mb-1 text-lg font-bold">
          <CircleDollarSign aria-hidden className="me-2 inline-block size-4 shrink-0 align-[-0.15em] text-muted" />
          {t("dueConfirm")}
        </h2>
        <p className="mb-3 text-sm text-muted">{t("dueConfirmHint")}</p>
        {due.length ? (
          <>
            {hr ? <RewardsBulk id="bulk-confirm" kind="confirm" /> : null}
            <RewardsTable rewards={due} selectForm={hr ? "bulk-confirm" : undefined} />
          </>
        ) : (
          <Card>
            <EmptyState art="inbox" compact product={BRAND_ID} locale={f.locale} title={t("noDue")} />
          </Card>
        )}
      </section>
      <section aria-labelledby="due-approve">
        <h2 id="due-approve" className="mb-1 text-lg font-bold">
          <Hourglass aria-hidden className="me-2 inline-block size-4 shrink-0 align-[-0.15em] text-muted" />
          {t("dueApprove")}
        </h2>
        <p className="mb-3 text-sm text-muted">{t("dueApproveHint")}</p>
        {eligible.length ? (
          <>
            {approver ? <RewardsBulk id="bulk-approve" kind="approve" /> : null}
            <RewardsTable rewards={eligible} selectForm={approver ? "bulk-approve" : undefined} />
          </>
        ) : (
          <Card>
            <EmptyState art="inbox" compact product={BRAND_ID} locale={f.locale} title={t("noEligible")} />
          </Card>
        )}
      </section>
    </div>
  );
}

export default async function DuePage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("rewards");
  return (
    <>
      <PageHeader title={t("dueTitle")} description={t("dueDescription")} />
      <Suspense fallback={<SkeletonTable rows={6} columns={5} label={t("loading")} />}>
        <Due />
      </Suspense>
    </>
  );
}
