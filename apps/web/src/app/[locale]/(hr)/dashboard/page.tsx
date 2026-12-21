import { CopilotWorkflows } from "@/components/copilot-workflows";
import { workflowsUrl } from "@/lib/copilot";
import { publicRole } from "@/lib/copilot-link";
import { DailyActions } from "@/components/daily-actions";
import { ProductScene } from "@/components/product-scene";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { BarList, Funnel } from "@resana/ui/chart";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonCards } from "@resana/ui/skeleton";
import { Stat } from "@resana/ui/stat";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import {
  ArrowLeft,
  BriefcaseBusiness,
  CalendarRange,
  ChartSpline,
  ClipboardCheck,
  Clock,
  Clock3,
  Coins,
  Filter,
  Gauge,
  Gavel,
  Handshake,
  Megaphone,
  Timer,
  Trophy,
  UserCheck,
  UsersRound,
  Wallet,
} from "lucide-react";
import { connection } from "next/server";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { StatusBadge } from "@/components/status";
import { everyPage } from "@/lib/pages";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { daysAgoIso, todayIso } from "@/lib/dates";
import { formatter } from "@/lib/format";
import { isProgramAdmin, isRecruiter } from "@/lib/roles";
import { getMe } from "@/lib/session";
import { BriefingSkeleton, CopilotInsights } from "@/components/copilot-insights";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "dashboard" });
  return { title: t("title") };
}

async function RewardActions() {
  await connection();
  const me = await getMe();
  if (!me || !isProgramAdmin(me)) return null;
  const fa = (await getLocale()) === "fa";
  const client = await api();
  const today = todayIso();
  const rewardStatus = await getTranslations("status.reward");
  const [pending, eligible, approved] = await Promise.all(
    ["pending_probation", "eligible", "approved"].map((status) =>
      everyPage((cursor) =>
        client.GET("/v1/rewards", { params: { query: { status, limit: 100, cursor } } }).then(unwrap),
      ).catch(() => null),
    ),
  );
  const responses = [pending, eligible, approved];
  const rows = responses
    .flatMap((response) => response ?? [])
    .sort((a, b) => a.eligible_at.localeCompare(b.eligible_at));
  const group = (
    code: string,
    label: string,
    action: string,
    source: typeof responses,
    matches: (reward: (typeof rows)[number]) => boolean,
  ) => ({
    code,
    label,
    action,
    dateLabel: fa ? "سررسید" : "Eligible",
    placeholder: fa ? "عنوان شغل یا نام معرف" : "Search by role or referrer",

    unavailable: source.some((response) => !response),
    items: rows.filter(matches).map((reward) => ({
      href: "/rewards/" + reward.id,
      title: reward.job_title || (fa ? "معرفی" : "Referral"),
      detail: reward.referrer_name || (fa ? "پاداش معرفی" : "Referral reward"),
      date: reward.eligible_at,
      criteria: {
        [fa ? "عنوان شغل" : "Job title"]: [reward.job_title || (fa ? "نامشخص" : "Unknown")],
        [fa ? "وضعیت پاداش" : "Reward stage"]: [rewardStatus(reward.status)],
        [fa ? "تأیید اشتغال" : "Employment"]: [
          reward.employment_confirmed_at ? (fa ? "تأییدشده" : "Confirmed") : fa ? "بررسی‌نشده" : "Unconfirmed",
        ],
        [fa ? "اولویت بررسی" : "Review flag"]: [
          ...(reward.hold ? [fa ? "متوقف" : "On hold"] : []),
          ...(reward.attention ? [fa ? "نیازمند توجه" : "Needs attention"] : []),
          ...(!reward.hold && !reward.attention ? [fa ? "بدون علامت" : "Unflagged"] : []),
        ],
      },
    })),
  });
  const review = (reward: (typeof rows)[number]) => Boolean(reward.hold || reward.attention);
  const open = fa ? "بررسی" : "Review";
  return (
    <DailyActions
      heading={fa ? "پیگیری پاداش‌ها بر اساس تاریخ سررسید" : "Reward actions by eligibility date"}
      groups={[
        group("review", fa ? "نیاز به بررسی" : "Flagged", open, responses, review),
        group(
          "due",
          fa ? "تأیید اشتغال" : "Confirm employment",
          open,
          [pending],
          (item) => item.status === "pending_probation" && item.eligible_at <= today && !review(item),
        ),
        group(
          "approve",
          fa ? "منتظر تأیید" : "Awaiting approval",
          open,
          [eligible],
          (item) => item.status === "eligible" && !review(item),
        ),
        group(
          "payroll",
          fa ? "آمادهٔ پرداخت" : "Payroll ready",
          open,
          [approved],
          (item) => item.status === "approved" && !review(item),
        ),
        group(
          "upcoming",
          fa ? "سررسیدهای بعدی" : "Upcoming",
          open,
          [pending],
          (item) => item.status === "pending_probation" && item.eligible_at > today && !review(item),
        ),
      ]}
    />
  );
}

