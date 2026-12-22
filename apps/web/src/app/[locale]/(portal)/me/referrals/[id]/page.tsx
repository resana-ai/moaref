import { PageTitle } from "@resana/ui/page-art";
import { Alert } from "@resana/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { Timeline, type TimelineItem } from "@resana/ui/timeline";
import { Heart, ListChecks } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton, ActionForm, SubmitButton } from "@/components/action-form";
import { AppLink } from "@/components/app-link";
import { SelectField, TextField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { AppealFields } from "../../appeal-fields";
import { cancelReferral, declareRelationship, fileAppeal } from "../../actions";

type Props = { params: Promise<{ locale: string; id: string }> };
const RELATIONSHIPS = ["former_colleague", "friend", "classmate", "family", "acquaintance", "other"] as const;

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.referrals" });
  return { title: t("detailTitle") };
}

async function Detail({ id }: { id: string }) {
  const t = await getTranslations("portal.referrals");
  const coarse = await getTranslations("status.coarse");
  const relation = await getTranslations("status.relationship");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const r = unwrap(
    await (await api()).GET("/v1/me/referrals/{referral_id}", { params: { path: { referral_id: id } } }),
  );
  const timeline: TimelineItem[] = ((r.timeline ?? []) as { coarse_status: string; at: string }[])
    .slice()
    .reverse()
    .map((e, i) => ({
      id: `${e.at}-${i}`,
      title: coarse.has(e.coarse_status) ? coarse(e.coarse_status) : e.coarse_status,
      time: f.dateTime(e.at),
      datetime: e.at,
      tone: e.coarse_status === "hired" ? "success" : e.coarse_status === "closed" ? "default" : "product",
    }));
  const reward = r.reward as { id: string; status: string; amount?: { amount: number } } | null;
  const receipt = await getTranslations("employeeReceipt");
  const appeals = r.can_appeal ?? [];
  return (
    <div className="flex flex-col gap-5">
      <div>
        <AppLink href="/me/referrals" className="text-sm text-accent">
          {t("back")}
        </AppLink>
        <PageTitle className="mt-2 text-2xl font-bold" device="people">
          {r.candidate_display_name ?? t("someone")}
        </PageTitle>
        <p className="text-sm text-muted">{r.job.title}</p>
        <div className="mt-2">
          <StatusBadge kind="coarse" value={r.coarse_status} />
        </div>
      </div>
      {r.coarse_status === "hidden" ? (
        <Alert tone="info" title={t("hiddenTitle")}>
          {t("hiddenBody")}
        </Alert>
      ) : null}
      {r.credit === "secondary" ? (
        <Alert tone="info" title={t("creditOtherTitle")}>
          {t("creditOtherBody")}
        </Alert>
      ) : null}
      {r.needs_relationship ? (
        <Card>
          <CardHeader>
            <CardTitle icon={<Heart aria-hidden />}>{t("relationshipTitle")}</CardTitle>
          </CardHeader>
          <CardContent>
            <ActionForm action={declareRelationship} className="flex flex-col gap-4">
              <input type="hidden" name="referral_id" value={r.id} />
              <SelectField
                name="relationship"
                label={t("relationship")}
                hint={t("relationshipHint")}
                options={RELATIONSHIPS.map((v) => ({ value: v, label: relation(v) }))}
              />
              <TextField name="note" label={common("note")} optional maxLength={200} />
              <SubmitButton>{common("save")}</SubmitButton>
            </ActionForm>
          </CardContent>
        </Card>
      ) : r.relationship ? (
        <p className="text-sm">
          {t("relationship")}: <strong>{relation(r.relationship)}</strong>
        </p>
      ) : null}
      {reward ? (
        <Card>
          <CardContent className="flex items-center justify-between gap-3 pt-5">
            <div>
              <p className="text-xs text-muted">{t("reward")}</p>
              <p className="tabular text-xl font-bold">{reward.amount ? f.money(reward.amount) : "—"}</p>
            </div>
            <div className="flex flex-col items-end">
              <StatusBadge kind="reward" value={reward.status} />
              <AppLink
                href={`/me/rewards#reward-${reward.id}`}
                className="inline-flex min-h-11 items-center text-sm text-accent underline"
              >
                {receipt("seeReceipt")}
              </AppLink>
            </div>
          </CardContent>
        </Card>
      ) : null}
      {r.appeals?.length ? (
        <Card>
          <CardHeader>
            <CardTitle>{receipt("history")}</CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="divide-y divide-line">
              {r.appeals.map((entry) => (
                <li key={entry.id} data-appeal={entry.id} className="space-y-2 py-3 text-sm [overflow-wrap:anywhere]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong>{t(`subjects.${entry.subject}`)}</strong>
                    <StatusBadge kind="appeal" value={entry.status} />
                  </div>
                  <p className="text-xs text-muted">
                    {receipt("submitted")} · {f.dateTime(entry.created_at)}
                  </p>
                  {entry.review_due_on && (
                    <p>
                      {receipt("target")} ·{" "}
                      <time dateTime={entry.review_due_on}>{f.dateLong(entry.review_due_on)}</time>
                    </p>
                  )}
                  {entry.decided_at && (
                    <p>
                      {receipt("decided")} · {f.dateTime(entry.decided_at)}
                    </p>
                  )}
                  {entry.reason && (
                    <p className="whitespace-pre-wrap" dir="auto">
                      {entry.reason}
                    </p>
                  )}
                  <details>
                    <summary className="min-h-11 cursor-pointer py-3 font-medium">{receipt("details")}</summary>
                    <p className="whitespace-pre-wrap" dir="auto">
                      {entry.body}
                    </p>
                    {entry.supporting_info && (
                      <p className="mt-2 whitespace-pre-wrap rounded-control bg-surface-2 p-3" dir="auto">
                        {entry.supporting_info}
                      </p>
                    )}
                  </details>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      ) : null}
      {timeline.length ? (
        <Card>
          <CardHeader>
            <CardTitle icon={<ListChecks aria-hidden />}>{t("progress")}</CardTitle>
          </CardHeader>
          <CardContent>
            <Timeline items={timeline} />
          </CardContent>
        </Card>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {r.can_cancel ? (
          <ActionButton
            action={cancelReferral}
            fields={{ referral_id: r.id }}
            variant="danger-ghost"
            confirm={{ title: t("cancelTitle"), description: t("cancelHint"), label: t("cancel"), tone: "danger" }}
          >
            {t("cancel")}
          </ActionButton>
        ) : null}
        {appeals.length ? (
          <FormDialog
            trigger={t("appeal")}
            title={t("appeal")}
            description={t("appealHint")}
            action={fileAppeal}
            fields={{ referral_id: r.id, ...(reward ? { reward_id: reward.id } : {}) }}
            submitLabel={common("send")}
          >
            <SelectField
              name="subject"
              label={t("subject")}
              options={appeals.map((s) => ({ value: s, label: t(`subjects.${s}`) }))}
            />
            <AppealFields label={t("appealBody")} />
          </FormDialog>
        ) : null}
      </div>
    </div>
  );
}

export default async function MyReferralPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Detail id={id} />
    </Suspense>
  );
}
