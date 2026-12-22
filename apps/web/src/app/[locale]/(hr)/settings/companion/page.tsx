import { PageHeader } from "@resana/ui/page-header";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { CompanionSettings } from "@/components/companion-settings";
import { companionEnabled } from "@/lib/features";
import { isAdmin } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { SettingsNav } from "../nav";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "companion" });
  return { title: t("title") };
}

/** Pair this browser with the company so the Resana companion can refer people found on profile pages. */
export default async function CompanionSettingsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  if (!companionEnabled()) notFound(); // needs the old Core's companion service (ADR 0020)
  const t = await getTranslations("settings");
  const me = await getMe();
  const coreUrl = (process.env.RESANA_CORE_PUBLIC_URL || process.env.OIDC_ISSUER || "").replace(/\/+$/, "");
  return (
    <>
      <PageHeader title={t("title")} />
      <SettingsNav current="companion" />
      <CompanionSettings coreUrl={coreUrl} manager={me ? isAdmin(me) : false} />
    </>
  );
}
