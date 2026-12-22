"""Pin the verifier's history inputs independently of the evidence provider."""

import hashlib
import hmac
from typing import Final

from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.core import (
    RegisteredKey,
    RegistryDomain,
    RunContext,
    TaskBinding,
    WireModel,
    canonical_bytes,
)
from verifiable_mas.core.models import Digest, Identifier

from .models import VerifierTrust

TRUST_PIN_DOMAIN: Final[bytes] = b"MAS/verifier-trust/v2\x00"


class _TrustPinInput(WireModel):
    task: TaskBinding
    context: RunContext
    execution_id: Identifier
    root_scope_id: Identifier
    root_actor_id: Identifier
    registry: tuple[RegisteredKey, ...]
    domain: RegistryDomain
    checkpoint_policy: CheckpointPolicy
    expected_snapshot_pin: Digest | None


def compute_trust_pin(trust: VerifierTrust) -> str:
    """Commit to history verification inputs. Pin plugin claim_context separately."""
    registry = sorted(
        trust.registry,
        key=lambda k: (k.observer.actor_id, k.observer.observer_id, k.key_id, k.public_key_hex),
    )
    domain = trust.domain.model_copy(
        update={"registry_address": trust.domain.registry_address.lower()}
    )
    inputs = _TrustPinInput(
        task=trust.task,
        context=trust.context,
        execution_id=trust.execution_id,
        root_scope_id=trust.root_scope_id,
        root_actor_id=trust.root_actor_id,
        registry=tuple(registry),
        domain=domain,
        checkpoint_policy=trust.checkpoint_policy,
        expected_snapshot_pin=trust.expected_snapshot_pin,
    )
    return hashlib.sha256(TRUST_PIN_DOMAIN + canonical_bytes(inputs)).hexdigest()


def verify_trust_pin(trust: VerifierTrust, expected_pin: str) -> bool:
    """Compare against an independently retained pre-dispute pin."""
    return expected_pin.isascii() and hmac.compare_digest(compute_trust_pin(trust), expected_pin)
