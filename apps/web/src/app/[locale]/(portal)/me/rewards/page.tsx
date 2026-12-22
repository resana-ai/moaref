import { PageTitle } from "@resana/ui/page-art";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { Skeleton } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { Gift, History } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { AppealFields } from "../appeal-fields";
import { FormDialog } from "@/components/form-dialog";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { fileAppeal } from "../actions";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.rewards" });
  return { title: t("title") };
}

async function Rewards() {
  const t = await getTranslations("portal.rewards");
  const common = await getTranslations("common");
  const receipt = await getTranslations("employeeReceipt");
  const f = formatter(await getLocale());
  const r = unwrap(await (await api()).GET("/v1/me/rewards"));
  const totals = r.totals as {
    paid?: { amount: number } | number;
    upcoming?: { amount: number } | number;
    pending?: { amount: number } | number;
  };
  const amount = (v: { amount: number } | number | undefined) =>
    v === undefined ? 0 : typeof v === "number" ? v : v.amount;
  return (
    <div className="flex flex-col gap-5">
      <section aria-label={t("summary")} className="grid grid-cols-2 gap-3">
        <Stat label={t("paid")} {...f.moneyStat(amount(totals.paid))} />
        <Stat label={t("upcoming")} {...f.moneyStat(amount(totals.upcoming ?? totals.pending))} />
        <Stat label={t("points")} value={f.number(r.points_total)} className="col-span-2" />
      </section>
      <Card>
        <CardHeader>
          <CardTitle icon={<Gift aria-hidden />}>{t("rewards")}</CardTitle>
        </CardHeader>
        <CardContent>
          {r.rewards.length ? (
            <>
              <p className="mb-3 text-xs leading-5 text-muted">{receipt("dueNote")}</p>
              <ul className="divide-y divide-line">
                {r.rewards.map((w) => (
                  <li
                    key={w.id}
                    id={`reward-${w.id}`}
                    className="flex scroll-mt-24 flex-col gap-2 py-4 target:ring-1 target:ring-line"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <AppLink
                        href={`/me/referrals/${w.referral_id}`}
                        className="inline-flex min-h-11 items-center font-medium [overflow-wrap:anywhere] hover:underline"
                      >
                        {w.job_title ?? "—"}
                      </AppLink>
                      <span className="tabular font-bold">{f.money(w.amount)}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                      <StatusBadge kind="reward" value={w.status} />
                      {w.status === "paid" ? (
                        <span>{t("paidOn", { date: f.date(w.paid_at) })}</span>
                      ) : (
                        <span>
                          {receipt("eligible")} · {f.date(w.eligible_at)}
                        </span>
                      )}
                      {w.on_hold ? <span className="text-warning-fg">{t("onHold")}</span> : null}
                    </div>
                    {w.reason ? <p className="text-xs text-muted">{w.reason}</p> : null}
                    <details className="rounded-control border border-line bg-surface-2/40 px-3">
                      <summary className="min-h-11 cursor-pointer py-3 text-sm font-semibold">
                        {receipt("receipt")}
                      </summary>
                      <dl className="flex flex-col gap-2 pb-3 text-sm [overflow-wrap:anywhere]">
                        <div>
                          <dt className="text-xs text-muted">{receipt("milestone")}</dt>
                          <dd>{receipt(`qualifies.${w.receipt.milestone}`)}</dd>
                        </div>
                        <div>
                          <dt className="text-xs text-muted">{receipt("eligible")}</dt>
                          <dd>
                            <time dateTime={w.eligible_at}>{f.dateLong(w.eligible_at)}</time>
                          </dd>
                        </div>
                        {w.receipt.blocker && (
                          <div>
                            <dt className="text-xs text-muted">{receipt("next")}</dt>
                            <dd>{receipt(`blocker.${w.receipt.blocker}`)}</dd>
                          </div>
                        )}
                        <div className="border-t border-line pt-3">
                          <dt className="font-medium">{receipt("calculation")}</dt>
                          <dd className="mt-1 flex flex-col gap-1">
                            {w.receipt.base && w.receipt.calculated ? (
                              <>
                                <span>
                                  {receipt("base")} · {f.money(w.receipt.base)}
                                </span>
                                {w.receipt.multiplier && (
                                  <span>
                                    {receipt("factor")} · <bdi>× {f.factor(w.receipt.multiplier)}</bdi>
                                  </span>
                                )}
                                {w.receipt.bonus && (
                                  <span>
                                    {receipt("bonus")} · {f.money(w.receipt.bonus)}
                                  </span>
                                )}
                                {w.receipt.calculated.amount !== w.amount.amount && (
                                  <>
                                    <span>
                                      {receipt("original")} · {f.money(w.receipt.calculated)}
                                    </span>
                                    <small className="text-muted">{receipt("manual")}</small>
                                  </>
                                )}
                              </>
                            ) : (
                              <small>{receipt("missing")}</small>
                            )}
                            <strong>
                              {receipt("final")} · {f.money(w.amount)}
                            </strong>
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-muted">{receipt("ref")}</dt>
                          <dd>
                            <bdi className="font-mono text-xs [overflow-wrap:anywhere]">{w.id}</bdi>
                          </dd>
                        </div>
                      </dl>
                      <AppLink
                        className="inline-flex min-h-11 items-center text-sm font-semibold text-accent underline"
                        href={`/me/referrals/${w.referral_id}`}
                      >
                        {receipt("open")}
                      </AppLink>
                    </details>
                    {w.can_appeal_rejection ? (
                      <FormDialog
                        trigger={t("appeal")}
                        triggerSize="sm"
                        triggerVariant="ghost"
                        title={t("appeal")}
                        description={t("appealHint")}
                        action={fileAppeal}
                        fields={{ reward_id: w.id, referral_id: w.referral_id, subject: "reward_rejection" }}
                        submitLabel={common("send")}
                      >
                        <AppealFields label={t("appealBody")} />
                      </FormDialog>
                    ) : null}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <EmptyState
              art="inbox"
              compact
              product={BRAND_ID}
              locale={f.locale}
              title={t("emptyTitle")}
              description={t("emptyBody")}
            />
          )}
        </CardContent>
      </Card>
      {r.points.length ? (
        <Card>
          <CardHeader>
            <CardTitle icon={<History aria-hidden />}>{t("pointsHistory")}</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="flex flex-col gap-2 text-sm">
              {r.points.slice(0, 30).map((p, i) => (
                <li key={`${p.at}-${i}`} className="flex items-center justify-between gap-3">
                  <span>
                    {t.has(`reasons.${p.reason}`) ? t(`reasons.${p.reason}`) : p.reason}
                    {p.note ? <span className="text-muted"> — {p.note}</span> : null}
                  </span>
                  <span className={`tabular font-bold ${p.points < 0 ? "text-danger-fg" : "text-success-fg"}`}>
                    {p.points > 0 ? "+" : ""}
                    {f.number(p.points)}
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

export default async function MyRewardsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("portal.rewards");
  return (
    <>
      <PageTitle className="mb-1 text-2xl font-bold" device="billing">
        {t("title")}
      </PageTitle>
      <p className="mb-4 text-sm text-muted">{t("subtitle")}</p>
      <Suspense fallback={<Skeleton className="h-96" />}>
        <Rewards />
      </Suspense>
    </>
  );
}
