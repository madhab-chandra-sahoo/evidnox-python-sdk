"""The /developers/quickstart chain through the SDK, against a real API.

    EVIDNOX_API_KEY=evx_test_… EVIDNOX_ORG_ID=… EVIDNOX_PROJECT_ID=… \
    EVIDNOX_TYPE_ID=… EVIDNOX_BASE_URL=http://localhost:8000/api/v1 \
    python examples/quickstart.py
"""

import os

from evidnox import Evidnox

client = Evidnox(
    os.environ["EVIDNOX_API_KEY"],
    os.environ["EVIDNOX_ORG_ID"],
    base_url=os.environ.get("EVIDNOX_BASE_URL", "https://evidnox.com/api/v1"),
)

record = client.evidence.create(
    project_id=os.environ["EVIDNOX_PROJECT_ID"],
    evidence_type_id=os.environ["EVIDNOX_TYPE_ID"],
    title="SDK quickstart — order 8812",
    event_type="service.completed",
    payload={"order": "8812", "filters_replaced": 2},
    idempotency_key="sdk-quickstart-order-8812",
)
print("created:", record.public_id, record.status, "payload_hash:", (record.payload_hash or "")[:16])

replay = client.evidence.create(
    project_id=os.environ["EVIDNOX_PROJECT_ID"],
    evidence_type_id=os.environ["EVIDNOX_TYPE_ID"],
    title="SDK quickstart — order 8812",
    event_type="service.completed",
    payload={"order": "8812", "filters_replaced": 2},
    idempotency_key="sdk-quickstart-order-8812",
)
print("idempotent replay:", "same record" if replay.id == record.id else "DIFFERENT RECORD (bug!)")

run = client.evidence.verify(record.id)
print("verification:", run.resulting_status)
for result in run.results:
    print(f"  {result.rule_name:24s} {result.status:14s} {result.reason}")

events = client.evidence.audit(record.id)
print("audit events:", [e["event_type"] for e in events])
