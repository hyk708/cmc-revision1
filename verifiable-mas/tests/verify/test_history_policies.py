import pytest

from verifiable_mas import core
from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.anchor.snapshot import compute_snapshot_pin
from verifiable_mas.verify import verify_history

from .fixtures import ROOT_KEY, evidence


@pytest.mark.parametrize("policy", list(CheckpointPolicy))
def test_policies(policy: CheckpointPolicy) -> None:
    bundle, trust = evidence(policy)
    verdict = verify_history(bundle.package, bundle.snapshot, trust)
    assert verdict.status == core.Verdict.VERIFIED, verdict
    assert ("ordering_mode:offchain_fallback" in verdict.checks) == (
        policy == CheckpointPolicy.SCOPE_CLOSE
    )


def test_no_policy_downgrade() -> None:
    bundle, trust = evidence(CheckpointPolicy.SCOPE_CLOSE)
    assert (
        verify_history(
            bundle.package,
            bundle.snapshot,
            trust.model_copy(update={"checkpoint_policy": CheckpointPolicy.PER_EVENT}),
        ).status
        == core.Verdict.INSUFFICIENT
    )


@pytest.mark.parametrize("withhold", ["checkpoint", "child", "both"])
def test_prefix_conflict_before_missing_evidence(withhold: str) -> None:
    bundle, trust = evidence()
    root, child = bundle.package.scopes
    first, *rest = root.dag.nodes
    first = first.model_copy(
        update={"event": first.event.model_copy(update={"raw_commitment": "0" * 64})}
    )
    root = root.model_copy(update={"dag": root.dag.model_copy(update={"nodes": (first, *rest)})})
    if withhold != "child":
        root = root.model_copy(update={"checkpoints": root.checkpoints[:2] + root.checkpoints[3:]})
    scopes = (child, root) if withhold == "checkpoint" else (root,)
    package = bundle.package.model_copy(update={"scopes": scopes})
    verdict = verify_history(package, bundle.snapshot, trust)
    assert (verdict.status, verdict.reason) == (core.Verdict.FALSIFIED, "prefix_root_mismatch")


@pytest.mark.parametrize("omitted", ["child", "event", "checkpoint"])
def test_omission(omitted: str) -> None:
    bundle, trust = evidence()
    root, child = bundle.package.scopes
    if omitted == "event":
        root = root.model_copy(
            update={
                "dag": root.dag.model_copy(
                    update={"nodes": root.dag.nodes[:1] + root.dag.nodes[2:]}
                )
            }
        )
    elif omitted == "checkpoint":
        root = root.model_copy(update={"checkpoints": root.checkpoints[1:]})
    package = bundle.package.model_copy(
        update={"scopes": (root,) if omitted == "child" else (root, child)}
    )
    assert verify_history(package, bundle.snapshot, trust).status == core.Verdict.INSUFFICIENT


def test_equivocation() -> None:
    bundle, trust = evidence()
    snap = bundle.snapshot
    assert snap is not None
    one = snap.registrations[0]
    other = core.sign_checkpoint(
        one.checkpoint.header.model_copy(update={"tree_root": "0" * 64}), ROOT_KEY.private_key
    )
    snap = snap.model_copy(
        update={
            "registrations": (*snap.registrations, one.model_copy(update={"checkpoint": other}))
        }
    )
    verdict = verify_history(
        bundle.package,
        snap,
        trust.model_copy(update={"expected_snapshot_pin": compute_snapshot_pin(snap)}),
    )
    assert (verdict.status, verdict.reason) == (core.Verdict.FALSIFIED, "checkpoint_equivocation")


