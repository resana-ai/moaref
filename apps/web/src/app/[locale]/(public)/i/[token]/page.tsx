import { PageTitle } from "@resana/ui/page-art";
import { Alert } from "@resana/ui/alert";
import { Button } from "@resana/ui/button";
import { Card, CardContent } from "@resana/ui/card";
import { Skeleton } from "@resana/ui/skeleton";
import { FileText } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { type Company, PublicFrame } from "@/components/public-frame";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { getMe, hasSession } from "@/lib/session";
import { declineInvitation, reportInvitation } from "../../actions";
import { CandidateForm } from "../../candidate-form";

type Props = { params: Promise<{ locale: string; token: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "public.invite" });
  return { title: t("title"), robots: { index: false } };
}

async function Invitation({ token }: { token: string }) {
  const t = await getTranslations("public.invite");
  const relation = await getTranslations("status.relationship");
  const locale = await getLocale();
  const f = formatter(locale);
  const returnTo = `${locale === "en" ? "/en" : ""}/i/${encodeURIComponent(token)}`;
  const result = await (await api()).GET("/v1/public/invitations/{token}", { params: { path: { token } } });
  if (result.response.status === 410) {
    return (
      <PublicFrame>
        <Alert tone="info" title={t("expiredTitle")}>
          {t("expiredBody")}
        </Alert>
      </PublicFrame>
    );
  }
  const invite = unwrap(result);
  const company = invite.company as Company;
  const job = invite.job as { title: string; city?: string | null; summary?: string | null } | null;
  const signedIn = await hasSession();
  const me = signedIn ? await getMe() : null;
  return (
    <PublicFrame company={company}>
      <div className="flex flex-col gap-5">
        {invite.state !== "pending" ? (
          <Alert tone="info" title={t(`states.${invite.state}`)}>
            {t("closedBody")}
          </Alert>
        ) : (
          <>
            <Card>
              <CardContent className="flex flex-col gap-2 pt-5">
                <p className="text-sm text-muted">
                  {t("intro", { referrer: invite.referrer_name ?? t("someone"), company: company.name ?? "" })}
                </p>
                <PageTitle className="text-2xl font-bold" device="board">
                  {job?.title}
                </PageTitle>
                {job?.city ? <p className="text-sm text-muted">{job.city}</p> : null}
                {job?.summary ? <p className="text-sm leading-7">{job.summary}</p> : null}
                {invite.expires_at ? (
                  <p className="text-xs text-muted">{t("expires", { date: f.dateTime(invite.expires_at) })}</p>
                ) : null}
              </CardContent>
            </Card>
            {me ? (
              <Card>
                <CardContent className="pt-5">
                  <h2 className="mb-1 text-lg font-bold">
                    <FileText aria-hidden className="me-2 inline-block size-4 shrink-0 align-[-0.15em] text-muted" />
                    {t("formTitle")}
                  </h2>
                  <p className="mb-4 text-sm text-muted">{t("formHint")}</p>
                  <CandidateForm
                    via={{ token }}
                    defaultName={invite.candidate_name ?? me.name}
                    resumeRequired={invite.resume_required}
                    relationship={invite.relationship ? relation(invite.relationship) : null}
                  />
                </CardContent>
              </Card>
            ) : (
              <Card>
                <CardContent className="flex flex-col gap-3 pt-5">
                  <p className="text-sm text-muted">{t("signInBody")}</p>
                  <Button asChild size="lg">
                    <a href={`/api/auth/login?returnTo=${encodeURIComponent(returnTo)}`}>{t("signIn")}</a>
                  </Button>
                </CardContent>
              </Card>
            )}
            <div className="flex flex-col items-center gap-2 text-sm">
              <ActionButton
                action={declineInvitation}
                fields={{ token }}
                variant="ghost"
                confirm={{ title: t("declineTitle"), description: t("declineHint"), label: t("decline") }}
              >
                {t("decline")}
              </ActionButton>
              <ActionButton
                action={reportInvitation}
                fields={{ token }}
                variant="link"
                confirm={{ title: t("reportTitle"), description: t("reportHint"), label: t("report"), tone: "danger" }}
              >
                {t("report")}
              </ActionButton>
            </div>
          </>
        )}
      </div>
    </PublicFrame>
  );
}

export default async function InvitationPage({ params }: Props) {
  const { locale, token } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="m-4 h-96" />}>
      <Invitation token={token} />
    </Suspense>
  );
}
