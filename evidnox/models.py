"""Lightweight typed views over API responses. Tolerant of additive
fields (`/api/v1` only ever grows — docs/api.md), so an SDK release never
breaks when the API adds a key: unknown keys land in `.raw`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _pick(data: dict[str, Any], *names: str) -> dict[str, Any]:
    return {n: data.get(n) for n in names}


@dataclass
class Timestamp:
    status: str | None
    digest_sha256: str | None
    gen_time: str | None
    tsa_common_name: str | None
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Timestamp | None:
        if not data:
            return None
        return cls(**_pick(data, "status", "digest_sha256", "gen_time", "tsa_common_name"), raw=data)


@dataclass
class Evidence:
    id: str
    public_id: str
    title: str
    status: str
    payload_hash: str | None
    event_type: str | None
    created_at: str | None
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Evidence:
        return cls(**_pick(data, "id", "public_id", "title", "status", "payload_hash", "event_type", "created_at"), raw=data)


@dataclass
class RuleResult:
    rule_name: str
    status: str
    reason: str
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuleResult:
        return cls(**_pick(data, "rule_name", "status", "reason"), raw=data)


@dataclass
class VerificationRun:
    resulting_status: str
    verification_score: int | None
    results: list[RuleResult]
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VerificationRun:
        return cls(
            resulting_status=data.get("resulting_status", ""),
            verification_score=data.get("verification_score"),
            results=[RuleResult.from_dict(r) for r in data.get("results", [])],
            raw=data,
        )


@dataclass
class Certificate:
    id: str
    public_id: str
    status: str
    integrity_hash: str | None
    download_url: str | None
    timestamp: Timestamp | None
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Certificate:
        return cls(
            **_pick(data, "id", "public_id", "status", "integrity_hash", "download_url"),
            timestamp=Timestamp.from_dict(data.get("timestamp")),
            raw=data,
        )


@dataclass
class ProofPackage:
    id: str
    name: str
    status: str
    public_id: str | None
    integrity_hash: str | None
    download_url: str | None
    timestamp: Timestamp | None
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProofPackage:
        return cls(
            **_pick(data, "id", "name", "status", "public_id", "integrity_hash", "download_url"),
            timestamp=Timestamp.from_dict(data.get("timestamp")),
            raw=data,
        )


@dataclass
class TripCase:
    id: str
    external_trip_reference: str
    source_system: str
    trip_status: str | None
    validation_status: str | None
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TripCase:
        return cls(**_pick(data, "id", "external_trip_reference", "source_system", "trip_status", "validation_status"), raw=data)


@dataclass
class EvidenceShare:
    """An external disclosure grant (docs/evidence-sharing.md).

    `share_url` is present ONLY on the object returned by `shares.create`
    — the server stores just a SHA-256 of the token, so it can never be
    read back. A lost link means revoke and create another.
    """

    id: str
    evidence_id: str
    label: str | None
    expires_at: str | None
    effective_expires_at: str | None
    revoked_at: str | None
    availability: str | None
    opened_count: int | None
    share_url: str | None
    raw: dict[str, Any] = field(repr=False, default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvidenceShare:
        return cls(
            **_pick(
                data,
                "id",
                "evidence_id",
                "label",
                "expires_at",
                "effective_expires_at",
                "revoked_at",
                "availability",
                "opened_count",
                "share_url",
            ),
            raw=data,
        )
