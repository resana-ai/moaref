import { EmptyState } from "@resana/ui/empty-state";
import { LoadingScreen } from "@resana/ui/loading";
import { headers } from "next/headers";
import { redirect as toLogin } from "next/navigation";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { type ReactNode, Suspense } from "react";
import { Brand } from "@/components/brand";
import { PortalShell } from "@/components/portal-shell";
import { redirect } from "@/i18n/navigation";
import { BRAND_ID } from "@/lib/constants";
import { isMember, isStaff } from "@/lib/roles";
import { noticesUrl } from "@/lib/notices";
import { getMe } from "@/lib/session";

async function SignedIn({ children }: { children: ReactNode }) {
  const locale = await getLocale();
  const me = await getMe();
  if (!me) {
    const from = (await headers()).get("x-resana-return-to");
    const fallback = locale === "en" ? "/en/me" : "/me";
    toLogin("/api/auth/login?returnTo=" + encodeURIComponent(from || fallback));
  }
  if (!isMember(me)) {
    if (isStaff(me)) return redirect({ href: "/dashboard", locale });
    const t = await getTranslations("access");
    return (
      <main id="main" className="mx-auto flex min-h-dvh max-w-xl items-center px-4">
        <EmptyState
          art="inbox"
          product={BRAND_ID}
          locale={locale === "en" ? "en" : "fa"}
          title={t("notMemberTitle")}
          description={t("notMemberBody")}
        />
      </main>
    );
  }
  const org = me.orgs.find((o) => o.id === me.org_id);
  return (
    <PortalShell
      brand={<Brand org={org?.name} compact />}
      userName={me.name}
      orgName={org?.name}
      noticesUrl={noticesUrl()}
      staff={isStaff(me)}
      leaderboard={(me.programs ?? []).some((p) => p.leaderboard_enabled)}
    >
      {children}
    </PortalShell>
  );
}

export default async function PortalLayout({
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