async function Queues() {
  await connection();
  const t = await getTranslations("dashboard");
  const me = await getMe();
  if (!me || !isProgramAdmin(me)) return null;
  const client = await api();
  const [queue, due, appeals] = await Promise.all([
    client.GET("/v1/review-queue"),
    client.GET("/v1/rewards", {
      params: { query: { status: "pending_probation", due_before: todayIso(), limit: 1 } },
    }),
    client.GET("/v1/appeals", { params: { query: { status: "open", limit: 1 } } }),
  ]);
  const f = formatter(await getLocale());
  const items = [
    { href: "/review-queue", icon: <ClipboardCheck />, label: t("queueReview"), count: queue.data?.length ?? 0 },
    {
      href: "/rewards/due",
      icon: <Timer />,
      label: t("queueDue"),
      count: due.data?.total ?? due.data?.items.length ?? 0,
    },
    {
      href: "/appeals",
      icon: <Gavel />,
      label: t("queueAppeals"),
      count: appeals.data?.total ?? appeals.data?.items.length ?? 0,
    },
  ];
  return (
    <section aria-label={t("queues")} className="work-queues">
      {items.map((item) => (
        <AppLink key={item.href} href={item.href} className="group">
          <Card interactive className="flex items-center gap-4 p-4">
            <span className="grid size-11 place-items-center rounded-control bg-product-soft text-product-fg [&_svg]:size-5">
              {item.icon}
            </span>
            <span className="flex-1">
              <span className="block text-sm text-muted">{item.label}</span>
              <span className="tabular block text-2xl font-bold">{f.number(item.count)}</span>
            </span>
            <ArrowLeft
              aria-hidden
              className="size-4 text-muted transition-transform group-hover:-translate-x-1 ltr:rotate-180"
            />
          </Card>
        </AppLink>
      ))}
    </section>
  );
}

type Search = Promise<{ days?: string }>;

