import { PlatformIcon } from "@resana/ui/platform-icon";
import { Badge } from "@resana/ui/badge";
import { Card, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Plus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { SelectField, TextField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { connectBot, disconnectBot, pingBotHook } from "../actions";
import { SettingsNav } from "../nav";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "settings" });
  return { title: t("tabs.bots") };
}

async function Bots() {
  const t = await getTranslations("settings.bots");
  const f = formatter(await getLocale());
  const bots = unwrap(await (await api()).GET("/v1/settings/bots"));
  if (!bots.length) {
    return (
      <Card>
        <EmptyState product={BRAND_ID} locale={f.locale} title={t("emptyTitle")} description={t("emptyBody")} />
      </Card>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      {bots.map((b) => (
        <Card key={b.id}>
          <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle icon={false} className="flex items-center gap-2 text-base">
                <PlatformIcon name={b.provider} size={26} />
                {b.title ?? `@${b.bot_username}`}
                <Badge tone="outline">{t(`names.${b.provider === "bale" ? "bale" : "telegram"}`)}</Badge>
              </CardTitle>
              <CardDescription>
                <a href={b.deep_link} target="_blank" rel="noreferrer" dir="ltr" className="underline">
                  @{b.bot_username}
                </a>
              </CardDescription>
            </div>
            <ActionButton
              action={disconnectBot}
              fields={{ connection_id: b.id }}
              variant="danger-ghost"
              size="sm"
              confirm={{
                title: t("disconnectTitle"),
                description: t("disconnectBody"),
                label: t("disconnectTitle"),
                tone: "danger",
              }}
            >
              {t("disconnectTitle")}
            </ActionButton>
          </CardHeader>
        </Card>
      ))}
    </div>
  );
}

export default async function BotsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("bots.description")}
        actions={
          <div className="flex flex-wrap gap-2">
            <ActionButton action={pingBotHook} variant="outline">
              {t("bots.ping")}
            </ActionButton>
            <FormDialog
              trigger={
                <>
                  <Plus /> {t("bots.add")}
                </>
              }
              triggerVariant="primary"
              title={t("bots.add")}
              description={t("bots.addHint")}
              action={connectBot}
              submitLabel={t("bots.add")}
            >
              <SelectField
                name="provider"
                label={t("bots.provider")}
                required
                options={[
                  { value: "telegram", label: t("bots.names.telegram") },
                  { value: "bale", label: t("bots.names.bale") },
                ]}
              />
              <TextField name="bot_token" label={t("bots.token")} type="password" autoComplete="off" required ltr />
            </FormDialog>
          </div>
        }
      />
      <SettingsNav current="bots" />
      <Suspense fallback={<Skeleton className="h-40" />}>
        <Bots />
      </Suspense>
    </>
  );
}
