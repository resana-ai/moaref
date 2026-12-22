import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { Markdown } from "@/components/markdown";
import { PublicFrame } from "@/components/public-frame";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";

type Props = { params: Promise<{ locale: string; programId: string; version: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "public.terms" });
  return { title: t("title") };
}

async function Terms({ programId, version }: { programId: string; version: number }) {
  const t = await getTranslations("public.terms");
  const f = formatter(await getLocale());
  const terms = unwrap(
    await (
      await api()
    ).GET("/v1/programs/{program_id}/terms/{version}", { params: { path: { program_id: programId, version } } }),
  );
  return (
    <PublicFrame>
      <Card>
        <CardHeader>
          <CardTitle>{t("heading", { version: f.number(terms.version) })}</CardTitle>
          <p className="text-xs text-muted">{t("published", { date: f.date(terms.published_at) })}</p>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Markdown text={terms.body_md} />
          <AppLink href="/me" className="text-sm text-accent">
            {t("back")}
          </AppLink>
        </CardContent>
      </Card>
    </PublicFrame>
  );
}

export default async function TermsPage({ params }: Props) {
  const { locale, programId, version } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="m-4 h-96" />}>
      <Terms programId={programId} version={Number(version) || 1} />
    </Suspense>
  );
}
