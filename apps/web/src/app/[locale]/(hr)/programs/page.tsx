import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { EmptyState } from "@resana/ui/empty-state";
import { PageHeader } from "@resana/ui/page-header";
import { SkeletonCards } from "@resana/ui/skeleton";
import { Plus } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { AppLink } from "@/components/app-link";
import { FormDialog } from "@/components/form-dialog";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { BRAND_ID } from "@/lib/constants";
import { formatter } from "@/lib/format";
import { everyPage } from "@/lib/pages";
import { createProgram } from "./actions";
import { ProgramFields } from "./program-fields";

type Props = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "programs" });
  return { title: t("title") };
}

async function Create() {
  const t = await getTranslations("programs");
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
      action={createProgram}
      submitLabel={t("create")}
      size="lg"
    >
      <ProgramFields create />
    </FormDialog>
  );
}

async function Programs() {
  const t = await getTranslations("programs");
  const f = formatter(await getLocale());
  const client = await api();
  const items = await everyPage((cursor) =>
    client.GET("/v1/programs", { params: { query: { limit: 100, cursor } } }).then(unwrap),
  );
  if (items.length === 0) {
    return (
      <Card>
        <EmptyState
          art="plane"
          product={BRAND_ID}
          locale={f.locale}
          title={t("emptyTitle")}
          description={t("emptyBody")}
          steps={[t("step1"), t("step2"), t("step3")]}
          actions={<Create />}
        />
      </Card>
    );
  }
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {items.map((p) => (
        <AppLink key={p.id} href={`/programs/${p.id}`}>
          <Card interactive className="h-full">
            <CardHeader>
              <CardTitle>
                <span className="flex flex-wrap items-center gap-2">
                  <span className="min-w-0 [overflow-wrap:anywhere]">{p.name}</span>
                  <StatusBadge kind="program" value={p.status} />
                </span>
              </CardTitle>
              <CardDescription>
                {t("cardMeta", { days: f.number(p.ownership_days), version: f.number(p.terms_version) })}
              </CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <p className="text-muted">{t("openJobs")}</p>
                <p className="tabular text-lg font-bold">{f.number(p.open_jobs ?? 0)}</p>
              </div>
              <div>
                <p className="text-muted">{t("accepted")}</p>
                <p className="tabular text-lg font-bold">{f.number(p.members_accepted ?? 0)}</p>
              </div>
            </CardContent>
          </Card>
        </AppLink>
      ))}
    </div>
  );
}

export default async function ProgramsPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("programs");
  return (
    <>
      <PageHeader title={t("title")} description={t("description")} actions={<Create />} />
      <Suspense fallback={<SkeletonCards count={2} label={t("loading")} />}>
        <Programs />
      </Suspense>
    </>
  );
}
