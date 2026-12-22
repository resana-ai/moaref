import { PageTitle } from "@resana/ui/page-art";
import { Alert } from "@resana/ui/alert";
import { Card, CardContent } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { formatter } from "@/lib/format";
import { findReferableJobs } from "@/lib/pickers";
import { getMe } from "@/lib/session";
import { ReferForm } from "./refer-form";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.refer" });
  return { title: t("title") };
}

async function Refer() {
  const t = await getTranslations("portal.refer");
  const f = formatter(await getLocale());
  const me = await getMe();
  const jobs = await findReferableJobs("");
  const remaining = me?.daily_direct_remaining ?? 0;
  if (!jobs.items.length) {
    return (
      <Alert tone="info" title={t("unavailableTitle")}>
        {t("unavailableBody")}
      </Alert>
    );
  }
  return (
    <Card>
      <CardContent className="flex flex-col gap-4 pt-5">
        <p className="text-sm text-muted">{t("remaining", { count: f.number(remaining) })}</p>
        <ReferForm remaining={remaining} />
      </CardContent>
    </Card>
  );
}

export default async function ReferPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("portal.refer");
  return (
    <>
      <PageTitle className="mb-1 text-2xl font-bold" device="network">
        {t("title")}
      </PageTitle>
      <p className="mb-4 text-sm text-muted">{t("subtitle")}</p>
      <Suspense fallback={<Skeleton className="h-96" />}>
        <Refer />
      </Suspense>
    </>
  );
}
