import { Badge, type BadgeTone } from "@resana/ui/badge";
import { useTranslations } from "next-intl";

type Kind =
  | "referral"
  | "coarse"
  | "reward"
  | "program"
  | "job"
  | "campaign"
  | "member"
  | "batch"
  | "appeal"
  | "delivery"
  | "health"
  | "invitation";

const TONES: Record<string, BadgeTone> = {
  // referrals
  pending_candidate: "warning",
  declined: "neutral",
  expired: "neutral",
  submitted: "info",
  received: "info",
  in_review: "info",
  interviewing: "product",
  offer: "product",
  hired: "success",
  not_selected: "neutral",
  closed: "neutral",
  withdrawn: "neutral",
  duplicate: "warning",
  hidden: "neutral",
  // rewards
  pending_probation: "warning",
  eligible: "info",
  approved: "success",
  rejected: "danger",
  exported: "product",
  paid: "success",
  void: "neutral",
  // programs, jobs, campaigns, members, batches
  draft: "neutral",
  active: "success",
  open: "success",
  paused: "warning",
  archived: "neutral",
  suggested: "ai",
  scheduled: "info",
  ended: "neutral",
  cancelled: "neutral",
  invited: "info",
  left: "neutral",
  suspended: "danger",
  reopened: "warning",
  // appeals
  upheld: "success",
  dismissed: "neutral",
  // deliveries and connections
  pending: "warning",
  queued: "warning",
  delivered: "success",
  failed: "danger",
  job_closed: "neutral",
  board: "neutral",
  healthy: "success",
  degraded: "warning",
  failing: "danger",
  unknown: "neutral",
  confirmed: "success",
};

/** A status as a coloured, labelled badge (the colour never carries the meaning alone). */
export function StatusBadge({ kind, value }: { kind: Kind; value: string | null | undefined }) {
  const t = useTranslations(`status.${kind}`);
  if (!value) return null;
  return (
    <Badge tone={TONES[value] ?? "neutral"} dot>
      {t.has(value) ? t(value) : value}
    </Badge>
  );
}

/** Conflict-of-interest and duplicate flags on a referral. */
export function FlagBadges({ flags }: { flags: readonly string[] }) {
  const t = useTranslations("status.flag");
  if (!flags.length) return null;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {flags.map((flag) => (
        <Badge key={flag} tone="danger">
          {t.has(flag) ? t(flag) : flag}
        </Badge>
      ))}
    </span>
  );
}
