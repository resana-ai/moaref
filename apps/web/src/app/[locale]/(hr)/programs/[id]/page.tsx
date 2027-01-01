import { Badge } from "@resana/ui/badge";
import { Button } from "@resana/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@resana/ui/table";
import { Copy, Pause, Play, Plus, ScrollText, Settings2, ShieldCheck } from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton, ActionForm, SubmitButton } from "@/components/action-form";
import { AppLink, crumbLink } from "@/components/app-link";
import { TextField, Toggle } from "@/components/fields";
import { RewardNote } from "@/components/reward-note";
import { FormDialog } from "@/components/form-dialog";
import { StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { everyPage } from "@/lib/pages";
import { addRule, deleteRule, duplicateProgram, setProgramState, updateProgram, updateRule } from "../actions";
import { ProgramFields } from "../program-fields";
import { RuleFields } from "../rule-fields";

type Props = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "programs" });
  return { title: t("detailTitle") };
}

async function Detail({ id }: { id: string }) {
  const t = await getTranslations("programs");
  const rules = await getTranslations("programs.rules");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const client = await api();
  const path = { params: { path: { program_id: id } } };
  const [p, ruleList, acceptances, jobs] = await Promise.all([
    client.GET("/v1/programs/{program_id}", path).then(unwrap),
    client.GET("/v1/programs/{program_id}/reward-rules", path).then(unwrap),
    client.GET("/v1/programs/{program_id}/acceptances", path).then(unwrap),
    everyPage((cursor) =>
      client.GET("/v1/jobs", { params: { query: { program_id: id, limit: 100, cursor } } }).then(unwrap),
    ),
  ]);
  const hidden = { program_id: p.id };
  const jobTitle = new Map(jobs.map((j) => [j.id, j.title]));
  const accepted = acceptances.filter((a) => a.current).length;
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/programs" }, { label: p.name }]}
        title={p.name}
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge kind="program" value={p.status} />
            <Badge tone="neutral">{t("termsVersion", { version: f.number(p.terms_version) })}</Badge>
          </div>
        }
        actions={
          <>
            <FormDialog
              trigger={
                <>
                  <Copy /> {t("duplicate")}
                </>
              }
              title={t("duplicate")}
              description={t("duplicateHint")}
              action={duplicateProgram}
              fields={hidden}
              submitLabel={t("duplicate")}
            >
              <TextField name="name" label={t("form.name")} defaultValue={t("copyOf", { name: p.name })} required />
            </FormDialog>
            <Button asChild variant="outline">
              <AppLink href={`/programs/${p.id}/terms`}>
                <ScrollText /> {t("terms")}
              </AppLink>
            </Button>
            {p.status === "active" ? (
              <ActionButton
                action={setProgramState}
                fields={{ ...hidden, state: "pause" }}
                variant="outline"
                confirm={{ title: t("pauseTitle"), description: t("pauseHint"), label: t("pause"), tone: "danger" }}
              >
                <Pause /> {t("pause")}
              </ActionButton>
            ) : p.status !== "archived" ? (
              <ActionButton
                action={setProgramState}
                fields={{ ...hidden, state: "activate" }}
                confirm={{ title: t("activateTitle"), description: t("activateHint"), label: t("activate") }}
              >
                <Play /> {t("activate")}
              </ActionButton>
            ) : null}
          </>
        }
      />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          <Card>
            <CardHeader className="items-start justify-between gap-3 sm:flex-row">
              <div>
                <CardTitle>{rules("title")}</CardTitle>
                <CardDescription>{rules("hint")}</CardDescription>
              </div>
              <FormDialog
                trigger={
                  <>
                    <Plus /> {rules("add")}
                  </>
                }
                triggerSize="sm"
                title={rules("add")}
                action={addRule}
                fields={hidden}
                submitLabel={common("save")}
                size="lg"
              >
                <RuleFields jobs={jobs.map((j) => ({ id: j.id, title: j.title }))} />
              </FormDialog>
            </CardHeader>
            <CardContent className="px-0 sm:px-0">
              <Table aria-label={rules("title")}>
                <THead>
                  <TR>
                    <TH>{rules("scope")}</TH>
                    <TH>{rules("amount")}</TH>
                    <TH>{rules("probation")}</TH>
                    <TH>{rules("rewards")}</TH>
                    <TH>
                      <span className="sr-only">{common("actions")}</span>
                    </TH>
                  </TR>
                </THead>
                <TBody>
                  {ruleList.map((rule) => (
                    <TR key={rule.id}>
                      <TD mobileLabel={rules("scope")}>
                        {rule.scope !== "default" || rule.id !== p.default_rule_id ? (
                          <span className="font-medium">{rules(`scopes.${rule.scope}`)}</span>
                        ) : null}
                        {rule.department ? <span className="block text-xs text-muted">{rule.department}</span> : null}
                        {rule.job_id ? (
                          <span className="block text-xs text-muted">{jobTitle.get(rule.job_id) ?? rule.job_id}</span>
                        ) : null}
                        {rule.id === p.default_rule_id ? (
                          <Badge tone="product" className="mt-1">
                            {rules("default")}
                          </Badge>
                        ) : null}
                      </TD>
                      <TD mobileLabel={rules("amount")} className="tabular font-medium">
                        {f.money(rule.amount)}
                      </TD>
                      <TD mobileLabel={rules("probation")}>
                        {rule.requires_probation
                          ? rules("days", { days: f.number(rule.default_probation_days) })
                          : rules("noProbation")}
                      </TD>
                      <TD mobileLabel={rules("rewards")} className="tabular">
                        {f.number(rule.rewards ?? 0)}
                      </TD>
                      <TD mobileLabel={common("actions")}>
                        <div className="flex flex-wrap gap-1 sm:justify-end">
                          <FormDialog
                            trigger={common("edit")}
                            triggerVariant="ghost"
                            triggerSize="sm"
                            title={rules("edit")}
                            description={rules("editHint")}
                            action={updateRule}
                            fields={{ rule_id: rule.id, version: String(rule.version) }}
                            submitLabel={common("save")}
                          >
                            <TextField
                              name="amount_toman"
                              label={rules("amount")}
                              defaultValue={String(rule.amount.amount / 10)}
                              inputMode="decimal"
                              ltr
                            />
                            <RewardNote name="amount_toman" />
                            <TextField
                              name="default_probation_days"
                              label={rules("probationDays")}
                              defaultValue={String(rule.default_probation_days)}
                              inputMode="numeric"
                              ltr
                            />
                            <Toggle
                              name="requires_probation"
                              label={rules("requiresProbation")}
                              defaultChecked={rule.requires_probation}
                            />
                            <Toggle
                              name="both_employed_required"
                              label={rules("bothEmployed")}
                              defaultChecked={rule.both_employed_required}
                            />
                          </FormDialog>
                          {rule.id !== p.default_rule_id && !rule.rewards ? (
                            <ActionButton
                              action={deleteRule}
                              fields={{ rule_id: rule.id }}
                              variant="danger-ghost"
                              size="sm"
                              confirm={{ title: rules("deleteTitle"), label: common("delete"), tone: "danger" }}
                            >
                              {common("delete")}
                            </ActionButton>
                          ) : null}
                        </div>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle icon={<Settings2 aria-hidden />}>{t("settings")}</CardTitle>
              <CardDescription>{t("settingsHint")}</CardDescription>
            </CardHeader>
            <CardContent>
              <ActionForm action={updateProgram} className="flex flex-col gap-4">
                <input type="hidden" name="program_id" value={p.id} />
                <input type="hidden" name="version" value={p.version} />
                <ProgramFields values={p} />
                <SubmitButton className="self-end">{common("save")}</SubmitButton>
              </ActionForm>
            </CardContent>
          </Card>
        </div>
        <Card>
          <CardHeader>
            <CardTitle icon={<ShieldCheck aria-hidden />}>{t("acceptances")}</CardTitle>
            <CardDescription>
              {t("acceptancesHint", { accepted: f.number(accepted), total: f.number(acceptances.length) })}
            </CardDescription>
          </CardHeader>
          <CardContent className="px-0 sm:px-0">
            <Table aria-label={t("acceptances")}>
              <THead>
                <TR>
                  <TH>{t("member")}</TH>
                  <TH>{t("acceptedVersion")}</TH>
                  <TH>{t("acceptedAt")}</TH>
                </TR>
              </THead>
              <TBody>
                {acceptances.slice(0, 50).map((a) => (
                  <TR key={a.member_id}>
                    <TD mobileLabel={t("member")}>
                      <AppLink href={`/members/${a.member_id}`} className="hover:underline">
                        {a.name}
                      </AppLink>
                      {a.department ? <span className="block text-xs text-muted">{a.department}</span> : null}
                    </TD>
                    <TD mobileLabel={t("acceptedVersion")}>
                      {a.accepted_version ? (
                        <Badge tone={a.current ? "success" : "warning"}>{f.number(a.accepted_version)}</Badge>
                      ) : (
                        <Badge tone="neutral">{t("notAccepted")}</Badge>
                      )}
                    </TD>
                    <TD mobileLabel={t("acceptedAt")} className="text-muted">
                      {f.date(a.accepted_at)}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export default async function ProgramPage({ params }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Detail id={id} />
    </Suspense>
  );
}
