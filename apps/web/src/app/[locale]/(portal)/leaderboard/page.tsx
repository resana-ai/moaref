import { PageTitle } from "@resana/ui/page-art";
import { Alert } from "@resana/ui/alert";
import { Avatar } from "@resana/ui/avatar";
import { Card, CardContent } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { Skeleton } from "@resana/ui/skeleton";
import { Medal } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };
const PERIODS = ["month", "quarter", "all"] as const;

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.leaderboard" });
  return { title: t("title") };
}

async function Board({ period }: { period: string }) {
  const t = await getTranslations("portal.leaderboard");
  const f = formatter(await getLocale());
  const board = unwrap(await (await api()).GET("/v1/leaderboard", { params: { query: { period } } }));
  return (
    <div className="flex flex-col gap-4">
      {!board.opted_in ? (
        <Alert tone="info" title={t("optInTitle")}>
          {t("optInBody")}{" "}
          <AppLink href="/me/settings" className="font-medium underline">
            {t("optInLink")}
          </AppLink>
        </Alert>
      ) : null}
      {board.my_rank ? (
        <Card>
          <CardContent className="flex items-center justify-between pt-5">
            <span className="text-sm text-muted">{t("myRank")}</span>
            <span className="tabular text-xl font-bold">
              {f.number(board.my_rank)} · {t("points", { points: f.number(board.my_points) })}
            </span>
          </CardContent>
        </Card>
      ) : null}
      {board.rows.length ? (
        <ol className="flex flex-col gap-2">
          {board.rows.map((row) => (
            <li key={row.member_id}>
              <Card className={row.me ? "border-product" : undefined}>
                <CardContent className="flex items-center gap-3 py-3 pt-3">
                  <span className="tabular grid size-8 shrink-0 place-items-center font-bold">
                    {row.rank <= 3 ? (
                      <Medal
                        aria-label={f.number(row.rank)}
                        className={row.rank === 1 ? "text-copper-500" : "text-muted"}
                      />
                    ) : (
                      f.number(row.rank)
                    )}
                  </span>
                  <Avatar name={row.name} size="sm" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{row.name}</span>
                    {row.department ? <span className="block text-xs text-muted">{row.department}</span> : null}
                  </span>
                  <span className="tabular font-bold">{f.number(row.points)}</span>
                </CardContent>
              </Card>
            </li>
          ))}
        </ol>
      ) : (
        <Card>
          <EmptyState
            art="inbox"
            compact
            product={BRAND_ID}
            locale={f.locale}
            title={t("emptyTitle")}
            description={t("emptyBody")}
          />
        </Card>
      )}
      <p className="text-xs text-muted">{t("rules")}</p>
    </div>
  );
}

export default async function LeaderboardPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("portal.leaderboard");
  const search = await searchParams;
  const period = PERIODS.includes(search.period as (typeof PERIODS)[number]) ? (search.period as string) : "month";
  return (
    <>
      <PageTitle className="mb-1 text-2xl font-bold" device="network">
        {t("title")}
      </PageTitle>
      <p className="mb-4 text-sm text-muted">{t("subtitle")}</p>
      <nav aria-label={t("period")} className="mb-4 flex gap-1 rounded-control bg-surface-2 p-1">
        {PERIODS.map((p) => (
          <AppLink
            key={p}
            href={`/leaderboard?period=${p}`}
            aria-current={p === period ? "page" : undefined}
            className="flex-1 rounded-control px-3 py-1.5 text-center text-sm font-medium text-muted aria-[current=page]:bg-surface aria-[current=page]:text-fg aria-[current=page]:shadow-sm"
          >
            {t(`periods.${p}`)}
          </AppLink>
        ))}
      </nav>
      <Suspense key={period} fallback={<Skeleton className="h-96" />}>
        <Board period={period} />
      </Suspense>
    </>
  );
}
