"use client";

import { Alert } from "@resana/ui/alert";
import { Button, type ButtonProps } from "@resana/ui/button";
import { ConfirmDialog } from "@resana/ui/dialog";
import { toast } from "@resana/ui/toast";
import { useTranslations } from "next-intl";
import {
  createContext,
  type ReactNode,
  type RefObject,
  useActionState,
  useContext,
  useEffect,
  useRef,
  useState,
  useTransition,
} from "react";
import { useFormStatus } from "react-dom";
import type { ActionResult, FormAction } from "@/lib/action-result";

const FieldErrors = createContext<Record<string, string> | undefined>(undefined);

/** The API's message for one field of the surrounding {@link ActionForm}, if it rejected it. */
export function useFieldError(name: string): string | undefined {
  return useContext(FieldErrors)?.[name];
}

function report(result: ActionResult, fallback: string | undefined, source: "form" | "button") {
  if (result.ok) {
    const title = result.message ?? fallback;
    if (title) toast({ title, tone: "success" });
  } else if (source === "button" || !result.error.fields) {
    toast({ title: result.error.title, description: result.error.detail ?? undefined, tone: "danger" });
  }
}

/**
 * A form posting to a server action: pending state for its {@link SubmitButton}, a toast for the
 * outcome, per-field API errors, and an Idempotency-Key that stays the same until it succeeds.
 */
export interface RecoveryCopy {
  unconfirmed: string;
  changed: string;
  href: string;
  review: string;
  separate: string;
}

function attemptDetails(form: FormData) {
  return JSON.stringify(
    Array.from(form.entries()).filter(([name]) => name !== "_idem" && !name.startsWith("$ACTION_")),
  );
}

function RetryInstructions({
  copy,
  changed,
  submittedFocus,
  onNew,
}: {
  copy: RecoveryCopy;
  changed: boolean;
  submittedFocus: RefObject<Element | null>;
  onNew: () => void;
}) {
  const { pending } = useFormStatus();
  const notice = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (
      !pending &&
      submittedFocus.current &&
      (document.activeElement === submittedFocus.current || document.activeElement === document.body)
    ) {
      notice.current?.focus();
    }
  }, [pending, changed, submittedFocus]);
  return (
    <div
      ref={notice}
      tabIndex={-1}
      className="space-y-3 rounded-xl border border-line bg-surface p-4 text-sm"
      role="alert"
    >
      <p>{changed ? copy.changed : copy.unconfirmed}</p>
      <div className="flex flex-wrap items-center gap-3">
        <a
          href={copy.href}
          target="_blank"
          rel="noreferrer"
          className="inline-flex min-h-11 items-center underline underline-offset-4"
        >
          {copy.review}
        </a>
        {changed ? (
          <Button type="button" variant="outline" disabled={pending} onClick={onNew}>
            {copy.separate}
          </Button>
        ) : null}
      </div>
    </div>
  );
}

