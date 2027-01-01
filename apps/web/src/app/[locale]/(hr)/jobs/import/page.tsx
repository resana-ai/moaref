import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { crumbLink } from "@/components/app-link";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Sparkles } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { SuggestionChoice } from "@/components/suggestion-choice";
import { ResultBar } from "@/components/result-bar";
import { DirectoryWait } from "@/components/directory-wait";
import { checkDirectory, DirectoryLimit, onlyDirectoryLimit } from "@/lib/directory-limit";
import { DirectoryFilters } from "@/components/directory-filters";
import { DirectoryRecovery, Pager, param } from "@/components/pager";
import { CsvImport } from "@/components/csv-import";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { invalidPageToken } from "@/lib/directory-errors";
import { everyPage } from "@/lib/pages";
import { importSuggestions } from "../actions";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

const TEMPLATE =
  "عنوان شغل,واحد,شهر,نوع همکاری,خلاصه,لینک,رزومه لازم\nبرنامه‌نویس اندروید,فنی,تهران,full_time,کاتلین و Jetpack Compose,,no\n";

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "jobs" });
  return { title: t("importTitle") };
}

async function Import({ search, fa }: { search: Search; fa: boolean }) {
  const t = await getTranslations("jobs");
  const client = await api();
  const filters = {
    q: param(search, "q"),
    source: param(search, "source"),
    cursor: param(search, "cursor"),
  };
  const lists = await Promise.all([
    everyPage((cursor) =>
      client
        .GET("/v1/programs", { params: { query: { limit: 100, cursor } } })
        .then(checkDirectory)
        .then(unwrap),
    ),
    client.GET("/v1/jobs/suggestions", { params: { query: { ...filters, limit: 25 } } }).then(checkDirectory),
  ]).catch(onlyDirectoryLimit);
  if (lists instanceof DirectoryLimit) {
    return <DirectoryWait key={lists.request} seconds={lists.seconds} />;
  }
  const [programs, result] = lists;
  const invalid = [400, 422].includes(result.response.status);
  const invalidPage = Boolean(filters.cursor && invalidPageToken(result.error));
  const suggestions = invalid ? [] : optional(result);
  const total = result.response.headers.get("x-total-count");
  const active = programs.filter((p) => p.status !== "archived").map((p) => ({ id: p.id, name: p.name }));
  return (
    <div className="flex flex-col gap-6">
      <CsvImport
        kind="jobs"
        programs={active}
        template={TEMPLATE}
        columns={
          <ul className="ms-5 list-disc space-y-1">
            <li>{t("columns.title")}</li>
            <li>{t("columns.optional")}</li>
            <li>{t("columns.limit")}</li>
          </ul>
        }
      />
      {suggestions ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2" icon={<Sparkles aria-hidden />}>
              {t("suggestions")}
            </CardTitle>
            <CardDescription>{t("suggestionsHint")}</CardDescription>
          </CardHeader>
          <CardContent>
            <DirectoryFilters
              search={t("suggestionSearch")}
              fields={[
                {
                  name: "source",
                  label: t("suggestionSource"),
                  options: (["kadr", "core", "fori"] as const).map((value) => ({
                    value,
                    label: t(`sources.${value}`),
                  })),
                },
              ]}
            />
            {invalid || (filters.cursor && !suggestions.length) ? (
              <DirectoryRecovery
                path="/jobs/import"
                params={filters}
                fa={fa}
                invalidFilters={invalid && !invalidPage}
              />
            ) : (
              <>
                <ResultBar params={filters} total={total !== null ? Number(total) : suggestions.length} fa={fa} />
                {suggestions.length ? (
                  <SuggestionChoice
                    key={JSON.stringify([filters, active.map((p) => p.id), suggestions.map((s) => [s.id, s.version])])}
                    suggestions={suggestions}
                    programs={active}
                    action={importSuggestions}
                  />
                ) : (
                  <p className="text-sm text-muted">{t("suggestionEmpty")}</p>
                )}
                <Pager path="/jobs/import" params={filters} next={result.response.headers.get("x-next-cursor")} />
              </>
            )}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

export default async function JobsImportPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("jobs");
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/jobs" }, { label: t("importTitle") }]}
        title={t("importTitle")}
        description={t("importDescription")}
      />
      <Suspense fallback={<Skeleton className="h-80" />}>
        <Import search={await searchParams} fa={locale === "fa"} />
      </Suspense>
    </>
  );
}
