"use client";

import { CheckboxField } from "@resana/ui/checkbox";
import { Field } from "@resana/ui/field";
import { Input, type InputProps, Textarea } from "@resana/ui/input";
import { NativeSelect } from "@resana/ui/select";
import { SwitchField } from "@resana/ui/switch";
import type { ComponentProps, ReactNode } from "react";
import { useFieldError } from "./action-form";
import { DateInput } from "./date-input";
import { type Hits, RecordPicker } from "./record-picker";

interface Common {
  name: string;
  label: ReactNode;
  hint?: ReactNode;
  required?: boolean;
  optional?: boolean;
  className?: string;
}

/** Labelled input inside an ActionForm; shows the API's message when it rejected this field. */
export function TextField({
  name,
  label,
  hint,
  required,
  optional,
  className,
  ...props
}: Common & Omit<InputProps, "name">) {
  const error = useFieldError(name);
  return (
    <Field label={label} hint={hint} error={error} required={required} optional={optional} className={className}>
      <Input name={name} required={required} {...props} />
    </Field>
  );
}

/** A date chosen from the reader's own calendar; the form gets the ISO date. */
export function DateField({
  name,
  label,
  hint,
  required,
  optional,
  className,
  ...props
}: Common & Omit<ComponentProps<typeof DateInput>, "name" | "clearable">) {
  const error = useFieldError(name);
  return (
    <Field label={label} hint={hint} error={error} required={required} optional={optional} className={className}>
      <DateInput name={name} clearable={!required} {...props} />
    </Field>
  );
}

export function TextareaField({
  name,
  label,
  hint,
  required,
  optional,
  className,
  ...props
}: Common & Omit<ComponentProps<"textarea">, "name">) {
  const error = useFieldError(name);
  return (
    <Field label={label} hint={hint} error={error} required={required} optional={optional} className={className}>
      <Textarea name={name} required={required} {...props} />
    </Field>
  );
}

export function SelectField({
  name,
  label,
  hint,
  required,
  optional,
  className,
  options,
  placeholder,
  ...props
}: Common &
  Omit<ComponentProps<"select">, "name"> & {
    options: { value: string; label: ReactNode }[];
    placeholder?: string;
  }) {
  const error = useFieldError(name);
  return (
    <Field label={label} hint={hint} error={error} required={required} optional={optional} className={className}>
      <NativeSelect name={name} required={required} {...props}>
        {placeholder !== undefined ? <option value="">{placeholder}</option> : null}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </NativeSelect>
    </Field>
  );
}

/** A choice from a long list, searched while typing; the form gets the id. */
export function PickField({
  name,
  label,
  placeholder,
  hint,
  required,
  optional,
  className,
  search,
}: Omit<Common, "label"> & {
  label: string;
  placeholder: string;
  search: (words: string, cursor?: string) => Promise<Hits>;
}) {
  const error = useFieldError(name);
  return (
    <Field label={label} hint={hint} error={error} required={required} optional={optional} className={className}>
      <RecordPicker name={name} label={label} placeholder={placeholder} search={search} required={required} />
    </Field>
  );
}

export function Toggle({
  name,
  label,
  description,
  defaultChecked,
}: {
  name: string;
  label: ReactNode;
  description?: ReactNode;
  defaultChecked?: boolean;
}) {
  return <SwitchField name={name} label={label} description={description} defaultChecked={defaultChecked} />;
}

export function Check({
  name,
  label,
  description,
  defaultChecked,
  required,
  value,
  className,
}: {
  name: string;
  label: ReactNode;
  description?: ReactNode;
  defaultChecked?: boolean;
  required?: boolean;
  value?: string;
  className?: string;
}) {
  return (
    <CheckboxField
      name={name}
      label={label}
      description={description}
      defaultChecked={defaultChecked}
      required={required}
      value={value}
      className={className}
    />
  );
}
