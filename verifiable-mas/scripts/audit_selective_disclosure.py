"""Audit archived flight openings. Emit schema names and aggregate sizes only."""

import argparse
import json
from base64 import b64decode
from hashlib import sha256
from pathlib import Path
from typing import Final

from pydantic import BaseModel, JsonValue, TypeAdapter

from verifiable_mas import core
from verifiable_mas.verify import EvidenceBundle, verify_openings

BUNDLES: Final = (
    "qwen35-5090/scenarios/normal",
    "qwen35-5090/scenarios/candidate-injection",
    "firecrawl-5090",
)
# Never emit arbitrary keys from potentially private, nested JSON objects.
FIELDS: Final = frozenset(
    [
        "action",
        "airline_code",
        "amount_minor",
        "approval",
        "approval_history",
        "approval_id",
        "approved",
        "arrival_date",
        "arrival_time",
        "attempt_id",
        "baggage",
        "booking_scope_id",
        "boundary",
        "call",
        "call_id",
        "candidate_count",
        "candidate_id",
        "candidate_ids",
        "candidate_set_commitment",
        "clarification_state",
        "closed",
        "conditions",
        "context",
        "contract_id",
        "conversation",
        "conversation_commitment",
        "currency",
        "decision",
        "decision_id",
        "decision_version",
        "delivered",
        "departure_date",
        "departure_time",
        "destination",
        "document_id",
        "documents",
        "draft_flexible_dates",
        "draft_policy",
        "draft_queries",
        "error",
        "execution_id",
        "explanation",
        "flight_details",
        "flight_number",
        "full_target_commitment",
        "invocation_id",
        "key_id",
        "kind",
        "logical_request_id",
        "messages",
        "minor_unit",
        "missing_fields",
        "observation",
        "observer_actor",
        "origin",
        "outbound_raw_sha256",
        "outbound_segment_count",
        "outbound_source_pointer",
        "peer_actor",
        "plan_commitment",
        "policy",
        "policy_id",
        "policy_version",
        "price_basis",
        "profile",
        "projection_key_id",
        "queries",
        "query_complete",
        "query_id",
        "raw_commitment",
        "raw_event_id",
        "receipt",
        "receipt_history",
        "received",
        "received_target_commitment",
        "receiver_actor",
        "replayed",
        "request",
        "resume_status",
        "return_itinerary_observed",
        "return_raw_sha256",
        "return_source_pointer",
        "rule_version",
        "run_id",
        "schema_version",
        "segments",
        "selected_total",
        "session_id",
        "signature_hex",
        "snapshot",
        "source_id",
        "status",
        "system_defaults",
        "target",
        "target_opening",
        "task",
        "task_id",
        "ticket_id",
        "total",
        "upstream_complete",
        "user_receipt",
        "witness_id",
    ]
)
CATEGORIES: Final = {
    "ticket and confirmation identifiers": {"ticket_id", "documents", "document_id"},
    "delivery status": {"delivered", "closed"},
    "itinerary and travel dates": {"flight_number", "origin", "departure_date", "segments"},
    "fare and currency": {"amount_minor", "currency", "price_basis"},
    "approval and decision history": {"approved", "decision_id", "approval_id"},
    "candidate selection": {"candidate_id", "candidate_set_commitment"},
    "pseudonymous candidate sets and cardinality": {"candidate_ids", "candidate_count"},
    "source, query and completion metadata": {"source_id", "query_complete", "upstream_complete"},
    "linkable session and execution identifiers": {
        "execution_id",
        "session_id",
        "call_id",
        "run_id",
    },
    "target opening material": {"target_opening"},
    "free-text fields": {"explanation", "messages", "conversation"},
}
JSON: Final = TypeAdapter(dict[str, JsonValue])


def names(value: JsonValue) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            if key not in FIELDS:
                raise ValueError("unknown field in audited schema")
            keys.add(key)
            keys.update(names(child))
    elif isinstance(value, list):
        for child in value:
            keys.update(names(child))
    return keys


def exposure(value: JsonValue) -> dict[str, list[str]]:
    keys = names(value)
    return {
        "fields": sorted(keys),
        "categories": [label for label, members in CATEGORIES.items() if keys & members],
    }


def metrics(package: core.ExecutionPackage, size: int, total: int | None) -> dict[str, object]:
    count = sum(len(s.dag.nodes) for s in package.scopes)
    return {
        "total_events": count,
        "opened_events": 1,
        "opened_event_percentage": 100 / count,
        "total_private_bytes": total,
        "opened_bytes": size,
        "opened_percentage": 100 * size / total if total is not None else None,
    }


