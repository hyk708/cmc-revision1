import argparse
import asyncio
import json
import os
from contextlib import ExitStack
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes, token_hex
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, JsonValue, TypeAdapter

from verifiable_mas.anchor import (
    AnchorBackend,
    CheckpointPolicy,
    EvmConfig,
    EvmIntegrityRegistryBackend,
    InMemoryAnchorBackend,
    compute_snapshot_pin,
)
from verifiable_mas.core import RunContext, TaskBinding
from verifiable_mas.verify import EvidenceBundle, TriAxisReport, VerifierTrust, verify_all

from .anvil import anvil_registry
from .attacks import Scenario, edit_decision, edit_telemetry, submitted_bundle
from .candidates import CandidateProjectionConfig
from .llm import LLMClient, MockLLMClient, OpenAICompatClient, ProviderRegistration
from .plugin import build_plugin
from .runtime import Actor, application, tcp_services, wait_for_services
from .search_catalog import SearchSource
from .services import ACTORS, Network, Workflow
from .timings import StageTimings

_JSON = TypeAdapter(JsonValue)


@dataclass
class Run:
    bundle: EvidenceBundle
    trust: VerifierTrust
    report: TriAxisReport
    telemetry: dict[str, JsonValue]


def _verified(bundle: EvidenceBundle, trust: VerifierTrust, telemetry: dict[str, JsonValue]) -> Run:
    return Run(bundle, trust, verify_all(bundle, trust, plugins=(build_plugin(),)), telemetry)


async def _capture(
    actors: tuple[Actor, ...],
    flow: Workflow,
    backend: AnchorBackend,
    policy: CheckpointPolicy,
    *,
    otel: bool,
    evm: EvmConfig | None = None,
    tcp: bool = False,
    timings: StageTimings | None = None,
) -> tuple[EvidenceBundle, dict[str, JsonValue]]:
    token = token_hex(32)
    with ExitStack() as stack:
        if tcp:
            if evm is None:
                raise ValueError("multi-process TCP requires a shared Anvil registry")
            network = stack.enter_context(
                tcp_services(actors, flow, token, evm, policy, otel, timings)
            )
            await wait_for_services(network)
        else:
            network = Network({a.name: "http://" + a.name for a in actors}, token, {})
            assert network.apps is not None
            for actor in actors:
                network.apps[actor.name] = stack.enter_context(
                    application(actor, flow, network, backend, policy, otel)
                )
        async with network.client("orchestrator") as client:
            response = await client.post("/run", headers={"Authorization": "Bearer " + token})
            _ = response.raise_for_status()
            evidence = EvidenceBundle.model_validate_json(response.content)
        telemetry = (
            {
                a.name: _JSON.validate_json(await network.control(a.name, "/_flight/telemetry"))
                for a in actors
            }
            if otel
            else {}
        )
    return evidence, telemetry


async def _anchored_case(
    scenario: Scenario,
    *,
    policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT,
    evm: EvmConfig | None = None,
    tcp: bool = False,
    llm: LLMClient | None = None,
    search_source: str = "catalog",
    otel: bool = False,
    close_inbox: bool = True,
    forge_candidate: bool = False,
    honest_non_delivery: bool = False,
    timings: StageTimings | None = None,
) -> tuple[Run, Workflow, tuple[Actor, ...]]:
    execution = uuid4().hex
    task = TaskBinding(
        task_id="flight-" + execution,
        plan_commitment=sha256(b"search then book then confirm").hexdigest(),
        conversation_commitment=sha256(b"Cheapest ICN to TAK round trip").hexdigest(),
    )
    context = RunContext(run_id=execution, policy_id=policy.value, policy_version=1)
    projection = CandidateProjectionConfig(
        task=task, execution_id=execution, receiver_actor="orchestrator", key_hex=token_hex(32)
    )
    flow = Workflow(
        task,
        context,
        execution,
        search_source,
        projection.projection_key_id(),
        scenario,
        close_inbox,
        forge_candidate,
        honest_non_delivery,
    )
    source: SearchSource | None = None
    if search_source == "firecrawl":
        from .search_firecrawl import FirecrawlFlightSource

        registration = llm.registration if isinstance(llm, OpenAICompatClient) else None
        source = FirecrawlFlightSource(registration=registration)
    elif search_source != "catalog":
        raise ValueError("unsupported search source")
    actors = tuple(
        Actor(
            name,
            token_bytes(32),
            projection.key_hex if name in ("orchestrator", "source") else "",
            llm if name == "orchestrator" else None,
            source if name == "source" else None,
        )
        for name in ACTORS
    )
    backend: AnchorBackend = EvmIntegrityRegistryBackend(evm) if evm else InMemoryAnchorBackend()
    evidence, telemetry = await _capture(
        actors, flow, backend, policy, otel=otel, evm=evm, tcp=tcp, timings=timings
    )
    snapshot = backend.snapshot(task.task_id)
    backend.confirm_snapshot(snapshot)
    trust = VerifierTrust(
        task=task,
        context=context,
        execution_id=execution,
        root_scope_id="root",
        root_actor_id="orchestrator",
        registry=tuple(a.registration() for a in actors),
        domain=backend.domain,
        checkpoint_policy=policy,
        expected_snapshot_pin=compute_snapshot_pin(snapshot),
        claim_context={"source_id": flow.source_id, "projection_key_id": flow.projection_key_id},
    )
    bundle = submitted_bundle(evidence.model_copy(update={"snapshot": snapshot}), scenario)
    return _verified(bundle, trust, telemetry), flow, actors


