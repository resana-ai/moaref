import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { CircleHelp, ShieldCheck } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { TextField } from "@/components/fields";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { saveSettings } from "../actions";
import { SettingsNav } from "../nav";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "settings" });
  return { title: t("tabs.privacy") };
}

async function Privacy() {
  const t = await getTranslations("settings.privacy");
  const common = await getTranslations("common");
  const s = unwrap(await (await api()).GET("/v1/settings"));
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle icon={<ShieldCheck aria-hidden />}>{t("retention")}</CardTitle>
          <CardDescription>{t("retentionHint")}</CardDescription>
        </CardHeader>
        <CardContent>
          <ActionForm action={saveSettings} className="flex flex-col gap-4">
            <input type="hidden" name="version" value={s.version} />
            <TextField
              name="retention_months"
              label={t("months")}
              hint={t("monthsHint")}
              defaultValue={String(s.retention_months)}
              inputMode="numeric"
              ltr
            />
            <SubmitButton className="self-end">{common("save")}</SubmitButton>
          </ActionForm>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle icon={<CircleHelp aria-hidden />}>{t("practices")}</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="ms-5 list-disc space-y-2 text-sm">
            {(["consent", "minimal", "contacts", "ip", "resume", "dsr", "ai"] as const).map((k) => (
              <li key={k}>{t(`items.${k}`)}</li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}

export default async function PrivacyPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader title={t("title")} description={t("privacy.description")} />
      <SettingsNav current="privacy" />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <Privacy />
      </Suspense>
    </>
  );
}
