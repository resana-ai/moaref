# 13. Single-use link tokens are derived, not stored

- Status: accepted
- Date: 2026-10-22

## Context

Candidate invitations, candidate status pages and member invitations are links sent by SMS. The
worker sends the first message and a reminder 72 hours later, and both must carry the same link;
yet the database must not hold a usable token, and Kafka events must not carry one.

## Decision

A token is an HMAC of the row it opens (`kind`, tenant, row id and a stamp), keyed by a key derived
from `MOAREF_SECRET_KEY`. The database keeps only its hash; the worker re-derives the same token
when it sends. Changing the stamp (a resend, a decline, an expiry) retires the old link at once.

## Consequences

Nothing secret is stored or published, reminders need no extra state, and a leaked database dump
opens nothing. Rotating `MOAREF_SECRET_KEY` invalidates every open link, so rotation is scheduled
after invitations expire (14 days) or followed by a resend.
