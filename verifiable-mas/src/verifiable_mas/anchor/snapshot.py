import hashlib
import hmac
from typing import Final

from verifiable_mas.core.canonical import canonical_bytes
from verifiable_mas.core.models import ChainSnapshot, RegisteredCheckpoint, RegistryDomain

SNAPSHOT_PIN_DOMAIN: Final = b"MAS/chain-snapshot/v2\x00"


def _normalized_domain(domain: RegistryDomain) -> RegistryDomain:
    return domain.model_copy(update={"registry_address": domain.registry_address.lower()})


def normalize_snapshot(snapshot: ChainSnapshot) -> ChainSnapshot:
    """Build the pin preimage. Check signatures against the original snapshot."""
    registrations: list[RegisteredCheckpoint] = []
    for record in sorted(
        snapshot.registrations, key=lambda r: (r.publication.block_number, r.publication.index)
    ):
        pub = record.publication
        normalized = pub.model_copy(
            update={"tx_hash": pub.tx_hash.lower(), "block_hash": pub.block_hash.lower()}
        )
        cp = record.checkpoint
        header = cp.header.model_copy(update={"domain": _normalized_domain(cp.header.domain)})
        registrations.append(
            record.model_copy(
                update={
                    "publication": normalized,
                    "checkpoint": cp.model_copy(update={"header": header}),
                }
            )
        )
    return snapshot.model_copy(
        update={
            "domain": _normalized_domain(snapshot.domain),
            "block_hash": snapshot.block_hash.lower(),
            "registrations": tuple(registrations),
        }
    )


def compute_snapshot_pin(snapshot: ChainSnapshot) -> str:
    return hashlib.sha256(
        SNAPSHOT_PIN_DOMAIN + canonical_bytes(normalize_snapshot(snapshot))
    ).hexdigest()


def verify_snapshot_pin(snapshot: ChainSnapshot, expected_pin: str) -> bool:
    return expected_pin.isascii() and hmac.compare_digest(
        compute_snapshot_pin(snapshot), expected_pin
    )
