import { Alert } from "@resana/ui/alert";
import { getTranslations } from "next-intl/server";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { AppLink } from "@/components/app-link";
import type { Me } from "@/lib/session";
import { acceptTerms } from "./actions";

/** Programs whose current terms the member hasn't accepted yet: nothing else works until they do. */
export async function TermsGate({ me }: { me: Me }) {
  const t = await getTranslations("portal.terms");
  const pending = (me.programs ?? []).filter((p) => !p.accepted);
  if (!pending.length) return null;
  return (
    <div className="mb-5 flex flex-col gap-3">
      {pending.map((p) => (
        <Alert key={p.id} tone="warning" title={t("title", { program: p.name })}>
          <p className="mb-3">{t("body")}</p>
          <div className="flex flex-wrap items-center gap-3">
            <AppLink href={`/terms/${p.id}/${p.terms_version}`} className="text-sm font-medium text-accent underline">
              {t("read")}
            </AppLink>
            <ActionForm action={acceptTerms}>
              <input type="hidden" name="program_id" value={p.id} />
              <input type="hidden" name="version" value={p.terms_version} />
              <SubmitButton size="sm">{t("accept")}</SubmitButton>
            </ActionForm>
          </div>
        </Alert>
      ))}
    </div>
  );
}