@pytest.mark.parametrize(
    "reason",
    [
        "missing_snapshot",
        "missing_snapshot_pin",
        "snapshot_domain_mismatch",
        "snapshot_pin_mismatch",
    ],
)
def test_pin_gate(reason: str) -> None:
    bundle, trust = evidence()
    snap = bundle.snapshot
    if reason == "missing_snapshot":
        snap = None
    elif reason == "missing_snapshot_pin":
        trust = trust.model_copy(update={"expected_snapshot_pin": None})
    elif reason == "snapshot_domain_mismatch":
        trust = trust.model_copy(update={"domain": trust.domain.model_copy(update={"chain_id": 2})})
    else:
        trust = trust.model_copy(update={"expected_snapshot_pin": "0" * 64})
    verdict = verify_history(bundle.package, snap, trust)
    assert (verdict.status, verdict.reason) == (core.Verdict.INSUFFICIENT, reason)


def test_transition_rejects_broken_consistency_link(monkeypatch: pytest.MonkeyPatch) -> None:
    from verifiable_mas.verify import history

    def corrupt(leaves: tuple[bytes, ...], old_size: int) -> tuple[str, ...]:
        proof = core.consistency_proof(leaves, old_size)
        return ("0" * 64, *proof[1:]) if old_size == 1 and len(leaves) > 2 else proof

    monkeypatch.setattr(history, "consistency_proof", corrupt)
    bundle, trust = evidence(CheckpointPolicy.TRANSITION)
    assert (
        verify_history(bundle.package, bundle.snapshot, trust).reason
        == "prefix_consistency_mismatch"
    )


@pytest.mark.parametrize("ambiguous", ["actor_id", "observer_id"])
def test_trusted_registry_identity_must_be_unique(ambiguous: str) -> None:
    bundle, trust = evidence()
    first, second = trust.registry
    changed = second.observer.model_copy(update={ambiguous: getattr(first.observer, ambiguous)})
    trust = trust.model_copy(
        update={"registry": (first, second.model_copy(update={"observer": changed}))}
    )
    assert verify_history(bundle.package, bundle.snapshot, trust).status == core.Verdict.ERROR


@pytest.mark.parametrize("field", ["execution_id", "root_scope_id", "task", "context"])
def test_execution_context_must_match(field: str) -> None:
    bundle, trust = evidence()
    value = (
        trust.task.model_copy(update={"task_id": "other"})
        if field == "task"
        else trust.context.model_copy(update={"run_id": "other"})
        if field == "context"
        else "other"
    )
    verdict = verify_history(
        bundle.package.model_copy(update={field: value}), bundle.snapshot, trust
    )
    assert (verdict.status, verdict.reason) == (
        core.Verdict.FALSIFIED,
        "execution_binding_mismatch",
    )


@pytest.mark.parametrize("policy", [CheckpointPolicy.PER_EVENT, CheckpointPolicy.TRANSITION])
@pytest.mark.parametrize(
    ("first", "second", "reason"),
    [
        ("root.3", "child.1", "child_open_before_declaration"),
        ("root.4", "child.2", "exchange_registration_order_mismatch"),
        ("child.6", "root.6", "execution_seal_before_child_closure"),
    ],
)
def test_anchor_causality(policy: CheckpointPolicy, first: str, second: str, reason: str) -> None:
    bundle, trust = evidence(policy)
    snap = bundle.snapshot
    assert snap is not None
    order = list(snap.registrations)
    ids = [r.checkpoint.header.last_event_id for r in order]
    moved = order.pop(ids.index(first))
    order.insert(
        next(i for i, r in enumerate(order) if r.checkpoint.header.last_event_id == second) + 1,
        moved,
    )
    if first == "root.3":
        send = next(r for r in order if r.checkpoint.header.last_event_id == "root.4")
        order.remove(send)
        order.insert(order.index(moved) + 1, send)
    records = tuple(
        r.model_copy(
            update={"publication": r.publication.model_copy(update={"log_index": i, "index": i})}
        )
        for i, r in enumerate(order)
    )
    snap = snap.model_copy(update={"registrations": records})
    verdict = verify_history(
        bundle.package,
        snap,
        trust.model_copy(update={"expected_snapshot_pin": compute_snapshot_pin(snap)}),
    )
    assert (verdict.status, verdict.reason) == (core.Verdict.FALSIFIED, reason)


