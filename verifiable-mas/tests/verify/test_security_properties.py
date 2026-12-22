import pytest

from verifiable_mas import core
from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.anchor.snapshot import compute_snapshot_pin
from verifiable_mas.core import Verdict
from verifiable_mas.verify import (
    TRUST_PIN_DOMAIN,
    EvidenceBundle,
    VerifierTrust,
    compute_trust_pin,
    verify_history,
    verify_trust_pin,
)

from . import fixtures
from .fixtures import CHILD_KEY, ROOT_KEY, Stream, evidence


def _history(bundle: EvidenceBundle, trust: VerifierTrust) -> tuple[Verdict, str]:
    verdict = verify_history(bundle.package, bundle.snapshot, trust)
    return verdict.status, verdict.reason


def _pin_ledger(
    bundle: EvidenceBundle, trust: VerifierTrust, ledger: list[core.RegisteredCheckpoint]
) -> tuple[EvidenceBundle, VerifierTrust]:
    """Treat these registrations as independently observed so the pin gate passes."""
    assert bundle.snapshot is not None
    snapshot = bundle.snapshot.model_copy(update={"registrations": tuple(ledger)})
    return (
        bundle.model_copy(update={"snapshot": snapshot}),
        trust.model_copy(update={"expected_snapshot_pin": compute_snapshot_pin(snapshot)}),
    )


def test_trust_pin_binds_policy_keys_and_snapshot() -> None:
    _, trust = evidence()
    pin = compute_trust_pin(trust)
    assert TRUST_PIN_DOMAIN == b"MAS/verifier-trust/v2\x00"
    assert pin == "3b9106342cab99bbb78965d664c5c8d16b7be59a213e356b02a7b407ed7a42d6"
    assert verify_trust_pin(trust, pin)
    assert not verify_trust_pin(trust, "é" + pin[1:])

    reordered = trust.model_copy(update={"registry": tuple(reversed(trust.registry))})
    assert compute_trust_pin(reordered) == pin
    assert verify_trust_pin(reordered, pin)
    assert verify_trust_pin(trust.model_copy(update={"claim_context": {"plugin": "example"}}), pin)

    def with_address(address: str) -> VerifierTrust:
        domain = trust.domain.model_copy(update={"registry_address": address})
        return trust.model_copy(update={"domain": domain})

    mixed = with_address("0x" + "Ab" * 20)
    assert verify_trust_pin(mixed, compute_trust_pin(with_address("0x" + "ab" * 20)))

    changes = [
        trust.model_copy(update={"task": trust.task.model_copy(update={"task_id": "other"})}),
        trust.model_copy(update={"context": trust.context.model_copy(update={"run_id": "other"})}),
        trust.model_copy(update={"execution_id": "other"}),
        trust.model_copy(update={"root_scope_id": "other"}),
        trust.model_copy(update={"root_actor_id": "other"}),
        trust.model_copy(update={"checkpoint_policy": CheckpointPolicy.TRANSITION}),
        trust.model_copy(update={"expected_snapshot_pin": "0" * 64}),
        trust.model_copy(update={"expected_snapshot_pin": None}),
        trust.model_copy(update={"domain": trust.domain.model_copy(update={"chain_id": 2})}),
        mixed,
    ]
    for i, key in enumerate(trust.registry):
        keys = list(trust.registry)
        keys[i] = key.model_copy(update={"public_key_hex": "0" * 64})
        changes.append(trust.model_copy(update={"registry": tuple(keys)}))
    for changed in changes:
        assert compute_trust_pin(changed) != pin
        assert not verify_trust_pin(changed, pin)


def test_post_closure_append() -> None:
    bundle, trust = evidence()
    assert bundle.snapshot is not None
    ledger = list(bundle.snapshot.registrations)
    root, _ = bundle.package.scopes
    stream = Stream(
        root.scope,
        ROOT_KEY,
        trust.checkpoint_policy,
        ledger,
        events=[(n.event, n.receipt) for n in root.dag.nodes],
    )
    _ = stream.append(core.EventKind.PROCESS, b"late")
    assert _history(*_pin_ledger(bundle, trust, ledger)) == (
        Verdict.FALSIFIED,
        "post_closure_append",
    )


