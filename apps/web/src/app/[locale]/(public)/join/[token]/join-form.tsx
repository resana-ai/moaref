"use client";

import { useTranslations } from "next-intl";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { useRouter } from "@/i18n/navigation";
import { joinProgram } from "../../actions";

export function JoinForm({ token }: { token: string }) {
  const t = useTranslations("public.join");
  const router = useRouter();
  return (
    <ActionForm action={joinProgram} onSuccess={() => router.push("/me")}>
      <input type="hidden" name="token" value={token} />
      <SubmitButton size="lg" block>
        {t("join")}
      </SubmitButton>
    </ActionForm>
  );
}
