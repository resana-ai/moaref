import { ResultBar } from "@/components/result-bar";
import { Badge } from "@resana/ui/badge";
import { Button } from "@resana/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { CopyButton } from "@resana/ui/copy-button";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Link2, Upload, UserPlus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton } from "@/components/action-form";
import { AppLink } from "@/components/app-link";
import { ExportButton } from "@/components/export-button";
import { Check, TextField } from "@/components/fields";
import { DirectoryFilters } from "@/components/directory-filters";
import { FormDialog } from "@/components/form-dialog";
import { DirectoryRecovery, Pager, param } from "@/components/pager";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { createInviteLink, inviteMember, revokeInviteLink } from "./actions";
import { MEMBERS_FORM, MembersBulkBar } from "./bulk-bar";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "members" });
  return { title: t("title") };
}

async function InviteLinks() {
  const t = await getTranslations("members.links");
  const f = formatter(await getLocale());
  const links = optional(await (await api()).GET("/v1/invite-links")) ?? [];
  const live = links.filter((l) => !l.revoked_at);
  return (
    <Card className="mb-6">
      <CardHeader className="flex-row items-start justify-between gap-3">
        <div>
          <CardTitle>{t("title")}</CardTitle>
          <CardDescription>{t("hint")}</CardDescription>
        </div>
        <FormDialog
          trigger={
            <>
              <Link2 /> {t("create")}
            </>
          }
          triggerSize="sm"
          title={t("create")}
          description={t("createHint")}
          action={createInviteLink}
          submitLabel={t("create")}
        >
          <TextField
            name="domains"
            label={t("domains")}
            hint={t("domainsHint")}
            placeholder="example.ir"
            required
            ltr
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField name="days" label={t("days")} defaultValue="14" inputMode="numeric" ltr />
            <TextField name="max_uses" label={t("maxUses")} inputMode="numeric" optional ltr />
          </div>
        </FormDialog>
      </CardHeader>
      {live.length ? (
        <CardContent>
          <ul className="flex flex-col gap-3">
            {live.map((l) => (
              <li key={l.id} className="flex flex-wrap items-center gap-3 text-sm">
                <span className="font-medium" dir="ltr">
                  @{l.allowed_domains.join(", @")}
                </span>
                <span className="text-muted">
                  {t("usage", { uses: f.number(l.uses), expires: f.date(l.expires_at) })}
                </span>
                <span className="flex-1" />
                {l.url ? <CopyButton text={l.url} size="sm" label={t("copy")} /> : null}
                <ActionButton action={revokeInviteLink} fields={{ link_id: l.id }} variant="danger-ghost" size="sm">
                  {t("revoke")}
                </ActionButton>
              </li>
            ))}
          </ul>
        </CardContent>
      ) : null}
    </Card>
  );
}

