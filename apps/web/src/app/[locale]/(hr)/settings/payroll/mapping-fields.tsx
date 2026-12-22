"use client";

import { useTranslations } from "next-intl";
import { Check, SelectField, TextField } from "@/components/fields";

const SOURCES = [
  "employee_code",
  "referrer_name",
  "amount",
  "payroll_item_code",
  "description",
  "period",
  "reward_id",
  "hire_date",
] as const;
const DEFAULT_ON = new Set(["employee_code", "referrer_name", "amount", "payroll_item_code", "period"]);

/** Your payroll system's import format: file type, encoding, unit and the columns in order. */
export function MappingFields() {
  const t = useTranslations("settings.payroll");
  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField name="name" label={t("name")} required placeholder={t("namePlaceholder")} />
        <TextField name="payroll_item_code" label={t("itemCode")} hint={t("itemCodeHint")} ltr />
      </div>
      <div className="grid gap-4 sm:grid-cols-4">
        <SelectField
          name="format"
          label={t("format")}
          options={[
            { value: "xlsx", label: "Excel" },
            { value: "csv", label: "CSV" },
          ]}
        />
        <SelectField
          name="encoding"
          label={t("encoding")}
          options={[
            { value: "utf8_bom", label: "UTF-8" },
            { value: "windows_1256", label: "Windows-1256" },
          ]}
        />
        <SelectField
          name="amount_unit"
          label={t("unit")}
          options={[
            { value: "IRR", label: t("rial") },
            { value: "IRT", label: t("toman") },
          ]}
        />
        <SelectField
          name="date_format"
          label={t("dates")}
          options={[
            { value: "jalali", label: t("jalali") },
            { value: "gregorian", label: t("gregorian") },
          ]}
        />
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t("columns")}</legend>
        {SOURCES.map((source) => (
          <div key={source} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center gap-3">
            <Check
              name="source"
              value={source}
              label={t(`sources.${source}`)}
              defaultChecked={DEFAULT_ON.has(source)}
            />
            <TextField name={`header_${source}`} label={t("header")} defaultValue={t(`headers.${source}`)} />
          </div>
        ))}
      </fieldset>
    </div>
  );
}
