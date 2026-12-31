"""Compare three history checks on one flight execution and its alternate submissions."""

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path

from pydantic import JsonValue

from verifiable_mas.anchor import CheckpointPolicy, EvmConfig
from verifiable_mas.core import (
    ChildDeclaration,
    DagViolationError,
    EventKind,
    ExecutionPackage,
    ExecutionSeal,
    PublicEvent,
    Representation,
    ResultBinding,
    ScopeProof,
    StatementDisclosure,
    Verdict,
    canonical_bytes,
    checkpoint_digest,
    event_digest,
    public_leaf_bytes,
    statement_bytes,
    tree_root,
    verify_checkpoint_signature,
    verify_dag,
    verify_opening,
)
from verifiable_mas.verify import AxisVerdict, EvidenceBundle, VerifierTrust, verify_all

from .attacks import Scenario
from .plugin import build_plugin
from .runner import Run, run_same_key_cases
from .services import ACTORS


def verify_otel_trace(telemetry: Mapping[str, JsonValue]) -> AxisVerdict:
    """Check unsigned correlation attributes emitted by the flight OTel log exporter.

    The exporter exposes task, scope and event IDs. Native span IDs and parents are absent.
    A complete set of correlated records says nothing about the authenticity of their data.
    """
    tasks: set[str] = set()
    events: set[tuple[str, str]] = set()
    for actor in ACTORS:
        records = telemetry.get(actor)
        if not isinstance(records, list) or not records:
            return AxisVerdict(status=Verdict.INSUFFICIENT, reason="missing_actor_telemetry")
        for record in records:
            if not isinstance(record, dict):
                return AxisVerdict(status=Verdict.FALSIFIED, reason="invalid_telemetry_record")
            task = record.get("vmas.task_id")
            scope = record.get("vmas.scope_id")
            event = record.get("vmas.event_id")
            if (
                not isinstance(task, str)
                or not task
                or not isinstance(scope, str)
                or not scope
                or not isinstance(event, str)
                or not event
            ):
                return AxisVerdict(status=Verdict.INSUFFICIENT, reason="missing_trace_identity")
            tasks.add(task)
            if len(tasks) != 1 or (scope, event) in events:
                return AxisVerdict(status=Verdict.FALSIFIED, reason="inconsistent_trace_identity")
            events.add((scope, event))
    return AxisVerdict(
        status=Verdict.VERIFIED,
        reason="otel_trace_structure_verified",
        checks=("actor_presence", "task_scope_event_correlation"),
        details={"actors": len(ACTORS), "events": len(events)},
    )


class _LogFailure(Exception):
    def __init__(self, reason: str, status: Verdict = Verdict.FALSIFIED) -> None:
        super().__init__(reason)
        self.verdict: AxisVerdict = AxisVerdict(status=status, reason=reason)


def _check_openings(proof: ScopeProof, events: Mapping[str, PublicEvent]) -> None:
    expected = {
        e.event_id
        for e in events.values()
        if e.representation == Representation.NORMALIZED
        and e.kind in (EventKind.STATE, EventKind.SEND, EventKind.RECEIVE)
    }
    for disclosure in (*proof.statements, *proof.exchanges):
        if disclosure.event_id not in expected:
            raise _LogFailure("unexpected_disclosure")
        expected.remove(disclosure.event_id)
        event = events[disclosure.event_id]
        if isinstance(disclosure, StatementDisclosure):
            if event.kind != EventKind.STATE:
                raise _LogFailure("statement_event_mismatch")
            statement = disclosure.statement
            if isinstance(statement, ExecutionSeal) and (
                proof.scope.role != "execution" or event.sequence != len(events) - 1
            ):
                raise _LogFailure("invalid_execution_seal_position")
            if isinstance(statement, ResultBinding):
                result = events.get(statement.event_id)
                if (
                    result is None
                    or statement.scope_id != proof.scope.scope_id
                    or result.kind != EventKind.SEND
                    or result.representation != Representation.RAW
                    or result.sequence >= event.sequence
                    or result.raw_commitment != statement.output_commitment
                ):
                    raise _LogFailure("result_event_mismatch")
            raw = statement_bytes(statement)
        else:
            exchange = disclosure.statement
            actor = (
                exchange.sender_actor if exchange.direction == "send" else exchange.receiver_actor
            )
            if (
                event.kind.value != exchange.direction
                or exchange.task_id != proof.scope.task.task_id
                or actor != proof.scope.actor_id
            ):
                raise _LogFailure("exchange_event_mismatch")
            raw = canonical_bytes(exchange)
        if not verify_opening(event.raw_commitment, raw, bytes.fromhex(disclosure.opening_hex)):
            raise _LogFailure("disclosure_opening_mismatch")
    if expected:
        raise _LogFailure("missing_disclosure", Verdict.INSUFFICIENT)


