# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The OSAP Authors
"""Registry federation subset (standard.md §6.1–§6.10).

The reference implementation covers what M2.2 needs:

- indexing an app manifest only after its signature verifies (§6.1);
- indexing a capability record only when its schema is valid and it is not
  expired (§6.2, §6.10);
- discovery candidates that carry a static `consent_hint` and never a live
  `policy_verdict` (§6.6, §6.9).

External registry adapters (§6.7) and namespace mapping (§6.8) are out of
scope until a bridge milestone.
"""

from __future__ import annotations

import copy

from datetime import datetime, timedelta, timezone

from . import crypto, identity, schema
from .clock import parse_timestamp
from .errors import OsapError

MANIFEST_SCHEMA = "manifest.schema.json"
RECORD_SCHEMA = "capability-record.schema.json"

#: Candidate fields that would leak payload data (§6.6).
PRIVATE_CANDIDATE_KEYS = frozenset({"data", "body", "content"})

RISK_ORDER = {f"L{level}": level for level in range(5)}

#: Selectors a `describe` query may use (§7.2).
DESCRIBE_KEYS = ("agent", "capability", "record_id")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Registry:
    """In-memory RFS holding verified manifests and fresh capability records."""

    def __init__(self, trust_store: dict[str, str] | None = None, *, selector=None) -> None:
        if selector is not None and not callable(selector):
            raise ValueError("selector must be callable")
        self._trust: dict[str, str] = dict(trust_store or {})
        self._manifests: dict[str, dict] = {}
        self._records: dict[str, dict] = {}
        self._rotations: dict[str, tuple[datetime, int]] = {}
        # Binding policy for a core-domain name with several offers. The
        # default is first-match (a reference placeholder, not a policy);
        # a deployment injects trust/preference/consent and MUST be able
        # to explain and override the choice (namespace-governance.md).
        self._selector = selector

    # --- trust -------------------------------------------------------------

    def trust(self, app: str, public_key_b64: str) -> None:
        """Pin the key that signs `app`'s manifest."""

        self._trust[app] = public_key_b64

    def trusted_key(self, app: str) -> str | None:
        return self._trust.get(app)

    # --- manifests ---------------------------------------------------------

    def index_manifest(self, manifest: dict) -> dict:
        """Validate, verify, and namespace-check a manifest before indexing (§6.1)."""

        schema.validate(MANIFEST_SCHEMA, manifest)
        self.require_manifest_signature(manifest)
        self._check_manifest_namespaces(manifest)
        self._manifests[manifest["app"]] = manifest
        return manifest

    def _check_manifest_namespaces(self, manifest: dict) -> None:
        """§4.4: system prefixes stay system-only; cap://os names are offers.

        `cap://os/...` is a core-domain interface name, not app property
        (docs/namespace-governance.md), so an offer is indexed and the
        registry later binds it. Agent names and event publication are
        different: those prefixes are the system's.
        """

        app = manifest["app"]
        for entry in manifest.get("agents", []):
            agent = entry.get("agent", "")
            try:
                owner = identity.app_of_agent(agent)
            except OsapError:
                raise OsapError(
                    "AUTH_DENIED",
                    "manifest agent is not a valid agent name",
                    details={"agent": agent},
                )
            if owner != app:
                raise OsapError(
                    "AUTH_DENIED",
                    "manifest agent does not belong to the app",
                    details={"agent": agent, "app": app},
                )
            if identity.is_reserved(agent):
                raise OsapError(
                    "AUTH_DENIED",
                    "reserved agent namespace cannot be registered by a third party",
                    details={"agent": agent},
                )
            publishes = (entry.get("events") or {}).get("publishes") or []
            for topic in publishes:
                if topic.startswith("event://os/"):
                    raise OsapError(
                        "AUTH_DENIED",
                        "reserved event topics cannot be published by a third party",
                        details={"topic": topic},
                    )

    def require_manifest_signature(self, manifest: dict) -> None:
        app = manifest.get("app")
        if not isinstance(app, str):
            raise OsapError("SCHEMA_INVALID", "manifest.app is required")
        crypto.require_verified(manifest, self._trust.get(app), what="app manifest")

    def manifest_for(self, app: str) -> dict | None:
        return self._manifests.get(app)

    def agent_entry(self, agent: str) -> dict | None:
        manifest = self._manifests.get(identity.app_of_agent(agent))
        if manifest is None:
            return None
        for entry in manifest.get("agents", []):
            if entry.get("agent") == agent:
                return entry
        return None

    def capability_offers(self, cap_uri: str) -> list[tuple[dict, str]]:
        """Every `(descriptor, agent)` offering `cap_uri`, in indexing order.

        A core-domain name may have several offers (namespace-governance.md);
        this exposes them so a binding policy can choose rather than let
        indexing order decide silently.
        """

        offers: list[tuple[dict, str]] = []
        for manifest in self._manifests.values():
            for entry in manifest.get("agents", []):
                for descriptor in entry.get("capabilities", []):
                    if descriptor.get("cap") == cap_uri:
                        offers.append((descriptor, entry["agent"]))
        for record in self._records.values():
            if record["capability"]["cap"] == cap_uri:
                offers.append((record["capability"], record["agent"]))
        return offers

    def capability_descriptor(self, cap_uri: str) -> tuple[dict, str] | None:
        """Resolve `cap://...` to the BOUND `(descriptor, agent)`.

        The Bus needs this to turn an envelope route (`to.capability`) into
        the receiving agent, and to read the declared risk class (§5.1,
        §5.4). With several offers, the injected `selector` decides; the
        reference default is first-match, which is a placeholder, not a
        production policy. A selector returning None leaves the name
        unbound (and therefore unroutable).
        """

        offers = self.capability_offers(cap_uri)
        if not offers:
            return None
        if len(offers) == 1:
            return offers[0]
        if self._selector is None:
            return offers[0]
        chosen = self._selector(cap_uri, list(offers))
        if chosen is None:
            return None
        if chosen not in offers:
            raise ValueError("selector returned an offer that was not proposed")
        return chosen

    def risk_of(self, cap_uri: str) -> str | None:
        """Return the declared risk class for a capability, if known."""

        found = self.capability_descriptor(cap_uri)
        return found[0].get("risk") if found else None

    # --- key rotation ------------------------------------------------------

    def mark_rotated(self, agent: str, *, rotated_at: datetime | None = None, grace_seconds: int = 0) -> None:
        """Record a key rotation; the old key stays usable during the grace window."""

        self._rotations[agent] = (rotated_at or _now(), int(grace_seconds))

    def key_usable(self, agent: str, *, at: datetime | None = None) -> bool:
        rotation = self._rotations.get(agent)
        if rotation is None:
            return True
        rotated_at, grace_seconds = rotation
        return (at or _now()) <= rotated_at + timedelta(seconds=grace_seconds)

    # --- capability records ------------------------------------------------

    def index_record(self, record: dict, *, now: datetime | None = None) -> bool:
        """Index a record when valid and fresh; return whether it was indexed."""

        schema.validate(RECORD_SCHEMA, record)
        if not self._fresh(record, now):
            return False
        self._records[record["record_id"]] = record
        return True

    def _fresh(self, record: dict, now: datetime | None = None) -> bool:
        expires_at = parse_timestamp(record["freshness"]["expires_at"])
        return expires_at > (now or _now())

    def records(self) -> list[dict]:
        return list(self._records.values())

    def describe(self, target: dict | str, *, now: datetime | None = None) -> list[dict]:
        """Return full fresh records for one agent, capability, or id (§7.2).

        `describe` is the idempotent detail lookup behind a `describe`
        message: `discover` answers "who can do X", `describe` answers
        "what exactly does this thing offer". The selector is one of
        `{"agent": uri}`, `{"capability": cap://uri}`, or
        `{"record_id": id}`; a bare string is shorthand for `agent`.

        Visibility follows the discovery rule: only `discoverable` records
        are returned, and stale records are excluded. The returned records
        are detached copies; an empty result means the caller reports
        `ROUTING_NOT_FOUND`.
        """

        if isinstance(target, str):
            target = {"agent": target}
        if not isinstance(target, dict) or len(target) != 1 or not target:
            raise ValueError(
                "describe target must be exactly one of agent/capability/record_id"
            )
        key, value = next(iter(target.items()))
        if key not in DESCRIBE_KEYS or not isinstance(value, str) or not value:
            raise ValueError(
                f"describe target key must be one of {DESCRIBE_KEYS} with a non-empty string"
            )

        matches = []
        for record in self._records.values():
            if not self._fresh(record, now):
                continue
            if record["policy"]["visibility"] != "discoverable":
                continue
            if key == "agent" and record["agent"] == value:
                matches.append(copy.deepcopy(record))
            elif key == "capability" and record["capability"]["cap"] == value:
                matches.append(copy.deepcopy(record))
            elif key == "record_id" and record["record_id"] == value:
                matches.append(copy.deepcopy(record))
        matches.sort(key=lambda item: item["record_id"])
        return matches

    # --- discovery ---------------------------------------------------------

    def visible(self, record: dict, *, now: datetime | None = None,
                sources: list[str] | None = None, risk_max: str | None = None) -> bool:
        """The §6.5 MUST-level filters (freshness, visibility, source, risk).

        Both `discover` and the semantic reranker (docs/semantic-discovery.md
        §4) MUST go through this method: semantic similarity is a ranking
        hint and can never admit a record these filters exclude.
        """

        if not self._fresh(record, now):
            return False
        if record["policy"]["visibility"] != "discoverable":
            return False
        if sources and record["source"]["kind"] not in sources:
            return False
        capability = record["capability"]
        if risk_max and RISK_ORDER[capability["risk"]] > RISK_ORDER[risk_max]:
            return False
        return True

    def discover(self, query: dict, *, now: datetime | None = None) -> list[dict]:
        """Return candidates for an `osap.discover/v1` query (§6.5, §6.6)."""

        requires = query.get("requires") or []
        schemas = query.get("schemas") or []
        risk_max = query.get("risk_max")
        sources = query.get("sources")
        limit = int(query.get("limit", 5))

        candidates = []
        for record in self._records.values():
            if not self.visible(record, now=now, sources=sources, risk_max=risk_max):
                continue
            score = self._match(record, requires, schemas)
            if score == 0:
                continue
            candidates.append(self._candidate(record, score))

        candidates.sort(key=lambda item: item["match"], reverse=True)
        return candidates[:limit]

    @staticmethod
    def _match(record: dict, requires: list[str], schemas: list[str]) -> float:
        capability = record["capability"]
        wanted_actions = {item.split(".", 1)[-1] for item in requires} & set(capability["actions"])
        wanted_schemas = set(schemas) & set(capability["schemas"])
        if not wanted_actions and not wanted_schemas:
            return 0.0
        total = max(len(requires) + len(schemas), 1)
        return round((len(wanted_actions) + len(wanted_schemas)) / total, 2)

    @staticmethod
    def _candidate(record: dict, score: float) -> dict:
        return {
            "record_id": record["record_id"],
            "agent": record["agent"],
            "capability": record["capability"]["cap"],
            "match": score,
            "risk": record["capability"]["risk"],
            # Static policy hint, never a live verdict (§6.6).
            "consent_hint": record["policy"]["consent"],
            "source": {
                "kind": record["source"]["kind"],
                "registry": record["source"]["registry"],
            },
            "trust": record["provenance"]["trust"],
            "schemas": list(record["capability"]["schemas"]),
        }


def leaks_payload(candidates: list[dict]) -> bool:
    """True when a candidate carries a payload field (§6.6)."""

    return any(PRIVATE_CANDIDATE_KEYS & set(candidate) for candidate in candidates)


def has_live_verdict(candidates: list[dict]) -> bool:
    """True when a candidate carries a live `policy_verdict` (§6.6, §6.9)."""

    return any("policy_verdict" in candidate for candidate in candidates)
