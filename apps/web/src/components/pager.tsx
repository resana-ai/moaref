import { Button } from "@resana/ui/button";
import { ChevronLeft } from "lucide-react";
import { getTranslations } from "next-intl/server";
import { AppLink } from "./app-link";

/** Cursor pagination as plain links: `?cursor=` is added to the current filters. */
export async function Pager({
  path,
  params,
  next,
}: {
  path: string;
  params: Record<string, string | string[] | undefined>;
  next?: string | null;
}) {
  const t = await getTranslations("common");
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (key === "cursor" || value === undefined) continue;
    for (const v of Array.isArray(value) ? value : [value]) query.append(key, v);
  }
  const first = query.toString();
  const hasCursor = Boolean(param(params, "cursor"));
  if (!next && !hasCursor) return null;
  const withCursor = new URLSearchParams(query);
  if (next) withCursor.set("cursor", next);
  return (
    <nav aria-label={t("nextPage")} className="flex items-center justify-between gap-3 py-4">
      {hasCursor ? (
        <Button asChild variant="ghost" size="sm">
          <AppLink href={`${path}${first ? `?${first}` : ""}`}>{t("firstPage")}</AppLink>
        </Button>
      ) : (
        <span />
      )}
      {next ? (
        <Button asChild variant="outline" size="sm">
          <AppLink href={`${path}?${withCursor.toString()}`}>
            {t("nextPage")}
            <ChevronLeft aria-hidden className="ltr:rotate-180" />
          </AppLink>
        </Button>
      ) : null}
    </nav>
  );
}

/** First value of a search param. */
export function param(params: Record<string, string | string[] | undefined>, key: string): string | undefined {
  const value = params[key];
  const first = Array.isArray(value) ? value[0] : value;
  return first === "" ? undefined : first;
}

/** Recover from a removed page without dropping filters or masking other failures. */
export function DirectoryRecovery({
  path,
  params,
  fa,
  invalidFilters = false,
}: {
  path: string;
  params: Record<string, string | string[] | undefined>;
  fa: boolean;
  invalidFilters?: boolean;
}) {
  return (
    <section className="space-y-3 rounded-xl border border-line p-4">
      <p role="status">
        {invalidFilters
          ? fa
            ? "یکی از فیلترها معتبر نیست. فیلترها را پاک کنید و دوباره جست‌وجو کنید."
            : "One of the filters is invalid. Clear the filters and search again."
          : fa
            ? "این صفحه دیگر در دسترس نیست. فیلترهای شما حفظ شده‌اند."
            : "This page is no longer available. Your filters are still applied."}
      </p>
      {invalidFilters ? (
        <Button asChild variant="outline">
          <AppLink href={path}>{fa ? "پاک کردن همهٔ فیلترها" : "Clear all filters"}</AppLink>
        </Button>
      ) : (
        <Pager path={path} params={params} />
      )}
    </section>
  );
}