def _check_scope(
    proof: ScopeProof, scopes: Mapping[str, ScopeProof], trust: VerifierTrust
) -> list[str]:
    scope = proof.scope
    if (scope.task, scope.context, scope.execution_id) != (
        trust.task,
        trust.context,
        trust.execution_id,
    ):
        raise _LogFailure("scope_descriptor_mismatch")
    # verify_dag authenticates each receipt and traverses the ancestry of every closure.
    verify_dag(proof.dag, trust.context, trust.registry)
    nodes = sorted(proof.dag.nodes, key=lambda n: n.event.sequence)
    if nodes[-1].event.kind != EventKind.CLOSURE:
        raise _LogFailure("missing_scope_closure", Verdict.INSUFFICIENT)
    if any(
        n.event.call_id != scope.scope_id
        or n.event.observer.actor_id != scope.actor_id
        or n.receipt.key_id != scope.key_id
        or n.event.logical_request_id != nodes[-1].event.logical_request_id
        or n.event.observer != nodes[-1].event.observer
        for n in nodes
    ):
        raise _LogFailure("event_scope_identity_mismatch")

    events = {n.event.event_id: n.event for n in nodes}
    statements = {d.event_id: d.statement for d in proof.statements}
    _check_openings(proof, events)

    leaves = tuple(public_leaf_bytes(n.event, n.receipt) for n in nodes)
    checkpoints = {cp.header.tree_size: cp for cp in proof.checkpoints}
    if len(checkpoints) != len(proof.checkpoints):
        raise _LogFailure("duplicate_checkpoint")
    for cp in proof.checkpoints:
        h = cp.header
        if h.scope != scope or h.domain != trust.domain:
            raise _LogFailure("checkpoint_domain_or_scope_mismatch")
        if not verify_checkpoint_signature(cp, trust.registry):
            raise _LogFailure("invalid_checkpoint_signature")
        if h.tree_size > len(nodes):
            raise _LogFailure("missing_dag_evidence", Verdict.INSUFFICIENT)
        last = nodes[h.tree_size - 1].event
        if h.tree_root != tree_root(leaves[: h.tree_size]) or h.last_event_id != last.event_id:
            raise _LogFailure("prefix_root_mismatch")
        if h.closed != (last.kind == EventKind.CLOSURE) or h.statement != statements.get(
            last.event_id
        ):
            raise _LogFailure("checkpoint_event_mismatch")
    required = {len(nodes)}
    if trust.checkpoint_policy == CheckpointPolicy.PER_EVENT:
        required.update(range(1, len(nodes) + 1))
    elif trust.checkpoint_policy == CheckpointPolicy.TRANSITION:
        required.add(1)
        required.update(events[d.event_id].sequence for d in (*proof.statements, *proof.exchanges))
    if required - checkpoints.keys():
        raise _LogFailure("missing_checkpoint", Verdict.INSUFFICIENT)

    children: list[str] = []
    for event_id, declaration in statements.items():
        if not isinstance(declaration, ChildDeclaration):
            continue
        child = scopes.get(declaration.child_scope_id)
        if child is None:
            raise _LogFailure("missing_declared_scope", Verdict.INSUFFICIENT)
        desc = child.scope
        event = events[event_id]
        parent = checkpoints.get(event.sequence)
        digest = checkpoint_digest(parent) if parent is not None else event_digest(event)
        if (
            desc.role != "invocation"
            or desc.parent_scope_id != scope.scope_id
            or desc.parent_declaration_digest != digest
            or desc.actor_id != declaration.child_actor_id
            or desc.key_id != declaration.child_key_id
            or desc.operation != declaration.operation
            or desc.previous_scope_id != declaration.previous_scope_id
        ):
            raise _LogFailure("declared_child_identity_mismatch")
        children.append(desc.scope_id)
    return children


