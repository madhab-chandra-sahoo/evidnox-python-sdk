"""SDK unit tests over httpx.MockTransport — no network, no server."""

import json

import httpx
import pytest

from evidnox import Evidnox, NotFoundError, PlanLimitError, RateLimitedError, ValidationError


def make_client(handler):  # type: ignore[no-untyped-def]
    return Evidnox(
        "evx_test_k", "org-1", base_url="https://api.test/api/v1", transport=httpx.MockTransport(handler)
    )


def test_create_sends_auth_idempotency_and_parses_typed_model() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        assert request.url.path == "/api/v1/evidence"
        return httpx.Response(
            201,
            json={
                "id": "e1",
                "public_id": "EVX-ACME-2026-000001",
                "title": "T",
                "status": "DRAFT",
                "payload_hash": "ab" * 32,
                "event_type": "x.y",
                "created_at": "2026-08-24T00:00:00Z",
                "a_future_field": {"the_sdk": "must tolerate additive fields"},
            },
        )

    with make_client(handler) as client:
        record = client.evidence.create(
            project_id="p", evidence_type_id="t", title="T", payload={"k": 1}, idempotency_key="my-key"
        )
    assert record.public_id == "EVX-ACME-2026-000001"
    assert record.payload_hash == "ab" * 32
    assert record.raw["a_future_field"]["the_sdk"] == "must tolerate additive fields"
    assert seen["headers"]["x-api-key"] == "evx_test_k"
    assert seen["headers"]["x-organization-id"] == "org-1"
    assert seen["headers"]["idempotency-key"] == "my-key"
    assert seen["body"]["source"] == "api"


def test_create_generates_an_idempotency_key_when_omitted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["idempotency-key"].startswith("evidnox-py-")
        return httpx.Response(201, json={"id": "e", "public_id": "E", "title": "T", "status": "DRAFT"})

    with make_client(handler) as client:
        client.evidence.create(project_id="p", evidence_type_id="t", title="T")


def test_errors_map_to_typed_exceptions_with_codes() -> None:
    responses = iter(
        [
            httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "Evidence not found", "request_id": "r1"}}),
            httpx.Response(402, json={"error": {"code": "PLAN_LIMIT_EXCEEDED", "message": "limit", "request_id": "r2"}}),
            httpx.Response(422, json={"detail": [{"loc": ["body", "title"], "msg": "Field required"}]}),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return next(responses)

    with make_client(handler) as client:
        with pytest.raises(NotFoundError) as e1:
            client.evidence.get("nope")
        assert e1.value.code == "NOT_FOUND" and e1.value.request_id == "r1"
        with pytest.raises(PlanLimitError) as e2:
            client.evidence.get("x")
        assert e2.value.status == 402
        with pytest.raises(ValidationError) as e3:
            client.evidence.get("y")
        assert "Field required" in e3.value.message


def test_429_is_retried_on_gets_and_raises_when_exhausted(monkeypatch: pytest.MonkeyPatch) -> None:
    import evidnox.client as client_mod

    monkeypatch.setattr(client_mod.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": {"code": "RATE_LIMITED", "message": "slow down"}})
        return httpx.Response(200, json={"id": "e", "public_id": "E", "title": "T", "status": "DRAFT"})

    with make_client(handler) as client:
        assert client.evidence.get("e").id == "e"
    assert calls["n"] == 3

    calls["n"] = 0

    def always_429(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429, json={"error": {"code": "RATE_LIMITED", "message": "slow down"}})

    with make_client(always_429) as client, pytest.raises(RateLimitedError):
        client.evidence.get("e")
    assert calls["n"] == 4  # initial + 3 retries


def test_plain_posts_are_never_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    import evidnox.client as client_mod

    monkeypatch.setattr(client_mod.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429, json={"error": {"code": "RATE_LIMITED", "message": "x"}})

    with make_client(handler) as client, pytest.raises(RateLimitedError):
        client.evidence.verify("e1")  # POST without an idempotency key
    assert calls["n"] == 1


def test_verification_run_is_explained_not_a_bare_score() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            201,
            json={
                "resulting_status": "REQUIRES_REVIEW",
                "verification_score": 60,
                "results": [{"rule_name": "required_evidence", "status": "FAIL", "reason": "No files uploaded."}],
            },
        )

    with make_client(handler) as client:
        run = client.evidence.verify("e1")
    assert run.resulting_status == "REQUIRES_REVIEW"
    assert run.results[0].reason == "No files uploaded."


