"use client";

import { Button } from "@resana/ui/button";
import { MobileShell, type MobileTab } from "@resana/ui/app-shell";
import { Briefcase, Gift, ListChecks, Trophy, UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ComponentProps, ReactNode } from "react";
import { Link, usePathname } from "@/i18n/navigation";
import { AccountMenu } from "./account-menu";

function TabLink({ href, ...props }: Omit<ComponentProps<typeof Link>, "href"> & { href: string }) {
  return <Link href={href as ComponentProps<typeof Link>["href"]} {...props} />;
}

/** The employee portal: phone-first, opens inside Bale and Telegram's in-app browsers too. */
export function PortalShell({
  brand,
  userName,
  orgName,
  noticesUrl = null,
  staff,
  leaderboard,
  children,
}: {
  brand: ReactNode;
  userName: string;
  orgName?: string | null;
  /** Core's page for what reaches this person outside the app. */
  noticesUrl?: string | null;
  staff: boolean;
  leaderboard: boolean;
  children: ReactNode;
}) {
  const t = useTranslations("portal.tabs");
  const pathname = usePathname();
  const tabs: MobileTab[] = [
    { href: "/me", label: t("jobs"), icon: <Briefcase />, exact: true },
    { href: "/me/refer", label: t("refer"), icon: <UserPlus /> },
    { href: "/me/referrals", label: t("referrals"), icon: <ListChecks /> },
    { href: "/me/rewards", label: t("rewards"), icon: <Gift /> },
  ];
  return (
    <MobileShell
      brand={brand}
      tabs={tabs}
      pathname={pathname}
      linkComponent={TabLink}
      navLabel={t("label")}
      actions={
        <>
          {leaderboard ? (
            <Button asChild variant="ghost" size="icon" aria-label={t("leaderboard")}>
              <Link href="/leaderboard">
                <Trophy />
              </Link>
            </Button>
          ) : null}
          <AccountMenu userName={userName} orgName={orgName} staff={staff} member noticesUrl={noticesUrl} />
        </>
      }
    >
      {children}
    </MobileShell>
  );
}