def _check_seal(root: ScopeProof, scopes: Mapping[str, ScopeProof]) -> None:
    seals = [d.statement for d in root.statements if isinstance(d.statement, ExecutionSeal)]
    if not seals:
        raise _LogFailure("missing_execution_seal", Verdict.INSUFFICIENT)
    if len(seals) != 1:
        raise _LogFailure("duplicate_execution_seal")
    (seal,) = seals
    closures = {c.scope_id: c for c in seal.closures}
    if len(closures) != len(seal.closures) or closures.keys() != scopes.keys() - {
        root.scope.scope_id
    }:
        raise _LogFailure("execution_seal_scope_set_mismatch")
    for scope_id, closure in closures.items():
        child = scopes[scope_id]
        terminal = max(child.checkpoints, key=lambda cp: cp.header.tree_size)
        if (
            closure.actor_id != child.scope.actor_id
            or closure.checkpoint_digest != checkpoint_digest(terminal)
        ):
            raise _LogFailure("execution_seal_closure_mismatch")
    selected = scopes.get(seal.result.scope_id)
    if selected is None or [
        d.statement for d in selected.statements if isinstance(d.statement, ResultBinding)
    ] != [seal.result]:
        raise _LogFailure("selected_result_mismatch")


def verify_signed_log_only(package: ExecutionPackage, trust: VerifierTrust) -> AxisVerdict:
    """Authenticate the submitted log against pinned actor keys, with no external history."""
    if (
        package.task != trust.task
        or package.context != trust.context
        or package.execution_id != trust.execution_id
        or package.root_scope_id != trust.root_scope_id
    ):
        return AxisVerdict(status=Verdict.FALSIFIED, reason="execution_binding_mismatch")
    try:
        package = ExecutionPackage.model_validate_json(
            package.model_dump_json(warnings="error", serialize_as_any=True)
        )
        scopes = {p.scope.scope_id: p for p in package.scopes}
        if len(scopes) != len(package.scopes):
            raise _LogFailure("duplicate_scope_proof")
        root = scopes.get(trust.root_scope_id)
        if root is None:
            raise _LogFailure("missing_root_scope", Verdict.INSUFFICIENT)
        if root.scope.role != "execution" or root.scope.actor_id != trust.root_actor_id:
            raise _LogFailure("execution_root_mismatch")
        seen: set[str] = set()
        pending = [trust.root_scope_id]
        while pending:
            scope_id = pending.pop()
            if scope_id in seen:
                raise _LogFailure("duplicate_child_declaration")
            seen.add(scope_id)
            pending.extend(_check_scope(scopes[scope_id], scopes, trust))
        if seen != scopes.keys():
            raise _LogFailure("unexpected_scope_proof")
        _check_seal(root, scopes)
    except _LogFailure as failure:
        return failure.verdict
    except DagViolationError as exc:
        return AxisVerdict(status=Verdict.FALSIFIED, reason=exc.code)
    except ValueError:
        return AxisVerdict(status=Verdict.FALSIFIED, reason="malformed_public_package")
    return AxisVerdict(
        status=Verdict.VERIFIED,
        reason="signed_log_signatures_and_dag_verified",
        checks=(
            "actor_signatures",
            "dag_closure",
            "disclosure_openings",
            "signed_prefixes",
            "declared_scopes",
            "execution_seal",
        ),
    )


def replay_original_checkpoints(bundle: EvidenceBundle, trust: VerifierTrust) -> AxisVerdict:
    """Diagnostic only. Keep the rewritten DAGs but use the original signed prefixes.

    With both sets of signed checkpoints present the SDK reports equivocation first.
    This second submission isolates its check of the event prefixes against the anchor.
    """
    snapshot = bundle.snapshot
    if snapshot is None:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="missing_snapshot")
    proofs: list[ScopeProof] = []
    for proof in bundle.package.scopes:
        records = tuple(
            r
            for r in snapshot.registrations
            if r.checkpoint.header.scope.scope_id == proof.scope.scope_id
        )
        if not records:
            return AxisVerdict(status=Verdict.INSUFFICIENT, reason="missing_checkpoint")
        proofs.append(
            proof.model_copy(
                update={
                    "scope": records[0].checkpoint.header.scope,
                    "checkpoints": tuple(r.checkpoint for r in records),
                    "references": tuple(r.publication for r in records),
                }
            )
        )
    package = bundle.package.model_copy(update={"scopes": tuple(proofs)})
    diagnostic = bundle.model_copy(update={"package": package})
    return verify_all(diagnostic, trust, plugins=(build_plugin(),)).v_hist


def _root(run: Run) -> ScopeProof:
    return next(p for p in run.bundle.package.scopes if p.scope.scope_id == run.trust.root_scope_id)