@pytest.mark.parametrize(
    "event_id", ["root.3", "root.4", "root.6", "child.1", "child.4", "child.6"]
)
def test_transition_boundary_needs_authenticated_registration(event_id: str) -> None:
    bundle, trust = evidence(CheckpointPolicy.TRANSITION, domain_kind="example")
    snap = bundle.snapshot
    assert snap is not None
    records = tuple(r for r in snap.registrations if r.checkpoint.header.last_event_id != event_id)
    assert len(records) == len(snap.registrations) - 1
    snap = snap.model_copy(update={"registrations": records})
    package = bundle.package
    if event_id.startswith("child"):
        package = package.model_copy(update={"scopes": tuple(reversed(package.scopes))})
    verdict = verify_history(
        package,
        snap,
        trust.model_copy(update={"expected_snapshot_pin": compute_snapshot_pin(snap)}),
    )
    assert (verdict.status, verdict.reason) == (core.Verdict.INSUFFICIENT, "missing_checkpoint")


@pytest.mark.parametrize(
    "defect", ["statement_opening", "exchange_opening", "missing_exchange", "dag"]
)
def test_closing_root_does_not_replace_disclosure_and_dag_checks(defect: str) -> None:
    bundle, trust = evidence(CheckpointPolicy.SCOPE_CLOSE)
    root, child = bundle.package.scopes
    if defect == "statement_opening":
        stmt, *rest = root.statements
        root = root.model_copy(
            update={"statements": (stmt.model_copy(update={"opening_hex": "f" * 64}), *rest)}
        )
    elif defect == "exchange_opening":
        exchange, *others = root.exchanges
        root = root.model_copy(
            update={"exchanges": (exchange.model_copy(update={"opening_hex": "f" * 64}), *others)}
        )
    elif defect == "missing_exchange":
        root = root.model_copy(update={"exchanges": root.exchanges[1:]})
    else:
        root = root.model_copy(update={"dag": root.dag.model_copy(update={"root_hash": "f" * 64})})
    package = bundle.package.model_copy(update={"scopes": (root, child)})
    verdict = verify_history(package, bundle.snapshot, trust)
    assert verdict.status == (
        core.Verdict.INSUFFICIENT if defect == "missing_exchange" else core.Verdict.FALSIFIED
    )


def test_cross_scope_prefixes_checked_before_missing_boundaries() -> None:
    bundle, trust = evidence()
    root, child = bundle.package.scopes
    root = root.model_copy(update={"checkpoints": root.checkpoints[1:]})
    first, *rest = child.dag.nodes
    event = first.event.model_copy(update={"raw_commitment": "0" * 64})
    child = child.model_copy(
        update={
            "dag": child.dag.model_copy(
                update={"nodes": (first.model_copy(update={"event": event}), *rest)}
            )
        }
    )
    verdict = verify_history(
        bundle.package.model_copy(update={"scopes": (root, child)}), bundle.snapshot, trust
    )
    assert (verdict.status, verdict.reason) == (core.Verdict.FALSIFIED, "prefix_root_mismatch")


def test_invalid_snapshot_signature_cannot_supply_boundary() -> None:
    bundle, trust = evidence()
    snap = bundle.snapshot
    assert snap is not None
    first, *rest = snap.registrations
    cp = first.checkpoint.model_copy(update={"signature_hex": "0" * 128})
    snap = snap.model_copy(
        update={"registrations": (first.model_copy(update={"checkpoint": cp}), *rest)}
    )
    verdict = verify_history(
        bundle.package,
        snap,
        trust.model_copy(update={"expected_snapshot_pin": compute_snapshot_pin(snap)}),
    )
    assert (verdict.status, verdict.reason) == (core.Verdict.INSUFFICIENT, "missing_checkpoint")
