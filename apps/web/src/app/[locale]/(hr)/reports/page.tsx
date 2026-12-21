import { Card, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { BarChart3, Filter, Gift, Megaphone, Scale, Share2, Users } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { AppLink } from "@/components/app-link";

type Props = { params: Promise<{ locale: string }> };

const REPORTS = [
  { name: "overview", icon: <BarChart3 /> },
  { name: "funnel", icon: <Filter /> },
  { name: "channels", icon: <Share2 /> },
  { name: "members", icon: <Users /> },
  { name: "rewards", icon: <Gift /> },
  { name: "campaigns", icon: <Megaphone /> },
  { name: "fairness", icon: <Scale /> },
] as const;

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "reportsPage" });
  return { title: t("title") };
}

export default async function ReportsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("reportsPage");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {REPORTS.map((r) => (
          <AppLink key={r.name} href={`/reports/${r.name}`}>
            <Card interactive className="h-full">
              <CardHeader className="pb-5 sm:pb-6">
                <span className="mb-2 grid size-10 place-items-center rounded-control bg-product-soft text-product-fg [&_svg]:size-5">
                  {r.icon}
                </span>
                <CardTitle>{t(`names.${r.name}`)}</CardTitle>
                <CardDescription>{t(`hints.${r.name}`)}</CardDescription>
              </CardHeader>
            </Card>
          </AppLink>
        ))}
      </div>
    </>
  );
}
