# Moaref · AI agents

[Introduction](index.md) · [Features](features.md) · **AI agents** · [Interfaces](interfaces.md) · [Deployment](deployment.md) · [فارسی](../fa/agents.md)

Open referrals for one role. Set eligibility and the reward milestone, then preview the invitation an employee will share. Follow the first referral from receipt through review to a recorded reward decision.

<p align="center"><img src="../figures/ai.svg" alt="Request, assistant and review" width="496"></p>

## Try this request

> List the roles accepting referrals in Moaref. Show today’s reward and the end date of any active campaign for each role. Do not share a link.

Open Copilot and check the active account, product and workspace. Choose a record you can inspect yourself. If several records match, identify the intended one before continuing.

![Moaref](../../images/assistant-guide.png)

## Find roles open to referrals

```mermaid
sequenceDiagram
    actor Person
    participant Run as Workflow
    participant P0 as Moaref
    Person->>Run: moaref_roles
    Note over Person,Run: Check account, permissions and inputs
    Run->>P0: list_referable_jobs
    P0-->>Run: Result or request for review
    Run-->>Person: Inspect the record and any outstanding decision
```

The diagram follows the published workflow definition. A free-form model request can choose a different route. Read the inputs and tool order below before starting.

Match the referral to the correct job and program version. A hire and an approved reward have separate evidence. Resolve duplicates and appeals before preparing a payroll batch.

Open the program terms that applied on the referral date. Match the originating link and applicant before recording a reward. If two people claim the same referral, check the attribution history.

## Registered workflows

### Check job and referral channels

`channel_review` · `resana.hire_copilot` · Tool sequence

**Inputs** `job`

1. `kadr.list_jobs`
2. `moaref.list_referable_jobs`
3. `ahanroba.list_pools`

### Find roles open to referrals

`moaref_roles` · `resana.hire_copilot` · Tool sequence

**Inputs** `job`

1. `moaref.list_referable_jobs`

## Access and effects

<p align="center"><img src="../figures/access.svg" alt="Consent, scopes and restrictions" width="496"></p>

The list below describes registered tools. Product installation, consent, delegated scopes and the current role determine what a particular assistant can use. Direct product access and assistant access are checked separately.

`outward` × 7 · `read` × 38 · `write` × 13

For a proposed change, compare the destination, contents, subject and effect with the source. Decline a stale proposal. After approval, open the resulting record in the product. For external actions, check the separate delivery or acceptance receipt.

[Interface and permission inventory](interfaces.md)

## Connect a model in Core

Configure inference on the Core service. Supply the credential through the server's secret manager. Keep it out of the browser, repository, image and logs. Free routes depend on provider capacity and the models currently in its catalogue.

```dotenv
CORE_AI_FREE_MODELS_ONLY=true
CORE_AI_OPENROUTER_DATA_COLLECTION=deny
CORE_AI_TRACE_CONTENT=false
```

For OpenRouter, provide `CORE_AI_OPENROUTER_API_KEY` on the server. Use a synthetic record and inspect the selected route, usage, cost, result and run identifier. A guided workflow may complete entirely through tools. Look for the actual inference receipt to confirm a model call.

## When a run stops

| Symptom | Next check |
| --- | --- |
| Tool unavailable | Check installation, account, scope and consent in that order. |
| Waiting for a decision | Inspect the revision, the eligible reviewer and required votes. |
| Incomplete model response | Keep the original draft. Inspect the finish reason and route capacity. |
| Unknown outcome after retry | Read the run history and target record before submitting another change. |

Check the public share endpoint separately from the internal API. A referral may be visible while its reward is still awaiting a worker or review. Compare program version and event timestamps before reprocessing a batch.

[Introduction](index.md) · [Features](features.md) · **AI agents** · [Interfaces](interfaces.md) · [Deployment](deployment.md)
