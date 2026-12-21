import { PlatformIcon } from "@resana/ui/platform-icon";
import { Card } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonTable } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Bell, Mail, Plus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { FormDialog } from "@/components/form-dialog";
import { Pager, param } from "@/components/pager";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { everyPage } from "@/lib/pages";
import { createCampaign } from "./actions";
import { CampaignFields } from "./campaign-fields";

type Search = Record<string, string | string[] | undefined>;
type Props = { params: Promise<{ locale: string }>; searchParams: Promise<Search> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "campaigns" });
  return { title: t("title") };
}

async function Create() {
  const t = await getTranslations("campaigns");
  const client = await api();
  const [programs, jobs] = await Promise.all([
    everyPage((cursor) =>
      client.GET("/v1/programs", { params: { query: { status: "active", limit: 100, cursor } } }).then(unwrap),
    ),
    everyPage((cursor) =>
      client.GET("/v1/jobs", { params: { query: { status: "open", limit: 100, cursor } } }).then(unwrap),
    ),
  ]);
  return (
    <FormDialog
      trigger={
        <>
          <Plus /> {t("create")}
        </>
      }
      triggerVariant="primary"
      title={t("create")}
      description={t("createHint")}
      action={createCampaign}
      submitLabel={t("create")}
      size="lg"
    >
      <CampaignFields
        signs={{
          bale: <PlatformIcon name="bale" size={22} />,
          telegram: <PlatformIcon name="telegram" size={22} />,
          in_app: <Bell aria-hidden className="size-5 text-muted" />,
          email: <Mail aria-hidden className="size-5 text-muted" />,
        }}
        programs={programs.map((p) => ({ id: p.id, name: p.name }))}
        jobs={jobs.map((j) => ({ id: j.id, title: j.title, program_id: j.program_id }))}
      />
    </FormDialog>
  );
}

async function Campaigns({ search }: { search: Search }) {
  const t = await getTranslations("campaigns");
  const f = formatter(await getLocale());
  const page = unwrap(
    await (await api()).GET("/v1/campaigns", { params: { query: { cursor: param(search, "cursor"), limit: 25 } } }),
  );
  if (page.items.length === 0) {
    return (
      <Card>
        <EmptyState
          art="plane"
          product={BRAND_ID}
          locale={f.locale}
          title={t("emptyTitle")}
          description={t("emptyBody")}
          actions={<Create />}
        />
      </Card>
    );
  }
  return (
    <>
      <Card className="overflow-hidden">
        <Table>
          <THead>
            <TR>
              <TH>{t("name")}</TH>
              <TH>{t("boost")}</TH>
              <TH>{t("jobs")}</TH>
              <TH>{t("period")}</TH>
              <TH>{t("status")}</TH>
            </TR>
          </THead>
          <TBody>
            {page.items.map((c) => (
              <TR key={c.id}>
                <TD>
                  <AppLink href={`/campaigns/${c.id}`} className="font-medium hover:underline">
                    {c.name}
                  </AppLink>
                  {c.overlaps?.length ? <span className="block text-xs text-warning-fg">{t("overlaps")}</span> : null}
                </TD>
                <TD className="tabular">{c.multiplier ? `×${f.factor(c.multiplier)}` : `+${f.money(c.bonus)}`}</TD>
                <TD className="tabular">{f.number(c.job_ids.length)}</TD>
                <TD className="text-muted">
                  {f.date(c.starts_at)} – {f.date(c.ends_at)}
                </TD>
                <TD>
                  <StatusBadge kind="campaign" value={c.status} />
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </Card>
      <Pager path="/campaigns" params={search} next={page.next_cursor} />
    </>
  );
}

export default async function CampaignsPage({ params, searchParams }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("campaigns");
  const search = await searchParams;
  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Suspense fallback={null}>
            <Create />
          </Suspense>
        }
      />
      <Suspense fallback={<SkeletonTable rows={5} columns={5} label={t("loading")} />}>
        <Campaigns search={search} />
      </Suspense>
    </>
  );
}