async function Overview({ search }: { search: Search }) {
  await connection();
  const t = await getTranslations("dashboard");
  const step = await getTranslations("reports.steps");
  const locale = await getLocale();
  const f = formatter(locale);
  const client = await api();
  const selected = (await search).days;
  const days = selected === "7" ? 7 : selected === "30" ? 30 : 90;
  const now = new Date();
  const range = { from: daysAgoIso(days - 1, now), to: todayIso(now) };
  const priorRange = { from: daysAgoIso(days * 2 - 1, now), to: daysAgoIso(days, now) };
  const [overview, funnel, channels, prior] = await Promise.all([
    client.GET("/v1/reports/overview", { params: { query: range } }).then(optional),
    client.GET("/v1/reports/funnel", { params: { query: range } }).then(optional),
    client.GET("/v1/reports/channels", { params: { query: range } }).then(optional),
    client.GET("/v1/reports/overview", { params: { query: priorRange } }).then(optional),
  ]);
  if (!overview) return null;
  const channel = await getTranslations("channels");
  const change = (value: number, previous?: number) => {
    if (previous == null || previous === value) return {};
    const diff = value - previous;
    return { delta: diff, deltaText: f.number(Math.abs(diff)) };
  };
  const fa = locale === "fa";
  return (
    <>
      <div className="work-toolbar">
        <div>
          <strong>
            <ChartSpline aria-hidden /> {t("kpis")}
          </strong>
          {prior ? <p>{fa ? "تغییر تعداد نسبت به بازهٔ قبل" : "Change in counts vs the preceding period"}</p> : null}
        </div>
        <nav className="work-period" aria-label={fa ? "بازهٔ گزارش" : "Report period"}>
          <CalendarRange aria-hidden />
          {[7, 30, 90].map((value) => (
            <AppLink
              href={`/dashboard?days=${value}`}
              key={value}
              prefetch={false}
              aria-current={days === value ? "true" : undefined}
              scroll={false}
            >
              {f.number(value)} {t("days")}
            </AppLink>
          ))}
        </nav>
      </div>
      <section aria-label={t("kpis")} className="work-metrics">
        <Stat
          icon={<UsersRound />}
          {...change(overview.referrals, prior?.referrals)}
          label={t("referrals")}
          value={f.number(overview.referrals)}
          hint={t("confirmedHint", { count: f.number(overview.confirmed) })}
        />
        <Stat
          icon={<Trophy />}
          {...change(overview.hires, prior?.hires)}
          label={t("hires")}
          value={f.number(overview.hires)}
          hint={t("inProgressHint", { count: f.number(overview.in_progress) })}
        />
        <Stat
          label={fa ? "تأیید معرفی" : "Confirmed referrals"}
          icon={<UserCheck />}
          value={f.number(overview.confirmed)}
          {...change(overview.confirmed, prior?.confirmed)}
          hint={overview.referrals ? f.percent(overview.confirmed / overview.referrals) : undefined}
        />
        <Stat
          icon={<Gauge />}
          label={t("share")}
          value={f.percent(overview.referral_share_of_hires)}
          hint={t("shareHint")}
        />
        {overview.participation == null ? (
          // under 10 members a percentage says little, so show the head count instead
          <Stat
            icon={<Handshake />}
            label={t("participation")}
            value={f.number(overview.referring_members)}
            unit={t("people")}
            hint={t("participationSmall", { members: f.number(overview.active_members) })}
          />
        ) : (
          <Stat
            icon={<Handshake />}
            label={t("participation")}
            value={f.percent(overview.participation)}
            hint={t("participationHint", {
              referring: f.number(overview.referring_members),
              members: f.number(overview.active_members),
            })}
          />
        )}
        <Stat
          icon={<Clock3 />}
          label={t("daysToHire")}
          value={f.days(overview.median_days_to_hire)}
          unit={t("days")}
          goodWhen="down"
        />
        <Stat icon={<Coins />} label={t("rewardCost")} {...f.moneyStat(overview.reward_cost)} />
        <Stat icon={<Wallet />} label={t("costPerHire")} {...f.moneyStat(overview.cost_per_hire)} goodWhen="down" />
      </section>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {funnel ? (
          <Card>
            <CardHeader>
              <CardTitle icon={<Filter aria-hidden />}>{t("funnel")}</CardTitle>
              <CardDescription>{t("funnelHint")}</CardDescription>
            </CardHeader>
            <CardContent>
              <Funnel
                caption={t("funnel")}
                stages={funnel.steps.map((s) => ({ label: step(s.step), value: s.count, display: f.number(s.count) }))}
                conversionLabel={(ratio) => f.percent(ratio)}
              />
            </CardContent>
          </Card>
        ) : null}
        {channels ? (
          <Card>
            <CardHeader>
              <CardTitle icon={<Megaphone aria-hidden />}>{t("channels")}</CardTitle>
              <CardDescription>{t("channelsHint")}</CardDescription>
            </CardHeader>
            <CardContent>
              {channels.rows.length ? (
                <BarList
                  caption={t("channels")}
                  colorByIndex
                  data={channels.rows.map((row) => ({
                    label: channel.has(row.channel) ? channel(row.channel) : row.channel,
                    value: row.clicks,
                    display: f.number(row.clicks),
                    hint: t("channelRow", { referrals: f.number(row.referrals), hires: f.number(row.hires) }),
                  }))}
                />
              ) : (
                <p className="text-sm text-muted">{t("noChannels")}</p>
              )}
            </CardContent>
          </Card>
        ) : null}
      </div>
    </>
  );
}

