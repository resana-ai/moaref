import { Badge } from "@resana/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Plus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { FormDialog } from "@/components/form-dialog";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { createMapping, deleteMapping } from "../actions";
import { SettingsNav } from "../nav";
import { MappingFields } from "./mapping-fields";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "settings" });
  return { title: t("tabs.payroll") };
}

async function Mappings() {
  const t = await getTranslations("settings.payroll");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const mappings = unwrap(await (await api()).GET("/v1/payroll-mappings"));
  if (!mappings.length) {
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
    <div className="grid gap-4 md:grid-cols-2">
      {mappings.map((m) => {
        const columns = m.columns as { source: string; header: string }[];
        return (
          <Card key={m.id}>
            <CardHeader className="flex-row items-start justify-between gap-3">
              <div>
                <CardTitle>{m.name}</CardTitle>
                <CardDescription>
                  {m.format.toUpperCase()} · {m.encoding === "windows_1256" ? "Windows-1256" : "UTF-8"} ·{" "}
                  {m.amount_unit === "IRT" ? t("toman") : t("rial")} ·{" "}
                  {m.date_format === "jalali" ? t("jalali") : t("gregorian")}
                </CardDescription>
              </div>
              <ActionButton
                action={deleteMapping}
                fields={{ mapping_id: m.id }}
                variant="danger-ghost"
                size="sm"
                confirm={{ title: t("deleteTitle"), label: common("delete"), tone: "danger" }}
              >
                {common("delete")}
              </ActionButton>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-1.5">
              {columns.map((c, i) => (
                <Badge key={`${c.source}-${i}`} tone="outline">
                  {f.digits(i + 1)}. {c.header}
                </Badge>
              ))}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

export default async function PayrollSettingsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("payroll.description")}
        actions={
          <FormDialog
            trigger={
              <>
                <Plus /> {t("payroll.add")}
              </>
            }
            triggerVariant="primary"
            title={t("payroll.add")}
            description={t("payroll.addHint")}
            action={createMapping}
            submitLabel={t("payroll.add")}
            size="lg"
          >
            <MappingFields />
          </FormDialog>
        }
      />
      <SettingsNav current="payroll" />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <Mappings />
      </Suspense>
    </>
  );
}
