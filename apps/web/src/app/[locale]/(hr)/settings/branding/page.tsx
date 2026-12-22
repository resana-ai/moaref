import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { TextareaField, TextField } from "@/components/fields";
import { Refine } from "@/components/refine";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { saveBranding } from "../actions";
import { SettingsNav } from "../nav";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "settings" });
  return { title: t("tabs.branding") };
}

async function Branding() {
  const t = await getTranslations("settings.branding");
  const common = await getTranslations("common");
  const s = unwrap(await (await api()).GET("/v1/settings"));
  const b = s.branding as {
    name?: string | null;
    logo_url?: string | null;
    accent?: string | null;
    welcome?: string | null;
  };
  return (
    <Card className="max-w-2xl">
      <CardHeader>
        <CardTitle>{t("title")}</CardTitle>
        <CardDescription>{t("hint")}</CardDescription>
      </CardHeader>
      <CardContent>
        <ActionForm action={saveBranding} className="flex flex-col gap-4">
          <input type="hidden" name="version" value={s.version} />
          <TextField
            name="name"
            label={t("name")}
            hint={t("nameHint")}
            defaultValue={b.name ?? ""}
            optional
            maxLength={80}
          />
          <TextField
            name="logo_url"
            label={t("logo")}
            hint={t("logoHint")}
            defaultValue={b.logo_url ?? ""}
            type="url"
            optional
            ltr
          />
          <TextField
            name="accent"
            label={t("accent")}
            hint={t("accentHint")}
            defaultValue={b.accent ?? "#8B5CF6"}
            pattern="^#[0-9A-Fa-f]{6}$"
            optional
            ltr
          />
          <TextareaField
            name="welcome"
            label={t("welcome")}
            hint={t("welcomeHint")}
            defaultValue={b.welcome ?? ""}
            rows={3}
            optional
            maxLength={280}
          />
          <Refine
            surface="referral_welcome"
            field="Welcome line on the referral page, at most 280 characters"
            actions={["clearer", "shorten", "friendly", "fix"]}
            target="welcome"
          />
          <SubmitButton className="self-end">{common("save")}</SubmitButton>
        </ActionForm>
      </CardContent>
    </Card>
  );
}

export default async function BrandingPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader title={t("title")} description={t("branding.description")} />
      <SettingsNav current="branding" />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <Branding />
      </Suspense>
    </>
  );
}