async function Recent() {
  await connection();
  const t = await getTranslations("dashboard");
  const me = await getMe();
  if (!me || !isRecruiter(me)) return null;
  const locale = await getLocale();
  const f = formatter(locale);
  const page = optional(await (await api()).GET("/v1/referrals", { params: { query: { limit: 6 } } }));
  if (!page) return null;
  return (
    <Card className="mt-6">
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle icon={<Clock aria-hidden />}>{t("recent")}</CardTitle>
        <AppLink href="/referrals" className="text-sm text-accent hover:underline">
          {t("allReferrals")}
        </AppLink>
      </CardHeader>
      <CardContent>
        {page.items.length === 0 ? (
          <EmptyState
            art="inbox"
            compact
            product={BRAND_ID}
            locale={f.locale}
            title={t("emptyTitle")}
            description={t("emptyBody")}
            steps={[t("step1"), t("step2"), t("step3")]}
          />
        ) : (
          <Table>
            <THead>
              <TR>
                <TH>{t("candidate")}</TH>
                <TH>{t("job")}</TH>
                <TH>{t("status")}</TH>
                <TH>{t("when")}</TH>
              </TR>
            </THead>
            <TBody>
              {page.items.map((r) => (
                <TR key={r.id}>
                  <TD>
                    <AppLink href={`/referrals/${r.id}`} className="font-medium hover:underline">
                      {(r.candidate as { name?: string | null }).name ?? t("anonymous")}
                    </AppLink>
                  </TD>
                  <TD>{r.job.title}</TD>
                  <TD>
                    <StatusBadge kind="referral" value={r.status} />
                  </TD>
                  <TD className="text-muted">{f.relative(r.referred_at)}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

async function AgentReview({ locale }: { locale: string }) {
  // Read the runtime Core address after the prerender boundary.
  await connection();
  const endpoint = workflowsUrl();
  if (!endpoint) return null;
  const me = await getMe();
  if (!me?.org_id || !me.orgs.some((org) => org.id === me.org_id) || !isRecruiter(me)) return null;
  const client = await api();
  const jobs = await everyPage((cursor) =>
    client.GET("/v1/me/jobs", { params: { query: { limit: 100, cursor } } }).then(unwrap),
  ).catch(() => null);
  // Offer only titles that are open for referrals and have an external posting.
  const titles = (jobs ?? [])
    .filter((job) => job.details_url?.startsWith("https://") && publicRole(job.title))
    .map((job) => job.title);
  const options = [...new Set(titles)].map((title) => ({ value: title, name: title }));
  return <CopilotWorkflows key={me.org_id} endpoint={endpoint} org={me.org_id} locale={locale} options={options} />;
}

export default async function DashboardPage({ params, searchParams }: Props & { searchParams: Search }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("dashboard");
  return (
    <>
      <section className="workspace-intro">
        <div>
          <PageHeader
            title={locale === "fa" ? "عملکرد معرفی‌ها" : "Referral performance"}
            description={
              locale === "fa"
                ? "از پیشنهاد همکار تا استخدام و پرداخت پاداش"
                : "Track introductions, hires and reward payments."
            }
          />
          <div className="work-actions">
            <AppLink href="/jobs">
              <BriefcaseBusiness /> {locale === "fa" ? "مدیریت آگهی‌ها" : "Manage jobs"}
            </AppLink>
            <AppLink href="/campaigns">
              <Megaphone /> {locale === "fa" ? "کمپین‌ها" : "Campaigns"}
            </AppLink>
          </div>
        </div>
        <ProductScene />
      </section>
      <Suspense fallback={<BriefingSkeleton />}>
        <CopilotInsights product="moaref" locale={locale} />
      </Suspense>
      <Suspense fallback={null}>
        <AgentReview locale={locale} />
      </Suspense>
      <Suspense fallback={null}>
        <Queues />
      </Suspense>
      <Suspense fallback={null}>
        <RewardActions />
      </Suspense>
      <Suspense fallback={<SkeletonCards count={4} label={t("loading")} />}>
        <Overview search={searchParams} />
      </Suspense>
      <Suspense fallback={null}>
        <Recent />
      </Suspense>
    </>
  );
}
