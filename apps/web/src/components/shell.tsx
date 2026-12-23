"use client";

import { CopilotDock, askCopilot } from "@resana/ui/ai";
import { AppShell, type NavSection } from "@resana/ui/app-shell";
import { Badge } from "@resana/ui/badge";
import {
  Activity,
  BarChart3,
  Briefcase,
  ClipboardCheck,
  Columns3,
  FileSpreadsheet,
  Gavel,
  Gift,
  LayoutDashboard,
  ListChecks,
  Megaphone,
  ScrollText,
  Settings,
  Timer,
  TrendingUp,
  Users,
} from "lucide-react";
import { formatNumber } from "@resana/ui/format";
import { useLocale, useTranslations } from "next-intl";
import type { ComponentProps, ReactNode } from "react";
import {
  CommandField,
  CommandPalette,
  CopilotStrip,
  copilotHref,
  copilotLabel,
  suggestionsFor,
} from "@/components/command-palette";
import { Link, usePathname, useRouter } from "@/i18n/navigation";
import { AccountMenu } from "./account-menu";

function ShellLink({ href, ...props }: Omit<ComponentProps<typeof Link>, "href"> & { href: string }) {
  return <Link href={href as ComponentProps<typeof Link>["href"]} {...props} />;
}

/** What the signed-in person may open; computed on the server from their relations. */
export interface Access {
  programs: boolean;
  referrals: boolean;
  review: boolean;
  rewards: boolean;
  payroll: boolean;
  members: boolean;
  reports: boolean;
  activity: boolean;
  settings: boolean;
  member: boolean;
}

export interface Counters {
  review: number;
  due: number;
  appeals: number;
}

function counter(value: number, locale: string) {
  return value > 0 ? (
    <Badge tone="product" className="h-5 px-2 tabular">
      {formatNumber(value, locale === "en" ? "en" : "fa")}
    </Badge>
  ) : undefined;
}

/** HR panel layout: navigation grouped by job, with live counters on the three queues. */
export function Shell({
  brand,
  userName,
  conversationKey = "",
  orgName,
  noticesUrl = null,
  access,
  counters,
  copilotUrl = null,
  assistantHref = null,
  copilotApi = false,
  children,
}: {
  brand: ReactNode;
  userName: string;
  conversationKey?: string;
  orgName?: string | null;
  /** Core's page for what reaches this person outside the app. */
  noticesUrl?: string | null;
  access: Access;
  counters: Counters;
  /** Core's copilot on the Resana Hire Stack; the command menu then also asks Resana Copilot. */
  copilotUrl?: string | null;
  assistantHref?: string | null;
  /** Core takes agent runs from this web: the dock answers in place instead of opening Core's page. */
  copilotApi?: boolean;
  children: ReactNode;
}) {
  const t = useTranslations("shell");
  const locale = useLocale();
  const count = (value: number) => counter(value, locale);
  const pathname = usePathname();
  const router = useRouter();
  const sections: NavSection[] = [
    { items: [{ href: "/dashboard", label: t("dashboard"), icon: <LayoutDashboard />, exact: true }] },
    {
      title: t("referralsSection"),
      items: [
        ...(access.referrals
          ? [
              { href: "/referrals", label: t("referrals"), icon: <ListChecks />, exact: true },
              { href: "/referrals/board", label: t("board"), icon: <Columns3 /> },
            ]
          : []),
        ...(access.review
          ? [
              {
                href: "/review-queue",
                label: t("reviewQueue"),
                icon: <ClipboardCheck />,
                badge: count(counters.review),
              },
              { href: "/appeals", label: t("appeals"), icon: <Gavel />, badge: count(counters.appeals) },
            ]
          : []),
      ],
    },
    {
      title: t("rewardsSection"),
      items: access.rewards
        ? [
            { href: "/rewards", label: t("rewards"), icon: <Gift />, exact: true },
            { href: "/rewards/due", label: t("due"), icon: <Timer />, badge: count(counters.due) },
            { href: "/rewards/forecast", label: t("forecast"), icon: <TrendingUp /> },
            ...(access.payroll ? [{ href: "/payroll", label: t("payroll"), icon: <FileSpreadsheet /> }] : []),
          ]
        : [],
    },
    {
      title: t("programSection"),
      items: [
        ...(access.programs ? [{ href: "/programs", label: t("programs"), icon: <ScrollText /> }] : []),
        ...(access.referrals ? [{ href: "/jobs", label: t("jobs"), icon: <Briefcase /> }] : []),
        ...(access.programs ? [{ href: "/campaigns", label: t("campaigns"), icon: <Megaphone /> }] : []),
        ...(access.members ? [{ href: "/members", label: t("members"), icon: <Users /> }] : []),
      ],
    },
    {
      title: t("insightsSection"),
      items: [
        ...(access.reports ? [{ href: "/reports", label: t("reports"), icon: <BarChart3 /> }] : []),
        ...(access.activity ? [{ href: "/activity", label: t("activity"), icon: <Activity /> }] : []),
        ...(access.settings ? [{ href: "/settings", label: t("settings"), icon: <Settings /> }] : []),
      ],
    },
  ].filter((section) => section.items.length > 0);
  const pages = sections.flatMap((section) => section.items.map((item) => ({ href: item.href, label: item.label })));
  return (
    <>
      <AppShell
        brand={brand}
        nav={sections}
        pathname={pathname}
        linkComponent={ShellLink}
        navLabel={t("navigation")}
        topbarStart={
          <CommandField
            locale={locale}
            copilot={Boolean(copilotUrl && copilotApi)}
            {...(copilotApi ? { product: "moaref", pathname } : {})}
          />
        }
        copilot={
          copilotUrl
            ? {
                href: assistantHref ?? copilotHref(copilotUrl, "moaref", locale === "fa" ? "fa" : "en", ""),
                label: copilotLabel(locale),
                ...(copilotApi ? { onOpen: () => askCopilot() } : {}),
              }
            : undefined
        }
        banner={
          copilotUrl && copilotApi ? (
            <CopilotStrip url={copilotUrl} product="moaref" locale={locale} pathname={pathname} inPlace />
          ) : null
        }
        topbarEnd={
          <>
            <CommandField locale={locale} copilot={Boolean(copilotUrl && copilotApi)} compact />
            <AccountMenu userName={userName} orgName={orgName} staff member={access.member} noticesUrl={noticesUrl} />
          </>
        }
      >
        {children}
      </AppShell>
      <CommandPalette
        url={copilotApi ? copilotUrl : assistantHref}
        product="moaref"
        pathname={pathname}
        locale={locale}
        inPlace={copilotApi && Boolean(copilotUrl)}
        links={pages}
        onNavigate={(href) => router.push(href as Parameters<typeof router.push>[0])}
      />
      {copilotUrl && copilotApi ? (
        <CopilotDock
          product="moaref"
          key={conversationKey}
          owner={conversationKey}
          productName={locale === "fa" ? "معرف" : "Moaref"}
          locale={locale === "fa" ? "fa" : "en"}
          pathname={pathname}
          suggestions={suggestionsFor("moaref", locale === "fa" ? "fa" : "en", pathname)}
          fullHref={assistantHref ?? copilotHref(copilotUrl, "moaref", locale === "fa" ? "fa" : "en", "")}
        />
      ) : null}
    </>
  );
}
