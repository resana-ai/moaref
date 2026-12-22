import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { ChartColumn } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { SelectField, TextField } from "@/components/fields";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { saveHiringStat, saveSettings } from "./actions";
import { SettingsNav } from "./nav";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "settings" });
  return { title: t("title") };
}

async function General() {
  const t = await getTranslations("settings.general");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const client = await api();
  const [s, connections, mappings, stats] = await Promise.all([
    client.GET("/v1/settings").then(unwrap),
    client.GET("/v1/ats-connections").then(optional),
    client.GET("/v1/payroll-mappings").then(optional),
    client.GET("/v1/hiring-stats").then(optional),
  ]);
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <Card>
        <CardHeader>
          <CardTitle>{t("title")}</CardTitle>
          <CardDescription>{t("hint")}</CardDescription>
        </CardHeader>
        <CardContent>
          <ActionForm action={saveSettings} className="flex flex-col gap-4">
            <input type="hidden" name="version" value={s.version} />
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField
                name="daily_direct_limit"
                label={t("dailyDirect")}
                hint={t("dailyDirectHint")}
                defaultValue={String(s.daily_direct_limit)}
                inputMode="numeric"
                ltr
              />
              <TextField
                name="stale_referral_days"
                label={t("stale")}
                hint={t("staleHint")}
                defaultValue={String(s.stale_referral_days)}
                inputMode="numeric"
                ltr
              />
              <TextField
                name="payroll_cutoff_day"
                label={t("cutoff")}
                hint={t("cutoffHint")}
                defaultValue={String(s.payroll_cutoff_day)}
                inputMode="numeric"
                ltr
              />
              <SelectField
                name="hr_digest"
                label={t("digest")}
                defaultValue={s.hr_digest}
                options={[
                  { value: "instant", label: t("digestInstant") },
                  { value: "daily", label: t("digestDaily") },
                  { value: "off", label: t("digestOff") },
                ]}
              />
              <SelectField
                name="default_ats_connection_id"
                label={t("defaultDestination")}
                defaultValue={s.default_ats_connection_id ?? ""}
                placeholder={t("internalBoard")}
                options={(connections ?? []).map((c) => ({ value: c.id, label: c.name }))}
              />
              <SelectField
                name="payroll_mapping_id"
                label={t("payrollMapping")}
                defaultValue={s.payroll_mapping_id ?? ""}
                placeholder={t("defaultMapping")}
                options={(mappings ?? []).map((m) => ({ value: m.id, label: m.name }))}
              />
            </div>
            <SubmitButton className="self-end">{common("save")}</SubmitButton>
          </ActionForm>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle icon={<ChartColumn aria-hidden />}>{t("hiringStats")}</CardTitle>
          <CardDescription>{t("hiringStatsHint")}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <ActionForm action={saveHiringStat} reset className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
            <TextField name="period" label={t("period")} placeholder="1405-07" required ltr />
            <TextField name="total_hires" label={t("totalHires")} inputMode="numeric" required ltr />
            <SubmitButton variant="outline">{common("save")}</SubmitButton>
          </ActionForm>
          {stats?.length ? (
            <Table>
              <THead>
                <TR>
                  <TH>{t("period")}</TH>
                  <TH>{t("totalHires")}</TH>
                </TR>
              </THead>
              <TBody>
                {stats.slice(0, 12).map((row) => (
                  <TR key={row.period}>
                    <TD className="tabular">{f.digits(row.period)}</TD>
                    <TD className="tabular">{f.number(row.total_hires)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}

export default async function SettingsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <SettingsNav current="" />
      <Suspense fallback={<Skeleton className="h-80" />}>
        <General />
      </Suspense>
    </>
  );
}
