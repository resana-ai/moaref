import { Alert } from "@resana/ui/alert";
import { Button } from "@resana/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Download, FileSpreadsheet, FolderOpen } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { AppLink, crumbLink } from "@/components/app-link";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { isProgramAdmin } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { exportBatch, reopenBatch } from "../actions";
import { MarkPaid } from "./mark-paid";

type Props = { params: Promise<{ locale: string; batchId: string }> };

interface Line {
  reward_id: string;
  member_id: string;
  referrer_name: string;
  employee_code: string | null;
  amount: { amount: number };
  status: string;
  hire_date: string;
}

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "payroll" });
  return { title: t("batchTitle") };
}

async function Batch({ id }: { id: string }) {
  const t = await getTranslations("payroll");
  const f = formatter(await getLocale());
  const me = await getMe();
  const b = unwrap(await (await api()).GET("/v1/payroll-batches/{batch_id}", { params: { path: { batch_id: id } } }));
  const admin = me ? isProgramAdmin(me) : false;
  const lines = (b.lines ?? []) as unknown as Line[];
  const fields = { batch_id: b.id };
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/payroll" }, { label: b.period_label }]}
        title={t("batchHeading", { period: b.period_label })}
        meta={<StatusBadge kind="batch" value={b.status} />}
        actions={
          <>
            {b.file_name ? (
              <Button asChild variant="outline">
                <a href={`/api/payroll/${b.id}/file`}>
                  <Download /> {t("download")}
                </a>
              </Button>
            ) : null}
            {admin && (b.status === "draft" || b.status === "reopened") ? (
              <ActionButton
                action={exportBatch}
                fields={fields}
                confirm={{ title: t("exportTitle"), description: t("exportHint"), label: t("export") }}
              >
                <FileSpreadsheet /> {t("export")}
              </ActionButton>
            ) : null}
            {admin && b.status === "exported" ? (
              <ActionButton
                action={reopenBatch}
                fields={fields}
                variant="ghost"
                confirm={{ title: t("reopenTitle"), description: t("reopenHint"), label: t("reopen"), tone: "danger" }}
              >
                {t("reopen")}
              </ActionButton>
            ) : null}
          </>
        }
      />
      <section aria-label={t("summary")} className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label={t("rewards")} value={f.number(b.rewards)} />
        <Stat label={t("total")} {...f.moneyStat(b.total)} />
        <Stat label={t("exportedAt")} value={f.date(b.exported_at)} />
        <Stat label={t("paidAt")} value={f.date(b.paid_at)} />
      </section>
      {b.checksum ? (
        <Alert tone="info" title={t("fileReady", { name: b.file_name ?? "" })} className="mb-6">
          {t("checksum")}:{" "}
          <code dir="ltr" className="text-xs">
            {b.checksum.slice(0, 16)}…
          </code>
        </Alert>
      ) : null}
      <Card className="overflow-hidden">
        <CardHeader>
          <CardTitle icon={<FolderOpen aria-hidden />}>{t("lines")}</CardTitle>
        </CardHeader>
        <CardContent className="px-0 sm:px-0">
          <Table>
            <THead>
              <TR>
                {admin && b.status === "exported" ? (
                  <TH>
                    <span className="sr-only">{t("except")}</span>
                  </TH>
                ) : null}
                <TH>{t("referrer")}</TH>
                <TH>{t("employeeCode")}</TH>
                <TH>{t("amount")}</TH>
                <TH>{t("hireDate")}</TH>
                <TH>{t("status")}</TH>
              </TR>
            </THead>
            <TBody>
              {lines.map((line) => (
                <TR key={line.reward_id}>
                  {admin && b.status === "exported" ? (
                    <TD>
                      <input
                        type="checkbox"
                        name="except"
                        value={line.reward_id}
                        form="mark-paid"
                        aria-label={t("exceptRow", { name: line.referrer_name })}
                        className="size-4 accent-[var(--product)]"
                      />
                    </TD>
                  ) : null}
                  <TD>
                    <AppLink href={`/rewards/${line.reward_id}`} className="font-medium hover:underline">
                      {line.referrer_name}
                    </AppLink>
                  </TD>
                  <TD className="tabular" dir="ltr">
                    {line.employee_code ?? "—"}
                  </TD>
                  <TD className="tabular">{f.money(line.amount)}</TD>
                  <TD>{f.date(line.hire_date)}</TD>
                  <TD>
                    <StatusBadge kind="reward" value={line.status} />
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </CardContent>
      </Card>
      {admin && b.status === "exported" ? <MarkPaid batchId={b.id} /> : null}
    </>
  );
}

export default async function BatchPage({ params }: Props) {
  const { locale, batchId } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Batch id={batchId} />
    </Suspense>
  );
}
