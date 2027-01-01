import { Alert } from "@resana/ui/alert";
import { Badge } from "@resana/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { Pencil, UserRound } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton, ActionForm, SubmitButton } from "@/components/action-form";
import { AppLink, crumbLink } from "@/components/app-link";
import { TextareaField, TextField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { adjustPoints, markLeft, reinstateMember, resendMemberInvite, suspendMember, updateMember } from "../actions";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "members" });
  return { title: t("detailTitle") };
}

async function Detail({ id }: { id: string }) {
  const t = await getTranslations("members");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const m = unwrap(await (await api()).GET("/v1/members/{member_id}", { params: { path: { member_id: id } } }));
  const fields = { member_id: m.id, version: String(m.version) };
  const suspension = m.suspension as { reason?: string; at?: string } | null;
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/members" }, { label: m.name }]}
        title={m.name}
        description={[m.department, m.employee_code].filter(Boolean).join(" · ") || undefined}
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge kind="member" value={m.status} />
            {m.bots.map((b) => (
              <Badge key={b} tone="info">
                {t(`bots.${b}`)}
              </Badge>
            ))}
          </div>
        }
        actions={
          <>
            {m.status === "invited" ? (
              <ActionButton action={resendMemberInvite} fields={fields} variant="outline">
                {t("resend")}
              </ActionButton>
            ) : null}
            {m.status === "suspended" ? (
              <ActionButton action={reinstateMember} fields={fields}>
                {t("reinstate")}
              </ActionButton>
            ) : null}
            {m.status === "active" ? (
              <FormDialog
                trigger={t("suspend")}
                title={t("suspend")}
                description={t("suspendHint")}
                action={suspendMember}
                fields={fields}
                submitLabel={t("suspend")}
                submitVariant="danger"
              >
                <TextareaField name="reason" label={common("reason")} required rows={3} />
              </FormDialog>
            ) : null}
            {m.status !== "left" ? (
              <ActionButton
                action={markLeft}
                fields={fields}
                variant="danger-ghost"
                confirm={{ title: t("leftTitle"), description: t("leftHint"), label: t("markLeft"), tone: "danger" }}
              >
                {t("markLeft")}
              </ActionButton>
            ) : null}
          </>
        }
      />
      {suspension ? (
        <Alert tone="danger" title={t("suspendedTitle")} className="mb-6">
          {suspension.reason}
        </Alert>
      ) : null}
      <section aria-label={t("stats")} className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label={t("referralLinks")} value={f.number(m.links)} />
        <Stat label={t("referrals")} value={f.number(m.referrals)} />
        <Stat label={t("hires")} value={f.number(m.hires)} />
        <Stat label={t("points")} value={f.number(m.points)} />
      </section>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle icon={<UserRound aria-hidden />}>{t("profile")}</CardTitle>
          </CardHeader>
          <CardContent>
            <ActionForm action={updateMember} className="flex flex-col gap-4">
              <input type="hidden" name="member_id" value={m.id} />
              <input type="hidden" name="version" value={m.version} />
              <TextField name="department" label={t("department")} defaultValue={m.department ?? ""} optional />
              <TextField
                name="employee_code"
                label={t("employeeCode")}
                hint={t("employeeCodeHint")}
                defaultValue={m.employee_code ?? ""}
                optional
                ltr
              />
              <p className="text-sm text-muted">
                {t("joined", { date: f.date(m.joined_at) })} · {m.terms_current ? t("termsOk") : t("termsPending")}
              </p>
              <SubmitButton className="self-end">{common("save")}</SubmitButton>
            </ActionForm>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle icon={<Pencil aria-hidden />}>{t("adjustPoints")}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <p className="text-sm text-muted">{t("adjustHint")}</p>
            <ActionForm action={adjustPoints} reset className="flex flex-col gap-4">
              <input type="hidden" name="member_id" value={m.id} />
              <TextField
                name="points"
                label={t("pointsDelta")}
                hint={t("pointsDeltaHint")}
                inputMode="numeric"
                required
                ltr
              />
              <TextareaField name="note" label={common("note")} required rows={2} />
              <SubmitButton variant="outline" className="self-end">
                {common("save")}
              </SubmitButton>
            </ActionForm>
            <AppLink href={`/referrals?member_id=${m.id}`} className="text-sm text-accent hover:underline">
              {t("seeReferrals")}
            </AppLink>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export default async function MemberPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Detail id={id} />
    </Suspense>
  );
}