def test_checkpoint_registration_order_mismatch() -> None:
    bundle, trust = evidence()
    assert bundle.snapshot is not None
    first, second, *rest = bundle.snapshot.registrations
    ledger = [
        first.model_copy(update={"checkpoint": second.checkpoint}),
        second.model_copy(update={"checkpoint": first.checkpoint}),
        *rest,
    ]
    assert _history(*_pin_ledger(bundle, trust, ledger)) == (
        Verdict.FALSIFIED,
        "checkpoint_registration_order_mismatch",
    )


def test_registration_outside_snapshot() -> None:
    bundle, trust = evidence()
    assert bundle.snapshot is not None
    *ledger, last = bundle.snapshot.registrations
    later = last.publication.model_copy(
        update={"block_number": bundle.snapshot.block_number + 1, "block_hash": "0x" + "bb" * 32}
    )
    ledger.append(last.model_copy(update={"publication": later}))
    assert _history(*_pin_ledger(bundle, trust, ledger)) == (
        Verdict.ERROR,
        "registration_outside_snapshot",
    )


def test_scope_metadata_equivocation() -> None:
    bundle, trust = evidence()
    assert bundle.snapshot is not None
    first, *rest = bundle.snapshot.registrations
    header = first.checkpoint.header
    scope = header.scope.model_copy(update={"operation": "other"})
    changed = core.sign_checkpoint(header.model_copy(update={"scope": scope}), ROOT_KEY.private_key)
    ledger = [first.model_copy(update={"checkpoint": changed}), *rest]
    assert _history(*_pin_ledger(bundle, trust, ledger)) == (
        Verdict.FALSIFIED,
        "scope_metadata_equivocation",
    )


def test_unlinked_authenticated_scope() -> None:
    bundle, trust = evidence()
    assert bundle.snapshot is not None
    ledger = list(bundle.snapshot.registrations)
    _, child = bundle.package.scopes
    unlinked = child.scope.model_copy(update={"scope_id": "undeclared"})
    stream = Stream(unlinked, CHILD_KEY, trust.checkpoint_policy, ledger)
    _ = stream.append(core.EventKind.STATE, core.InvocationOpen())
    assert _history(*_pin_ledger(bundle, trust, ledger)) == (
        Verdict.INSUFFICIENT,
        "unlinked_authenticated_scope",
    )


def _closed_execution(
    execution_id: str, *, omit_child: bool = False
) -> tuple[EvidenceBundle, VerifierTrust]:
    """Reissue both closures and the signed seal, keeping the original exchanges."""
    bundle, trust = evidence(CheckpointPolicy.SCOPE_CLOSE)
    root, child = bundle.package.scopes
    ledger: list[core.RegisteredCheckpoint] = []
    # SCOPE_CLOSE binds the parent declaration by event digest, independent of execution_id.
    invocation = Stream(
        child.scope.model_copy(update={"execution_id": execution_id}),
        CHILD_KEY,
        trust.checkpoint_policy,
        ledger,
        events=[(n.event, n.receipt) for n in child.dag.nodes[:-1]],
        statements=list(child.statements),
        exchanges=list(child.exchanges),
    )
    close = invocation.append(core.EventKind.CLOSURE, b"")
    execution = Stream(
        root.scope.model_copy(update={"execution_id": execution_id}),
        ROOT_KEY,
        trust.checkpoint_policy,
        ledger,
        events=[(n.event, n.receipt) for n in root.dag.nodes[:-2]],
        statements=list(root.statements[:-1]),
        exchanges=list(root.exchanges),
    )
    seal = root.statements[-1].statement
    assert isinstance(seal, core.ExecutionSeal)
    closure = seal.closures[0].model_copy(
        update={"checkpoint_digest": core.checkpoint_digest(close)}
    )
    _ = execution.append(
        core.EventKind.STATE, seal.model_copy(update={"closures": () if omit_child else (closure,)})
    )
    _ = execution.append(core.EventKind.CLOSURE, b"")
    package = bundle.package.model_copy(
        update={"execution_id": execution_id, "scopes": (execution.proof(), invocation.proof())}
    )
    return _pin_ledger(
        EvidenceBundle(package=package, snapshot=bundle.snapshot),
        trust.model_copy(update={"execution_id": execution_id}),
        ledger,
    )


