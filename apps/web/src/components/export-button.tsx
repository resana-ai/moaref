"use client";

import { Button } from "@resana/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@resana/ui/dropdown-menu";
import { toast } from "@resana/ui/toast";
import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { exportStatus, startExport } from "@/lib/server-actions/exports";

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * CSV / Excel export of a list or report. Exports run in the background on the API; this waits for
 * the file (a 24-hour link that needs sign-in) and starts the download.
 */
export function ExportButton({
  kind,
  report,
  filters,
}: {
  kind: "referrals" | "rewards" | "members" | "report";
  report?: "overview" | "funnel" | "members" | "rewards" | "channels";
  filters?: Record<string, string>;
}) {
  const t = useTranslations("export");
  const [busy, setBusy] = useState(false);
  const run = async (format: "csv" | "xlsx") => {
    setBusy(true);
    try {
      const started = await startExport(kind, format, report, filters);
      if (!started.ok || !started.data) {
        toast({ title: started.ok ? t("failed") : started.error.title, tone: "danger" });
        return;
      }
      let state = started.data;
      for (let attempt = 0; attempt < 40 && (state.status === "queued" || state.status === "running"); attempt++) {
        await sleep(1500);
        state = (await exportStatus(state.id)) ?? state;
      }
      if (state.status === "completed" && state.download_url) {
        window.location.assign(state.download_url);
        toast({ title: t("ready", { rows: state.rows }), tone: "success" });
      } else {
        toast({ title: t("failed"), tone: "danger" });
      }
    } finally {
      setBusy(false);
    }
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" loading={busy}>
          <Download /> {t("label")}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuItem onSelect={() => void run("xlsx")}>{t("xlsx")}</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => void run("csv")}>{t("csv")}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
