import { PlatformIcon } from "@resana/ui/platform-icon";
import { PageTitle } from "@resana/ui/page-art";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { Bell, Mail, MessageCircle, Settings2 } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton, ActionForm, SubmitButton } from "@/components/action-form";
import { Check, SelectField, Toggle } from "@/components/fields";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { getMe } from "@/lib/session";
import { savePreferences, unlinkChannel } from "../actions";
import { ConnectBot } from "./connect-bot";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "portal.settings" });
  return { title: t("title") };
}

async function Preferences() {
  const t = await getTranslations("portal.settings");
  const common = await getTranslations("common");
  const me = await getMe();
  const p = unwrap(await (await api()).GET("/v1/me/preferences"));
  const channels = (me?.channels ?? {}) as Record<string, boolean>;
  const shown = (["bale", "telegram"] as const).filter((c) => channels[c] || me?.bots?.includes(c));
  return (
    <div className="flex flex-col gap-5">
      <Card>
        <CardHeader>
          <CardTitle icon={<MessageCircle aria-hidden />}>{t("bots")}</CardTitle>
          <CardDescription>{t("botsHint")}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {shown.length ? null : <p className="text-sm text-muted">{t("noBots")}</p>}
          {shown.map((c) => (
            <div key={c} className="flex items-center justify-between gap-3">
              <span className="font-medium">{t(`names.${c}`)}</span>
              {channels[c] ? (
                <ActionButton action={unlinkChannel} fields={{ channel: c }} variant="ghost" size="sm">
                  {t("disconnect")}
                </ActionButton>
              ) : (
                <ConnectBot channel={c} logo={<PlatformIcon name={c} size={22} />} />
              )}
            </div>
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle icon={<Settings2 aria-hidden />}>{t("preferences")}</CardTitle>
        </CardHeader>
        <CardContent>
          <ActionForm action={savePreferences} className="flex flex-col gap-4">
            <Toggle
              name="show_name_on_links"
              label={t("showName")}
              description={t("showNameHint")}
              defaultChecked={p.show_name_on_links ?? false}
            />
            <Toggle
              name="leaderboard_opt_in"
              label={t("leaderboard")}
              description={t("leaderboardHint")}
              defaultChecked={p.leaderboard_opt_in ?? false}
            />
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium">{t("notify")}</legend>
              {(["in_app", "bale", "telegram", "email"] as const).map((c) => (
                <Check
                  key={c}
                  name="channels"
                  value={c}
                  label={
                    <span className="inline-flex items-center gap-2">
                      {CHANNEL_SIGNS[c]}
                      {t(`channels.${c}`)}
                    </span>
                  }
                  defaultChecked={(p.channels ?? ["in_app"]).includes(c)}
                />
              ))}
            </fieldset>
            <SelectField
              name="language"
              label={t("language")}
              defaultValue={p.language ?? "fa"}
              options={[
                { value: "fa", label: "فارسی" },
                { value: "en", label: "English" },
              ]}
            />
            <SubmitButton>{common("save")}</SubmitButton>
          </ActionForm>
        </CardContent>
      </Card>
    </div>
  );
}

const CHANNEL_SIGNS = {
  in_app: <Bell aria-hidden className="size-5 text-muted" />,
  bale: <PlatformIcon name="bale" size={22} />,
  telegram: <PlatformIcon name="telegram" size={22} />,
  email: <Mail aria-hidden className="size-5 text-muted" />,
};

export default async function MySettingsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("portal.settings");
  return (
    <>
      <PageTitle className="mb-4 text-2xl font-bold" device="tools">
        {t("title")}
      </PageTitle>
      <Suspense fallback={<Skeleton className="h-96" />}>
        <Preferences />
      </Suspense>
    </>
  );
}
