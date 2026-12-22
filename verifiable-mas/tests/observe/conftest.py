from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.core import (
    ChainSnapshot,
    EventSigningKey,
    ObserverIdentity,
    PackagePublication,
    RegisteredCheckpoint,
    RegistryDomain,
    RunContext,
    SignedCheckpoint,
    TaskBinding,
)
from verifiable_mas.observe import ObservationSink, ScopeRecorder, WitnessStore


class TestLedger:
    __test__: bool = False
    domain: RegistryDomain = RegistryDomain(
        chain_id=1, registry_address="0x" + "ab" * 20, code_hash="c" * 64
    )

    def __init__(self) -> None:
        self.entries: list[RegisteredCheckpoint] = []

    def publish_checkpoint(self, checkpoint: SignedCheckpoint) -> RegisteredCheckpoint:
        index = len(self.entries)
        h = f"0x{index:064x}"
        publication = PackagePublication(
            tx_hash=h, log_index=0, block_number=index + 1, block_hash=h, index=index
        )
        entry = RegisteredCheckpoint(checkpoint=checkpoint, publication=publication)
        self.entries.append(entry)
        return entry

    def snapshot(self, task_id: str, *, block_number: int | None = None) -> ChainSnapshot:
        raise NotImplementedError((task_id, block_number))

    def confirm_snapshot(self, snapshot: ChainSnapshot) -> None:
        raise NotImplementedError(snapshot)


TASK = TaskBinding(task_id="task", plan_commitment="a" * 64, conversation_commitment="b" * 64)
CONTEXT = RunContext(run_id="run", policy_id="policy", policy_version=1)
TRACE = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def recorder(
    actor: str = "parent",
    *,
    ledger: TestLedger | None = None,
    policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT,
    sinks: tuple[ObservationSink, ...] = (),
) -> ScopeRecorder:
    identity = ObserverIdentity(
        observer_id=actor,
        actor_id=actor,
        authenticated_subject=actor,
        control_domain=actor,
        observation_point="boundary",
    )
    key = EventSigningKey(identity, actor + "-key", Ed25519PrivateKey.generate())
    return ScopeRecorder(key, WitnessStore(), ledger or TestLedger(), policy=policy, sinks=sinks)
