"use client";

import { Button } from "@resana/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { OtpInput } from "@resana/ui/otp-input";
import { toast } from "@resana/ui/toast";
import { Download, Settings2, Trash2, Undo2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { requestCode, statusAction } from "../../actions";

type Kind = "show" | "hide" | "withdraw" | "export" | "erase";

/** Every change on the status page needs a fresh SMS code to the candidate's own mobile. */
export function StatusActions({ token, canSee, closed }: { token: string; canSee: boolean; closed: boolean }) {
  const t = useTranslations("public.status");
  const [pending, start] = useTransition();
  const [kind, setKind] = useState<Kind | null>(null);
  const [otp, setOtp] = useState<{ otp_id: string; destination_masked: string } | null>(null);
  const [code, setCode] = useState("");

  const begin = (next: Kind) =>
    start(async () => {
      const sent = await requestCode(token);
      if (!sent.ok || !sent.data) {
        toast({ title: sent.ok ? t("codeFailed") : sent.error.title, tone: "danger" });
        return;
      }
      setKind(next);
      setOtp(sent.data);
      setCode("");
    });

  const finish = () =>
    start(async () => {
      if (!kind || !otp) return;
      const result = await statusAction(token, kind, { otp_id: otp.otp_id, code });
      if (!result.ok) {
        toast({ title: result.error.title, description: result.error.detail ?? undefined, tone: "danger" });
        return;
      }
      toast({ title: result.message ?? t("done"), tone: "success" });
      const url = (result.data as { download_url?: string | null } | undefined)?.download_url;
      if (url) window.location.assign(url);
      setKind(null);
      setOtp(null);
    });

  return (
    <Card>
      <CardHeader>
        <CardTitle icon={<Settings2 aria-hidden />}>{t("yourChoices")}</CardTitle>
        <CardDescription>{t("choicesHint")}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {otp && kind ? (
          <div className="flex flex-col gap-3 rounded-control border border-line p-4">
            <p className="text-sm">{t("codeSent", { to: otp.destination_masked })}</p>
            <OtpInput length={6} value={code} onChange={setCode} label={t("code")} />
            <div className="flex gap-2">
              <Button
                onClick={finish}
                loading={pending}
                disabled={code.length < 6}
                variant={kind === "withdraw" || kind === "erase" ? "danger" : "primary"}
              >
                {t(`confirm.${kind}`)}
              </Button>
              <Button variant="ghost" onClick={() => setOtp(null)}>
                <X aria-hidden />
                {t("cancel")}
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {!closed ? (
              <Button
                variant="outline"
                loading={pending && kind === null}
                onClick={() => begin(canSee ? "hide" : "show")}
              >
                {canSee ? t("hide") : t("show")}
              </Button>
            ) : null}
            <Button variant="outline" onClick={() => begin("export")}>
              <Download aria-hidden />
              {t("export")}
            </Button>
            {!closed ? (
              <Button variant="danger-ghost" onClick={() => begin("withdraw")}>
                <Undo2 aria-hidden />
                {t("withdraw")}
              </Button>
            ) : null}
            <Button variant="danger-ghost" onClick={() => begin("erase")}>
              <Trash2 aria-hidden />
              {t("erase")}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
