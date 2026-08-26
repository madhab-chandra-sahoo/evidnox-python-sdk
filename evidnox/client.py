"""The Evidnox client (delta prompt §25): small, sync, evidence-centric.

    from evidnox import Evidnox

    client = Evidnox(api_key="evx_test_…", organization_id="…")
    record = client.evidence.create(project_id=…, evidence_type_id=…,
                                    title="Site visit", payload={"order": "8812"})
    run = client.evidence.verify(record.id)

Design: httpx only; retries only where safe (network errors and 429 — on
GETs always, on POSTs only when an Idempotency-Key makes the retry a
no-op server-side); structured exceptions from the API's error codes;
transport injectable for tests. Trip helpers ingest EVIDENCE about trips
an external system operates — there is deliberately no booking/dispatch/
routing client here and never will be.
"""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from typing import Any

import httpx

from . import errors
from .models import Certificate, Evidence, EvidenceShare, ProofPackage, TripCase, VerificationRun

DEFAULT_BASE_URL = "https://evidnox.com/api/v1"
_RETRIES = 3
_BACKOFF_SECONDS = [0.5, 2.0, 5.0]


class Evidnox:
    def __init__(
        self,
        api_key: str,
        organization_id: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
        signing_secret: str | None = None,
    ) -> None:
        # Signed-source mode: if the API key has request signing enabled
        # (POST /api-keys/{id}/signing), pass the returned signing secret
        # and every request is signed. Without it, such a key gets 401.
        self._signing_secret = signing_secret
        self._http = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            headers={
                "X-API-Key": api_key,
                "X-Organization-Id": organization_id,
                "User-Agent": "evidnox-python/0.3.0",
            },
        )
        self.evidence = _EvidenceResource(self)
        self.certificates = _CertificatesResource(self)
        self.proof_packages = _ProofPackagesResource(self)
        self.trips = _TripsResource(self)
        self.shares = _SharesResource(self)
        self.retention = _RetentionResource(self)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Evidnox:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- transport core ---------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        retryable: bool | None = None,
    ) -> httpx.Response:
        if retryable is None:
            retryable = method == "GET" or bool(headers and "Idempotency-Key" in headers)
        attempt = 0
        while True:
            try:
                response = self._send(method, path, json=json, params=params, headers=headers)
            except httpx.HTTPError as exc:
                if retryable and attempt < _RETRIES:
                    time.sleep(_BACKOFF_SECONDS[min(attempt, len(_BACKOFF_SECONDS) - 1)])
                    attempt += 1
                    continue
                raise errors.EvidnoxError(f"network error: {exc}", code="NETWORK_ERROR") from exc
            if response.status_code == 429 and retryable and attempt < _RETRIES:
                retry_after = _retry_after(response)
                time.sleep(retry_after if retry_after is not None else _BACKOFF_SECONDS[min(attempt, len(_BACKOFF_SECONDS) - 1)])
                attempt += 1
                continue
            if response.status_code >= 400:
                body: object
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                raise errors.for_response(response.status_code, body, _retry_after(response))
            return response

    def _paginate(self, path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Follow server cursor pagination (X-Next-Cursor) to completion.
        A 25-page ceiling (25 x 200 = 5000) guards against a runaway loop."""
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(25):
            page_params = dict(params or {})
            if cursor:
                page_params["cursor"] = cursor
            resp = self._request("GET", path, params=page_params or None)
            items.extend(resp.json())
            cursor = resp.headers.get("X-Next-Cursor")
            if not cursor:
                break
        return items

    def _send(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None,
        params: dict[str, Any] | None,
        headers: dict[str, str] | None,
    ) -> httpx.Response:
        request = self._http.build_request(method, path, json=json, params=params, headers=headers)
        if self._signing_secret is not None:
            # Signature over the exact bytes and target the server will see:
            # "{t}.{METHOD}.{path[?query]}.{sha256(body) hex}". Built fresh
            # per attempt so a retried request never reuses a stale timestamp.
            timestamp = str(int(time.time()))
            target = request.url.raw_path.decode()
            payload = f"{timestamp}.{method.upper()}.{target}.{hashlib.sha256(request.content).hexdigest()}"
            mac = hmac.new(self._signing_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
            request.headers["Evidnox-Request-Signature"] = f"t={timestamp},v1={mac}"
        return self._http.send(request)

    # --- resources --------------------------------------------------------


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


class _EvidenceResource:
    def __init__(self, client: Evidnox) -> None:
        self._c = client

    def create(
        self,
        *,
        project_id: str,
        evidence_type_id: str,
        title: str,
        payload: dict[str, Any] | None = None,
        event_type: str | None = None,
        occurred_at: str | None = None,
        performed_by: str | None = None,
        source_identifier: str | None = None,
        idempotency_key: str | None = None,
        **extra: Any,
    ) -> Evidence:
        """Idempotent by default: a key is generated per call object if you
        don't pass one, so YOUR retry of this call must reuse your own key
        to deduplicate — pass idempotency_key for retry-safe pipelines."""
        body = {
            "project_id": project_id,
            "evidence_type_id": evidence_type_id,
            "title": title,
            "source": "api",
            **({"payload": payload} if payload is not None else {}),
            **({"event_type": event_type} if event_type else {}),
            **({"occurred_at": occurred_at} if occurred_at else {}),
            **({"performed_by": performed_by} if performed_by else {}),
            **({"source_identifier": source_identifier} if source_identifier else {}),
            **extra,
        }
        headers = {"Idempotency-Key": idempotency_key or f"evidnox-py-{uuid.uuid4()}"}
        return Evidence.from_dict(self._c._request("POST", "/evidence", json=body, headers=headers).json())

    def get(self, evidence_id: str) -> Evidence:
        return Evidence.from_dict(self._c._request("GET", f"/evidence/{evidence_id}").json())

    def list(self, **params: Any) -> list[Evidence]:
        return [Evidence.from_dict(e) for e in self._c._paginate("/evidence", params or None)]

    def verify(self, evidence_id: str) -> VerificationRun:
        return VerificationRun.from_dict(self._c._request("POST", f"/evidence/{evidence_id}/verify").json())

    def audit(self, evidence_id: str) -> list[dict[str, Any]]:
        return self._c._request("GET", f"/evidence/{evidence_id}/audit").json()


class _CertificatesResource:
    def __init__(self, client: Evidnox) -> None:
        self._c = client

    def get_latest(self, evidence_id: str) -> Certificate:
        return Certificate.from_dict(self._c._request("GET", f"/evidence/{evidence_id}/certificate").json())


class _ProofPackagesResource:
    def __init__(self, client: Evidnox) -> None:
        self._c = client

    def list(self) -> list[ProofPackage]:
        return [ProofPackage.from_dict(p) for p in self._c._paginate("/proof-packages")]

    def get(self, proof_package_id: str) -> ProofPackage:
        return ProofPackage.from_dict(self._c._request("GET", f"/proof-packages/{proof_package_id}").json())

    def download_archive(self, proof_package_id: str) -> bytes:
        """The verifiable ZIP (manifest + PDF + RFC 3161 token) — validate
        it offline with evidnox-verify."""
        return self._c._request("GET", f"/proof-packages/{proof_package_id}/archive").content


class _TripsResource:
    """Evidence about trips an external system operates. Schema helpers
    only — never an operational trip client (§25/§108)."""

    def __init__(self, client: Evidnox) -> None:
        self._c = client

    def create_case(self, *, external_trip_reference: str, source_system: str, **extra: Any) -> TripCase:
        body = {"external_trip_reference": external_trip_reference, "source_system": source_system, **extra}
        return TripCase.from_dict(self._c._request("POST", "/trip-evidence/cases", json=body).json())

    def get_case(self, case_id: str) -> TripCase:
        return TripCase.from_dict(self._c._request("GET", f"/trip-evidence/cases/{case_id}").json())

    def ingest_event(
        self, case_id: str, *, external_event_reference: str, event_type: str, occurred_at: str, **extra: Any
    ) -> dict[str, Any]:
        body = {
            "external_event_reference": external_event_reference,
            "event_type": event_type,
            "occurred_at": occurred_at,
            **extra,
        }
        return self._c._request("POST", f"/trip-evidence/cases/{case_id}/events", json=body).json()

    def validate(self, case_id: str) -> dict[str, Any]:
        return self._c._request("POST", f"/trip-evidence/cases/{case_id}/validate").json()


class _SharesResource:
    """Secure client sharing (docs/evidence-sharing.md): an explicitly
    scoped, expiring, revocable disclosure grant for a party outside the
    organization. Needs the `evidence_share:read`/`:write` scopes."""

    def __init__(self, client: Evidnox) -> None:
        self._c = client

    def create(
        self,
        evidence_id: str,
        *,
        label: str | None = None,
        file_ids: list[str] | None = None,
        expires_in: str = "7d",
        send_to: str | None = None,
        idempotency_key: str | None = None,
        **disclosure: Any,
    ) -> EvidenceShare:
        """Returns the share INCLUDING its URL — shown once, never
        retrievable again (the server stores only a hash of the token).
        Disclosure flags (include_description, location_disclosure, …)
        pass through as keyword arguments; everything sensitive defaults
        to private server-side."""
        body = {
            "expires_in": expires_in,
            **({"label": label} if label is not None else {}),
            **({"file_ids": file_ids} if file_ids is not None else {}),
            **({"send_to": send_to} if send_to is not None else {}),
            **disclosure,
        }
        headers = {"Idempotency-Key": idempotency_key or f"evidnox-py-{uuid.uuid4()}"}
        return EvidenceShare.from_dict(
            self._c._request("POST", f"/evidence/{evidence_id}/shares", json=body, headers=headers).json()
        )

    def list(self) -> list[EvidenceShare]:
        return [EvidenceShare.from_dict(s) for s in self._c._paginate("/shares")]

    def list_for_evidence(self, evidence_id: str) -> list[EvidenceShare]:
        return [EvidenceShare.from_dict(s) for s in self._c._paginate(f"/evidence/{evidence_id}/shares")]

    def get(self, share_id: str) -> EvidenceShare:
        return EvidenceShare.from_dict(self._c._request("GET", f"/shares/{share_id}").json())

    def update(self, share_id: str, **changes: Any) -> EvidenceShare:
        return EvidenceShare.from_dict(self._c._request("PATCH", f"/shares/{share_id}", json=changes).json())

    def revoke(self, share_id: str) -> EvidenceShare:
        """Immediate for all future requests. Cannot recall what a
        recipient already downloaded — no method here claims otherwise."""
        return EvidenceShare.from_dict(self._c._request("POST", f"/shares/{share_id}/revoke", json={}).json())


class _RetentionResource:
    def __init__(self, client: Evidnox) -> None:
        self._c = client

    def status(self) -> dict[str, Any]:
        """The organization's retention position: the policy in force and
        its source, lifecycle counts, next expiry, and what is blocked
        from purge because issued proof depends on it."""
        return self._c._request("GET", "/evidence/retention").json()
