"use client";

import { Alert } from "@resana/ui/alert";
import { Button } from "@resana/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { FileDrop } from "@resana/ui/file-drop";
import { formatNumber } from "@resana/ui/format";
import { NativeSelect } from "@resana/ui/select";
import { SwitchField } from "@resana/ui/switch";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { toast } from "@resana/ui/toast";
import { Columns3, Upload } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";
import { type ImportState, importStatus, prepareUpload, startImport } from "@/lib/server-actions/uploads";

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * CSV import in two passes: a dry run that reports every bad row (with its line number), then the
 * real import. Files go straight from the browser to Resana Core's file storage.
 */
export function CsvImport({
  kind,
  programs,
  template,
  columns,
}: {
  kind: "jobs" | "members";
  programs?: { id: string; name: string }[];
  /** CSV text offered as a downloadable example. */
  template: string;
  columns: ReactNode;
}) {
  const t = useTranslations("import");
  const locale = useLocale() === "en" ? "en" : "fa";
  const [file, setFile] = useState<File | null>(null);
  const [program, setProgram] = useState(programs?.[0]?.id ?? "");
  const [invite, setInvite] = useState(true);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<number | undefined>();
  const [state, setState] = useState<ImportState | null>(null);
  const [fileId, setFileId] = useState<string | null>(null);

  const upload = async (picked: File): Promise<string | null> => {
    const slot = await prepareUpload(picked.name, picked.type || "text/csv", picked.size);
    if (!slot.ok || !slot.data) {
      toast({ title: slot.ok ? t("failed") : slot.error.title, tone: "danger" });
      return null;
    }
    setProgress(30);
    // straight to Core's signed link; a network or CORS failure is a failed upload too
    const put = await fetch(slot.data.upload_url, {
      method: "PUT",
      body: picked,
      headers: { "Content-Type": picked.type || "text/csv" },
    }).catch(() => null);
    setProgress(100);
    if (!put?.ok) {
      toast({ title: t("uploadFailed"), tone: "danger" });
      return null;
    }
    return slot.data.file_id;
  };

  const run = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    try {
      const id = fileId ?? (await upload(file));
      if (!id) return;
      setFileId(id);
      const started = await startImport(kind, id, { dryRun, programId: program, sendInvites: invite });
      if (!started.ok || !started.data) {
        toast({
          title: started.ok ? t("failed") : started.error.title,
          description: started.ok ? undefined : (started.error.detail ?? undefined),
          tone: "danger",
        });
        return;
      }
      let current = started.data;
      for (let i = 0; i < 60 && ["queued", "running"].includes(current.status); i++) {
        await sleep(1000);
        current = (await importStatus(kind, current.id)) ?? current;
      }
      setState(current);
      if (!dryRun && current.status === "completed")
        toast({ title: t("done", { rows: current.rows_ok }), tone: "success" });
    } finally {
      setBusy(false);
    }
  };

  const href = `data:text/csv;charset=utf-8,${encodeURIComponent(`﻿${template}`)}`;
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <Card>
        <CardHeader>
          <CardTitle as="h2" icon={<Upload aria-hidden />}>
            {t("upload")}
          </CardTitle>
          <CardDescription>{t("uploadHint")}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {programs ? (
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              {t("program")}
              <NativeSelect value={program} onChange={(e) => setProgram(e.target.value)}>
                {programs.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </NativeSelect>
            </label>
          ) : null}
          <FileDrop
            accept=".csv,text/csv"
            maxBytes={5 * 1024 * 1024}
            value={file}
            progress={progress}
            onChange={(picked) => {
              setFile(picked);
              setFileId(null);
              setState(null);
              setProgress(undefined);
            }}
            onReject={(reason) => toast({ title: t(reason === "size" ? "tooLarge" : "wrongType"), tone: "danger" })}
            hint={t("dropHint")}
          />
          {kind === "members" ? (
            <SwitchField
              label={t("sendInvites")}
              description={t("sendInvitesHint")}
              checked={invite}
              onCheckedChange={setInvite}
            />
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" disabled={!file || busy} loading={busy && !state} onClick={() => void run(true)}>
              {t("check")}
            </Button>
            <Button
              disabled={!file || busy || !state || !state.dry_run || state.rows_ok === 0}
              onClick={() => void run(false)}
            >
              <Upload aria-hidden />
              {t("import", { rows: formatNumber(state?.rows_ok ?? 0, locale) })}
            </Button>
          </div>
          {state ? (
            <Alert
              tone={state.rows_failed ? "warning" : "success"}
              title={t(state.dry_run ? "dryRunResult" : "result", {
                ok: formatNumber(state.rows_ok, locale),
                failed: formatNumber(state.rows_failed, locale),
              })}
            />
          ) : null}
          {state?.errors.length ? (
            <Table>
              <THead>
                <TR>
                  <TH>{t("row")}</TH>
                  <TH>{t("problem")}</TH>
                </TR>
              </THead>
              <TBody>
                {state.errors.slice(0, 50).map((e, i) => (
                  <TR key={i}>
                    <TD className="tabular">{formatNumber(Number(e.row ?? e.line ?? i + 1), locale)}</TD>
                    <TD>{String(e.message ?? e.error ?? e.code ?? "")}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          ) : null}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle as="h2" icon={<Columns3 aria-hidden />}>
            {t("format")}
          </CardTitle>
          <CardDescription>{t("formatHint")}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 text-sm">
          {columns}
          <Button asChild variant="outline" size="sm" className="self-start">
            <a href={href} download={`moaref-${kind}-template.csv`}>
              {t("template")}
            </a>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
