import hashlib
from dataclasses import dataclass, field
from typing import Final

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .canonical import canonical_json
from .models import (
    Digest,
    Identifier,
    ObserverIdentity,
    PublicEvent,
    RunContext,
    SignedEvent,
    WireModel,
)

EVENT_DOMAIN: Final = b"MAS-TRUTH-2026-09-30/public-event/v1\x00"
SIGNATURE_DOMAIN: Final = b"MAS-TRUTH-2026-09-30/event-signature/v1\x00"
SIGNATURE_HEX_LENGTH: Final = 128


class SignatureError(ValueError):
    reason: str

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class RegisteredKey(WireModel):
    observer: ObserverIdentity
    key_id: Identifier
    public_key_hex: Digest


@dataclass(frozen=True, slots=True)
class EventSigningKey:
    observer: ObserverIdentity
    key_id: str
    private_key: Ed25519PrivateKey = field(repr=False)

    def sign_event(self, event: PublicEvent) -> SignedEvent:
        if event.observer != self.observer:
            raise SignatureError(reason="observer_not_owned_by_signer")
        digest = event_digest(event)
        signature = self.private_key.sign(_signed_bytes(digest, self.key_id))
        return SignedEvent(
            event_id=event.event_id,
            observer_id=event.observer.observer_id,
            key_id=self.key_id,
            event_commitment=digest,
            signature=signature.hex(),
        )


def to_public_event(event: PublicEvent) -> PublicEvent:
    """Remove private checksum/storage metadata; preserve randomized raw binding."""
    return PublicEvent.model_validate_json(event.model_dump_json(exclude={"raw_ref"}))


def event_digest(event: PublicEvent) -> str:
    public = to_public_event(event)
    canonical = canonical_json(public.model_dump_json().encode())
    return hashlib.sha256(EVENT_DOMAIN + canonical).hexdigest()


def verify_receipt(
    event: PublicEvent,
    receipt: SignedEvent,
    registry: tuple[RegisteredKey, ...],
    expected_context: RunContext,
) -> bool:
    """Authenticate capture metadata only; no inference about semantic claim truth."""
    if (
        event.context != expected_context
        or receipt.event_id != event.event_id
        or receipt.observer_id != event.observer.observer_id
    ):
        return False
    try:
        actual_digest = event_digest(event)
    except ValueError:
        return False
    if receipt.event_commitment != actual_digest:
        return False
    registrations = tuple(
        key
        for key in registry
        if key.observer.observer_id == receipt.observer_id and key.key_id == receipt.key_id
    )
    if (
        len(registrations) != 1
        or registrations[0].observer != event.observer
        or len(receipt.signature) != SIGNATURE_HEX_LENGTH
    ):
        return False
    try:
        registered_bytes = bytes.fromhex(registrations[0].public_key_hex)
        public_key = Ed25519PublicKey.from_public_bytes(registered_bytes)
        public_key.verify(
            bytes.fromhex(receipt.signature),
            _signed_bytes(receipt.event_commitment, receipt.key_id),
        )
    except (InvalidSignature, ValueError):
        return False
    return True


def _signed_bytes(commitment: str, key_id: str) -> bytes:
    encoded_key = key_id.encode()
    key_frame = len(encoded_key).to_bytes(4, "big") + encoded_key
    return SIGNATURE_DOMAIN + key_frame + bytes.fromhex(commitment)
