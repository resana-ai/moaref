import { LoadingScreen } from "@resana/ui/loading";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { type ReactNode, Suspense } from "react";

/** Candidate pages read their token from the URL: they render per request, behind one boundary. */
export default async function PublicLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("common");
  return <Suspense fallback={<LoadingScreen label={t("loading")} />}>{children}</Suspense>;
}
