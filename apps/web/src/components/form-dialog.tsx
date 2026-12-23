"use client";

import { Button, type ButtonProps } from "@resana/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@resana/ui/dialog";
import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";
import type { FormAction } from "@/lib/action-result";
import { ActionForm, type RecoveryCopy, SubmitButton } from "./action-form";

/**
 * A button that opens a dialog with a form (create, reject with a reason, hold…). Hidden `fields`
 * are posted with the form, so one server action can serve many rows.
 */
export function FormDialog<T>({
  trigger,
  triggerVariant = "outline",
  triggerSize = "md",
  title,
  description,
  action,
  fields,
  recovery,
  submitLabel,
  submitVariant = "primary",
  success,
  size = "md",
  children,
}: {
  trigger: ReactNode;
  triggerVariant?: ButtonProps["variant"];
  triggerSize?: ButtonProps["size"];
  title: ReactNode;
  description?: ReactNode;
  action: FormAction<T>;
  recovery?: RecoveryCopy;
  fields?: Record<string, string>;
  submitLabel: ReactNode;
  submitVariant?: ButtonProps["variant"];
  success?: string;
  size?: "sm" | "md" | "lg" | "xl";
  children?: ReactNode;
}) {
  const t = useTranslations("common");
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant={triggerVariant} size={triggerSize}>
          {trigger}
        </Button>
      </DialogTrigger>
      <DialogContent size={size}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description ? <DialogDescription>{description}</DialogDescription> : null}
        </DialogHeader>
        <ActionForm
          action={action}
          recovery={recovery}
          success={success}
          onSuccess={() => setOpen(false)}
          className="mt-4 flex flex-col gap-4"
        >
          {Object.entries(fields ?? {}).map(([name, value]) => (
            <input key={name} type="hidden" name={name} value={value} />
          ))}
          {children}
          <DialogFooter className="mt-2">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              <X aria-hidden />
              {t("cancel")}
            </Button>
            <SubmitButton variant={submitVariant}>{submitLabel}</SubmitButton>
          </DialogFooter>
        </ActionForm>
      </DialogContent>
    </Dialog>
  );
}
