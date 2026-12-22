import hashlib
from typing import Final

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .canonical import canonical_bytes, canonical_json
from .models import CheckpointHeader, PublicEvent, PublicStatement, SignedCheckpoint, SignedEvent
from .signatures import RegisteredKey

CHECKPOINT_SIGNATURE_DOMAIN: Final = b"MAS/method-checkpoint-signature/v2\x00"
CHECKPOINT_DOMAIN: Final = b"MAS/method-checkpoint/v2\x00"


def statement_bytes(statement: PublicStatement) -> bytes:
    return canonical_bytes(statement)


def public_leaf_bytes(event: PublicEvent, receipt: SignedEvent) -> bytes:
    if type(event) is not PublicEvent:
        msg = "private_event_envelope_forbidden"
        raise ValueError(msg)
    return canonical_json(
        b'{"event":' + canonical_bytes(event) + b',"receipt":' + canonical_bytes(receipt) + b"}"
    )


def header_bytes(header: CheckpointHeader) -> bytes:
    validated = CheckpointHeader.model_validate_json(canonical_bytes(header))
    return CHECKPOINT_SIGNATURE_DOMAIN + canonical_bytes(validated)


def sign_checkpoint(header: CheckpointHeader, private_key: Ed25519PrivateKey) -> SignedCheckpoint:
    return SignedCheckpoint(
        header=header, signature_hex=private_key.sign(header_bytes(header)).hex()
    )


def checkpoint_bytes(checkpoint: SignedCheckpoint) -> bytes:
    validated = SignedCheckpoint.model_validate_json(canonical_bytes(checkpoint))
    return canonical_bytes(validated)


def checkpoint_digest(checkpoint: SignedCheckpoint) -> str:
    return hashlib.sha256(CHECKPOINT_DOMAIN + checkpoint_bytes(checkpoint)).hexdigest()


def verify_checkpoint_signature(
    checkpoint: SignedCheckpoint,
    registry: tuple[RegisteredKey, ...],
) -> bool:
    scope = checkpoint.header.scope
    matches = tuple(
        key
        for key in registry
        if key.key_id == scope.key_id and key.observer.actor_id == scope.actor_id
    )
    if len(matches) != 1:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(matches[0].public_key_hex)).verify(
            bytes.fromhex(checkpoint.signature_hex),
            header_bytes(checkpoint.header),
        )
    except (InvalidSignature, ValueError):
        return False
    return True
