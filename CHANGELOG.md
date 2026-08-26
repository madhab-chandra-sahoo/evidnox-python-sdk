# evidnox (Python) changelog

## 0.3.0 — 2026-08-27

- `client.shares`: secure client sharing — create (idempotent, returns
  the share URL exactly once), list, get, update, revoke. Needs the
  `evidence_share:read` / `evidence_share:write` API-key scopes.
- `client.retention.status()`: the organization's retention position.
- No breaking changes; all existing calls unchanged.

## 0.2.0 — 2026-08-25

- Signed-request support (`signing_secret`): per-key HMAC over
  `{t}.{METHOD}.{path}.{sha256(body)}`, rebuilt per retry attempt.

## 0.1.0 — 2026-08-24

- Initial release: evidence (idempotent create, get, list, verify,
  audit), certificates, proof packages (incl. verifiable archive),
  trip-evidence helpers, structured errors, safe retries.
