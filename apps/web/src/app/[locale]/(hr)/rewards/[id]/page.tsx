import { Alert } from "@resana/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Timeline, type TimelineItem } from "@resana/ui/timeline";
import { Check, Clock, HandCoins, ListChecks, Settings2 } from "lucide-react";
import { connection } from "next/server";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { AppLink, crumbLink } from "@/components/app-link";
import { Check as CheckField, DateField, TextField, TextareaField } from "@/components/fields";
import { RewardNote } from "@/components/reward-note";
import { FormDialog } from "@/components/form-dialog";
import { FlagBadges, StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { todayIso } from "@/lib/dates";
import { formatter } from "@/lib/format";
import { isApprover, isRecruiter } from "@/lib/roles";
import { getMe } from "@/lib/session";
import {
  approveReward,
  confirmEmployment,
  editReward,
  holdReward,
  rejectReward,
  releaseReward,
  voidReward,
} from "../actions";

type Props = { params: Promise<{ locale: string; id: string }> };

interface Event {
  from: string | null;
  to: string;
  actor_type: string;
  reason?: string | null;
  amount_before_irr?: number | null;
  amount_after_irr?: number | null;
  at: string;
}

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "reward" });
  return { title: t("title") };
}

async function Detail({ id }: { id: string }) {
  await connection();
  const t = await getTranslations("reward");
  const status = await getTranslations("status.reward");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const me = await getMe();
  const r = unwrap(await (await api()).GET("/v1/rewards/{reward_id}", { params: { path: { reward_id: id } } }));
  const hr = me ? isRecruiter(me) : false;
  const approver = me ? isApprover(me) : false;
  const fields = { reward_id: r.id, version: String(r.version) };
  const snapshot = r.amount_snapshot as {
    rule_id?: string;
    base_irr?: number;
    campaign_id?: string | null;
    campaign_name?: string | null;
    multiplier?: string | null;
    bonus_irr?: number | null;
  };
  const hold = r.hold as { reason?: string; by?: string; at?: string } | null;
  const final = ["paid", "void", "exported"].includes(r.status);
  const due = r.status === "pending_probation" && r.eligible_at <= todayIso();
  const events = (r.history as unknown as Event[]).slice().reverse();
  const timeline: TimelineItem[] = events.map((e, i) => ({
    id: `${e.at}-${i}`,
    title: e.from ? `${status(e.from)} ← ${status(e.to)}` : status(e.to),
    description: [
      t(`actor.${e.actor_type}`),
      e.reason,
      e.amount_after_irr != null && e.amount_before_irr != null
        ? t("amountChange", { from: f.money(e.amount_before_irr), to: f.money(e.amount_after_irr) })
        : null,
    ]
      .filter(Boolean)
      .join(" · "),
    time: f.dateTime(e.at),
    datetime: e.at,
    tone:
      e.to === "paid" || e.to === "approved"
        ? "success"
        : e.to === "rejected" || e.to === "void"
          ? "danger"
          : "product",
  }));

  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("breadcrumb"), href: "/rewards" }, { label: r.referrer_name ?? r.id }]}
        title={t("heading", { name: r.referrer_name ?? "—" })}
        description={r.job_title ?? undefined}
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge kind="reward" value={r.status} />
            <FlagBadges flags={r.flags} />
          </div>
        }
        actions={
          <>
            {hr && due ? (
              <FormDialog
                trigger={t("confirmEmployment")}
                triggerVariant="primary"
                title={t("confirmEmployment")}
                description={t("confirmHint")}
                action={confirmEmployment}
                fields={fields}
                submitLabel={common("confirm")}
              >
                <CheckField
                  name="both_employed"
                  label={t("bothEmployed")}
                  description={t("bothEmployedHint")}
                  defaultChecked
                />
                <TextareaField name="note" label={common("note")} optional rows={2} />
              </FormDialog>
            ) : null}
            {approver && r.status === "eligible" ? (
              <>
                <FormDialog
                  trigger={t("reject")}
                  triggerVariant="danger-ghost"
                  title={t("reject")}
                  description={t("rejectHint")}
                  action={rejectReward}
                  fields={fields}
                  submitLabel={t("reject")}
                  submitVariant="danger"
                >
                  <TextareaField name="reason" label={common("reason")} required rows={3} />
                </FormDialog>
                <ActionButton
                  action={approveReward}
                  fields={fields}
                  confirm={{
                    title: t("approveTitle"),
                    description: t("approveHint", { amount: f.money(r.amount) }),
                    label: t("approve"),
                  }}
                >
                  <Check /> {t("approve")}
                </ActionButton>
              </>
            ) : null}
          </>
        }
      />

      {r.attention ? (
        <Alert
          tone="warning"
          title={t.has(`attention.${r.attention}`) ? t(`attention.${r.attention}`) : r.attention}
          className="mb-6"
        >
          {t("attentionHint")}
        </Alert>
      ) : null}
      {hold ? (
        <Alert tone="danger" title={t("onHold")} className="mb-6">
          {hold.reason}
        </Alert>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle icon={<HandCoins aria-hidden />}>{t("amount")}</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-3xl font-bold">{f.money(r.amount)}</p>
              <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
                {snapshot.base_irr != null ? (
                  <div>
                    <dt className="text-muted">{t("base")}</dt>
                    <dd>{f.money(snapshot.base_irr)}</dd>
                  </div>
                ) : null}
                {snapshot.campaign_id ? (
                  <div>
                    <dt className="text-muted">{t("campaign")}</dt>
                    <dd>
                      {snapshot.campaign_name ?? snapshot.campaign_id}
                      {snapshot.multiplier ? ` · ×${f.factor(snapshot.multiplier)}` : ""}
                      {snapshot.bonus_irr ? ` · +${f.money(snapshot.bonus_irr)}` : ""}
                    </dd>
                  </div>
                ) : null}
                <div>
                  <dt className="text-muted">{t("hireDate")}</dt>
                  <dd>{f.date(r.hire_date)}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t("eligibleAt")}</dt>
                  <dd>
                    {f.date(r.eligible_at)}{" "}
                    <span className="text-xs text-muted">({t(`source.${r.eligibility_source}`)})</span>
                  </dd>
                </div>
                <div>
                  <dt className="text-muted">{t("employmentConfirmed")}</dt>
                  <dd>{r.employment_confirmed_at ? f.date(r.employment_confirmed_at) : "—"}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t("approvedAt")}</dt>
                  <dd>{r.approved_at ? f.date(r.approved_at) : "—"}</dd>
                </div>
                {r.payroll_batch_id ? (
                  <div>
                    <dt className="text-muted">{t("batch")}</dt>
                    <dd>
                      <AppLink href={`/payroll/${r.payroll_batch_id}`} className="text-accent hover:underline">
                        {t("openBatch")}
                      </AppLink>
                    </dd>
                  </div>
                ) : null}
                {r.reason ? (
                  <div className="sm:col-span-2">
                    <dt className="text-muted">{common("reason")}</dt>
                    <dd>{r.reason}</dd>
                  </div>
                ) : null}
              </dl>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle icon={<Clock aria-hidden />}>{t("history")}</CardTitle>
            </CardHeader>
            <CardContent>
              <Timeline items={timeline} />
            </CardContent>
          </Card>
        </div>
        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle icon={<ListChecks aria-hidden />}>{t("checks")}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-2 text-sm">
              <p>
                {t("panelExclusion")}:{" "}
                <strong>{r.panel_exclusion ? t(`exclusion.${r.panel_exclusion}`) : t("exclusion.none")}</strong>
              </p>
              <AppLink href={`/referrals/${r.referral_id}`} className="text-accent hover:underline">
                {t("openReferral")}
              </AppLink>
            </CardContent>
          </Card>
          {hr && !final ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<Settings2 aria-hidden />}>{t("manage")}</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-2">
                {hold ? (
                  <ActionButton action={releaseReward} fields={fields} variant="outline" size="sm">
                    {t("release")}
                  </ActionButton>
                ) : (
                  <FormDialog
                    trigger={t("hold")}
                    triggerSize="sm"
                    title={t("hold")}
                    description={t("holdHint")}
                    action={holdReward}
                    fields={fields}
                    submitLabel={t("hold")}
                  >
                    <TextareaField name="reason" label={common("reason")} required rows={3} />
                  </FormDialog>
                )}
                <FormDialog
                  trigger={t("edit")}
                  triggerSize="sm"
                  title={t("edit")}
                  description={t("editHint")}
                  action={editReward}
                  fields={fields}
                  submitLabel={common("save")}
                >
                  <TextField name="amount_toman" label={t("amountToman")} inputMode="numeric" optional ltr />
                  <RewardNote name="amount_toman" />
                  <DateField name="eligible_at" label={t("eligibleAt")} optional />
                  <TextareaField name="reason" label={common("reason")} required rows={2} />
                </FormDialog>
                <FormDialog
                  trigger={t("void")}
                  triggerSize="sm"
                  triggerVariant="danger-ghost"
                  title={t("void")}
                  description={t("voidHint")}
                  action={voidReward}
                  fields={fields}
                  submitLabel={t("void")}
                  submitVariant="danger"
                >
                  <TextareaField name="reason" label={common("reason")} required rows={3} />
                </FormDialog>
              </CardContent>
            </Card>
          ) : null}
        </div>
      </div>
    </>
  );
}

export default async function RewardPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Detail id={id} />
    </Suspense>
  );
}
