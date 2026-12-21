import { AiTag } from "@resana/ui/ai";
import { Alert } from "@resana/ui/alert";
import { Badge } from "@resana/ui/badge";
import { Button } from "@resana/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@resana/ui/card";
import { PageHeader } from "@resana/ui/page-header";
import { Skeleton } from "@resana/ui/skeleton";
import { Timeline, type TimelineItem } from "@resana/ui/timeline";
import {
  Clock,
  FileText,
  Gift,
  NotebookPen,
  RotateCcw,
  Send,
  ShieldCheck,
  TriangleAlert,
  UserCheck,
  UserRound,
} from "lucide-react";
import { getLocale, getTranslations, setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { ActionButton, ActionForm, SubmitButton } from "@/components/action-form";
import { AppLink } from "@/components/app-link";
import { SelectField, TextareaField } from "@/components/fields";
import { FormDialog } from "@/components/form-dialog";
import { PageInsight, PageSort } from "@/components/page-ai";
import { FlagBadges, StatusBadge } from "@/components/status";
import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/server";
import { formatter } from "@/lib/format";
import { isProgramAdmin, isRecruiter } from "@/lib/roles";
import { getMe } from "@/lib/session";
import {
  addNote,
  assignToMe,
  changeStatus,
  decideDuplicate,
  recordPanelExclusion,
  resendInvite,
  reviewConflict,
  reviewRelationship,
  undoStatus,
} from "../actions";
import { StatusFields } from "./status-fields";

type Props = { searchParams: Promise<{ from?: string }>; params: Promise<{ locale: string; id: string }> };

interface Candidate {
  name?: string | null;
  mobile?: string | null;
  email?: string | null;
  anonymized?: boolean;
}
interface History {
  from: string | null;
  to: string;
  source: string;
  actor?: string | null;
  reason?: string | null;
  undone?: boolean;
  at: string;
}
interface Conflict {
  flags: string[];
  review_state: string;
  review_reason?: string | null;
  panel_exclusion?: string | null;
  blocks_progress: boolean;
}

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "referral" });
  return { title: t("title") };
}

async function Notes({ id }: { id: string }) {
  const t = await getTranslations("referral");
  const f = formatter(await getLocale());
  const notes = unwrap(
    await (await api()).GET("/v1/referrals/{referral_id}/notes", { params: { path: { referral_id: id } } }),
  );
  const fa = f.locale === "fa";
  return (
    <Card>
      <CardHeader>
        <CardTitle icon={<NotebookPen aria-hidden />}>{t("notes")}</CardTitle>
        <CardDescription>{t("notesHint")}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {notes.length ? (
          <PageSort
            locale={f.locale}
            surface="referral_notes"
            items={notes.map((note) => ({ id: note.id, text: note.body }))}
            instruction="Each item is a recruiter's note on an employee referral. Say what kind of note it is."
            options={[
              {
                value: "positive_signal",
                title: fa ? "نشانه‌ی مثبت" : "Positive signal",
                description: "Evidence in favour of the candidate",
                tone: "good",
              },
              {
                value: "concern",
                title: fa ? "نگرانی" : "Concern",
                description: "A doubt, a risk or a conflict of interest",
                tone: "risk",
              },
              {
                value: "next_step",
                title: fa ? "قدم بعدی" : "Next step",
                description: "A task or follow-up somebody has to do",
                tone: "warn",
              },
              {
                value: "context",
                title: fa ? "توضیح" : "Context",
                description: "Neutral background information",
              },
            ]}
          >
            <ul className="flex flex-col gap-3">
              {notes.map((note) => (
                <li key={note.id} className="rounded-control bg-surface-2 p-3 text-sm">
                  <p className="whitespace-pre-wrap">{note.body}</p>
                  <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                    {f.dateTime(note.created_at)} <AiTag id={note.id} />
                  </p>
                </li>
              ))}
            </ul>
          </PageSort>
        ) : (
          <p className="text-sm text-muted">{t("noNotes")}</p>
        )}
        <ActionForm action={addNote} reset className="flex flex-col gap-2">
          <input type="hidden" name="referral_id" value={id} />
          <TextareaField name="body" label={t("newNote")} rows={3} required maxLength={2000} />
          <SubmitButton variant="outline" size="sm" className="self-end">
            {t("addNote")}
          </SubmitButton>
        </ActionForm>
      </CardContent>
    </Card>
  );
}

