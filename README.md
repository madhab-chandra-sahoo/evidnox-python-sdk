# evidnox — Python SDK

The Evidence API: turn an event into a verifiable evidence record.

```python
from evidnox import Evidnox

client = Evidnox(api_key="evx_test_…", organization_id="…")

record = client.evidence.create(
    project_id="…", evidence_type_id="…",
    title="Site visit — order 8812",
    event_type="service.completed",
    payload={"order": "8812", "filters_replaced": 2},
    idempotency_key="order-8812-visit-1",   # reuse YOUR key to make retries safe
)
run = client.evidence.verify(record.id)
for result in run.results:
    print(result.rule_name, result.status, result.reason)
```

## Install

Registry publication (PyPI) is pending; install straight from GitHub:

```bash
pip install "evidnox @ git+https://github.com/madhab-chandra-sahoo/evidnox-python-sdk.git@v0.3.0"
```


- One dependency (`httpx`); Python 3.10+.
- Structured exceptions carrying the API's stable error `code` and
  `request_id` (`docs/api.md`) — branch on class/code, never message text.
- Retries only where safe: network errors and 429, on GETs and on POSTs
  that carry an Idempotency-Key.
- Verification is deterministic and explained — a `VerificationRun` is a
  status plus per-rule reasons, never a bare confidence number.
- Trip helpers ingest evidence about trips **your** system operates;
  there is no booking/dispatch/routing client here by design.
- Signed source requests (0.2.0): if your key has request signing
  enabled, pass `signing_secret="evx_sig_…"` and every request is
  HMAC-signed automatically (timestamp, method, path+query, body).

Docs: https://evidnox.com/developers/quickstart · conventions: `docs/api.md`.

---

This repository is published from the Evidnox monorepo's `sdk/python`
tree; the SDK contract shared with the PHP and Node SDKs lives there
(`docs/developers/sdk-contract.md`). Issues and pull requests are
welcome here. Sibling SDKs: [PHP](https://github.com/madhab-chandra-sahoo/evidnox-php-sdk) ·
[Node.js](https://github.com/madhab-chandra-sahoo/evidnox-node-sdk).
