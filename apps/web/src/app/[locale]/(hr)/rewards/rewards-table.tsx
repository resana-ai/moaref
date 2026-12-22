import { Badge } from "@resana/ui/badge";
import { Card } from "@resana/ui/card";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { getLocale, getTranslations } from "next-intl/server";
import { AppLink } from "@/components/app-link";
import { StatusBadge } from "@/components/status";
import type { components } from "@/lib/api/schema";
import { formatter } from "@/lib/format";

type Reward = components["schemas"]["RewardOut"];

/** Rewards with amount, due date and attention flags; `selectForm` adds row checkboxes for bulk actions. */
export async function RewardsTable({ rewards, selectForm }: { rewards: Reward[]; selectForm?: string }) {
  const t = await getTranslations("rewards");
  const f = formatter(await getLocale());
  return (
    <Card className="overflow-hidden">
      <Table>
        <THead>
          <TR>
            {selectForm ? (
              <TH className="w-10">
                <span className="sr-only">{t("select")}</span>
              </TH>
            ) : null}
            <TH>{t("referrer")}</TH>
            <TH>{t("job")}</TH>
            <TH>{t("amount")}</TH>
            <TH>{t("status")}</TH>
            <TH>{t("eligibleAt")}</TH>
          </TR>
        </THead>
        <TBody>
          {rewards.map((r) => (
            <TR key={r.id}>
              {selectForm ? (
                <TD>
                  <input
                    type="checkbox"
                    name="reward_ids"
                    value={r.id}
                    form={selectForm}
                    aria-label={t("selectRow", { name: r.referrer_name ?? r.id })}
                    className="size-4 accent-[var(--product)]"
                  />
                </TD>
              ) : null}
              <TD>
                <AppLink href={`/rewards/${r.id}`} className="font-medium hover:underline">
                  {r.referrer_name ?? t("unknown")}
                </AppLink>
              </TD>
              <TD>
                <AppLink href={`/referrals/${r.referral_id}`} className="hover:underline">
                  {r.job_title ?? "—"}
                </AppLink>
              </TD>
              <TD className="tabular font-medium">{f.money(r.amount)}</TD>
              <TD>
                <span className="flex flex-wrap items-center gap-1">
                  <StatusBadge kind="reward" value={r.status} />
                  {r.hold ? <Badge tone="danger">{t("onHold")}</Badge> : null}
                  {r.attention ? (
                    <Badge tone="warning">
                      {t.has(`attention.${r.attention}`) ? t(`attention.${r.attention}`) : r.attention}
                    </Badge>
                  ) : null}
                </span>
              </TD>
              <TD className="text-muted">{f.date(r.eligible_at)}</TD>
            </TR>
          ))}
        </TBody>
      </Table>
    </Card>
  );
}
