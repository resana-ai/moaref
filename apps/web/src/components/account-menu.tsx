"use client";

import { Avatar } from "@resana/ui/avatar";
import { Button } from "@resana/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@resana/ui/dropdown-menu";
import { LocaleSwitcher } from "@resana/ui/locale-switcher";
import { ThemeToggle } from "@resana/ui/theme";
import { Bell, Briefcase, LayoutDashboard, LogOut, Settings } from "lucide-react";
import { useTranslations } from "next-intl";
import { usePathname } from "@/i18n/navigation";
import { AppLink } from "./app-link";

/** Language, theme and the account menu: the same at the end of every signed-in top bar. */
export function AccountMenu({
  userName,
  orgName,
  staff,
  member,
  noticesUrl = null,
}: {
  userName: string;
  orgName?: string | null;
  /** Show "HR panel" (the person has an HR, recruiting, approval or hiring-manager role). */
  staff: boolean;
  /** Show "My referrals" (the person is an active member of the program). */
  member: boolean;
  /** Core's page for what reaches this person outside the app. */
  noticesUrl?: string | null;
}) {
  const t = useTranslations("shell");
  const pathname = usePathname();
  return (
    <>
      <LocaleSwitcher
        options={[
          { locale: "fa", href: pathname },
          { locale: "en", href: `/en${pathname === "/" ? "" : pathname}` },
        ]}
      />
      <ThemeToggle />
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon" aria-label={t("account")}>
            <Avatar name={userName} size="sm" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          <DropdownMenuLabel>
            <span className="block">{userName}</span>
            {orgName ? <span className="block text-xs font-normal text-muted">{orgName}</span> : null}
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          {staff ? (
            <DropdownMenuItem asChild>
              <AppLink href="/dashboard">
                <LayoutDashboard /> {t("hrPanel")}
              </AppLink>
            </DropdownMenuItem>
          ) : null}
          {member ? (
            <>
              <DropdownMenuItem asChild>
                <AppLink href="/me">
                  <Briefcase /> {t("portal")}
                </AppLink>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <AppLink href="/me/settings">
                  <Settings /> {t("mySettings")}
                </AppLink>
              </DropdownMenuItem>
            </>
          ) : null}
          <DropdownMenuSeparator />
          {noticesUrl ? (
            <DropdownMenuItem asChild>
              <a href={noticesUrl} target="_blank" rel="noreferrer">
                <Bell /> {t("noticeSettings")}
              </a>
            </DropdownMenuItem>
          ) : null}
          <form action="/api/auth/logout" method="post">
            <DropdownMenuItem asChild>
              <button type="submit" className="w-full">
                <LogOut /> {t("signOut")}
              </button>
            </DropdownMenuItem>
          </form>
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  );
}
