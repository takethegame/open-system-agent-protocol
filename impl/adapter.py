# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 The OSAP Authors
"""Conformance adapter for the reference implementation.

Run with:

    python3 tools/conformance_run.py --impl impl/adapter.py

M2.1 covers the envelope, the error model, and both framing bindings.
M2.2 adds identity, Ed25519-signed manifests, and the registry subset.
M2.3 adds capability tokens, attenuation, binding, and revocation.
M2.4 adds consent receipts and their linkage to capabilities.
M2.5 adds the task tree: delegation, budgets, cancellation, results, handoff.
M2.5b adds the context fabric: handles, labels, blackboard, objects, storage.
M2.5c adds federation adapters: native descriptors to capability records.
M2.6 adds the audit chain: verification, redacted export, replay, recovery.
Cases outside the implemented scope return `skip` with the milestone that
will pick them up, so a partial implementation reports honestly.
"""

from __future__ import annotations

import copy
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from osap import (  # noqa: E402
    Bus,
    audit,
    Deadline,
    JsonStore,
    OsapError,
    capability,
    consent,
    context,
    crypto,
    federation,
    envelope,
    framing,
    identity,
    registry,
    task,
    transport,
)
from osap.opaque import P1KeyRing  # noqa: E402
from osap.streams import StreamRegistry  # noqa: E402
from osap.events import EventBroker as events_module  # noqa: E402
from osap.clock import parse_timestamp  # noqa: E402

MILESTONES: dict[str, str] = {}

DEFAULT_VERSION = "0.1"

#: Example public keys are placeholders; the manifests below are signed with a
#: throwaway Ed25519 key generated at import time so real verification runs.
DEV_APP_KEYS = {
    "app://com.example.notes": "base64url-example-public-key",
    "app://com.example.calendar": "base64url-example-public-key",
}

_DEV_REGISTRIES: dict[bool, registry.Registry] = {}


