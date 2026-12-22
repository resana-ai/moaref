import { Badge } from "@resana/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonCards } from "@resana/ui/skeleton";
import { connection } from "next/server";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { SelectField, TextareaField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { FlagBadges } from "@/components/status";
import { PageInsight } from "@/components/page-ai";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { decideDuplicate, reviewConflict, reviewRelationship } from "../referrals/actions";

type Props = { params: Promise<{ locale: string }> };
const KINDS = ["duplicate_suggested", "conflict", "relationship_flagged"] as const;

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "queue" });
  return { title: t("title") };
}

async function Queue() {
  await connection();
  const t = await getTranslations("queue");
  const r = await getTranslations("referral");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const items = unwrap(await (await api()).GET("/v1/review-queue"));
  if (items.length === 0) {
    return (
      <Card>
        <EmptyState
          art="inbox"
          product={BRAND_ID}
          locale={f.locale}
          title={t("emptyTitle")}
          description={t("emptyBody")}
        />
      </Card>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      <PageInsight
        locale={f.locale}
        surface="review_queue"
        task="suggest"
        title={t("title")}
        heading={f.locale === "fa" ? "اولویت‌بندی صف با هوش مصنوعی" : "AI triage of the queue"}
        instruction="These referrals wait for a person's decision. Say what to decide first and why. Never decide for the person."
        context={{
          waiting: items.length,
          by_reason: Object.fromEntries(
            KINDS.map((kind) => [t(`kinds.${kind}`), items.filter((i) => i.kind === kind).length]),
          ),
        }}
      />
      {KINDS.map((kind) => {
        const group = items.filter((i) => i.kind === kind);
        if (group.length === 0) return null;
        return (
          <Card key={kind}>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {t(`kinds.${kind}`)} <Badge tone="product">{f.number(group.length)}</Badge>
              </CardTitle>
              <CardDescription>{t(`hints.${kind}`)}</CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="divide-y divide-line">
                {group.map((item) => {
                  const hidden = { referral_id: item.referral_id };
                  return (
                    <li key={`${kind}-${item.referral_id}`} className="flex flex-wrap items-center gap-3 py-3">
                      <div className="min-w-0 flex-1">
                        <AppLink href={`/referrals/${item.referral_id}`} className="font-medium hover:underline">
                          {item.job.title}
                        </AppLink>
                        <p className="text-xs text-muted">{t("since", { when: f.relative(item.since) })}</p>
                      </div>
                      <FlagBadges flags={item.flags} />
                      {kind === "duplicate_suggested" ? (
                        <FormDialog
                          trigger={r("decide")}
                          triggerSize="sm"
                          title={r("duplicate")}
                          description={r("duplicateDialogHint")}
                          action={decideDuplicate}
                          fields={hidden}
                          submitLabel={common("save")}
                        >
                          <SelectField
                            name="outcome"
                            label={r("outcome")}
                            options={(["duplicate", "not_duplicate", "credit_this"] as const).map((o) => ({
                              value: o,
                              label: r(`outcomes.${o}`),
                            }))}
                          />
                          <TextareaField
                            name="reason"
                            label={common("reason")}
                            hint={r("reasonMin")}
                            required
                            minLength={20}
                            rows={3}
                          />
                        </FormDialog>
                      ) : kind === "conflict" ? (
                        <FormDialog
                          trigger={r("reviewConflict")}
                          triggerSize="sm"
                          title={r("reviewConflict")}
                          description={r("conflictReviewHint")}
                          action={reviewConflict}
                          fields={hidden}
                          submitLabel={common("save")}
                        >
                          <SelectField
                            name="decision"
                            label={r("decision")}
                            options={[
                              { value: "confirmed", label: r("conflictConfirmed") },
                              { value: "dismissed", label: r("conflictDismissed") },
                            ]}
                          />
                          <TextareaField name="reason" label={common("reason")} required minLength={3} rows={3} />
                        </FormDialog>
                      ) : (
                        <FormDialog
                          trigger={r("review")}
                          triggerSize="sm"
                          title={r("relationshipReview")}
                          action={reviewRelationship}
                          fields={hidden}
                          submitLabel={common("save")}
                        >
                          <SelectField
                            name="decision"
                            label={r("decision")}
                            options={[
                              { value: "confirmed", label: r("relationshipConfirmed") },
                              { value: "dismissed", label: r("relationshipDismissed") },
                            ]}
                          />
                          <TextareaField name="reason" label={common("reason")} required minLength={3} rows={3} />
                        </FormDialog>
                      )}
                    </li>
                  );
                })}
              </ul>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

export default async function ReviewQueuePage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("queue");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <Suspense fallback={<SkeletonCards count={3} label={t("loading")} />}>
        <Queue />
      </Suspense>
    </>
  );
}
