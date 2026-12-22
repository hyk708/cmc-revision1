import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from typing import Final

MAX_RAW_BYTES: Final = 64 * 1024 * 1024

OPENING_BYTES: Final = 32
COMMITMENT_DOMAIN: Final = b"MAS-TRUTH-2026-09-30/commitment/v1\x00"


class CommitmentError(ValueError):
    reason: str

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True, slots=True)
class PrivateCommitment:
    commitment: str
    opening: bytes = field(repr=False)


def commit_bytes(raw: bytes, *, opening: bytes | None = None) -> PrivateCommitment:
    """Commit exact bytes; the 32-byte opening stays in the protected witness store."""
    if len(raw) > MAX_RAW_BYTES:
        msg = "raw_size_limit"
        raise CommitmentError(msg)
    nonce = secrets.token_bytes(OPENING_BYTES) if opening is None else opening
    if len(nonce) != OPENING_BYTES:
        msg = "opening_must_be_32_bytes"
        raise CommitmentError(msg)
    framed = COMMITMENT_DOMAIN + nonce + len(raw).to_bytes(8, "big") + raw
    return PrivateCommitment(hashlib.sha256(framed).hexdigest(), nonce)


def verify_opening(commitment: str, raw: bytes, opening: bytes) -> bool:
    if len(opening) != OPENING_BYTES or len(raw) > MAX_RAW_BYTES or not commitment.isascii():
        return False
    return hmac.compare_digest(commit_bytes(raw, opening=opening).commitment, commitment)
