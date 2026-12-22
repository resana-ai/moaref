"use client";

import { Button } from "@resana/ui/button";
import { toast } from "@resana/ui/toast";
import { useTranslations } from "next-intl";
import { type ReactNode, useTransition } from "react";
import { linkChannel } from "../actions";

/** Opens Bale or Telegram with a one-time /start token that links this account to the bot. */
export function ConnectBot({ channel, logo }: { channel: "bale" | "telegram"; logo: ReactNode }) {
  const t = useTranslations("portal.settings");
  const [pending, start] = useTransition();
  return (
    <Button
      size="sm"
      variant="outline"
      loading={pending}
      onClick={() =>
        start(async () => {
          const result = await linkChannel(channel);
          if (result.ok && result.data) window.location.assign(result.data.deep_link);
          else toast({ title: result.ok ? t("linkFailed") : result.error.title, tone: "danger" });
        })
      }
    >
      {logo}
      {t(`connect.${channel}`)}
    </Button>
  );
}
