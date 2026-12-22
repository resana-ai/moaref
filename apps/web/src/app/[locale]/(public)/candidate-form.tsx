"use client";

import { Alert } from "@resana/ui/alert";
import { CheckboxField } from "@resana/ui/checkbox";
import { Field } from "@resana/ui/field";
import { FileDrop } from "@resana/ui/file-drop";
import { toast } from "@resana/ui/toast";
import { CheckCircle2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { TextField } from "@/components/fields";
import { apply, confirmInvitation, resumeSlot } from "./actions";

const ACCEPT =
  "application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,image/jpeg,image/png";

/**
 * The two-minute form: name (from the Resana account), optional email and résumé, and explicit
 * consent. Whether the referrer may see progress is the candidate's choice, off by default.
 */
export function CandidateForm({
  via,
  defaultName,
  resumeRequired,
  jobId,
  channel,
  relationship,
}: {
  via: { code: string } | { token: string };
  defaultName?: string;
  resumeRequired: boolean;
  jobId?: string;
  channel?: string;
  /** Invitations: the relationship the referrer declared, so the candidate can say it's wrong. */
  relationship?: string | null;
}) {
  const t = useTranslations("public.form");
  const [file, setFile] = useState<File | null>(null);
  const [fileId, setFileId] = useState<string | null>(null);
  const [progress, setProgress] = useState<number | undefined>();
  const [done, setDone] = useState(false);

  const upload = async (picked: File | null) => {
    setFile(picked);
    setFileId(null);
    setProgress(undefined);
    if (!picked) return;
    setProgress(10);
    const slot = await resumeSlot(via, { name: picked.name, type: picked.type, size: picked.size });
    if (!slot.ok || !slot.data?.upload_url) {
      setProgress(undefined);
      toast({ title: slot.ok ? t("uploadFailed") : slot.error.title, tone: "danger" });
      return;
    }
    // straight to Core's signed link; a network or CORS failure is a failed upload too
    const put = await fetch(slot.data.upload_url, {
      method: "PUT",
      body: picked,
      headers: { "Content-Type": picked.type },
    }).catch(() => null);
    if (!put?.ok) {
      setProgress(undefined);
      toast({ title: t("uploadFailed"), tone: "danger" });
      return;
    }
    setProgress(100);
    setFileId(slot.data.file_id);
  };

  if (done) {
    return (
      <Alert tone="success" title={t("doneTitle")}>
        <p className="flex items-start gap-2">
          <CheckCircle2 aria-hidden className="mt-0.5 size-5 shrink-0" />
          {t("doneBody")}
        </p>
      </Alert>
    );
  }
  return (
    <ActionForm
      action={"code" in via ? apply : confirmInvitation}
      onSuccess={() => setDone(true)}
      className="flex flex-col gap-4"
    >
      {"code" in via ? (
        <input type="hidden" name="code" value={via.code} />
      ) : (
        <input type="hidden" name="token" value={via.token} />
      )}
      {jobId ? <input type="hidden" name="job_id" value={jobId} /> : null}
      {channel ? <input type="hidden" name="channel" value={channel} /> : null}
      {fileId ? <input type="hidden" name="resume_file_id" value={fileId} /> : null}
      <TextField name="name" label={t("name")} defaultValue={defaultName} autoComplete="name" required maxLength={80} />
      <TextField name="email" label={t("email")} type="email" autoComplete="email" optional ltr />
      <Field
        label={t("resume")}
        hint={resumeRequired ? t("resumeRequired") : t("resumeOptional")}
        required={resumeRequired}
        optional={!resumeRequired}
      >
        <FileDrop
          accept={ACCEPT}
          maxBytes={10 * 1024 * 1024}
          value={file}
          progress={progress}
          onChange={(picked) => void upload(picked)}
          onReject={(reason) => toast({ title: t(reason === "size" ? "tooLarge" : "wrongType"), tone: "danger" })}
          label={t("drop")}
          hint={t("dropHint")}
        />
      </Field>
      <CheckboxField name="referrer_can_see_status" label={t("shareStatus")} description={t("shareStatusHint")} />
      {relationship ? (
        <CheckboxField
          name="relationship_incorrect"
          label={t("relationshipWrong", { relationship })}
          description={t("relationshipWrongHint")}
        />
      ) : null}
      <CheckboxField name="consent" required label={t("consent")} description={t("consentHint")} />
      <SubmitButton size="lg" block disabled={resumeRequired && !fileId}>
        {"code" in via ? t("submit") : t("confirm")}
      </SubmitButton>
      <p className="text-center text-xs text-muted">{t("privacy")}</p>
    </ActionForm>
  );
}