async function Members({ search }: { search: Search }) {
  const t = await getTranslations("members");
  const f = formatter(await getLocale());
  const response = await (
    await api()
  ).GET("/v1/members", {
    params: {
      query: {
        q: param(search, "q"),
        status: param(search, "status"),
        department: param(search, "department"),
        cursor: param(search, "cursor"),
        limit: 25,
      },
    },
  });
  if (response.response.status === 422) {
    return <DirectoryRecovery path="/members" params={search} fa={f.locale === "fa"} invalidFilters />;
  }
  if (param(search, "cursor") && (response.response.status === 400 || response.data?.items.length === 0)) {
    return <DirectoryRecovery path="/members" params={search} fa={f.locale === "fa"} />;
  }
  const page = unwrap(response);
  const bar = <ResultBar params={search} total={page.total} fa={f.locale === "fa"} />;
  if (page.items.length === 0) {
    if (Object.values(search).some(Boolean)) return bar;
    return (
      <>
        {bar}
        <Card>
          <EmptyState
            art="people"
            product={BRAND_ID}
            locale={f.locale}
            title={t("emptyTitle")}
            description={t("emptyBody")}
            actions={
              <Button asChild>
                <AppLink href="/members/import">
                  <Upload aria-hidden /> {t("emptyAction")}
                </AppLink>
              </Button>
            }
          />
        </Card>
      </>
    );
  }
  return (
    <>
      {bar}
      <MembersBulkBar />
      <Card className="overflow-hidden">
        <Table aria-label={t("title")}>
          <THead>
            <TR>
              <TH className="w-10">
                <span className="sr-only">{t("select")}</span>
              </TH>
              <TH>{t("name")}</TH>
              <TH>{t("status")}</TH>
              <TH>{t("referralLinks")}</TH>
              <TH>{t("referrals")}</TH>
              <TH>{t("hires")}</TH>
              <TH>{t("points")}</TH>
            </TR>
          </THead>
          <TBody>
            {page.items.map((m) => (
              <TR key={m.id}>
                <TD mobileLabel={t("select")}>
                  <label className="inline-flex size-11 items-center max-sm:justify-center sm:size-auto">
                    <input
                      type="checkbox"
                      name="member_ids"
                      value={m.id}
                      form={MEMBERS_FORM}
                      aria-label={t("selectRow", { name: m.name })}
                      className="size-4 accent-[var(--product)]"
                    />
                  </label>
                </TD>
                <TD mobileLabel={t("name")}>
                  <AppLink
                    href={`/members/${m.id}`}
                    className="inline-flex items-center font-medium hover:underline max-sm:min-h-11"
                  >
                    {m.name}
                  </AppLink>
                  <span className="block text-xs text-muted">
                    {[m.department, m.employee_code].filter(Boolean).join(" · ") || "—"}
                  </span>
                </TD>
                <TD mobileLabel={t("status")}>
                  <span className="flex flex-wrap gap-1">
                    <StatusBadge kind="member" value={m.status} />
                    {m.status === "active" && !m.terms_current ? (
                      <Badge tone="warning">{t("termsPending")}</Badge>
                    ) : null}
                  </span>
                </TD>
                <TD mobileLabel={t("referralLinks")} className="tabular">
                  {f.number(m.links)}
                </TD>
                <TD mobileLabel={t("referrals")} className="tabular">
                  {f.number(m.referrals)}
                </TD>
                <TD mobileLabel={t("hires")} className="tabular">
                  {f.number(m.hires)}
                </TD>
                <TD mobileLabel={t("points")} className="tabular">
                  {f.number(m.points)}
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </Card>
      <Pager path="/members" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function MembersPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("members");
  const s = await getTranslations("status.member");
  const search = await searchParams;
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <>
            <ExportButton kind="members" />
            <Button asChild variant="outline">
              <AppLink href="/members/import">
                <Upload /> {t("import")}
              </AppLink>
            </Button>
            <FormDialog
              trigger={
                <>
                  <UserPlus /> {t("invite")}
                </>
              }
              triggerVariant="primary"
              title={t("invite")}
              description={t("inviteHint")}
              action={inviteMember}
              submitLabel={t("invite")}
            >
              <TextField name="name" label={t("name")} required />
              <div className="grid gap-4 sm:grid-cols-2">
                <TextField name="mobile" label={t("mobile")} placeholder="09121234567" inputMode="tel" optional ltr />
                <TextField name="email" label={t("email")} type="email" optional ltr />
                <TextField name="department" label={t("department")} optional />
                <TextField name="employee_code" label={t("employeeCode")} optional ltr />
              </div>
              <Check name="send_invite" label={t("sendInvite")} defaultChecked />
            </FormDialog>
          </>
        }
      />
      <Suspense fallback={null}>
        <InviteLinks />
      </Suspense>
      <DirectoryFilters
        search={t("searchPlaceholder")}
        fields={[
          { name: "department", label: t("department"), maxLength: 120 },
          {
            name: "status",
            label: t("allStatuses"),
            options: (["active", "invited", "suspended", "left"] as const).map((v) => ({ value: v, label: s(v) })),
          },
        ]}
      />
      <Suspense key={JSON.stringify(search)} fallback={<SkeletonTable rows={8} columns={6} label={t("loading")} />}>
        <Members search={search} />
      </Suspense>
    </>
  );
}
