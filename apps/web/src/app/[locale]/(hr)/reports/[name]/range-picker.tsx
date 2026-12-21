"use client";

import { Segmented } from "@resana/ui/segmented";
import { useTranslations } from "next-intl";
import { useTransition } from "react";
import { usePathname, useRouter } from "@/i18n/navigation";

/** 30 / 90 / 365 days, kept in the URL (`?days=`). */
export function RangePicker({ days }: { days: number }) {
  const t = useTranslations("reportsPage.range");
  const router = useRouter();
  const pathname = usePathname();
  const [, start] = useTransition();
  return (
    <Segmented
      label={t("label")}
      size="sm"
      value={String(days)}
      onValueChange={(value) => start(() => router.replace(`${pathname}?days=${value}` as never, { scroll: false }))}
      options={[
        { value: "30", label: t("30") },
        { value: "90", label: t("90") },
        { value: "365", label: t("365") },
      ]}
    />
  );
}
