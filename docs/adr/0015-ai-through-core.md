# 15. AI drafts come from Resana Core's AI layer, and rules decide what is shown

- Status: accepted
- Date: 2026-12-08

## Context

Moaref is deliberately low-AI (product doc §7). Its value is in transparent rules, consent and
follow-up, not in prediction. It does not score or rank referred candidates. It does not predict
the "quality" of a referral or a referrer, and it does not suggest people from an employee's
contacts. Only two texts may be drafted: the short message an employee sends with their link
(`prompts/moaref/share_message`) and the announcement HR sends for a campaign
(`prompts/moaref/campaign_announcement`). Both are drafted only from facts Moaref has recorded,
and a person edits them before they go out.

Until now Moaref had its own model router: an OpenRouter key, lists of free models, a daily call
budget per organisation and PII masking. Resana Core now provides an AI layer that every product
uses. It holds the provider keys, routes to free models (`fast`, `smart`, `reasoning`, `embed`)
with breakers and failover, masks personal data, keeps each organisation's AI budget, checks each
answer against the prompt's output schema, and records every call.

## Decision

- Moaref keeps no model router, provider, key or model list. `moaref_api/ai/router.py` and
  `masking.py` are gone, and so are the `MOAREF_AI_*` settings except `MOAREF_AI_ENABLED`.
- The two prompts are registered in Core with `PUT /platform/v1/ai/prompts/{id}`, carrying their
  system and user templates, output JSON Schema and route (`core.ai:write`). Core keeps one
  version per digest. A process registers each prompt once, and again if Core answers 404.
- Drafts run with `POST /platform/v1/ai/chat/completions {prompt_id, input, locale, org_id}`
  (`core.ai:use`), so the organisation's AI budget in Core pays for them. Registered prompts
  replace Core's OpenAI-compatible endpoint. The prompt text, schema and version then live in Core
  (`prompt_version` in each answer), and Core validates the output, not Moaref.
- Every draft has a ready-made text of the same shape (`moaref_api/domain/copy.py`). It is shown
  when drafts are off, Core's budget is spent (`CORE_AI_BUDGET_EXCEEDED`), no model is available
  (`CORE_AI_UNAVAILABLE`, or no answer within 45 seconds), or an answer does not fit its schema.
  The response's `reason` says which. No request ever waits on AI or fails because of it.
- Moaref checks every draft against the facts it sent before showing it. Drafts with any of the
  following are dropped and replaced with the ready-made text (`reason: rules`):
  - a number, amount or date that is not in the facts;
  - a link or contact detail;
  - a word about who a person is (age, gender, marital status, religion, ethnicity, nationality,
    disability, looks);
  - a missing job title;
  - more than 200 characters (share messages) or 500 (announcements).
- Nothing is sent or saved by a draft. An employee copies a message and sends it themselves, and HR
  puts the announcement into the campaign and saves it there. The drafts are rate-limited to 10 a
  minute per person on top of Core's budget, and the database transaction is closed before the
  model call.

## Consequences

- One place (Core) holds model keys, model choice, budgets and the audit of AI calls. Moaref's own
  configuration is a single on/off switch.
- Tests need no model. Against a Core without a key, every draft is the ready-made text, and the
  prompts still register and reach Core's gateway. The `llm` test (`-m llm`, `OPENROUTER_API_KEY`
  passed to the test Core) makes two real calls to free models and checks the drafts against the
  facts.
- Changing a prompt's text or schema registers a new version in Core on the next start. Releasing
  a prompt version against the evals in product doc §7 is Core's process.
