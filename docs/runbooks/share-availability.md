# Runbook: MoarefShareAvailability

**Alert:** `moaref-share` answers 5xx on share links, cards or QR codes and burns the 99.95% SLO
(Sloth burn-rate alert). These are the links employees post in Bale, Telegram and WhatsApp groups:
a broken link loses a friend who will not try twice.
**Severity:** `page` for fast burn, `ticket` for slow burn.

## 1. Look

- Grafana → _Moaref — service health_: `moaref_share_requests_total` by `route` and `status`,
  `moaref_share_redirects_total` by `kind` (redirect, preview, inactive), cards rendered.
- Logs (Loki): `{service_name="moaref-share"} | json | level=~"warning|error"` — look for
  `link_lookup_failed`, `link_lookup_status` and `click_flush_failed`.
- `kubectl -n moaref get pods,hpa -l app.kubernetes.io/component=share`

## 2. Common causes

| Symptom                              | Likely cause                               | Action                                                                                                                                                                                                 |
| ------------------------------------ | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 5xx on `/c/…png` only                | card rendering (fonts, memory)             | check OOMKilled pods; raise the memory limit in `values.yaml`; cards are cached by the CDN, so most traffic never reaches us                                                                           |
| 5xx after a release                  | regression                                 | `kubectl argo rollouts abort moaref-share -n moaref`, or promote the previous chart version in `gitops`                                                                                                |
| `link_lookup_failed` everywhere      | API down or the internal token was rotated | redirects keep working from the 60 s cache and then send people to `/apply/{code}`; fix the API (see api-availability) or re-sync `MOAREF_SHARE_INTERNAL_TOKEN` with the API's `MOAREF_INTERNAL_TOKEN` |
| 429s climbing, 5xx flat              | a link is being hammered                   | expected: 60 redirects per minute per visitor and link; HR sees the pattern flag; nothing to do unless it is a real campaign                                                                           |
| `click_flush_failed`, buffer growing | API or PostgreSQL unreachable              | redirects are unaffected; the Valkey list keeps up to 100k events and flushes when the API is back                                                                                                     |

## 3. Recover and follow up

1. Mitigate first (rollback, scale up: the HPA scales on requests, so a manual
   `kubectl scale` is safe while you investigate).
2. Check that the click buffer drained: `valkey-cli LLEN moaref-share:clicks` returns to near 0.
3. For every `page`, a blameless postmortem in `docs/postmortems/` within 5 working days.
