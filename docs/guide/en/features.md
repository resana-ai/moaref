# Moaref · Features

[Introduction](index.md) · **Features** · [AI agents](agents.md) · [Interfaces](interfaces.md) · [Deployment](deployment.md) · [فارسی](../fa/features.md)

Open referrals for one role. Set eligibility and the reward milestone, then preview the invitation an employee will share. Follow the first referral from receipt through review to a recorded reward decision.

<p align="center"><img src="../figures/features.svg" alt="First task, feature index and AI assistant" width="496"></p>

| Guide | Before you start |
| --- | --- |
| [Define a referral program](features.md#topic-program-rules) | HR administrators open Programs with an agreed referral policy. |
| [Publish and accept terms](features.md#topic-program-terms) | An authorized administrator opens Programs → Program details → Terms. Referrers use the employee portal. |
| [Open a role for referrals](features.md#topic-referable-jobs) | Recruiters use Jobs after choosing the applicable program. |
| [Create a personal referral link](features.md#topic-share-link) | An eligible employee opens a job in the employee portal after accepting its terms. |
| [Refer someone directly](features.md#topic-direct-referral) | Employees open Refer in the portal when direct referrals are enabled, terms are accepted and daily capacity remains. |
| [Track hiring progress](features.md#topic-referral-pipeline) | Recruiters use Referrals or the referral board after a submission is received. |
| [Resolve competing claims](features.md#topic-review-queue) | Authorized HR reviewers open Review queue for duplicates, relationships and conflicts. |
| [Verify reward eligibility](features.md#topic-reward-triage) | HR uses the dashboard or Rewards → Due when the probation deadline arrives. |
| [Approve a reward](features.md#topic-reward-approval) | Designated approvers open the eligible item in Rewards. |
| [Export and reconcile payroll](features.md#topic-payroll-batch) | Payroll staff open Payroll with approved rewards and a mapping prepared in Settings → Payroll. |
| [Resolve an appeal](features.md#topic-appeals) | Employees start from My referrals or My rewards. Authorized HR reviewers open Appeals. |

![Moaref](../../images/workspace.png)

Moaref connects a program, a job and a referrer. Review the referral stage before checking reward eligibility. Saving a draft does not notify a candidate.

<a id="topic-program-rules"></a>

## Define a referral program

<p align="center"><img src="../figures/guide-program-rules.svg" alt="Define a referral program" width="496"></p>

HR administrators open Programs with an agreed referral policy.

### Steps

1. Create a program with a name and default reward in tomans.
2. Set the ownership period, probation requirements and exclusions.
3. Review the rules for referrers who leave the company.

### Worked example

The workshop sets a 180-day referral period, a 60-day probation period and a default reward of 5 million toman. HR compares two otherwise eligible referrals, one 170 days old and one 190 days old.

Only the 170-day referral falls within this window. Check the probation rule separately before treating a reward as due.

### Check the result

Publish the terms and activate the program before inviting employees to participate. Review job-specific rules separately.

> **Field note**
>
> Walk through one referral just before and one just after the ownership period ends. Specify how a later hire affects the reward before opening the program.

### Related API operations and tools

- [`POST /v1/programs`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fprograms)
- [`GET /v1/programs/{program_id}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D)
- [`GET /v1/programs/{program_id}/reward-rules`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Freward-rules)
- [`moaref.get_program`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_program)
- [`moaref.list_reward_rules`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.list_reward_rules)

[Interactive chapter](../../explore.html?lang=en#guide/program-rules) · [All features](features.md)

<a id="topic-program-terms"></a>

## Publish and accept terms

<p align="center"><img src="../figures/guide-program-terms.svg" alt="Publish and accept terms" width="496"></p>

An authorized administrator opens Programs → Program details → Terms. Referrers use the employee portal.

### Steps

1. Write the terms and a summary of changes.
2. Choose whether members must accept the new version, then publish.
3. Employees review the current text and confirm acceptance.

### Worked example

After a policy change, HR publishes version three of the workshop terms and requires members to accept again. Sina previously accepted version two.

Sina should see the current wording and its change summary. Check that his acceptance is recorded against version three before he shares a job.

### Check the result

The published version establishes which terms members see. If sharing is unavailable, check program status and acceptance of the current version.

> **Field note**
>
> If the reward or exclusions change, describe that change in the summary. Test which version an existing member is asked to accept.

### Related API operations and tools

- [`POST /v1/programs/{program_id}/terms`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Fterms)
- [`POST /v1/me/terms/accept`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fme%2Fterms%2Faccept)
- [`GET /v1/programs/{program_id}/acceptances`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Facceptances)
- [`moaref.get_program_terms`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_program_terms)

[Interactive chapter](../../explore.html?lang=en#guide/program-terms) · [All features](features.md)

<a id="topic-referable-jobs"></a>

## Open a role for referrals

<p align="center"><img src="../figures/guide-referable-jobs.svg" alt="Open a role for referrals" width="496"></p>

Recruiters use Jobs after choosing the applicable program.

### Steps

1. Create a job with its title, department, city and employment type.
2. Specify remote work, résumé requirements and any reward override.
3. Choose when to open it.

### Worked example

A precision machinist in Arak qualifies for a 7 million toman reward under a job-specific rule. The workshop’s default remains 5 million.

After opening the job, confirm an eligible member sees 7 million on its card. Check the job’s program and override if the default appears.

### Check the result

Open positions appear in the relevant employee program. If a job is missing, review its status, program and member eligibility.

> **Field note**
>
> A role-level reward can differ from the program default. Compare the amount on the job with the intended offer before sharing it.

### Related API operations and tools

- [`POST /v1/jobs`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fjobs)
- [`GET /v1/jobs/{job_id}/preview`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fjobs%2F%7Bjob_id%7D%2Fpreview)
- [`GET /v1/me/jobs`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fme%2Fjobs)
- [`moaref.get_job`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_job)
- [`moaref.list_referable_jobs`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.list_referable_jobs)

[Interactive chapter](../../explore.html?lang=en#guide/referable-jobs) · [All features](features.md)

<a id="topic-share-link"></a>

## Create a personal referral link

<p align="center"><img src="../figures/guide-share-link.svg" alt="Create a personal referral link" width="496"></p>

An eligible employee opens a job in the employee portal after accepting its terms.

### Steps

1. Check the role and reward.
2. Create a personal link, select the campaign if one applies and copy the link to share with the candidate.

### Worked example

Leila and Amir both share the Arak machinist opening. Leila wants her own link for the spring referral campaign.

Verify the campaign and role in Leila’s list of links. Copy her link from there. Creating the link leaves the hire and reward undecided.

### Check the result

The link carries referral attribution. Revoke an obsolete link from the portal. A shared link alone does not establish a hire or reward.

> **Field note**
>
> A teammate’s link carries their attribution. Generate the link from your own account for the exact job and campaign you want credited.

### Related API operations and tools

- [`GET /v1/me/jobs`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fme%2Fjobs)
- [`POST /v1/me/share-links`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fme%2Fshare-links)
- [`GET /v1/me/share-links`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fme%2Fshare-links)
- [`moaref.get_share_link`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=write+moaref.get_share_link)
- [`moaref.list_my_share_links`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.list_my_share_links)

[Interactive chapter](../../explore.html?lang=en#guide/share-link) · [All features](features.md)

<a id="topic-direct-referral"></a>

## Refer someone directly

<p align="center"><img src="../figures/guide-direct-referral.svg" alt="Refer someone directly" width="496"></p>

Employees open Refer in the portal when direct referrals are enabled, terms are accepted and daily capacity remains.

### Steps

1. Choose a job.
2. With the person’s permission, enter their name and mobile number and describe the relationship or recommendation.
3. Review the details before submitting.

### Worked example

With permission from her former teammate Reza, Mona selects Production Planner and explains that they worked together on weekly machine schedules.

Check Reza’s mobile number before submitting. Track his response under My referrals. A waiting invitation still needs his confirmation.

### Check the result

The candidate must confirm the invitation. Follow the status under My referrals and check remaining capacity before submitting another person.

> **Field note**
>
> Read back the mobile number before submitting. A transposed digit can associate the recommendation with the wrong person.

### Related API operations and tools

- [`POST /v1/me/referrals`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fme%2Freferrals)
- [`GET /v1/me/referrals/{referral_id}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fme%2Freferrals%2F%7Breferral_id%7D)
- [`moaref.refer_candidate`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=outward+moaref.refer_candidate)
- [`moaref.get_my_referrals`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_my_referrals)

[Interactive chapter](../../explore.html?lang=en#guide/direct-referral) · [All features](features.md)

<a id="topic-referral-pipeline"></a>

## Track hiring progress

<p align="center"><img src="../figures/guide-referral-pipeline.svg" alt="Track hiring progress" width="496"></p>

Recruiters use Referrals or the referral board after a submission is received.

### Steps

1. Find the candidate or job, open the referral and assign it to yourself.
2. Add a note and record the actual stage.
3. When recording a hire, check the hire date and probation end.

### Worked example

A new starter’s first day moves from 1 July to 8 July. The recruiter opens the existing referral and checks the replacement probation end date with HR.

Before evaluating the reward, compare the hire and probation dates in the referral history with the revised employment record.

### Check the result

The referral history reflects the decision. Check the linked reward and resolve any review flags before proceeding.

> **Field note**
>
> Probation may change after a revised start date. Reconcile both dates with the hire record before evaluating a reward.

### Related API operations and tools

- [`GET /v1/referrals/{referral_id}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Freferrals%2F%7Breferral_id%7D)
- [`POST /v1/referrals/{referral_id}/status`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Freferrals%2F%7Breferral_id%7D%2Fstatus)
- [`GET /v1/rewards`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Frewards)
- [`moaref.get_referral_timeline`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_referral_timeline)
- [`moaref.get_referral`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_referral)

[Interactive chapter](../../explore.html?lang=en#guide/referral-pipeline) · [All features](features.md)

<a id="topic-review-queue"></a>

## Resolve competing claims

<p align="center"><img src="../figures/guide-review-queue.svg" alt="Resolve competing claims" width="496"></p>

Authorized HR reviewers open Review queue for duplicates, relationships and conflicts.

### Steps

1. Open the flagged referral and compare the available evidence.
2. Select the appropriate decision, explain the reason and confirm.
3. Record a panel exclusion when the procedure calls for it.

### Worked example

Neda registered a referral on Monday and Bahram registered the same person on Tuesday. Both were confirmed inside the ownership window, but Bahram’s confirmation arrived first.

Use the earliest eligible registration, Neda’s Monday record. Explain both dates in the duplicate decision. Review any separate relationship flag on its own evidence.

### Check the result

The review resolves the selected issue. Other flags and reward holds require separate action. Keep the reason clear for any appeal.

> **Field note**
>
> Where two people claim the same referral, compare the original records and program terms. Explain which dated event determined the decision.

### Related API operations and tools

- [`GET /v1/review-queue`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Freview-queue)
- [`GET /v1/referrals/{referral_id}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Freferrals%2F%7Breferral_id%7D)
- [`POST /v1/referrals/{referral_id}/duplicate-decision`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Freferrals%2F%7Breferral_id%7D%2Fduplicate-decision)
- [`moaref.list_review_queue`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.list_review_queue)
- [`moaref.get_referral_timeline`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_referral_timeline)

[Interactive chapter](../../explore.html?lang=en#guide/review-queue) · [All features](features.md)

<a id="topic-reward-triage"></a>

## Verify reward eligibility

<p align="center"><img src="../figures/guide-reward-triage.svg" alt="Verify reward eligibility" width="496"></p>

HR uses the dashboard or Rewards → Due when the probation deadline arrives.

### Steps

1. Open the reward, compare the eligibility date with the employment record and confirm continued employment only after verification.
2. Check whether the program requires both people to remain employed.

### Worked example

Kian’s probation has ended, but his current employment status is missing from the HR record. His referrer’s reward appears in Due.

Place a hold with the missing evidence as the reason. Keep this reward out of payroll until continued employment has been verified.

### Check the result

Eligible rewards move to the approval process. Reviewers can place a hold with a reason when evidence is missing. Held rewards stay out of payroll.

> **Field note**
>
> An eligibility date alone does not confirm continued employment. Check the employment record for everyone covered by the rule.

### Related API operations and tools

- [`GET /v1/rewards/{reward_id}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Frewards%2F%7Breward_id%7D)
- [`POST /v1/rewards/{reward_id}/hold`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Frewards%2F%7Breward_id%7D%2Fhold)
- [`POST /v1/rewards/{reward_id}/confirm-employment`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Frewards%2F%7Breward_id%7D%2Fconfirm-employment)
- [`moaref.list_rewards`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.list_rewards)
- [`moaref.get_reward`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_reward)

[Interactive chapter](../../explore.html?lang=en#guide/reward-triage) · [All features](features.md)

<a id="topic-reward-approval"></a>

## Approve a reward

<p align="center"><img src="../figures/guide-reward-approval.svg" alt="Approve a reward" width="496"></p>

Designated approvers open the eligible item in Rewards.

### Steps

1. Compare the amount and eligibility date with the program and referral.
2. Review prior holds or corrections.
3. Approve or reject the reward and supply any requested reason.

### Worked example

A referral earned a 7 million toman reward before the machinist incentive changed to 6 million. The approver sees the earlier amount on the eligible reward.

Check the applicable terms and any recorded correction. If they support 7 million and no hold remains, the reviewer can approve that amount for payroll.

### Check the result

Approval makes the item available for payroll subject to holds. Review the timeline before editing or reversing an earlier decision.

> **Field note**
>
> If the amount differs from the current job, check the terms that applied when the referral was made and inspect any recorded correction.

### Related API operations and tools

- [`GET /v1/rewards/{reward_id}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Frewards%2F%7Breward_id%7D)
- [`GET /v1/programs/{program_id}/terms/{version}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fprograms%2F%7Bprogram_id%7D%2Fterms%2F%7Bversion%7D)
- [`POST /v1/rewards/{reward_id}/approve`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Frewards%2F%7Breward_id%7D%2Fapprove)
- [`moaref.get_reward`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_reward)
- [`moaref.get_program_terms`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_program_terms)

[Interactive chapter](../../explore.html?lang=en#guide/reward-approval) · [All features](features.md)

<a id="topic-payroll-batch"></a>

## Export and reconcile payroll

<p align="center"><img src="../figures/guide-payroll-batch.svg" alt="Export and reconcile payroll" width="496"></p>

Payroll staff open Payroll with approved rewards and a mapping prepared in Settings → Payroll.

### Steps

1. Create a batch for the pay period and select the mapping.
2. Review its lines, then export.
3. After actual payroll processing, select the unpaid exceptions before marking the remainder paid.

### Worked example

Payroll exported 12 rewards for the month. Its processing report lists failures for two lines in that batch.

Match the batch identifier and mark those two lines as unpaid exceptions. Only ten should be recorded as paid. Keep the failed lines for reconciliation.

### Check the result

Export locks the amounts. Reopening invalidates the previous file and requires a fresh export. Marking paid updates records and can notify referrers.

> **Field note**
>
> Keep the exported batch identifier with the payroll response. Match unpaid lines individually before recording the completed payments.

### Related API operations and tools

- [`GET /v1/payroll-batches/{batch_id}`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fpayroll-batches%2F%7Bbatch_id%7D)
- [`POST /v1/payroll-batches/{batch_id}/export`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fpayroll-batches%2F%7Bbatch_id%7D%2Fexport)
- [`POST /v1/payroll-batches/{batch_id}/mark-paid`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fpayroll-batches%2F%7Bbatch_id%7D%2Fmark-paid)
- [`moaref.list_payroll_batches`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.list_payroll_batches)

[Interactive chapter](../../explore.html?lang=en#guide/payroll-batch) · [All features](features.md)

<a id="topic-appeals"></a>

## Resolve an appeal

<p align="center"><img src="../figures/guide-appeals.svg" alt="Resolve an appeal" width="496"></p>

Employees start from My referrals or My rewards. Authorized HR reviewers open Appeals.

### Steps

1. Describe the disputed attribution, rejection or amount and file the appeal.
2. The reviewer opens the linked record, checks the evidence and records a decision and reason.

### Worked example

Sara expected the job-specific reward of 7 million toman and sees 5 million. She appeals with the role, registration date and a reference to the original terms.

The reviewer should explain which rule governs the 2 million difference. Verify any correction on Sara’s reward before the next payroll export.

### Check the result

The outcome can be explained to the referrer. Check any affected reward before the next payroll export.

> **Field note**
>
> Give the reviewer a specific date, record and disputed amount. Include only the personal details needed to decide this appeal.

### Related API operations and tools

- [`POST /v1/me/appeals`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fme%2Fappeals)
- [`GET /v1/appeals`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=get+%2Fv1%2Fappeals)
- [`POST /v1/appeals/{appeal_id}/decide`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=api&item=post+%2Fv1%2Fappeals%2F%7Bappeal_id%7D%2Fdecide)
- [`moaref.list_appeals`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.list_appeals)
- [`moaref.get_reward`](../../../apps/web/public/reference/index.html?lang=en&product=moaref&section=tools&item=read+moaref.get_reward)

[Interactive chapter](../../explore.html?lang=en#guide/appeals) · [All features](features.md)

[Introduction](index.md) · **Features** · [AI agents](agents.md) · [Interfaces](interfaces.md) · [Deployment](deployment.md)
