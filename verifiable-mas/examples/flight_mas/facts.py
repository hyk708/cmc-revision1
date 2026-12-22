from hashlib import sha256
from typing import Literal

from pydantic import JsonValue, TypeAdapter

from verifiable_mas.core import RunContext, TaskBinding, WireModel, canonical_bytes, canonical_json
from verifiable_mas.verify import ExternalObservation

JSON_OBJECT = TypeAdapter(dict[str, JsonValue])


class BookingClaim(WireModel):
    ticket_id: str
    delivered: bool
    document_id: str


class ObservationScope(WireModel):
    task: TaskBinding
    context: RunContext
    execution_id: str
    booking_scope_id: Literal["booking"] = "booking"


class TicketFact(ObservationScope):
    ticket_id: str


class InboxFact(ObservationScope):
    documents: tuple[str, ...]
    closed: bool


class ConfirmationDocument(WireModel):
    execution_id: str
    message: Literal["Your flight booking is confirmed."] = "Your flight booking is confirmed."

    def digest(self) -> str:
        return sha256(canonical_bytes(self)).hexdigest()


def confirmation_id(execution_id: str) -> str:
    return ConfirmationDocument(execution_id=execution_id).digest()


def observation_bytes(obs: ExternalObservation) -> bytes:
    return b"flight-mas/external-observation/v1\0" + canonical_json(
        obs.model_dump_json(exclude={"signature_hex"}).encode()
    )


def payload(fact: WireModel) -> dict[str, JsonValue]:
    return JSON_OBJECT.validate_json(canonical_bytes(fact))
