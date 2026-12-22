from collections.abc import Callable
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from verifiable_mas.core import (
    CheckpointHeader,
    DomainStatement,
    RegistryDomain,
    RunContext,
    ScopeDescriptor,
    SignedCheckpoint,
    TaskBinding,
    sign_checkpoint,
)


@pytest.fixture
def checkpoint() -> Callable[[RegistryDomain, str, int], SignedCheckpoint]:
    signer = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))

    def make(domain: RegistryDomain, task_id: str, sequence: int) -> SignedCheckpoint:
        task = TaskBinding(
            task_id=task_id, plan_commitment="a" * 64, conversation_commitment="b" * 64
        )
        scope = ScopeDescriptor(
            task=task,
            context=RunContext(run_id="run", policy_id="policy", policy_version=1),
            execution_id="exec",
            actor_id="actor",
            key_id="key",
            scope_id="scope",
            operation="run",
            role="execution",
        )
        return sign_checkpoint(
            CheckpointHeader(
                domain=domain,
                scope=scope,
                tree_size=sequence,
                statement=DomainStatement.model_validate(
                    {"kind": "result_count", "value": sequence}
                ),
                tree_root=sha256(str(sequence).encode()).hexdigest(),
                last_event_id=f"e{sequence}",
                closed=sequence == 3,
            ),
            signer,
        )

    return make