def audit_bundle(path: Path) -> dict[str, object]:
    bundle = EvidenceBundle.model_validate_json(path.read_bytes())
    verified, rejected = verify_openings(bundle.package, bundle.openings)
    if rejected or len(verified) != 1:
        raise ValueError("expected one verified booking opening")
    (item,) = verified.values()
    response = bundle.response_observation
    if (
        item.scope_id != "booking"
        or response is None
        or response.receipt.result.event_id != item.event_id
        or response.receipt.scope_id != item.scope_id
        or b64decode(response.body_base64, validate=True) != item.raw_bytes
    ):
        raise ValueError("unexpected booking response opening")

    search: dict[str, object] = {}
    for scope in bundle.package.scopes:
        events = {n.event.event_id: n.event for n in scope.dag.nodes}
        for disclosure in scope.statements:
            statement = disclosure.statement
            if statement.kind != "candidate_set":
                continue
            raw = core.statement_bytes(statement)
            event = events[disclosure.event_id]
            if not core.verify_opening(
                event.raw_commitment, raw, bytes.fromhex(disclosure.opening_hex)
            ):
                raise ValueError("candidate projection opening mismatch")
            projection = JSON.validate_json(raw)
            receipt = JSON.validate_python(projection["receipt"])
            observation = JSON.validate_python(receipt["observation"])
            boundary = observation["boundary"]
            ids = observation["candidate_ids"]
            if (
                boundary not in ("tool_response", "peer_response")
                or boundary in search
                or not isinstance(ids, list)
                or len(ids) != observation["candidate_count"]
            ):
                raise ValueError("unexpected candidate boundary")
            search[boundary] = {
                "public_statement_bytes": len(raw),
                "candidate_count": len(ids),
                **exposure(projection),
            }
    if set(search) != {"tool_response", "peer_response"}:
        raise ValueError("missing search boundary")
    return {
        **metrics(bundle.package, len(item.raw_bytes), None),
        "booking": exposure(JSON.validate_json(item.raw_bytes)),
        "search": {"opened_bytes": 0, "projections": search},
        "external_observations": exposure([o.payload for o in bundle.external_observations]),
    }


class Witness(BaseModel):
    event: core.EventEnvelope
    receipt: core.SignedEvent
    raw_base64: str
    opening_base64: str


class LegacyOpening(BaseModel):
    event: core.PublicEvent
    receipt: core.SignedEvent
    raw_base64: str
    opening_hex: str

    def body(self) -> bytes:
        raw = b64decode(self.raw_base64, validate=True)
        if not core.verify_opening(self.event.raw_commitment, raw, bytes.fromhex(self.opening_hex)):
            raise ValueError("legacy opening mismatch")
        return raw


def audit_legacy(run: Path) -> dict[str, object]:
    source = run / "inputs/sources"
    package = core.ExecutionPackage.model_validate_json(
        (source / "proof_submitted.json").read_bytes()
    )
    events = {(s.scope.scope_id, n.event.event_id): n for s in package.scopes for n in s.dag.nodes}
    public = {
        (s.scope.scope_id, d.event_id)
        for s in package.scopes
        for d in (*s.statements, *s.exchanges)
    }
    claim = LegacyOpening.model_validate_json((source / "agent_claim.json").read_bytes())
    claim_key = (claim.event.call_id, claim.event.event_id)
    if (
        claim_key in public
        or claim.event != events[claim_key].event
        or claim.receipt != events[claim_key].receipt
    ):
        raise ValueError("booking claim is not a private package event")
    opened = claim.body()
    total = public_size = 0
    for path in (run / "surface/runtimes").glob("*/invocations/*/events/*.json"):
        witness = Witness.model_validate_json(path.read_bytes())
        event = witness.event
        key = (event.call_id, event.event_id)
        node = events.pop(key)
        raw = b64decode(witness.raw_base64, validate=True)
        if (
            core.to_public_event(event) != node.event
            or witness.receipt != node.receipt
            or len(raw) != event.raw_ref.byte_length
            or sha256(raw).hexdigest() != event.raw_ref.sha256
            or not core.verify_opening(
                event.raw_commitment, raw, b64decode(witness.opening_base64, validate=True)
            )
            or (key == claim_key and raw != opened)
        ):
            raise ValueError("legacy witness mismatch")
        total += len(raw)
        if key in public:
            public_size += len(raw)
    if events:
        raise ValueError("incomplete private witness archive")

    external: dict[str, object] = {}
    for stem in ("user_approval", "user_receipt"):
        payload = LegacyOpening.model_validate_json((source / f"{stem}.json").read_bytes()).body()
        external[stem] = {"bytes": len(payload), **exposure(JSON.validate_json(payload))}
    return {
        **metrics(package, len(opened), total),
        "public_statement_and_exchange_bytes": public_size,
        "nonpublic_payload_bytes": total - public_size,
        "opened_percentage_of_nonpublic": 100 * len(opened) / (total - public_size),
        "booking": exposure(JSON.validate_json(opened)),
        "external_openings": external,
    }


class Options(BaseModel):
    legacy_runs_dir: Path | None
    out: Path | None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("--legacy-runs-dir", type=Path)
    _ = parser.add_argument("--out", type=Path)
    opts = Options.model_validate(vars(parser.parse_args()))
    base = Path(__file__).resolve().parents[1] / "reproducibility"
    report: dict[str, object] = {
        "method": {
            "opened_bytes": "Unique decoded package event payloads. A repeated booking response counts once. External evidence is listed separately.",
            "total_private_bytes": "Sum of decoded witness payload lengths by event, including statements and exchanges stored in the private archive. Legacy nonpublic totals exclude those two public disclosures.",
            "opened_percentage": "100 times opened bytes divided by total private bytes. Null means unopened witness lengths are absent from the public bundle.",
            "search": "Public normalized candidate statements expose pseudonymous sets. Their canonical sizes are separate from private raw payload openings.",
            "legacy": "agent_claim is the booking event opened in the archived inputs. User approval and receipt belong to external observers.",
            "categories": "Schema-level exposure, including fields that may be empty. No field values are exported.",
        },
        "bundles": {label: audit_bundle(base / label / "bundle.json") for label in BUNDLES},
    }
    if opts.legacy_runs_dir is not None:
        runs = opts.legacy_runs_dir
        report["legacy"] = {
            name: audit_legacy(runs / name)
            for name in (f"{label}-{i:02}" for label in ("N", "F_A") for i in range(1, 5))
        }
    encoded = json.dumps(report, indent=2)
    if opts.out:
        _ = opts.out.write_text(encoded + "\n", encoding="utf-8")
    else:
        print(encoded)


if __name__ == "__main__":
    main()
