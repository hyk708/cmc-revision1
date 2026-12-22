from enum import StrEnum
from typing import Literal, Protocol

from verifiable_mas.core.models import (
    ChainSnapshot,
    RegisteredCheckpoint,
    RegistryDomain,
    SignedCheckpoint,
)


class CheckpointPolicy(StrEnum):
    PER_EVENT = "per_event"
    TRANSITION = "transition"
    SCOPE_CLOSE = "scope_close"


class AnchorError(RuntimeError):
    def __init__(
        self, reason: str, *, status: Literal["FALSIFIED", "INSUFFICIENT", "ERROR"] = "ERROR"
    ) -> None:
        self.reason: str = reason
        self.status: Literal["FALSIFIED", "INSUFFICIENT", "ERROR"] = status
        super().__init__(reason)


class AnchorBackend(Protocol):
    @property
    def domain(self) -> RegistryDomain: ...
    def publish_checkpoint(self, checkpoint: SignedCheckpoint) -> RegisteredCheckpoint: ...
    def snapshot(self, task_id: str, *, block_number: int | None = None) -> ChainSnapshot: ...
    def confirm_snapshot(self, snapshot: ChainSnapshot) -> None: ...
