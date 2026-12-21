import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { FilterBar } from "@/components/filter-bar";
import { SelectField, TextareaField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { Pager, param } from "@/components/pager";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { decideAppeal } from "./actions";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "appeals" });
  return { title: t("title") };
}

async function Appeals({ search }: { search: Search }) {
  const t = await getTranslations("appeals");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const receipt = await getTranslations("employeeReceipt");
  const page = unwrap(
    await (
      await api()
    ).GET("/v1/appeals", {
      params: { query: { status: param(search, "status") ?? "open", cursor: param(search, "cursor"), limit: 25 } },
    }),
  );
  if (page.items.length === 0) {
    return (
      <Card>
        <EmptyState
          art="inbox"
          product={BRAND_ID}
          locale={f.locale}
          title={t("emptyTitle")}
          description={t("emptyBody")}
        />
      </Card>
    );
  }
  return (
    <>
      <Card className="overflow-hidden">
        <Table aria-label={t("title")}>
          <THead>
            <TR>
              <TH>{t("subject")}</TH>
              <TH>{t("body")}</TH>
              <TH>{common("status")}</TH>
              <TH>{t("opened")}</TH>
              <TH>
                <span className="sr-only">{common("actions")}</span>
              </TH>
            </TR>
          </THead>
          <TBody>
            {page.items.map((a) => (
              <TR key={a.id}>
                <TD mobileLabel={t("subject")}>
                  <span className="font-medium">{t(`subjects.${a.subject}`)}</span>
                  {a.referral_id ? (
                    <AppLink href={`/referrals/${a.referral_id}`} className="block text-xs text-accent hover:underline">
                      {t("openReferral")}
                    </AppLink>
                  ) : null}
                  {a.reward_id ? (
                    <AppLink href={`/rewards/${a.reward_id}`} className="block text-xs text-accent hover:underline">
                      {t("openReward")}
                    </AppLink>
                  ) : null}
                </TD>
                <TD mobileLabel={t("body")} className="max-w-md">
                  <details>
                    <summary className="min-h-11 cursor-pointer py-3 text-sm font-medium">{receipt("read")}</summary>
                    <p dir="auto" className="whitespace-pre-wrap text-sm [overflow-wrap:anywhere]">
                      {a.body}
                    </p>
                    {a.supporting_info && (
                      <p
                        dir="auto"
                        className="mt-2 whitespace-pre-wrap rounded-control bg-surface-2 p-2 text-sm [overflow-wrap:anywhere]"
                      >
                        {a.supporting_info}
                      </p>
                    )}
                  </details>
                  {a.reason ? <p className="mt-1 text-xs text-muted">{t("decision", { reason: a.reason })}</p> : null}
                </TD>
                <TD mobileLabel={common("status")}>
                  <StatusBadge kind="appeal" value={a.status} />
                </TD>
                <TD mobileLabel={t("opened")} className="text-muted">
                  {f.date(a.created_at)}
                  {a.review_due_on && (
                    <p className="mt-1 text-xs">
                      {receipt("target")} · <time dateTime={a.review_due_on}>{f.date(a.review_due_on)}</time>
                    </p>
                  )}
                </TD>
                <TD mobileLabel={common("actions")}>
                  {a.status === "open" ? (
                    <FormDialog
                      trigger={t("decide")}
                      triggerSize="sm"
                      title={t("decideTitle")}
                      description={t("decideHint")}
                      action={decideAppeal}
                      fields={{ appeal_id: a.id }}
                      submitLabel={common("save")}
                    >
                      <SelectField
                        name="decision"
                        label={t("outcome")}
                        options={[
                          { value: "upheld", label: t("upheld") },
                          { value: "dismissed", label: t("dismissed") },
                        ]}
                      />
                      <TextareaField name="reason" label={common("reason")} hint={t("reasonHint")} required rows={3} />
                    </FormDialog>
                  ) : null}
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </Card>
      <Pager path="/appeals" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function AppealsPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("appeals");
  const s = await getTranslations("status.appeal");
  const search = await searchParams;
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <FilterBar
        selects={[
          {
            name: "status",
            label: s("open"),
            options: [
              { value: "upheld", label: s("upheld") },
              { value: "dismissed", label: s("dismissed") },
            ],
          },
        ]}
      />
      <Suspense key={JSON.stringify(search)} fallback={<SkeletonTable rows={5} columns={5} label={t("loading")} />}>
        <Appeals search={search} />
      </Suspense>
    </>
  );
}
