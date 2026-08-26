"""Verify an Evidnox webhook delivery's signature (docs/WEBHOOKS.md).

    from evidnox.webhooks import verify_signature

    if not verify_signature(secret, request.headers["Evidnox-Signature"],
                            request.body, tolerance_seconds=300):
        return 401

Local HMAC arithmetic only — no API call. The header is
`t=<unix ts>,v1=<hex hmac>` and, during a secret rotation's grace window,
carries a SECOND `v1=` computed with the previous secret; a delivery is
valid if ANY v1 matches. (A naive `dict(p.split("=") …)` parse silently
keeps only the last v1 — this helper exists partly so nobody writes
that.)
"""

from __future__ import annotations

import hashlib
import hmac
import time

DEFAULT_TOLERANCE_SECONDS = 300


def verify_signature(
    secret: str,
    header: str,
    body: bytes | str,
    *,
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS,
    now: int | None = None,
) -> bool:
    """True only for a structurally valid header whose timestamp is within
    `tolerance_seconds` and where at least one v1 matches. Comparison is
    constant-time; malformed input returns False rather than raising."""
    raw = body.decode() if isinstance(body, bytes) else body
    timestamp: str | None = None
    candidates: list[str] = []
    for part in header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t" and not timestamp:
            timestamp = value
        elif key == "v1":
            candidates.append(value)
    if timestamp is None or not candidates:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    moment = now if now is not None else int(time.time())
    if abs(moment - ts) > tolerance_seconds:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.{raw}".encode(), hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in candidates)