export function ActionForm<T>({
  action,
  success,
  onSuccess,
  className,
  children,
  id,
  "aria-label": ariaLabel,
  recovery,
}: {
  recovery?: RecoveryCopy;
  action: FormAction<T>;
  /** Lets inputs elsewhere on the page join this form with `form={id}` (row checkboxes). */
  id?: string;
  /** Toast after success when the action itself returns no message. */
  success?: string;
  onSuccess?: (result: Extract<ActionResult<T>, { ok: true }>) => void;
  /** React already clears submitted inputs on success, including explicit reset forms. */
  reset?: boolean;
  className?: string;
  children: ReactNode;
  "aria-label"?: string;
}) {
  const [key, setKey] = useState(() => crypto.randomUUID());
  const submittedFocus = useRef<Element | null>(null);
  const unresolved = useRef<string | null>(null);
  // null when idle, false while waiting, true for a refusal or an edit made since submission.
  const preserve = useRef<boolean | null>(null);
  const [warning, setWarning] = useState<"changed" | "unconfirmed" | null>(null);
  const [state, dispatch] = useActionState(async (_: ActionResult<T> | null, form: FormData) => {
    preserve.current = false;
    submittedFocus.current = document.activeElement;
    const details = recovery ? attemptDetails(form) : "";
    if (recovery && unresolved.current !== null && unresolved.current !== details) {
      preserve.current = true;
      setWarning("changed");
      return null;
    }
    let result: ActionResult<T>;
    try {
      result = await action(form);
    } catch (cause) {
      if (!recovery || !(cause instanceof TypeError)) throw cause;
      result = { ok: false, error: { status: 0, title: recovery.unconfirmed } };
    }
    if (!result.ok) preserve.current = true;
    if (
      recovery &&
      !result.ok &&
      (result.error.status === 0 ||
        result.error.status >= 500 ||
        result.error.code === "idempotency_in_progress" ||
        result.error.code === "idempotency_key_reused" ||
        result.error.code?.startsWith("job_receipt_"))
    ) {
      unresolved.current ??= details;
      setWarning("unconfirmed");
    } else {
      report(result, success, "form");
    }
    if (result.ok) {
      unresolved.current = null;
      setWarning(null);
      setKey(crypto.randomUUID());
      onSuccess?.(result);
    }
    return result;
  }, null);
  const fields = state && !state.ok ? state.error.fields : undefined;
  return (
    <form
      id={id}
      action={dispatch}
      className={className}
      aria-label={ariaLabel}
      onChangeCapture={() => {
        if (preserve.current !== null) preserve.current = true;
        submittedFocus.current = null;
      }}
      onResetCapture={(event) => {
        if (preserve.current) {
          // Radix switches listen on the form and reset even if the default reset is cancelled.
          event.preventDefault();
          event.stopPropagation();
        }
        preserve.current = null;
      }}
    >
      <input type="hidden" name="_idem" value={key} />
      <FieldErrors.Provider value={fields}>
        {recovery && warning ? (
          <RetryInstructions
            copy={recovery}
            changed={warning === "changed"}
            submittedFocus={submittedFocus}
            onNew={() => {
              unresolved.current = null;
              setWarning(null);
              setKey(crypto.randomUUID());
            }}
          />
        ) : null}
        {fields ? (
          <Alert tone="danger" title={state && !state.ok ? state.error.title : undefined} className="mb-4">
            {state && !state.ok ? state.error.detail : null}
          </Alert>
        ) : null}
        {children}
      </FieldErrors.Provider>
    </form>
  );
}

/** Submit button of an {@link ActionForm}: spinner and no double submit while the action runs. */
export function SubmitButton({ children, ...props }: Omit<ButtonProps, "type" | "loading">) {
  const { pending } = useFormStatus();
  return (
    <Button type="submit" loading={pending} {...props}>
      {children}
    </Button>
  );
}

/**
 * One-click action (approve, resend, revoke…) with an optional confirmation dialog. The action
 * receives a FormData so the same server action can back both buttons and forms.
 */
export function ActionButton<T>({
  action,
  fields,
  success,
  confirm,
  children,
  ...props
}: Omit<ButtonProps, "onClick" | "loading"> & {
  action: FormAction<T>;
  fields?: Record<string, string>;
  success?: string;
  confirm?: { title: ReactNode; description?: ReactNode; label: ReactNode; tone?: "primary" | "danger" };
}) {
  const t = useTranslations("common");
  const [pending, start] = useTransition();
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID());
  const run = () =>
    new Promise<void>((resolve) => {
      start(async () => {
        const form = new FormData();
        form.set("_idem", key);
        for (const [name, value] of Object.entries(fields ?? {})) form.set(name, value);
        const result = await action(form);
        report(result, success, "button");
        if (result.ok) {
          setKey(crypto.randomUUID());
          setOpen(false);
        }
        resolve();
      });
    });
  if (!confirm) {
    return (
      <Button {...props} loading={pending} onClick={() => void run()}>
        {children}
      </Button>
    );
  }
  return (
    <ConfirmDialog
      open={open}
      onOpenChange={setOpen}
      trigger={<Button {...props}>{children}</Button>}
      title={confirm.title}
      description={confirm.description}
      confirmLabel={confirm.label}
      cancelLabel={t("cancel")}
      tone={confirm.tone ?? "primary"}
      loading={pending}
      onConfirm={run}
    />
  );
}

/** Calls `onChange` with the latest value after the person stops typing. */
export function useDebounced<T>(value: T, ms = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}
