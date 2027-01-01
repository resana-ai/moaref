import { Badge } from "@resana/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { crumbLink } from "@/components/app-link";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { CircleCheck, Clock, History, Send } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionForm, SubmitButton } from "@/components/action-form";
import { TextareaField, TextField, Toggle } from "@/components/fields";
import { Refine } from "@/components/refine";
import { TermsEditor } from "@/components/terms-editor";
import { Markdown } from "@/components/markdown";
import { api } from "@/lib/api/client";
import { optional, unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { publishTerms } from "../../actions";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "terms" });
  return { title: t("title") };
}

async function Terms({ id }: { id: string }) {
  const t = await getTranslations("terms");
  const f = formatter(await getLocale());
  const client = await api();
  const path = { params: { path: { program_id: id } } };
  const [program, versions] = await Promise.all([
    client.GET("/v1/programs/{program_id}", path).then(unwrap),
    client.GET("/v1/programs/{program_id}/terms", path).then(unwrap),
  ]);
  const sorted = versions.slice().sort((a, b) => b.version - a.version);
  const current = sorted[0];
  const diff =
    current && current.version > 1
      ? optional(
          await client.GET("/v1/programs/{program_id}/terms/{version}/diff", {
            params: { path: { program_id: id, version: current.version } },
          }),
        )
      : null;
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[
          { label: t("programs"), href: "/programs" },
          { label: program.name, href: `/programs/${id}` },
          { label: t("title") },
        ]}
        title={t("heading", { name: program.name })}
        description={t("description")}
      />
      <TermsEditor key={id} initialText={current?.body_md ?? t("template")} hasPublished={Boolean(current)}>
        <div className="flex min-w-0 flex-col gap-6 [overflow-wrap:anywhere]">
          {current ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<CircleCheck aria-hidden />} className="flex items-center gap-2">
                  {t("current")} <Badge tone="product">{t("version", { n: f.number(current.version) })}</Badge>
                </CardTitle>
                <CardDescription>{t("publishedAt", { at: f.dateTime(current.published_at) })}</CardDescription>
              </CardHeader>
              <CardContent>
                <Markdown text={current.body_md} />
              </CardContent>
            </Card>
          ) : null}
          {diff && diff.diff.length ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<History aria-hidden />}>
                  {t("changes", { from: f.number(diff.against), to: f.number(diff.version) })}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <pre className="overflow-x-auto whitespace-pre-wrap rounded-control bg-surface-2 p-3 text-xs leading-6">
                  {diff.diff.map((line, i) => (
                    <span
                      key={i}
                      className={
                        line.startsWith("+")
                          ? "block text-success-fg"
                          : line.startsWith("-")
                            ? "block text-danger-fg"
                            : "block"
                      }
                    >
                      {line}
                    </span>
                  ))}
                </pre>
              </CardContent>
            </Card>
          ) : null}
          {sorted.length > 1 ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<Clock aria-hidden />}>{t("history")}</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="flex flex-col gap-2 text-sm">
                  {sorted.map((v) => (
                    <li key={v.version} className="flex items-center justify-between gap-3">
                      <span>
                        {t("version", { n: f.number(v.version) })}
                        {v.change_summary ? <span className="text-muted"> — {v.change_summary}</span> : null}
                      </span>
                      <span className="text-xs text-muted">{f.date(v.published_at)}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </div>
        <Card>
          <CardHeader>
            <CardTitle icon={<Send aria-hidden />}>{t("publish")}</CardTitle>
            <CardDescription>{t("publishHint")}</CardDescription>
          </CardHeader>
          <CardContent>
            <ActionForm action={publishTerms} className="flex flex-col gap-4">
              <input type="hidden" name="program_id" value={id} />
              <TextareaField
                name="body_md"
                label={t("body")}
                hint={t("bodyHint")}
                defaultValue={current?.body_md ?? t("template")}
                rows={16}
                maxLength={20_000}
                required
              />
              <Refine
                surface="program_terms"
                field="Terms of an employee referral program; amounts, periods and conditions must stay the same"
                actions={["clearer", "shorten", "formal", "fix"]}
                target="body_md"
              />
              <TextField name="change_summary" label={t("summary")} hint={t("summaryHint")} optional maxLength={300} />
              <Toggle name="requires_reacceptance" label={t("reaccept")} description={t("reacceptHint")} />
              <SubmitButton className="self-end">{t("publishButton")}</SubmitButton>
            </ActionForm>
          </CardContent>
        </Card>
      </TermsEditor>
    </>
  );
}

export default async function TermsPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Terms id={id} />
    </Suspense>
  );
}