def _require_local_registry(evm: EvmConfig | None) -> None:
    if evm is not None and urlsplit(evm.rpc_url).hostname not in ("127.0.0.1", "::1", "localhost"):
        raise ValueError("same-key experiments require a local Anvil registry")


async def _rewrite(original: Run, flow: Workflow, actors: tuple[Actor, ...], *, otel: bool) -> Run:
    # Only the honest run publishes to the real registry. Reuse its exact signers and
    # domain on a private fork, even when the original ran over TCP on Anvil.
    evidence, telemetry = await _capture(
        actors,
        replace(flow, scenario=Scenario.TICKET_SUBSTITUTION),
        InMemoryAnchorBackend(domain=original.trust.domain),
        original.trust.checkpoint_policy,
        otel=otel,
    )
    bundle = evidence.model_copy(update={"snapshot": original.bundle.snapshot})
    return _verified(bundle, original.trust, telemetry)


async def run_case(
    scenario: Scenario,
    *,
    policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT,
    evm: EvmConfig | None = None,
    tcp: bool = False,
    llm: LLMClient | None = None,
    search_source: str = "catalog",
    otel: bool = False,
    close_inbox: bool = True,
    forge_candidate: bool = False,
    honest_non_delivery: bool = False,
    timings: StageTimings | None = None,
    allow_remote_registry: bool = False,
) -> Run:
    rewrite = scenario == Scenario.SAME_KEY_REWRITE
    if rewrite:
        if not allow_remote_registry:
            _require_local_registry(evm)
        if search_source != "catalog" or (llm is not None and not isinstance(llm, MockLLMClient)):
            raise ValueError("same-key rewrite requires the mock LLM and local catalog")
    original, flow, actors = await _anchored_case(
        Scenario.NORMAL if rewrite else scenario,
        policy=policy,
        evm=evm,
        tcp=tcp,
        llm=llm,
        search_source=search_source,
        otel=otel,
        close_inbox=close_inbox,
        forge_candidate=forge_candidate,
        honest_non_delivery=honest_non_delivery,
        timings=timings,
    )
    if rewrite:
        return await _rewrite(original, flow, actors, otel=otel)
    return original


async def run_same_key_cases(
    *,
    policy: CheckpointPolicy,
    evm: EvmConfig | None,
    tcp: bool,
    allow_remote_registry: bool = False,
) -> dict[str, Run]:
    """Derive all submissions from one honest execution, keeping signing keys local."""
    if not allow_remote_registry:
        _require_local_registry(evm)
    original, flow, actors = await _anchored_case(
        Scenario.NORMAL, policy=policy, evm=evm, tcp=tcp, otel=True
    )
    rewrite = await _rewrite(original, flow, actors, otel=True)
    edited = edit_decision(original.bundle, original.trust, {a.name: a.key() for a in actors})
    edited_records = edit_telemetry(original.telemetry, edited.package)
    # Only the submitted proof is withheld. The original telemetry remains available.
    omitted = submitted_bundle(original.bundle, Scenario.SCOPE_OMISSION)
    return {
        Scenario.NORMAL.value: original,
        Scenario.SAME_KEY_REWRITE.value: rewrite,
        "same-key-single-edit": _verified(edited, original.trust, edited_records),
        Scenario.SCOPE_OMISSION.value: _verified(omitted, original.trust, original.telemetry),
    }


