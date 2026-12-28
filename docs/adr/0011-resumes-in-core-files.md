# 11. Résumés live in Core's files service, not in a Moaref bucket

- Status: accepted
- Date: 2026-10-22

## Context

The doc keeps résumés in Moaref's own S3 bucket under a tenant key and sends them to Core for
parsing anyway. A bucket per product means another set of credentials, another lifecycle policy
and another place a malware scan must run.

## Decision

A candidate uploads straight to Core (`POST /platform/v1/files` returns a one-time upload URL);
Moaref keeps only the file id. Uploads that were never attached to a confirmed referral are held in
`pending_uploads` and purged after 24 hours (`purge-pending-uploads`); a referral is not delivered
before `core.file.scanned` says `clean`. Parsing (`documents/parse`) only pre-fills the form the
candidate confirms.

## Consequences

Moaref stores no file bytes, so its backups and DSR exports stay small, and one malware scanner and
one retention policy cover every product. Delivery to an ATS fetches a short-lived download link
from Core at send time; Core being down delays deliveries (they retry) but never loses a referral.