def test_signing_secret_signs_every_request_verifiably() -> None:
    """The signature must verify against the exact target and bytes the
    server receives — recomputed here from the captured request, the same
    way backend app/api_keys/signing.py verifies it."""
    import hashlib
    import hmac
    import time as _time

    secret = "evx_sig_unit-test-secret"
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["signature"] = request.headers.get("Evidnox-Request-Signature")
        seen["target"] = request.url.raw_path.decode()
        seen["content"] = request.content
        seen["method"] = request.method
        return httpx.Response(200, json=[])

    client = Evidnox(
        "evx_test_k",
        "org-1",
        base_url="https://api.test/api/v1",
        transport=httpx.MockTransport(handler),
        signing_secret=secret,
    )
    with client:
        client.evidence.list(status="VERIFIED")

    assert seen["signature"] is not None
    parts = dict(p.split("=", 1) for p in seen["signature"].split(","))
    assert abs(_time.time() - int(parts["t"])) < 30
    payload = f"{parts['t']}.{seen['method']}.{seen['target']}.{hashlib.sha256(seen['content']).hexdigest()}"
    expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    assert parts["v1"] == expected
    assert "?" in seen["target"]  # the query string is part of what was signed


def test_no_signing_secret_means_no_signature_header() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "Evidnox-Request-Signature" not in request.headers
        return httpx.Response(200, json=[])

    with make_client(handler) as client:
        client.evidence.list()


def test_list_follows_cursor_pagination_to_completion() -> None:
    # Two full pages then a short page — the SDK must return all three
    # batches, forwarding X-Next-Cursor as ?cursor= each hop (EVX-005).
    pages = {
        None: (["e1", "e2"], "cur-e2"),
        "cur-e2": (["e3", "e4"], "cur-e4"),
        "cur-e4": (["e5"], None),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/evidence"
        cursor = request.url.params.get("cursor")
        ids, next_cursor = pages[cursor]
        body = [
            {
                "id": i, "organization_id": "org-1", "public_id": f"EVX-{i}", "title": i,
                "status": "REQUIRES_REVIEW", "created_at": "x", "updated_at": "x",
            }
            for i in ids
        ]
        headers = {"X-Next-Cursor": next_cursor} if next_cursor else {}
        return httpx.Response(200, json=body, headers=headers)

    with make_client(handler) as client:
        result = client.evidence.list()
    assert [e.id for e in result] == ["e1", "e2", "e3", "e4", "e5"]


def test_share_create_is_idempotent_and_returns_the_url_once() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        assert request.url.path == "/api/v1/evidence/e1/shares"
        return httpx.Response(
            201,
            json={
                "id": "s1",
                "evidence_id": "e1",
                "label": "Northstar",
                "expires_at": "2026-09-03T00:00:00Z",
                "effective_expires_at": "2026-09-03T00:00:00Z",
                "revoked_at": None,
                "availability": "ACTIVE",
                "opened_count": 0,
                "share_url": "https://evidnox.com/share/tok",
            },
        )

    with make_client(handler) as client:
        share = client.shares.create(
            "e1", label="Northstar", file_ids=["f1"], include_description=True, expires_in="7d"
        )
    assert seen["headers"]["Idempotency-Key"].startswith("evidnox-py-")
    assert seen["body"]["file_ids"] == ["f1"]
    assert seen["body"]["include_description"] is True
    assert share.share_url == "https://evidnox.com/share/tok"
    assert share.availability == "ACTIVE"


def test_share_revoke_is_a_plain_post_and_never_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429, json={"error": "slow down"}, headers={"Retry-After": "1"})

    with make_client(handler) as client:
        with pytest.raises(RateLimitedError):
            client.shares.revoke("s1")
    # No Idempotency-Key on revoke → exactly one attempt (revoking twice is
    # a server-side conflict, so a blind retry would surface a confusing 409).
    assert calls["n"] == 1


def test_retention_status_returns_the_raw_read_model() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/evidence/retention"
        return httpx.Response(
            200,
            json={"policy_days": 365, "policy_source": "organization", "blocked_count": 0},
        )

    with make_client(handler) as client:
        status = client.retention.status()
    assert status["policy_source"] == "organization"


def test_webhook_signature_verification_accepts_any_v1_and_rejects_stale() -> None:
    import hashlib
    import hmac as hmac_mod

    from evidnox.webhooks import verify_signature

    secret, previous = "whsec_new", "whsec_old"
    body = b'{"event":"evidence.verified"}'
    ts = 1_756_200_000

    def sig(s: str) -> str:
        return hmac_mod.new(s.encode(), f"{ts}.{body.decode()}".encode(), hashlib.sha256).hexdigest()

    # Rotation grace: header carries new AND previous — either secret verifies.
    header = f"t={ts},v1={sig(secret)},v1={sig(previous)}"
    assert verify_signature(secret, header, body, now=ts)
    assert verify_signature(previous, header, body, now=ts)
    assert not verify_signature("whsec_wrong", header, body, now=ts)
    # Replay guard: same header outside the tolerance window.
    assert not verify_signature(secret, header, body, now=ts + 301)
    # Malformed input returns False, never raises.
    assert not verify_signature(secret, "gibberish", body, now=ts)
    assert not verify_signature(secret, "t=abc,v1=00", body, now=ts)
