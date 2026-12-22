import asyncio
import multiprocessing
import socket
from collections.abc import Generator
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field
from multiprocessing.synchronize import Lock
from time import monotonic
from typing import override

import httpx
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from starlette.types import ASGIApp

from verifiable_mas.anchor import (
    AnchorBackend,
    CheckpointPolicy,
    EvmConfig,
    EvmIntegrityRegistryBackend,
)
from verifiable_mas.core import (
    EventSigningKey,
    ObserverIdentity,
    RegisteredCheckpoint,
    RegisteredKey,
    SignedCheckpoint,
)
from verifiable_mas.observe import ObservationSink, ScopeRecorder, WitnessStore
from verifiable_mas.observe.otel import OtelExportSink

from .llm import LLMClient
from .search_catalog import SearchSource
from .services import ACTORS, Network, Workflow, service_app
from .timings import StageTimings


@dataclass(frozen=True)
class Actor:
    name: str
    seed: bytes = field(repr=False)
    secret: str = field(default="", repr=False)
    llm: LLMClient | None = None
    source: SearchSource | None = None

    def key(self) -> EventSigningKey:
        observer = ObserverIdentity(
            actor_id=self.name,
            observer_id=self.name,
            authenticated_subject=self.name,
            control_domain=self.name,
            observation_point="http",
        )
        return EventSigningKey(
            observer, self.name + "-key", Ed25519PrivateKey.from_private_bytes(self.seed)
        )

    def registration(self) -> RegisteredKey:
        key = self.key()
        return RegisteredKey(
            observer=key.observer,
            key_id=key.key_id,
            public_key_hex=key.private_key.public_key().public_bytes_raw().hex(),
        )


@contextmanager
def application(
    actor: Actor,
    flow: Workflow,
    network: Network,
    backend: AnchorBackend,
    policy: CheckpointPolicy,
    otel: bool,
) -> Generator[ASGIApp]:
    with ExitStack() as stack:
        store = WitnessStore()
        _ = stack.callback(store.close)
        sinks: list[ObservationSink] = []
        exporter = None
        if otel:
            provider = LoggerProvider(shutdown_on_exit=False)
            exporter = InMemoryLogRecordExporter()
            provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
            _ = stack.callback(provider.shutdown)
            sinks.append(OtelExportSink(provider))
        recorder = ScopeRecorder(actor.key(), store, backend, policy=policy, sinks=sinks)
        yield service_app(
            actor.name,
            recorder,
            flow,
            network,
            projection_secret=actor.secret,
            llm=actor.llm,
            source=actor.source,
            exporter=exporter,
        )


class _SharedPayer(EvmIntegrityRegistryBackend):
    """The six publishers draw transaction nonces from one development account."""

    def __init__(self, config: EvmConfig, lock: Lock) -> None:
        super().__init__(config)
        self.lock: Lock = lock

    @override
    def publish_checkpoint(self, checkpoint: SignedCheckpoint) -> RegisteredCheckpoint:
        with self.lock:
            return super().publish_checkpoint(checkpoint)


def _serve(
    actor: Actor,
    flow: Workflow,
    network: Network,
    evm: EvmConfig,
    policy: CheckpointPolicy,
    otel: bool,
    listener: socket.socket,
    payer_lock: Lock,
    timings: StageTimings | None,
) -> None:
    with (
        timings.watch(_SharedPayer.publish_checkpoint.__code__) if timings else nullcontext(),
        application(actor, flow, network, _SharedPayer(evm, payer_lock), policy, otel) as app,
    ):
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        asyncio.run(server.serve(sockets=[listener]))


@contextmanager
def tcp_services(
    actors: tuple[Actor, ...],
    flow: Workflow,
    token: str,
    evm: EvmConfig,
    policy: CheckpointPolicy,
    otel: bool,
    timings: StageTimings | None = None,
) -> Generator[Network]:
    with ExitStack() as stack:
        sockets = {a.name: stack.enter_context(socket.socket()) for a in actors}
        for sock in sockets.values():
            sock.bind(("127.0.0.1", 0))
        network = Network(
            {name: f"http://127.0.0.1:{sock.getsockname()[1]}" for name, sock in sockets.items()},
            token,
        )
        ctx = multiprocessing.get_context("spawn")
        payer_lock = ctx.Lock()
        for actor in actors:
            process = ctx.Process(
                target=_serve,
                args=(
                    actor,
                    flow,
                    network,
                    evm,
                    policy,
                    otel,
                    sockets[actor.name],
                    payer_lock,
                    timings,
                ),
            )
            process.start()
            _ = stack.callback(process.join)
            _ = stack.callback(process.terminate)
        yield network


async def wait_for_services(network: Network) -> None:
    deadline = monotonic() + 45
    for actor in ACTORS:
        async with network.client(actor) as client:
            while True:
                try:
                    if (await client.get("/health", timeout=1)).is_success:
                        break
                except httpx.TransportError:
                    pass
                if monotonic() >= deadline:
                    raise RuntimeError(f"{actor} failed to start")
                await asyncio.sleep(0.1)
