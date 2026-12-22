"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";
import { TextareaField } from "@/components/fields";

/** Import only reviewable plain text. The file, its filename and local path never leave the tab. */
export function AppealFields({ label }: { label: string }) {
  const t = useTranslations("employeeReceipt");
  const [body, setBody] = useState("");
  const [support, setSupport] = useState("");
  const [reading, setReading] = useState(false);
  const [invalid, setInvalid] = useState(false);
  async function attach(input: HTMLInputElement) {
    const file = input.files?.[0];
    if (!file || reading) return;
    setInvalid(false);
    setReading(true);
    input.setCustomValidity(t("loading"));
    try {
      if (!/\.txt$/i.test(file.name) || file.size > 16000) throw new Error();
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()).trim();
      const next = [support.trimEnd(), text].filter(Boolean).join("\n");
      if (!text || next.length > 4000 || text.includes("\u0000")) throw new Error();
      setSupport(next);
    } catch {
      setInvalid(true);
    } finally {
      input.setCustomValidity("");
      input.value = "";
      setReading(false);
    }
  }
  return (
    <>
      <TextareaField
        name="body"
        label={label}
        required
        minLength={10}
        maxLength={2000}
        rows={3}
        value={body}
        onChange={(e) => setBody(e.target.value)}
      />
      <TextareaField
        name="supporting_info"
        label={t("evidence")}
        optional
        readOnly={reading}
        maxLength={4000}
        rows={3}
        hint={t("format")}
        value={support}
        onChange={(e) => setSupport(e.target.value)}
      />
      <div>
        <label className="flex min-h-11 w-fit cursor-pointer items-center gap-2 rounded-control border border-line-strong px-3 text-sm focus-within:ring-2">
          <input
            type="file"
            accept=".txt,text/plain"
            className="sr-only"
            onChange={(e) => void attach(e.currentTarget)}
          />
          {reading ? t("loading") : t("attach")}
        </label>
        {invalid && (
          <p role="alert" className="mt-2 text-sm text-danger-fg">
            {t("invalid")}
          </p>
        )}
      </div>
    </>
  );
}
