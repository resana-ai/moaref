"use client";

import { Link2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { useRouter } from "@/i18n/navigation";
import { createShareLink } from "./actions";

/** "Get my link": creates the personal link (once per job) and opens its share page. */
export function GetLinkButton({ jobId, campaignId }: { jobId: string; campaignId?: string | null }) {
  const t = useTranslations("portal.jobs");
  const router = useRouter();
  return (
    <ActionForm action={createShareLink} onSuccess={() => router.push(`/me/jobs/${jobId}` as never)}>
      <input type="hidden" name="job_id" value={jobId} />
      {campaignId ? <input type="hidden" name="campaign_id" value={campaignId} /> : null}
      <SubmitButton size="sm" variant="product">
        <Link2 /> {t("getLink")}
      </SubmitButton>
    </ActionForm>
  );
}
