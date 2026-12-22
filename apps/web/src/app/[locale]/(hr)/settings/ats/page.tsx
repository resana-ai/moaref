import { Alert } from "@resana/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { CopyButton } from "@resana/ui/copy-button";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Plus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { FormDialog } from "@/components/form-dialog";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { createConnection, removeConnection, retryDelivery, testConnection } from "../actions";
import { SettingsNav } from "../nav";
import { ConnectionFields } from "./connection-fields";

type Props = { params: Promise<{ locale: string }> };

interface Delivery {
  id: string;
  referral_id: string;
  status: string;
  attempts?: number;
  last_error?: string | null;
  created_at?: string;
}

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "settings" });
  return { title: t("tabs.ats") };
}

async function Failed({ connectionId }: { connectionId: string }) {
  const t = await getTranslations("settings.ats");
  const f = formatter(await getLocale());
  const page = optional(
    await (
      await api()
    ).GET("/v1/ats-connections/{connection_id}/deliveries", {
      params: { path: { connection_id: connectionId }, query: { status: "failed", limit: 10 } },
    }),
  );
  const items = (page?.items ?? []) as unknown as Delivery[];
  if (!items.length) return null;
  return (
    <Table>
      <THead>
        <TR>
          <TH>{t("delivery")}</TH>
          <TH>{t("error")}</TH>
          <TH>
            <span className="sr-only">{t("retry")}</span>
          </TH>
        </TR>
      </THead>
      <TBody>
        {items.map((d) => (
          <TR key={d.id}>
            <TD className="text-xs" dir="ltr">
              {d.referral_id}
              <span className="block text-muted">{f.dateTime(d.created_at)}</span>
            </TD>
            <TD className="max-w-xs truncate text-xs text-danger-fg">{d.last_error ?? "—"}</TD>
            <TD>
              <ActionButton
                action={retryDelivery}
                fields={{ connection_id: connectionId, delivery_id: d.id }}
                size="sm"
                variant="outline"
              >
                {t("retry")}
              </ActionButton>
            </TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

async function Connections() {
  const t = await getTranslations("settings.ats");
  const f = formatter(await getLocale());
  const connections = unwrap(await (await api()).GET("/v1/ats-connections"));
  if (!connections.length) {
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
    <div className="flex flex-col gap-4">
      {connections.map((c) => (
        <Card key={c.id}>
          <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
            <div>
              <CardTitle className="flex items-center gap-2">
                {c.name} <StatusBadge kind="health" value={c.health} />
              </CardTitle>
              <CardDescription>
                {t(`kinds.${c.kind}`)} · {t("pending", { count: f.number(c.pending_deliveries) })}
              </CardDescription>
            </div>
            <div className="flex gap-2">
              <ActionButton action={testConnection} fields={{ connection_id: c.id }} variant="outline" size="sm">
                {t("test")}
              </ActionButton>
              <ActionButton
                action={removeConnection}
                fields={{ connection_id: c.id }}
                variant="danger-ghost"
                size="sm"
                confirm={{ title: t("removeTitle"), description: t("removeHint"), label: t("remove"), tone: "danger" }}
              >
                {t("remove")}
              </ActionButton>
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            {c.last_error ? (
              <Alert tone="danger" title={t("lastError")}>
                {c.last_error}
              </Alert>
            ) : null}
            {c.kind === "webhook" || c.kind === "kadr" ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-muted">{t("inbound")}</span>
                <code dir="ltr" className="rounded bg-surface-2 px-2 py-1 text-xs">
                  {c.inbound_url}
                </code>
                <CopyButton text={c.inbound_url} size="sm" />
              </div>
            ) : null}
            <p className="text-muted">
              {t("lastSuccess", { at: f.dateTime(typeof c.last_success_at === "string" ? c.last_success_at : null) })}
            </p>
            <Suspense fallback={null}>
              <Failed connectionId={c.id} />
            </Suspense>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export default async function AtsSettingsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("ats.description")}
        actions={
          <FormDialog
            trigger={
              <>
                <Plus /> {t("ats.add")}
              </>
            }
            triggerVariant="primary"
            title={t("ats.add")}
            description={t("ats.addHint")}
            action={createConnection}
            submitLabel={t("ats.add")}
          >
            <ConnectionFields />
          </FormDialog>
        }
      />
      <SettingsNav current="ats" />
      <Suspense fallback={<Skeleton className="h-64" />}>
        <Connections />
      </Suspense>
    </>
  );
}
