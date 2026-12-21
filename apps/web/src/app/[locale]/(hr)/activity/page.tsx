import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Bot } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { FilterBar } from "@/components/filter-bar";
import { Pager, param } from "@/components/pager";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "activity" });
  return { title: t("title") };
}

async function Activity({ search }: { search: Search }) {
  const t = await getTranslations("activity");
  const f = formatter(await getLocale());
  const page = unwrap(
    await (
      await api()
    ).GET("/v1/activity", {
      params: { query: { action: param(search, "q"), cursor: param(search, "cursor"), limit: 50 } },
    }),
  );
  if (!page.items.length) {
    return (
      <Card>
        <EmptyState art="inbox" product={BRAND_ID} locale={f.locale} title={t("emptyTitle")} />
      </Card>
    );
  }
  return (
    <>
      <Card className="overflow-hidden">
        <Table>
          <THead>
            <TR>
              <TH>{t("when")}</TH>
              <TH>{t("who")}</TH>
              <TH>{t("what")}</TH>
              <TH>{t("target")}</TH>
            </TR>
          </THead>
          <TBody>
            {page.items.map((a) => (
              <TR key={a.id}>
                <TD className="whitespace-nowrap text-muted">{f.dateTime(a.at)}</TD>
                <TD className="text-xs" dir="ltr">
                  {a.actor}
                  {a.agent ? (
                    <span className="ms-1 inline-flex items-center gap-1 text-ai-fg">
                      <Bot className="size-3.5" aria-hidden /> {a.agent}
                    </span>
                  ) : null}
                </TD>
                <TD>
                  {t.has(`actions.${a.action.replaceAll(".", "_")}`)
                    ? t(`actions.${a.action.replaceAll(".", "_")}`)
                    : a.action}
                </TD>
                <TD className="text-xs text-muted" dir="ltr">
                  {a.target}
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </Card>
      <Pager path="/activity" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function ActivityPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("activity");
  const search = await searchParams;
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <FilterBar search={t("searchPlaceholder")} />
      <Suspense key={JSON.stringify(search)} fallback={<SkeletonTable rows={10} columns={4} label={t("loading")} />}>
        <Activity search={search} />
      </Suspense>
    </>
  );
}