def _same_signers(original: Run, alternate: Run) -> bool:
    # Authenticate both sets of signed checkpoints under the original registry.
    snapshot = original.bundle.snapshot
    registry = original.trust.registry
    if snapshot is None or alternate.trust.registry != registry:
        return False
    expected = {(k.observer.actor_id, k.key_id) for k in registry}
    for checkpoints in (
        tuple(r.checkpoint for r in snapshot.registrations),
        tuple(cp for p in alternate.bundle.package.scopes for cp in p.checkpoints),
    ):
        actors = {(cp.header.scope.actor_id, cp.header.scope.key_id) for cp in checkpoints}
        if actors != expected or not all(
            verify_checkpoint_signature(cp, registry) for cp in checkpoints
        ):
            return False
    return True


def _verdict(axis: AxisVerdict) -> dict[str, JsonValue]:
    return {"status": axis.status.value, "reason": axis.reason}


def _export(directory: Path, run: Run, comparison: dict[str, JsonValue]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    _ = (directory / "bundle.json").write_text(run.bundle.model_dump_json() + "\n")
    _ = (directory / "trust.json").write_text(run.trust.model_dump_json() + "\n")
    # Match the expected.json contract of scripts/reproduce_paper.sh for CLI replay.
    report = run.report
    axes = {
        "v_hist": report.v_hist.status,
        "v_bind": report.v_bind.status,
        "v_claim": report.v_claim.status,
    }
    codes = {Verdict.FALSIFIED: 2, Verdict.ERROR: 1, Verdict.INSUFFICIENT: 3}
    code = next((code for status, code in codes.items() if status in axes.values()), 0)
    _ = (directory / "expected.json").write_text(
        json.dumps({**axes, "exit_code": code}, indent=2) + "\n"
    )
    _ = (directory / "comparison.json").write_text(json.dumps(comparison, indent=2) + "\n")


async def run_same_key_comparison_async(
    *,
    policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT,
    evm: EvmConfig | None = None,
    tcp: bool = False,
    export_dir: Path | None = None,
    allow_remote_registry: bool = False,
) -> dict[str, JsonValue]:
    """Compare trace presence, signed-log consistency and anchored execution history."""
    runs = await run_same_key_cases(
        policy=policy, evm=evm, tcp=tcp, allow_remote_registry=allow_remote_registry
    )
    original = runs[Scenario.NORMAL.value]
    rewrite = runs[Scenario.SAME_KEY_REWRITE.value]
    snapshot = original.bundle.snapshot
    assert snapshot is not None
    cases: dict[str, JsonValue] = {}
    for name, run in runs.items():
        root = _root(run)
        row: dict[str, JsonValue] = {
            "otel": _verdict(verify_otel_trace(run.telemetry)),
            "signed_log": _verdict(verify_signed_log_only(run.bundle.package, run.trust)),
            "proposed": _verdict(run.report.v_hist),
            "v_claim": _verdict(run.report.v_claim),
            "v_bind": _verdict(run.report.v_bind),
            "dag_root": root.dag.root_hash,
            "checkpoint_root": root.checkpoints[-1].header.tree_root,
        }
        if name in (Scenario.SAME_KEY_REWRITE.value, "same-key-single-edit"):
            row["original_checkpoints_replay"] = _verdict(
                replay_original_checkpoints(run.bundle, run.trust)
            )
        cases[name] = row
    before, after = _root(original), _root(rewrite)
    comparison: dict[str, JsonValue] = {
        "policy": policy.value,
        "checkpoint_count": len(snapshot.registrations),
        "same_public_keys": _same_signers(original, rewrite),
        "root_hashes_differ": (
            before.dag.root_hash != after.dag.root_hash
            and before.checkpoints[-1].header.tree_root != after.checkpoints[-1].header.tree_root
        ),
        "proposed_axis": "v_hist",
        "cases": cases,
    }
    if export_dir is not None:
        _export(export_dir / "same_key_rewrite", rewrite, comparison)
    return comparison


def run_same_key_comparison(
    *,
    policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT,
    evm: EvmConfig | None = None,
    tcp: bool = False,
    export_dir: Path | None = None,
    allow_remote_registry: bool = False,
) -> dict[str, JsonValue]:
    return asyncio.run(
        run_same_key_comparison_async(
            policy=policy,
            evm=evm,
            tcp=tcp,
            export_dir=export_dir,
            allow_remote_registry=allow_remote_registry,
        )
    )
