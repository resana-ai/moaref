import { PageTitle } from "@resana/ui/page-art";
import { Alert } from "@resana/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { Steps } from "@resana/ui/steps";
import { Share2 } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { StatusBadge } from "@/components/status";
import { type Company, PublicFrame } from "@/components/public-frame";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { StatusActions } from "./status-actions";

type Props = { params: Promise<{ locale: string; token: string }> };
const STEPS = ["submitted", "in_review", "interviewing", "hired"] as const;
const CLOSED = new Set(["not_selected", "withdrawn", "declined", "expired", "duplicate"]);

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "public.status" });
  return { title: t("title"), robots: { index: false } };
}

async function Status({ token }: { token: string }) {
  const t = await getTranslations("public.status");
  const status = await getTranslations("status.referral");
  const f = formatter(await getLocale());
  const result = await (await api()).GET("/v1/public/referrals/{token}", { params: { path: { token } } });
  if (result.response.status === 410 || result.response.status === 404) {
    return (
      <PublicFrame>
        <Alert tone="info" title={t("goneTitle")}>
          {t("goneBody")}
        </Alert>
      </PublicFrame>
    );
  }
  const s = unwrap(result);
  const shared = s.shared as { name?: string | null; mobile?: string | null; email?: string | null; resume?: boolean };
  const step = Math.max(0, STEPS.indexOf((s.status === "offer" ? "interviewing" : s.status) as (typeof STEPS)[number]));
  const closed = CLOSED.has(s.status);
  return (
    <PublicFrame company={s.company as Company}>
      <div className="flex flex-col gap-5">
        <div>
          <p className="text-sm text-muted">{t("forJob")}</p>
          <PageTitle className="text-2xl font-bold" device="path">
            {s.job.title}
          </PageTitle>
          <div className="mt-2">
            <StatusBadge kind="referral" value={s.status === "offer" ? "interviewing" : s.status} />
          </div>
        </div>
        {closed ? (
          <Alert tone="info" title={status(s.status)}>
            {t("closedBody")}
          </Alert>
        ) : (
          <Card>
            <CardContent className="pt-5">
              <Steps locale={f.locale} current={step} steps={STEPS.map((id) => ({ id, label: t(`steps.${id}`) }))} />
            </CardContent>
          </Card>
        )}
        <Card>
          <CardHeader>
            <CardTitle icon={<Share2 aria-hidden />}>{t("sharedTitle")}</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid gap-2 text-sm">
              <div className="flex justify-between gap-3">
                <dt className="text-muted">{t("name")}</dt>
                <dd>{shared.name ?? "—"}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">{t("mobile")}</dt>
                <dd dir="ltr">{shared.mobile ?? "—"}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">{t("email")}</dt>
                <dd dir="ltr">{shared.email ?? "—"}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">{t("resume")}</dt>
                <dd>{shared.resume ? t("yes") : t("no")}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">{t("recipient")}</dt>
                <dd>{t(`destinations.${s.destination}`)}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">{t("referrerSees")}</dt>
                <dd>{s.referrer_can_see_status ? t("referrerSeesYes") : t("referrerSeesNo")}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-muted">{t("since")}</dt>
                <dd>{f.date(s.referred_at)}</dd>
              </div>
            </dl>
          </CardContent>
        </Card>
        <StatusActions token={token} canSee={s.referrer_can_see_status} closed={closed} />
      </div>
    </PublicFrame>
  );
}

export default async function StatusPage({ params }: Props) {
  const { locale, token } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="m-4 h-96" />}>
      <Status token={token} />
    </Suspense>
  );
}
