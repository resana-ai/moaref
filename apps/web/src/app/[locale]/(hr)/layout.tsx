import { EmptyState } from "@resana/ui/empty-state";
import { LoadingScreen } from "@resana/ui/loading";
import { todayIsoInTehran } from "@resana/ui/jalali";
import { headers } from "next/headers";
import { redirect as toLogin } from "next/navigation";
import { connection } from "next/server";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { type ReactNode, Suspense } from "react";
import { Brand } from "@/components/brand";
import { CompanyTheme } from "@/components/company-theme";
import { type Access, type Counters, Shell } from "@/components/shell";
import { redirect } from "@/i18n/navigation";
import { api } from "@/lib/api/client";
import { BRAND_ID } from "@/lib/constants";
import { copilotDock, copilotUrl, hireCopilotUrl } from "@/lib/copilot";
import { reviewHref } from "@/lib/copilot-link";
import { isAdmin, isApprover, isManager, isMember, isProgramAdmin, isRecruiter, isStaff } from "@/lib/roles";
import { copilotOwner } from "@/lib/copilot-owner";
import { noticesUrl } from "@/lib/notices";
import { getMe, type Me } from "@/lib/session";

function accessOf(me: Me): Access {
  const hr = isProgramAdmin(me);
  return {
    programs: hr,
    referrals: isRecruiter(me) || isManager(me) || isApprover(me),
    review: hr,
    rewards: hr || isRecruiter(me) || isApprover(me),
    payroll: hr || isApprover(me),
    members: hr,
    reports: isStaff(me),
    activity: isAdmin(me),
    settings: hr,
    member: isMember(me),
  };
}

async function counters(access: Access): Promise<Counters> {
  await connection(); // "today" below is per request
  const client = await api();
  const [review, due, appeals] = await Promise.all([
    access.review ? client.GET("/v1/review-queue") : null,
    access.rewards
      ? client.GET("/v1/rewards", {
          params: { query: { status: "pending_probation", due_before: todayIsoInTehran(), limit: 1 } },
        })
      : null,
    access.review ? client.GET("/v1/appeals", { params: { query: { status: "open", limit: 1 } } }) : null,
  ]);
  return {
    review: review?.data?.length ?? 0,
    due: due?.data?.total ?? due?.data?.items.length ?? 0,
    appeals: appeals?.data?.total ?? appeals?.data?.items.length ?? 0,
  };
}

async function SignedIn({ children }: { children: ReactNode }) {
  const locale = await getLocale();
  const me = await getMe();
  if (!me) {
    const from = (await headers()).get("x-resana-return-to");
    const fallback = locale === "en" ? "/en/dashboard" : "/dashboard";
    toLogin("/api/auth/login?returnTo=" + encodeURIComponent(from || fallback));
  }
  if (!isStaff(me)) {
    if (isMember(me)) return redirect({ href: "/me", locale });
    const t = await getTranslations("access");
    return (
      <main id="main" className="mx-auto flex min-h-dvh max-w-xl items-center px-4">
        <EmptyState
          art="inbox"
          product={BRAND_ID}
          locale={locale === "en" ? "en" : "fa"}
          title={t("noRoleTitle")}
          description={t("noRoleBody")}
        />
      </main>
    );
  }
  const access = accessOf(me);
  const org = me.orgs.find((o) => o.id === me.org_id);
  const endpoint = hireCopilotUrl() ?? copilotUrl();
  const review = reviewHref(endpoint, org?.id, locale, "moaref_roles");
  return (
    <>
      <CompanyTheme orgId={me.org_id} />
      <Shell
        conversationKey={copilotOwner(me)}
        brand={<Brand org={org?.name} />}
        userName={me.name}
        orgName={org?.name}
        noticesUrl={noticesUrl()}
        access={access}
        counters={await counters(access)}
        copilotUrl={review ? endpoint : null}
        assistantHref={review ? `${review}&guidance=actions` : null}
        copilotApi={Boolean(review) && copilotDock()}
      >
        {children}
      </Shell>
    </>
  );
}

export default async function HrLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("common");
  return (
    <Suspense
      fallback={
        <div className="access-start">
          <noscript>
            <section data-access-help className="mx-auto grid max-w-lg gap-4 px-5 py-12">
              <h1 className="text-xl font-semibold">{t("scriptsTitle")}</h1>
              <p className="text-sm leading-7">{t("scriptsHelp")}</p>
              <nav className="grid gap-2 sm:grid-cols-2">
                {["fa", "en"].map((lang) => (
                  <a
                    key={lang}
                    className="inline-flex min-h-11 items-center justify-center rounded border border-line px-3"
                    href={lang === "fa" ? "/docs" : "/en/docs"}
                    hrefLang={lang}
                    lang={lang}
                    dir={lang === "fa" ? "rtl" : "ltr"}
                    rel="noreferrer"
                  >
                    {lang === "fa" ? "راهنمای فارسی" : "English guide"}
                  </a>
                ))}
              </nav>
            </section>
          </noscript>
          <LoadingScreen label={t("loading")} />
        </div>
      }
    >
      <SignedIn>{children}</SignedIn>
    </Suspense>
  );
}
