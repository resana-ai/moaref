import { Badge } from "@resana/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Plus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { Check, TextField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { createWebhook, deleteWebhook, testWebhook, toggleWebhook } from "../actions";
import { SettingsNav } from "../nav";

type Props = { params: Promise<{ locale: string }> };
const EVENTS = [
  "moaref.referral.submitted",
  "moaref.referral.status_changed",
  "moaref.reward.approved",
  "moaref.reward.paid",
  "moaref.payroll_batch.exported",
] as const;

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "settings" });
  return { title: t("tabs.webhooks") };
}

async function Webhooks() {
  const t = await getTranslations("settings.webhooks");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const hooks = unwrap(await (await api()).GET("/v1/webhooks"));
  if (!hooks.length) {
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
    <div className="flex flex-col gap-4">
      {hooks.map((h) => (
        <Card key={h.id}>
          <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle className="flex items-center gap-2 break-all text-base" dir="ltr">
                {h.url}
              </CardTitle>
              <CardDescription>{h.description ?? t("noDescription")}</CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={h.active === false ? "neutral" : "success"} dot>
                {h.active === false ? t("inactive") : t("active")}
              </Badge>
              <ActionButton action={testWebhook} fields={{ webhook_id: h.id }} variant="outline" size="sm">
                {t("test")}
              </ActionButton>
              <ActionButton
                action={toggleWebhook}
                fields={{ webhook_id: h.id, active: String(h.active === false) }}
                variant="ghost"
                size="sm"
              >
                {h.active === false ? t("enable") : t("disable")}
              </ActionButton>
              <ActionButton
                action={deleteWebhook}
                fields={{ webhook_id: h.id }}
                variant="danger-ghost"
                size="sm"
                confirm={{ title: t("deleteTitle"), label: common("delete"), tone: "danger" }}
              >
                {common("delete")}
              </ActionButton>
            </div>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-1.5">
            {h.events.map((e) => (
              <Badge key={e} tone="outline">
                <span dir="ltr">{e}</span>
              </Badge>
            ))}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export default async function WebhooksPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("webhooks.description")}
        actions={
          <FormDialog
            trigger={
              <>
                <Plus /> {t("webhooks.add")}
              </>
            }
            triggerVariant="primary"
            title={t("webhooks.add")}
            description={t("webhooks.addHint")}
            action={createWebhook}
            submitLabel={t("webhooks.add")}
            success={t("webhooks.secretHint")}
          >
            <TextField name="url" label={t("webhooks.url")} type="url" placeholder="https://" required ltr />
            <TextField name="description" label={t("webhooks.describe")} optional />
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium">{t("webhooks.events")}</legend>
              {EVENTS.map((e) => (
                <Check
                  key={e}
                  name="events"
                  value={e}
                  label={t(`webhooks.eventNames.${e.replaceAll(".", "_")}`)}
                  defaultChecked
                />
              ))}
            </fieldset>
          </FormDialog>
        }
      />
      <SettingsNav current="webhooks" />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <Webhooks />
      </Suspense>
    </>
  );
}