def test_execution_seal_scope_set_mismatch() -> None:
    bundle, trust = _closed_execution("exec", omit_child=True)
    assert _history(bundle, trust) == (Verdict.FALSIFIED, "execution_seal_scope_set_mismatch")


def test_key_change_unpinned_actor_key_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    root, child = fixtures.REGISTRY
    rotated = fixtures.signer(child.observer.actor_id, 3)
    assert rotated.observer == child.observer
    assert rotated.key_id == child.key_id
    public_key = rotated.private_key.public_key().public_bytes_raw().hex()
    assert public_key != child.public_key_hex
    # Generate a coherent alternate history, including the parent seal, with the rotated key.
    with monkeypatch.context() as setup:
        setup.setattr(fixtures, "CHILD_KEY", rotated)
        setup.setattr(
            fixtures, "REGISTRY", (root, child.model_copy(update={"public_key_hex": public_key}))
        )
        bundle, rotated_trust = evidence()
    assert _history(bundle, rotated_trust) == (
        Verdict.VERIFIED,
        "public_execution_integrity_verified",
    )
    pinned = rotated_trust.model_copy(update={"registry": fixtures.REGISTRY})
    assert not verify_trust_pin(rotated_trust, compute_trust_pin(pinned))
    assert _history(bundle, pinned) == (Verdict.FALSIFIED, "invalid_checkpoint_signature")


def test_replayed_records_from_other_execution_rejected() -> None:
    bundle, trust = evidence(CheckpointPolicy.SCOPE_CLOSE)
    other, other_trust = _closed_execution("other")
    assert _history(other, other_trust) == (Verdict.VERIFIED, "public_execution_integrity_verified")
    root, _ = bundle.package.scopes
    _, replayed = other.package.scopes
    assert replayed.scope.execution_id != trust.execution_id
    package = bundle.package.model_copy(update={"scopes": (root, replayed)})
    assert _history(bundle.model_copy(update={"package": package}), trust) == (
        Verdict.FALSIFIED,
        "scope_descriptor_mismatch",
    )


def test_conflicting_registry_entries_rejected() -> None:
    bundle, trust = evidence()
    assert bundle.snapshot is not None
    ledger = list(bundle.snapshot.registrations)
    root, _ = bundle.package.scopes
    opening = root.dag.nodes[0]
    fork = Stream(
        root.scope,
        ROOT_KEY,
        trust.checkpoint_policy,
        ledger,
        events=[(opening.event, opening.receipt)],
    )
    conflict = fork.append(core.EventKind.PROCESS, b"other internal event")
    original = root.checkpoints[1]
    assert original.header.scope == conflict.header.scope
    assert original.header.tree_size == conflict.header.tree_size
    assert original.header.tree_root != conflict.header.tree_root
    assert core.verify_checkpoint_signature(original, trust.registry)
    assert core.verify_checkpoint_signature(conflict, trust.registry)
    assert _history(*_pin_ledger(bundle, trust, ledger)) == (
        Verdict.FALSIFIED,
        "checkpoint_equivocation",
    )


@pytest.mark.parametrize(
    ("published", "required"),
    [
        (CheckpointPolicy.SCOPE_CLOSE, CheckpointPolicy.TRANSITION),
        (CheckpointPolicy.SCOPE_CLOSE, CheckpointPolicy.PER_EVENT),
        (CheckpointPolicy.TRANSITION, CheckpointPolicy.PER_EVENT),
    ],
)
def test_policy_downgrade_matrix(published: CheckpointPolicy, required: CheckpointPolicy) -> None:
    bundle, trust = evidence(published)
    pinned = trust.model_copy(update={"checkpoint_policy": required})
    assert not verify_trust_pin(trust, compute_trust_pin(pinned))
    assert _history(bundle, pinned) == (Verdict.INSUFFICIENT, "missing_checkpoint")