async function Detail({ id, query }: { id: string; query: Props["searchParams"] }) {
  const board = (await query).from === "board";
  const list = await getTranslations("referrals");
  const t = await getTranslations("referral");
  const status = await getTranslations("status.referral");
  const relation = await getTranslations("status.relationship");
  const common = await getTranslations("common");
  const f = formatter(await getLocale());
  const me = await getMe();
  const r = unwrap(await (await api()).GET("/v1/referrals/{referral_id}", { params: { path: { referral_id: id } } }));
  const candidate = r.candidate as Candidate;
  const referrer = r.referrer as { member_id: string; name: string } | null;
  const rel = r.relationship as { kind?: string | null; candidate_flagged?: boolean; reviewed?: unknown } | null;
  const ats = r.ats as { kind?: string; state?: string; synced_at?: string | null } | null;
  const conflict = r.conflict as Conflict | null;
  const reward = r.reward as { id: string; status: string; amount: { amount: number }; eligible_at: string } | null;
  const history = r.history as unknown as History[];
  const extraction = r.extraction as Record<string, unknown> | null;
  const recruiter = me ? isRecruiter(me) : false;
  const admin = me ? isProgramAdmin(me) : false;
  const hidden = { referral_id: r.id };
  const final = ["hired", "not_selected", "withdrawn", "declined", "expired", "duplicate"].includes(r.status);

  const timeline: TimelineItem[] = history
    .slice()
    .reverse()
    .map((h, i) => ({
      id: `${h.at}-${i}`,
      title: h.from ? t("moved", { from: status(h.from), to: status(h.to) }) : status(h.to),
      description: [t(`source.${h.source}`), h.reason, h.undone ? t("undoneLabel") : null].filter(Boolean).join(" · "),
      time: f.dateTime(h.at),
      datetime: h.at,
      tone: h.undone ? "default" : h.to === "hired" ? "success" : h.to === "not_selected" ? "danger" : "product",
    }));

  return (
    <>
      <PageHeader
        renderLink={(crumb, label) => (
          <AppLink className="inline-flex min-h-11 items-center hover:underline" href={crumb.href}>
            {label}
          </AppLink>
        )}
        breadcrumbs={[
          board
            ? { label: list("boardTitle"), href: "/referrals/board" }
            : { label: t("breadcrumb"), href: "/referrals" },
          { label: candidate.name ?? t("anonymous") },
        ]}
        title={candidate.name ?? t("anonymous")}
        description={t("forJob", { job: r.job.title })}
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge kind="referral" value={r.status} />
            <Badge tone="neutral">{t(`mode.${r.mode}`)}</Badge>
            <FlagBadges flags={r.flags} />
            <span className="text-xs text-muted">{t("daysInStatus", { days: f.number(r.days_in_status) })}</span>
          </div>
        }
        actions={
          recruiter ? (
            <>
              {r.can_undo ? (
                <ActionButton action={undoStatus} fields={hidden} variant="ghost">
                  <RotateCcw /> {t("undo")}
                </ActionButton>
              ) : null}
              {r.status === "pending_candidate" ? (
                <ActionButton action={resendInvite} fields={hidden} variant="outline">
                  <Send /> {t("resend")}
                </ActionButton>
              ) : null}
              {!r.review_owner_user_id && me ? (
                <ActionButton action={assignToMe} fields={{ ...hidden, user_id: me.id }} variant="outline">
                  <UserCheck /> {t("assignMe")}
                </ActionButton>
              ) : null}
              {r.has_resume ? (
                <Button asChild variant="outline">
                  {/* a 60-second link, audited on every view */}
                  <a href={`/api/referrals/${r.id}/resume`} target="_blank" rel="noopener">
                    <FileText /> {t("resume")}
                  </a>
                </Button>
              ) : null}
              {!final && r.status !== "pending_candidate" ? (
                <FormDialog
                  trigger={t("changeStatus")}
                  triggerVariant="primary"
                  title={t("statusDialog.title")}
                  description={t("statusDialog.description")}
                  action={changeStatus}
                  fields={hidden}
                  submitLabel={common("save")}
                >
                  <StatusFields current={r.status} />
                </FormDialog>
              ) : null}
            </>
          ) : null
        }
      />

      {conflict?.blocks_progress ? (
        <Alert tone="warning" title={t("blockedTitle")} className="mb-6">
          {t("blockedBody")}
        </Alert>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-6">
          <PageInsight
            locale={f.locale}
            surface="referral"
            task="suggest"
            title={t("forJob", { job: r.job.title })}
            heading={f.locale === "fa" ? "برداشت هوش مصنوعی از این معرفی" : "AI read of this referral"}
            instruction="Say where this referral stands, what could hold it up, and the next step for the recruiter. Never judge the person."
            context={{
              status: status(r.status),
              days_in_this_status: r.days_in_status,
              job: r.job.title,
              how_it_came_in: t(`mode.${r.mode}`),
              flags: r.flags,
              relationship_declared: rel?.kind ?? null,
              relationship_flagged_by_candidate: Boolean(rel?.candidate_flagged),
              conflict_blocks_progress: Boolean(conflict?.blocks_progress),
              ats_state: ats?.state ?? null,
              reward: reward ? { status: reward.status, eligible_at: reward.eligible_at } : null,
              has_resume: r.has_resume,
              has_owner: Boolean(r.review_owner_user_id),
              history: history.slice(-6).map((h) => ({ to: status(h.to), at: h.at, undone: Boolean(h.undone) })),
            }}
          />
          <Card>
            <CardHeader>
              <CardTitle icon={<UserRound aria-hidden />}>{t("candidate")}</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
                <div>
                  <dt className="text-muted">{t("name")}</dt>
                  <dd className="font-medium">{candidate.name ?? t("anonymous")}</dd>
                </div>
                {candidate.mobile ? (
                  <div>
                    <dt className="text-muted">{t("mobile")}</dt>
                    <dd className="tabular font-medium" dir="ltr">
                      {candidate.mobile}
                    </dd>
                  </div>
                ) : null}
                {candidate.email ? (
                  <div>
                    <dt className="text-muted">{t("email")}</dt>
                    <dd className="font-medium" dir="ltr">
                      {candidate.email}
                    </dd>
                  </div>
                ) : null}
                <div>
                  <dt className="text-muted">{t("referredAt")}</dt>
                  <dd>{f.dateTime(r.referred_at)}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t("confirmedAt")}</dt>
                  <dd>{f.dateTime(r.confirmed_at)}</dd>
                </div>
                {r.hire_date ? (
                  <div>
                    <dt className="text-muted">{t("hireDate")}</dt>
                    <dd>{f.date(r.hire_date)}</dd>
                  </div>
                ) : null}
              </dl>
              {extraction && Object.keys(extraction).length ? (
                <div className="mt-5 rounded-control border border-line p-4">
                  <p className="mb-2 flex items-center gap-2 text-sm font-medium">
                    <Badge tone="ai">{t("aiBadge")}</Badge> {t("extraction")}
                  </p>
                  <dl className="grid gap-2 text-sm sm:grid-cols-2">
                    {Object.entries(extraction)
                      .filter(([, v]) => v !== null && v !== "" && typeof v !== "object")
                      .slice(0, 8)
                      .map(([k, v]) => (
                        <div key={k}>
                          <dt className="text-muted">{t.has(`fields.${k}`) ? t(`fields.${k}`) : k}</dt>
                          <dd>{String(v)}</dd>
                        </div>
                      ))}
                  </dl>
                  <p className="mt-2 text-xs text-muted">{t("aiHint")}</p>
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle icon={<Clock aria-hidden />}>{t("history")}</CardTitle>
            </CardHeader>
            <CardContent>
              <Timeline items={timeline} />
            </CardContent>
          </Card>

          {recruiter ? (
            <Suspense fallback={<Skeleton className="h-40" />}>
              <Notes id={r.id} />
            </Suspense>
          ) : null}
        </div>

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle icon={<UserRound aria-hidden />}>{t("referrer")}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              {referrer ? (
                <AppLink href={`/members/${referrer.member_id}`} className="font-medium hover:underline">
                  {referrer.name}
                </AppLink>
              ) : (
                <p className="text-muted">{t("referrerHidden")}</p>
              )}
              {rel?.kind ? (
                <p>
                  {t("relationship")}: <strong>{relation.has(rel.kind) ? relation(rel.kind) : rel.kind}</strong>
                </p>
              ) : (
                <p className="text-muted">{t("noRelationship")}</p>
              )}
              {rel?.candidate_flagged ? (
                <Alert tone="warning" title={t("relationshipFlagged")}>
                  {admin ? (
                    <FormDialog
                      trigger={t("review")}
                      triggerSize="sm"
                      title={t("relationshipReview")}
                      action={reviewRelationship}
                      fields={hidden}
                      submitLabel={common("save")}
                    >
                      <SelectField
                        name="decision"
                        label={t("decision")}
                        options={[
                          { value: "confirmed", label: t("relationshipConfirmed") },
                          { value: "dismissed", label: t("relationshipDismissed") },
                        ]}
                      />
                      <TextareaField name="reason" label={common("reason")} required minLength={3} rows={3} />
                    </FormDialog>
                  ) : null}
                </Alert>
              ) : null}
              {r.endorsement ? (
                <blockquote className="border-s-2 border-product ps-3 text-muted">{r.endorsement}</blockquote>
              ) : null}
            </CardContent>
          </Card>

          {conflict ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<ShieldCheck aria-hidden />}>{t("conflict")}</CardTitle>
                <CardDescription>{t("conflictHint")}</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-3 text-sm">
                <FlagBadges flags={conflict.flags} />
                <p>
                  {t("reviewState")}: <strong>{t(`conflictState.${conflict.review_state}`)}</strong>
                </p>
                <p>
                  {t("panelExclusion")}:{" "}
                  <strong>
                    {conflict.panel_exclusion ? t(`exclusion.${conflict.panel_exclusion}`) : t("exclusion.pending")}
                  </strong>
                </p>
                {admin && conflict.review_state === "pending" ? (
                  <FormDialog
                    trigger={t("reviewConflict")}
                    triggerSize="sm"
                    title={t("reviewConflict")}
                    description={t("conflictReviewHint")}
                    action={reviewConflict}
                    fields={hidden}
                    submitLabel={common("save")}
                  >
                    <SelectField
                      name="decision"
                      label={t("decision")}
                      options={[
                        { value: "confirmed", label: t("conflictConfirmed") },
                        { value: "dismissed", label: t("conflictDismissed") },
                      ]}
                    />
                    <TextareaField name="reason" label={common("reason")} required minLength={3} rows={3} />
                  </FormDialog>
                ) : null}
                {recruiter && conflict.flags.length && !conflict.panel_exclusion ? (
                  <FormDialog
                    trigger={t("recordExclusion")}
                    triggerSize="sm"
                    title={t("recordExclusion")}
                    description={t("exclusionHint")}
                    action={recordPanelExclusion}
                    fields={hidden}
                    submitLabel={common("save")}
                  >
                    <SelectField
                      name="method"
                      label={t("method")}
                      options={(["hr_confirmed", "program_attested", "ats_enforced"] as const).map((m) => ({
                        value: m,
                        label: t(`exclusion.${m}`),
                      }))}
                    />
                    <TextareaField name="note" label={common("note")} optional rows={2} />
                  </FormDialog>
                ) : null}
              </CardContent>
            </Card>
          ) : null}

          {r.duplicate_state === "suggested" && admin ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<TriangleAlert aria-hidden />}>{t("duplicate")}</CardTitle>
                <CardDescription>{t("duplicateHint")}</CardDescription>
              </CardHeader>
              <CardContent>
                <FormDialog
                  trigger={t("decide")}
                  triggerVariant="product"
                  title={t("duplicate")}
                  description={t("duplicateDialogHint")}
                  action={decideDuplicate}
                  fields={hidden}
                  submitLabel={common("save")}
                >
                  <SelectField
                    name="outcome"
                    label={t("outcome")}
                    options={(["duplicate", "not_duplicate", "credit_this"] as const).map((o) => ({
                      value: o,
                      label: t(`outcomes.${o}`),
                    }))}
                  />
                  <TextareaField
                    name="reason"
                    label={common("reason")}
                    hint={t("reasonMin")}
                    required
                    minLength={20}
                    rows={3}
                  />
                </FormDialog>
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardHeader>
              <CardTitle icon={<Send aria-hidden />}>{t("sync")}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-2 text-sm">
              {ats ? (
                <>
                  <p>
                    {t("destination")}:{" "}
                    <strong>{t.has(`destinations.${ats.kind}`) ? t(`destinations.${ats.kind}`) : ats.kind}</strong>
                  </p>
                  <StatusBadge kind="delivery" value={ats.state} />
                  {ats.synced_at ? (
                    <p className="text-muted">{t("syncedAt", { at: f.dateTime(ats.synced_at) })}</p>
                  ) : null}
                </>
              ) : (
                <p className="text-muted">{t("notSynced")}</p>
              )}
            </CardContent>
          </Card>

          {reward ? (
            <Card>
              <CardHeader>
                <CardTitle icon={<Gift aria-hidden />}>{t("reward")}</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col items-start gap-2 text-sm">
                <p className="text-xl font-bold">{f.money(reward.amount)}</p>
                <StatusBadge kind="reward" value={reward.status} />
                <p className="text-muted">{t("eligibleAt", { date: f.date(reward.eligible_at) })}</p>
                <AppLink href={`/rewards/${reward.id}`} className="text-accent hover:underline">
                  {t("openReward")}
                </AppLink>
              </CardContent>
            </Card>
          ) : null}
        </div>
      </div>
    </>
  );
}

export default async function ReferralPage({ params, searchParams }: Props) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Detail id={id} query={searchParams} />
    </Suspense>
  );
}