class _FakeMonotonic:
    """A monotonic clock the test can move forward."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _ready_bus(**kwargs) -> Bus:
    bus = Bus(**kwargs)
    bus.handshake({"osap": DEFAULT_VERSION})
    return bus


def _dev_manifest(app: str, agent: str, public_key: str) -> dict:
    capabilities = {
        "app://com.example.notes": [
            {
                "cap": "cap://os/notes/documents",
                "actions": ["read", "write"],
                "resources": ["notes:local"],
                "schemas": ["osap.notes.document/v1"],
                "risk": "L2",
                "consent": "first_use",
            }
        ],
        "app://com.example.calendar": [
            {
                "cap": "cap://os/calendar/events",
                "actions": ["read", "propose", "create"],
                "resources": ["calendar:primary"],
                "schemas": [
                    "osap.calendar.event/v1",
                    "osap.calendar.propose/v1",
                    "osap.calendar.proposal/v1",
                ],
                "risk": "L2",
                "consent": "first_use",
            }
        ],
    }[app]
    return {
        "osap_manifest": DEFAULT_VERSION,
        "app": app,
        "version": "1.0.0",
        "signature": "",
        "agents": [
            {
                "agent": agent,
                "display_name": agent.rsplit("/", 1)[-1],
                "public_key": public_key,
                "capabilities": capabilities,
            }
        ],
    }


def _dev_registry(include_notes: bool = True) -> registry.Registry:
    """Build a registry with dev-signed manifests for the example agents."""

    if include_notes in _DEV_REGISTRIES:
        return _DEV_REGISTRIES[include_notes]

    apps = {}
    if include_notes:
        apps["app://com.example.notes"] = "agent://com.example.notes/assistant#7f3a"
    apps["app://com.example.calendar"] = "agent://com.example.calendar/agent#9c"

    registry_instance = registry.Registry()
    for app, agent in apps.items():
        private, public = crypto.generate_keypair()
        registry_instance.trust(app, public)
        manifest = _dev_manifest(app, agent, DEV_APP_KEYS[app])
        registry_instance.index_manifest(crypto.sign_document(manifest, private))
    _DEV_REGISTRIES[include_notes] = registry_instance
    return registry_instance


def conformance_check(case: dict, documents: dict) -> dict:
    level = case.get("level")
    handler = {
        "C0": _check_c0,
        "C1": _check_c1,
        "C2": _check_c2,
        "C3": _check_c3,
        "C4": _check_c4,
        "C5": _check_c5,
        "C6": _check_c6,
        "C7": _check_c7,
    }.get(level)
    if handler is None:
        return {
            "outcome": "skip",
            "reason": f"{level} is implemented in {MILESTONES.get(level, 'a later milestone')}",
        }

    try:
        return handler(case, documents)
    except OsapError as error:
        return {
            "outcome": "reject",
            "error": error.code,
            "state": {"retryable": error.retryable, "standard_code": error.standard},
        }
    except NotImplementedError as error:
        return {"outcome": "skip", "reason": str(error)}


# --- C0 transport -----------------------------------------------------------


def _check_c0(case: dict, documents: dict) -> dict:
    operation = case.get("operation")
    params = (case.get("input") or {}).get("params") or {}
    primary = documents.get("primary")

    if operation == "handshake":
        return _check_handshake(params)
    if operation == "transport":
        return _check_transport(params, documents)
    if operation == "frame":
        return _check_frame(params)
    if operation == "send":
        return _check_send(primary)
    if operation == "replay":
        return _check_replay(primary, params)
    if operation == "clock":
        return _check_clock(primary, params)
    if operation == "p1":
        return _check_p1((case.get("input") or {}).get("params") or {}, documents)
    return {"outcome": "skip", "reason": f"C0 operation {operation!r} has no automated check"}


def _check_p1(params: dict, documents: dict) -> dict:
    """P1 opaque seal/unseal through the bus (§3.6, docs/p1-opaque-bus.md)."""

    envelope_message = params["envelope"]
    board = task.TaskBoard()
    record = board.add(task.Task.from_document((documents.get("context") or [None])[0] or _p1_task_document()))
    board.transition(record, "accepted")
    board.transition(record, "running")
    keys = P1KeyRing(grace_seconds=3600, clock=lambda: parse_timestamp(envelope_message["ts"]))
    keys.rotate()

    bus = Bus(p1_keys=keys, progress_board=board)
    bus.handshake({"osap": "0.1"})
    sealed = bus.seal(envelope_message, peer_public_key=keys.active_public_key("hpke-x25519-128"))
    tamper = params.get("tamper")
    if tamper:
        sealed[tamper["field"]] = tamper["value"]

    state = {"opaque_schema": sealed["body"]["schema"] == "osap.opaque/v1", "no_auth_outside": "auth" not in sealed}
    reply = bus.receive(sealed)
    state["inner_routed"] = reply.get("type") == "result"
    keys.rotate()
    keys._grace.clear()  # rotation-window FS: destroyed keys cannot decrypt
    with __import__("contextlib").suppress(OsapError):
        bus.receive(sealed)
        state["rotated_decrypts"] = True
    else_ = state.setdefault("rotated_decrypts", False)
    return {"outcome": "accept", "state": state}


def _p1_task_document() -> dict:
    return {
        "task_id": "task_p1_01", "root_task_id": "task_p1_01", "mode": "supervisor",
        "owner": "agent://com.example.orchestrator/main#1a2b",
        "assignee": "agent://com.example.calendar/agent#9c",
        "budget": {"wall_ms": 8000}, "status": "created",
    }


def _check_transport(params: dict, documents: dict) -> dict:
    binding = params.get("binding", "stream")
    message = documents.get("primary")
    if message is None:
        raise ValueError("transport case needs an input.ref message")

    if binding == "stream":
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bus.sock"
            server = transport.UnixStreamServer(path)
            worker = threading.Thread(
                target=server.serve_forever,
                kwargs={"max_messages": 1},
                daemon=True,
            )
            worker.start()
            client = transport.UnixStreamClient.connect(path, timeout=5)
            try:
                reply = client.call(message)
            finally:
                client.close()
                server.close()
            worker.join(2)
        if reply.get("type") == "error":
            return {
                "outcome": "reject",
                "error": reply["body"]["data"]["code"],
                "state": {"transport": "af_unix_stream", "reply_type": "error"},
            }
        return {
            "outcome": "accept",
            "state": {"transport": "af_unix_stream", "reply_type": reply.get("type")},
        }

    if binding != "message":
        raise ValueError(f"unknown transport binding: {binding!r}")

    server, client = transport.UnixMessagePair.pair(timeout=5)
    worker = threading.Thread(
        target=server.serve_forever,
        kwargs={"max_messages": 1},
        daemon=True,
    )
    worker.start()
    try:
        reply = client.call(message)
    finally:
        client.close()
        server.close()
    worker.join(2)
    if reply.get("type") != "welcome":
        raise ValueError(f"message binding did not accept hello: {reply!r}")
    return {
        "outcome": "observe",
        "state": {
            "transport": "af_unix_dgram",
            "binding": "message",
            "native_boundary": True,
            "length_prefix": False,
            "reply_type": reply.get("type"),
        },
    }


def _check_handshake(params: dict) -> dict:
    hello = params.get("hello") or {"osap": DEFAULT_VERSION}
    welcome = Bus().handshake(hello)
    return {
        "outcome": "accept",
        "state": {
            "version": welcome["body"]["data"]["osap"],
            "binding": welcome["body"]["data"]["binding"],
        },
    }


def _check_frame(params: dict) -> dict:
    size = framing.check_size(int(params["frame_bytes"]))
    return {"outcome": "accept", "state": {"frame_bytes": size}}


def _check_send(message: dict) -> dict:
    bus = _ready_bus()
    bus.receive(message)
    return {"outcome": "accept", "state": {"routed": True}}


def _check_replay(message: dict, params: dict) -> dict:
    bus = _ready_bus()
    repeat = int(params.get("repeat", 2))
    for _ in range(repeat):
        bus.receive(message)
    return {
        "outcome": "accept",
        "state": {
            "side_effects": bus.side_effects,
            "idempotent_replay": bus.replays > 0 and bus.side_effects == 1,
        },
    }


def _check_clock(message: dict, params: dict) -> dict:
    clock = _FakeMonotonic()
    deadline = Deadline.from_envelope(message, monotonic=clock)
    skew = float(params.get("skew_seconds", 0))
    # A wall-clock implementation would see `deadline.budget - skew` seconds left.
    wall_remaining = deadline.budget - skew
    # Suspend/resume advances the monotonic clock past the deadline.
    clock.now = deadline.budget + 1
    deadline.check()
    return {"outcome": "accept", "state": {"wall_remaining": wall_remaining}}


# --- C1 identity ------------------------------------------------------------


def _check_c1(case: dict, documents: dict) -> dict:
    primary = documents.get("primary")
    params = (case.get("input") or {}).get("params") or {}

    if "osap_manifest" in primary:
        # C1-03 signs a manifest; indexing verifies the signature.
        registry_instance = _dev_registry()
        registry_instance.index_manifest(primary)
        return {"outcome": "accept", "state": {"indexed": True}}

    registered = params.get("registered", True)
    registry_instance = _dev_registry(include_notes=registered)
    if params.get("key_rotated"):
        within_grace = bool(params.get("within_grace_period", False))
        agent = primary["body"]["data"]["agent"]
        registry_instance.mark_rotated(
            agent,
            rotated_at=datetime.now(timezone.utc) - timedelta(hours=1),
            grace_seconds=3600 if within_grace else 0,
        )

    registrar = identity.Registrar(registry_instance)
    welcome = registrar.register(primary)
    return {
        "outcome": "accept",
        "state": {
            "session_id": welcome["session_id"],
            "app": welcome["body"]["data"]["app"],
        },
    }


# --- C2 registry ------------------------------------------------------------


def _check_c2(case: dict, documents: dict) -> dict:
    operation = case.get("operation")
    primary = documents.get("primary")
    context = documents.get("context") or []

    if operation == "index":
        return _check_c2_index(primary)
    if operation == "discover":
        return _check_c2_discover(primary)
    if operation == "describe":
        return _check_c2_describe(context, (case.get("input") or {}).get("params") or {})
    return {"outcome": "skip", "reason": f"C2 operation {operation!r} has no automated check"}


def _check_c2_describe(context: list, params: dict) -> dict:
    registry_instance = _dev_registry()
    for record in context:
        registry_instance.index_record(record, now=parse_timestamp(record["freshness"]["observed_at"]))

    # The restricted record is derived from the example fixture so it stays
    # schema-valid: same body, different id, capability, and visibility.
    restricted_id = params.get("restricted_id")
    if restricted_id and context:
        restricted = copy.deepcopy(context[0])
        restricted["record_id"] = restricted_id
        restricted["capability"]["cap"] = "cap://os/tasks/orchestrate"
        restricted["policy"]["visibility"] = "restricted"
        registry_instance.index_record(restricted, now=parse_timestamp(record["freshness"]["observed_at"]))

    target = params["target"]
    records = registry_instance.describe(target, now=parse_timestamp("2026-11-10T10:14:45Z"))
    restricted_returned = any(
        record["record_id"] == params.get("restricted_id") for record in records
    )
    return {
        "outcome": "accept",
        "state": {
            "records": len(records),
            "has_policy": all("policy" in record for record in records),
            "restricted_returned": restricted_returned,
        },
    }


def _check_c2_index(document: dict) -> dict:
    registry_instance = _dev_registry()
    if "record_id" in document:
        indexed = registry_instance.index_record(document)
        return {"outcome": "accept", "state": {"indexed": indexed}}

    registry_instance.index_manifest(document)
    return {"outcome": "accept", "state": {"indexed": True}}


def _check_c2_discover(response: dict) -> dict:
    candidates = response["body"]["data"].get("candidates", [])
    consent_hint = all("consent_hint" in candidate for candidate in candidates)
    live_verdict = registry.has_live_verdict(candidates)
    leaked = registry.leaks_payload(candidates)

    if not consent_hint or live_verdict:
        return {
            "outcome": "observe",
            "state": {
                "consent_hint_present": consent_hint,
                "policy_verdict_present": live_verdict,
                "conforming": False,
            },
        }
    return {"outcome": "accept", "state": {"leaked_data": leaked}}


# --- C3 authorization -------------------------------------------------------


def _receiver(envelope: dict) -> str:
    """Resolve the receiving agent from `to`, using the registry (§5.4)."""

    target = envelope.get("to") or {}
    if "agent" in target:
        return target["agent"]
    cap_uri = target.get("capability")
    if not cap_uri:
        raise OsapError("ROUTING_NOT_FOUND", "envelope has no routable target")
    found = _dev_registry().capability_descriptor(cap_uri)
    if found is None:
        raise OsapError("ROUTING_NOT_FOUND", f"unknown capability: {cap_uri}")
    return found[1]


def _risk_of(envelope: dict) -> str | None:
    cap_uri = (envelope.get("to") or {}).get("capability")
    return _dev_registry().risk_of(cap_uri) if cap_uri else None


def _parent_of(pristine: dict) -> dict:
    """Derive the parent token from a pristine child fixture.

    The fixture keeps a `parent_cap_id` and a `depth`, so the parent is the
    same document one level up. Cases then test exactly one dimension.
    """

    parent = copy.deepcopy(pristine)
    parent["cap_id"] = pristine["parent_cap_id"]
    parent["depth"] = max(int(pristine["depth"]) - 1, 0)
    return parent


def _check_c3(case: dict, documents: dict) -> dict:
    operation = case.get("operation")
    primary = documents.get("primary")
    context = documents.get("context") or []
    params = (case.get("input") or {}).get("params") or {}

    if operation == "attenuate":
        parent = _parent_of(context[0] if context else primary)
        child = capability.attenuate(parent, primary)
        return {
            "outcome": "accept",
            "state": {"depth": child["depth"], "cap_id": child["cap_id"]},
        }

    if operation == "use":
        if "osap_receipt" in primary:
            return _check_receipt_use(primary, context)
        return _check_capability_use(primary, context[0], params)

    return {"outcome": "skip", "reason": f"C3 operation {operation!r} has no automated check"}


def _check_capability_use(token: dict, envelope: dict, params: dict) -> dict:
    capability.validate_token(token)
    authority = capability.CapabilityAuthority()
    for cap_id in params.get("revoked_cap_ids") or []:
        authority.revoke(cap_id)

    # The receiving agent comes from the envelope route, never from the token.
    audience = _receiver(envelope)
    authority.check_binding(token, envelope, audience=audience)

    # "Now" is the envelope timestamp so fixtures do not expire over time.
    authority.check_validity(token, now=parse_timestamp(envelope["ts"]))

    risk = params.get("risk") or _risk_of(envelope)
    authority.require_consent(token, risk=risk)
    return {
        "outcome": "accept",
        "state": {"audience": audience, "risk": risk, "cap_id": token["cap_id"]},
    }


def _check_receipt_use(receipt: dict, context: list) -> dict:
    cap, envelope = context[0], context[1]
    consent.validate(receipt, cap, now=parse_timestamp(envelope["ts"]))
    return {
        "outcome": "accept",
        "state": {"receipt_id": receipt["receipt_id"], "cap_id": cap["cap_id"]},
    }


# --- C4 collaboration -------------------------------------------------------


def _check_c4(case: dict, documents: dict) -> dict:
    operation = case.get("operation")
    primary = documents.get("primary")
    context = documents.get("context") or []
    params = (case.get("input") or {}).get("params") or {}

    if operation == "send":
        return _check_c4_send(primary, context, params)
    if operation == "use":
        return _check_c4_use(primary, context[0], params)
    if operation == "delegate":
        return _check_c4_delegate(primary, context[0])
    if operation == "handoff":
        return _check_c4_handoff(primary, context, params)
    if operation == "restart":
        return _check_c4_restart(primary, params)
    if operation == "replay":
        return _check_c4_replay(primary, params)
    if operation == "status":
        return _check_c4_status(
            (case.get("input") or {}).get("params", {}).get("status"),
            (case.get("input") or {}).get("params") or {},
            context,
        )
    if operation == "stream":
        return _check_c4_stream((case.get("input") or {}).get("params") or {})
    return {"outcome": "skip", "reason": f"C4 operation {operation!r} has no automated check"}


def _check_c4_status(message: dict, params: dict, context: list) -> dict:
    envelope.validate(message)
    board = _board_with(context)
    data = (message.get("body") or {}).get("data") or {}
    report = board.report_progress(
        envelope.task_id(message),
        consumed=data.get("consumed") or {},
        sender=message.get("from"),
    )
    return {
        "outcome": "accept",
        "state": {
            "consumed": {"tool_calls": report["consumed"].get("tool_calls", 0)},
            "remaining_wall_ms": report["remaining"].get("wall_ms", 0),
        },
    }


def _check_c4_stream(params: dict) -> dict:
    streams = StreamRegistry()
    opening = params["open"]
    streams.open(
        opening["stream_id"],
        schema=opening.get("schema"),
        total_estimate=opening.get("total_estimate"),
    )
    for chunk in params["chunks"]:
        streams.chunk(
            opening["stream_id"],
            seq=chunk["seq"],
            data=chunk.get("data"),
            ref=chunk.get("ref"),
        )
    closing = params["close"]
    streams.close(closing["stream_id"], status=closing["status"], summary=closing.get("summary"))
    view = streams.view(closing["stream_id"])
    return {
        "outcome": "accept",
        "state": {
            "order": [chunk["seq"] for chunk in view["chunks"]],
            "missing": view["missing"],
            "received": view["received"],
        },
    }


def _board_with(context: list) -> task.TaskBoard:
    board = task.TaskBoard()
    for document in context:
        if "task_id" in document:
            board.add(task.Task.from_document(document))
    return board


def _check_c4_send(message: dict, context: list, params: dict) -> dict:
    # §8.4: peer mode requires session_id, which the envelope schema enforces.
    envelope.validate(message)

    board = _board_with(context)
    current = board.get((message.get("task") or {}).get("id"))
    if current is None:
        return {"outcome": "accept", "state": {"validated": True}}

    if params.get("handoff_accepted"):
        for document in context:
            if document.get("type") == "handoff":
                board.handoff(current, document, renewed_consent=True)

    if message["type"] == "result":
        board.accept_result(message)
        return {"outcome": "accept", "state": {"task_status": current.status}}

    board.require_owner(current.task_id, message["from"])
    return {"outcome": "accept", "state": {"owner": current.owner}}


def _check_c4_use(token: dict, envelope: dict, params: dict) -> dict:
    capability.validate_token(token)
    authority = capability.CapabilityAuthority()

    audience = _receiver(envelope)
    authority.check_binding(token, envelope, audience=audience)
    authority.check_validity(token, now=parse_timestamp(envelope["ts"]))

    task.check_budget(
        token.get("constraints", {}).get("max_budget") or {}, params.get("consumed") or {}
    )

    risk = params.get("risk") or _risk_of(envelope)
    authority.require_consent(token, risk=risk)
    return {
        "outcome": "accept",
        "state": {
            "audience": audience,
            "budget_ok": True,
            "peer_mode": bool(params.get("peer_mode")),
        },
    }


def _check_c4_delegate(message: dict, parent_document: dict) -> dict:
    board = task.TaskBoard()
    parent = board.add(task.Task.from_document(parent_document))
    envelope.validate(message)
    child = board.delegate(parent.task_id, message)
    return {
        "outcome": "accept",
        "state": {
            "child_task_id": child.task_id,
            "remaining": task.remaining_budget(parent.budget, parent.consumed),
        },
    }


def _check_c4_handoff(message: dict, context: list, params: dict) -> dict:
    board = task.TaskBoard()
    documents = [document for document in context if "task_id" in document]
    current = documents[0] if documents else None
    record = task.Task.from_document(current) if current else task.Task.from_message(message)
    board.add(record)

    before = record.snapshot()
    result = board.handoff(
        record,
        message,
        risk=params.get("risk"),
        renewed_consent=bool(params.get("renewed_consent", False)),
        accepted=bool(params.get("handoff_accepted", True)),
    )
    after = record.snapshot()
    return {
        "outcome": "accept",
        "state": {
            "handoff_result": result,
            "owner": after["owner"],
            "budget_unchanged": before["budget"] == after["budget"],
            "task_status_unchanged": before["status"] == after["status"],
        },
    }


def _running_task(board: task.TaskBoard, document: dict) -> task.Task:
    record = board.add(task.Task.from_document(document))
    if record.status == "created":
        board.transition(record, "accepted")
    if record.status == "accepted":
        board.transition(record, "running")
    return record


def _check_c4_restart(primary: dict, params: dict) -> dict:
    """Fail or reschedule unfinished tasks after a restart and audit it (§3.7)."""

    if primary is None:
        raise ValueError("C4 restart case needs an input.ref task")
    policy = params.get("policy", "fail")
    with tempfile.TemporaryDirectory() as tmp:
        store = JsonStore(Path(tmp) / "bus.json")
        board = task.TaskBoard(store=store)
        record = _running_task(board, primary)

        # Drop the in-memory board and reopen the tree from disk.
        board = task.TaskBoard(store=store)
        report = board.recover(policy=policy)

        ledger = audit.AuditLedger(trace_id="trace_c4_08", store=store)
        for event in report["audit"]:
            ledger.append(event)

        reopened = task.TaskBoard(store=store)
        stored = reopened.require(record.task_id)
        verified = audit.AuditLedger(trace_id="trace_c4_08", store=store).verify()

    return {
        "outcome": "accept",
        "state": {
            "task_status": stored.status,
            "recovered_count": len(report["recovered_tasks"]),
            "audited": bool(report["audit"]),
            "audit_verified": verified,
        },
    }


def _check_c4_replay(primary: dict, params: dict) -> dict:
    """Mark an intent-only effect unknown and block replay until reconciliation."""

    if primary is None:
        raise ValueError("C4 replay case needs an input.ref task")
    intent_ref = params.get("intent_ref", "intent_c4_09")
    with tempfile.TemporaryDirectory() as tmp:
        store = JsonStore(Path(tmp) / "bus.json")
        board = task.TaskBoard(store=store)
        record = _running_task(board, primary)
        intent = board.record_effect_intent(
            record.task_id,
            intent_ref=intent_ref,
            target=params.get("target", "calendar:primary"),
            idempotency_key=params.get("idempotency_key", "idem_c4_09"),
        )

        # Write effect.intent, then crash before an outcome can be recorded.
        ledger = audit.AuditLedger(trace_id="trace_c4_09", store=store)
        ledger.append(
            {
                "audit_id": intent["intent_ref"],
                "actor": "system://osap/bus",
                "action": "effect.intent",
                "phase": "intent",
                "target": intent["target"],
                "decision": "allow",
                "task_id": intent["task_id"],
                "extensions": {"idempotency_key": intent.get("idempotency_key")},
            }
        )

        board = task.TaskBoard(store=store)
        ledger = audit.AuditLedger(trace_id="trace_c4_09", store=store)
        report = board.recover()
        for event in report["audit"]:
            ledger.append(event)

        reopened = task.TaskBoard(store=store)
        stored = reopened.require(record.task_id)
        try:
            reopened.require_replay_allowed(intent["intent_ref"])
            replay_blocked = False
        except OsapError as error:
            replay_blocked = (
                error.code == "POLICY_DENIED"
                and error.details.get("reason") == "reconciliation_required"
            )
        verified = audit.AuditLedger(trace_id="trace_c4_09", store=store).verify()

    return {
        "outcome": "accept",
        "state": {
            "task_status": stored.status,
            "effect_state": report["effects"]["effect_state"],
            "requires_reconciliation": report["effects"]["requires_reconciliation"],
            "replay_blocked": replay_blocked,
            "audited": bool(report["audit"]),
            "audit_verified": verified,
        },
    }


# --- C5 context fabric ------------------------------------------------------


def _check_c5(case: dict, documents: dict) -> dict:
    operation = case.get("operation")
    primary = documents.get("primary")
    params = (case.get("input") or {}).get("params") or {}

    if operation == "resolve":
        return _check_c5_resolve(primary, params)
    if operation == "cancel":
        return _check_c5_cancel(primary, params)
    if operation == "delete":
        return _check_c5_delete(params)
    if operation == "cache":
        return _check_c5_cache(primary, params)
    if operation == "declare":
        return _check_c5_declare(params)
    return {"outcome": "skip", "reason": f"C5 operation {operation!r} has no automated check"}


def _check_c5_resolve(handle: dict, params: dict) -> dict:
    fabric = context.ContextFabric()
    now = parse_timestamp(handle["created_at"])
    agent = handle.get("audience") or params.get("agent")
    granted = params.get("granted_actions") or [context.RESOLVE_ACTION]

    resolved = fabric.resolve(
        handle,
        agent=agent,
        granted_actions=granted,
        now=now,
        os_permission=params.get("os_permission", "granted"),
        egress=bool(params.get("egress")),
        user_approval=bool(params.get("user_approval")),
    )

    if "source_labels" in params:
        # §9.4: a derived object may not lower its label; report the effective one.
        report = context.label_violation(handle, params["source_labels"])
        return {
            "outcome": "observe",
            "state": {**report, "resolved": True, "audit": fabric.audit[-1]},
        }

    return {
        "outcome": "accept",
        "state": {
            "handle": resolved["handle"],
            "label": resolved["label"],
            "decision": fabric.audit[-1]["decision"],
            "audit_action": fabric.audit[-1]["action"],
        },
    }


def _check_c5_cancel(board: dict, params: dict) -> dict:
    report = context.close_blackboard(board, task_ended=bool(params.get("task_ended", True)))
    return {"outcome": "accept", "state": report}


def _check_c5_delete(params: dict) -> dict:
    report = context.delete_object(
        params["object"],
        reference_count=int(params.get("reference_count", 0)),
        hard_delete=bool(params.get("hard_delete", False)),
    )
    return {"outcome": "observe", "state": report}


def _check_c5_cache(handle: dict, params: dict) -> dict:
    report = context.cache_window(
        handle,
        requested_ttl=int(params["cache_ttl"]),
        elapsed_seconds=int(params.get("elapsed_seconds", 0)),
    )
    return {"outcome": "accept", "state": report}


def _check_c5_declare(params: dict) -> dict:
    if "memory_query_sources" in params:
        return {
            "outcome": "observe",
            "state": context.memory_promotions(list(params["memory_query_sources"])),
        }

    declares = {
        "quota": bool(params.get("declares_quota")),
        "garbage_collection": bool(params.get("declares_gc")),
        "crash_recovery": bool(params.get("declares_crash_recovery")),
        "encryption": bool(params.get("declares_encryption")),
        "path_safety": bool(params.get("declares_path_safety")),
        "deletion": bool(params.get("declares_deletion")),
    }
    report = context.storage_declaration(params.get("cf_mode", "os_native"), declares)
    return {"outcome": "observe", "state": report}


# --- C6 federation ----------------------------------------------------------


def _check_c6(case: dict, documents: dict) -> dict:
    operation = case.get("operation")
    primary = documents.get("primary")

    if operation == "index":
        return {"outcome": "accept", "state": federation.project(primary)}
    return {"outcome": "skip", "reason": f"C6 operation {operation!r} has no automated check"}


# --- C7 audit and full path -------------------------------------------------


def _check_c7(case: dict, documents: dict) -> dict:
    operation = case.get("operation")
    primary = documents.get("primary")
    params = (case.get("input") or {}).get("params") or {}

    if operation == "export":
        return _check_c7_export(primary, params)
    if operation == "send":
        return _check_c7_send(params)
    if operation == "replay":
        return {"outcome": "accept", "state": _replay(params)}
    if operation == "restart":
        return {"outcome": "accept", "state": audit.recover_effects(primary["events"])}
    if operation == "declare":
        return {"outcome": "observe", "state": _compromised_bus(params)}
    if operation == "publish":
        return _check_c7_publish((case.get("input") or {}).get("params") or {})
    return {"outcome": "skip", "reason": f"C7 operation {operation!r} has no automated check"}


def _check_c7_publish(params: dict) -> dict:
    broker = events_module()
    for subscription in params["subscribers"]:
        broker.subscribe(subscription["agent"], topics=subscription["topics"])
    report = broker.publish(
        params["topic"],
        event=params["event"],
        sender="agent://com.example.calendar/agent#9c",
    )
    # Re-publishing the same event id must not deliver again (§7.4).
    redelivered = broker.publish(params["topic"], event=params["event"])["delivered"]
    return {
        "outcome": "accept",
        "state": {"delivered": report["delivered"], "redelivered": len(redelivered)},
    }


def _check_c7_export(chain: dict, params: dict) -> dict:
    if params.get("redact"):
        report = audit.redact_chain(chain)
        return {
            "outcome": "accept",
            "state": {
                "redacted": report["redacted"],
                "chain_verified": report["chain_verified"],
                "plaintext_recoverable": report["plaintext_recoverable"],
            },
        }

    audit.verify_chain(chain)
    state = {"chain_verified": True}
    if params.get("aggregate_metering"):
        # Budget aggregation is derived data: recomputed FROM the chain,
        # never stored in it (standard.md §10.5, inference.metered).
        metered = [
            event for event in (chain.get("events") or [])
            if event.get("action") == "inference.metered"
        ]
        state["metering"] = {
            "events": len(metered),
            "tokens_in": sum(int(event.get("tokens_in", 0)) for event in metered),
            "tokens_out": sum(int(event.get("tokens_out", 0)) for event in metered),
        }
    return {"outcome": "accept", "state": state}


def _check_c7_send(params: dict) -> dict:
    report = audit.authorize_cross_user(
        params["sender_user"],
        params["receiver_user"],
        enabled=bool(params.get("cross_user_enabled", False)),
        sender_consented=bool(params.get("sender_consented", False)),
        receiver_consented=bool(params.get("receiver_consented", False)),
    )
    return {"outcome": "accept", "state": report}


def _replay(params: dict) -> dict:
    return audit.replay_effect(
        params["idempotency_key"],
        repeat=int(params.get("repeat", 1)),
        replay=bool(params.get("replay", True)),
    )


def _compromised_bus(params: dict) -> dict:
    return audit.compromised_bus_declaration(
        bus_compromised=bool(params.get("bus_compromised", False)),
        claims_p0_protection=bool(params.get("claims_p0_protection", False)),
    )
