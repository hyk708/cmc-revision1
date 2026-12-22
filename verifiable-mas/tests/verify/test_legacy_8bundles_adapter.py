import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from verifiable_mas import core

from .fixtures import evidence


def test_legacy_adapter_preserves_digests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "path", [str(Path(__file__).resolve().parents[2]), *sys.path])
    from scripts.reverify_legacy_8bundles import adapt_legacy, terminal_snapshot, verify_policies

    # Synthetic signed streams in the legacy three-file layout, including its raw file pin.
    bundle, trust = evidence()
    assert bundle.snapshot is not None
    package = bundle.package
    submitted = package.model_dump_json(indent=2).encode()
    prior = bundle.snapshot.model_dump_json(indent=2).encode()
    pin = json.dumps(
        {
            "arm": "P",
            "task": trust.task.model_dump(),
            "context": trust.context.model_dump(),
            "execution_id": trust.execution_id,
            "root_scope_id": trust.root_scope_id,
            "orchestrator_actor_id": trust.root_actor_id,
            "registry": [entry.model_dump() for entry in trust.registry],
            "snapshot_sha256": sha256(prior).hexdigest(),
        }
    ).encode()

    adapted, snapshot, pinned = adapt_legacy(submitted, prior, pin)
    assert pinned == trust
    assert core.package_digest(adapted) == core.package_digest(package)
    assert snapshot == bundle.snapshot
    for before, after in zip(package.scopes, adapted.scopes, strict=True):
        for original, node in zip(before.dag.nodes, after.dag.nodes, strict=True):
            assert core.canonical_bytes(original.event) == core.canonical_bytes(node.event)
            assert core.event_digest(node.event) == original.receipt.event_commitment
            assert core.canonical_bytes(original.receipt) == core.canonical_bytes(node.receipt)
        for cp, new in zip(before.checkpoints, after.checkpoints, strict=True):
            assert core.checkpoint_bytes(cp) == core.checkpoint_bytes(new)
            assert core.checkpoint_digest(cp) == core.checkpoint_digest(new)

    terminal = terminal_snapshot(snapshot).registrations
    assert len(terminal) == len(package.scopes)
    assert all(
        item in snapshot.registrations and item.checkpoint.header.closed for item in terminal
    )
    results = verify_policies(adapted, snapshot, pinned)
    assert results["per_event"].status == results["scope_close"].status == core.Verdict.VERIFIED
    mismatch = results["scope_close_as_per_event"]
    assert (mismatch.status, mismatch.reason) == (core.Verdict.INSUFFICIENT, "missing_checkpoint")

    with pytest.raises(ValueError, match="snapshot SHA-256 mismatch"):
        _ = adapt_legacy(submitted, prior + b" ", pin)
    with pytest.raises(ValueError, match="wire bytes changed"):
        _ = adapt_legacy(submitted.replace(b'"projection_version": 1,', b"", 1), prior, pin)
