import { Button } from "@resana/ui/button";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonCards } from "@resana/ui/skeleton";
import { List } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { loadBoard } from "./load";
import { Board } from "./board";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "referrals" });
  return { title: t("boardTitle") };
}

async function Columns() {
  const initial = await loadBoard();
  return <Board key={initial.scope} initial={initial} />;
}

export default async function BoardPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("referrals");
  return (
    <>
      <PageHeader
        title={t("boardTitle")}
        description={t("boardDescription")}
        actions={
          <Button asChild variant="outline" className="min-h-11">
            <AppLink href="/referrals">
              <List /> {t("list")}
            </AppLink>
          </Button>
        }
      />
      <Suspense fallback={<SkeletonCards count={4} label={t("loading")} />}>
        <Columns />
      </Suspense>
    </>
  );
}