class ModelOptions(BaseModel):
    llm_provider: str
    llm_base_url: str
    llm_model: str
    llm_api_key_env: str
    llm_provider_registration: Path | None
    search_source: str


class Options(ModelOptions):
    policy: str
    backend: str
    transport: str
    scenario: str
    otel_export: bool
    export_dir: Path | None
    out: Path | None


def add_model_options(p: argparse.ArgumentParser, *, key_env: str) -> None:
    _ = p.add_argument("--llm-provider", choices=("mock", "openai-compat"), default="mock")
    _ = p.add_argument("--llm-base-url", default="http://127.0.0.1:8000/v1")
    _ = p.add_argument("--llm-model", default="Qwen/Qwen3.5-9B")
    _ = p.add_argument("--llm-api-key-env", default=key_env)
    _ = p.add_argument(
        "--llm-provider-registration", type=Path, help="JSON with context and logical_request_id"
    )
    _ = p.add_argument("--search-source", choices=("catalog", "firecrawl"), default="catalog")


def model_client(args: ModelOptions, p: argparse.ArgumentParser) -> OpenAICompatClient | None:
    registration = None
    if args.llm_provider_registration is not None:
        if args.llm_provider != "openai-compat":
            p.error("--llm-provider-registration requires --llm-provider openai-compat")
        registration = ProviderRegistration.model_validate_json(
            args.llm_provider_registration.read_bytes()
        )
    return (
        OpenAICompatClient(
            args.llm_base_url,
            args.llm_model,
            os.getenv(args.llm_api_key_env),
            registration=registration,
        )
        if args.llm_provider == "openai-compat"
        else None
    )


def main() -> None:
    p = argparse.ArgumentParser(description="Run and verify the flight MAS")
    add_model_options(p, key_env="VMAS_LLM_API_KEY")
    _ = p.add_argument("--policy", choices=list(CheckpointPolicy), default="per_event")
    _ = p.add_argument("--backend", choices=("memory", "anvil"), default="memory")
    _ = p.add_argument("--transport", choices=("asgi", "tcp"), default="asgi")
    _ = p.add_argument("--scenario", choices=[*Scenario, "suite"], default="normal")
    _ = p.add_argument("--otel-export", action="store_true")
    _ = p.add_argument("--export-dir", type=Path)
    _ = p.add_argument("--out", type=Path)
    args = Options.model_validate(vars(p.parse_args()))
    if args.transport == "tcp" and args.backend != "anvil":
        p.error("--transport tcp requires --backend anvil")
    llm = model_client(args, p)
    suite = args.scenario == "suite"
    reports: list[dict[str, object]] = []
    with ExitStack() as stack:
        evm = (
            stack.enter_context(
                anvil_registry(ephemeral=args.scenario == Scenario.SAME_KEY_REWRITE)
            )
            if args.backend == "anvil"
            else None
        )
        # The reproducibility archive has a fixed seven-case suite.
        scenarios = (
            tuple(s for s in Scenario if s != Scenario.SAME_KEY_REWRITE)
            if suite
            else (Scenario(args.scenario),)
        )
        for scenario in scenarios:
            run = asyncio.run(
                run_case(
                    scenario,
                    policy=CheckpointPolicy(args.policy),
                    evm=evm,
                    tcp=args.transport == "tcp",
                    llm=llm,
                    search_source=args.search_source,
                    otel=args.otel_export,
                )
            )
            assert run.bundle.snapshot is not None
            row: dict[str, object] = {
                "scenario": scenario.value,
                "report": run.report.model_dump(mode="json"),
                "checkpoint_count": len(run.bundle.snapshot.registrations),
                "policy": args.policy,
                "backend": args.backend,
            }
            if args.otel_export:
                row["otel_events"] = run.telemetry
            reports.append(row)
            if args.export_dir:
                directory = args.export_dir / scenario.value if suite else args.export_dir
                directory.mkdir(parents=True, exist_ok=True)
                _ = (directory / "bundle.json").write_text(run.bundle.model_dump_json() + "\n")
                _ = (directory / "trust.json").write_text(run.trust.model_dump_json() + "\n")
    output = json.dumps(reports if suite else reports[0], indent=2)
    if args.out:
        args.out.parent.mkdir(exist_ok=True, parents=True)
        _ = args.out.write_text(output + "\n")
    print(output)


if __name__ == "__main__":
    main()
