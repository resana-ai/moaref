import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Plus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { SelectField, TextField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { Pager, param } from "@/components/pager";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { isProgramAdmin } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { createBatch } from "./actions";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "payroll" });
  return { title: t("title") };
}

async function CreateBatch() {
  const t = await getTranslations("payroll");
  const me = await getMe();
  if (!me || !isProgramAdmin(me)) return null;
  const mappings = optional(await (await api()).GET("/v1/payroll-mappings")) ?? [];
  return (
    <FormDialog
      trigger={
        <>
          <Plus /> {t("create")}
        </>
      }
      triggerVariant="primary"
      title={t("create")}
      description={t("createHint")}
      action={createBatch}
      submitLabel={t("create")}
    >
      <TextField name="period" label={t("period")} hint={t("periodHint")} placeholder="1405-08" optional ltr />
      <SelectField
        name="mapping_id"
        label={t("mapping")}
        hint={t("mappingHint")}
        placeholder={t("defaultMapping")}
        options={mappings.map((m) => ({ value: m.id, label: m.name }))}
      />
    </FormDialog>
  );
}

async function Batches({ search }: { search: Search }) {
  const t = await getTranslations("payroll");
  const f = formatter(await getLocale());
  const page = unwrap(
    await (
      await api()
    ).GET("/v1/payroll-batches", { params: { query: { cursor: param(search, "cursor"), limit: 24 } } }),
  );
  if (page.items.length === 0) {
    return (
      <Card>
        <EmptyState
          art="document"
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
        <Table>
          <THead>
            <TR>
              <TH>{t("period")}</TH>
              <TH>{t("rewards")}</TH>
              <TH>{t("total")}</TH>
              <TH>{t("status")}</TH>
              <TH>{t("exportedAt")}</TH>
              <TH>{t("paidAt")}</TH>
            </TR>
          </THead>
          <TBody>
            {page.items.map((b) => (
              <TR key={b.id}>
                <TD>
                  <AppLink href={`/payroll/${b.id}`} className="font-medium hover:underline">
                    {b.period_label}
                  </AppLink>
                  {b.batch_version > 1 ? (
                    <span className="ms-2 text-xs text-muted">{t("version", { n: f.number(b.batch_version) })}</span>
                  ) : null}
                </TD>
                <TD className="tabular">{f.number(b.rewards)}</TD>
                <TD className="tabular font-medium">{f.money(b.total)}</TD>
                <TD>
                  <StatusBadge kind="batch" value={b.status} />
                </TD>
                <TD className="text-muted">{f.date(b.exported_at)}</TD>
                <TD className="text-muted">{f.date(b.paid_at)}</TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </Card>
      <Pager path="/payroll" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function PayrollPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("payroll");
  const search = await searchParams;
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Suspense fallback={null}>
            <CreateBatch />
          </Suspense>
        }
      />
      <Suspense fallback={<SkeletonTable rows={6} columns={6} label={t("loading")} />}>
        <Batches search={search} />
      </Suspense>
    </>
  );
}
