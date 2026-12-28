# 14. Demo data goes through the API

- Status: accepted (revised 2026-12-08: through Resana Core and from outside the API)
- Date: 2026-10-22

## Context

Screenshots, GIFs and e2e tests need a believable story: links shared on Bale and Telegram, friends
applying, a hire whose reward was paid in last month's payroll, one waiting for the approver, a
family referral flagged for a conflict of interest.

## Decision

`make seed-demo` (`scripts/seed_demo.py`) drives the running compose stack from outside, as people
would: the demo people sign up on Resana Core's pages with the codes Mailpit receives, the owner
creates the organisation, installs Moaref and invites the staff, Resana operations moves it to a
plan in Core's console, and the people being referred verify their mobile with the code Core
texts them. Then everyone signs in with the web app's authorization-code flow (PKCE) and uses
Moaref's public API: employees join with the invitation Core texted them, friends open the
personal links on moaref-share and apply, candidates confirm with the link Core texted them (each
from their own address, so the public rate limits hold), and the background work is the worker's.

Nothing is written to a database directly, so the seed cannot spread a story over the weeks it
would really take: every referral is dated today. Start dates are typed the way HR records a hire
after the fact, so the rewards stand at every stage (paid, waiting for the approver, in probation);
reports leave a start date before the referral out of "days to hire". The seed is idempotent
(people sign in instead of signing up; an organisation with a programme is left alone), and
`--env <person>` prints that person's token and organisation (`make token`).

## Consequences

The demo can never show a state the product and Resana Core cannot reach; changing an endpoint
breaks the seed, and the e2e job (which runs it before Playwright) fails first.
