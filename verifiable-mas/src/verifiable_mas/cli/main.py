"""Verify exit codes, applied in order after loading the inputs and plugins.

2 if any axis is FALSIFIED.
1 if any axis is ERROR, or arguments, inputs, or plugins are invalid.
3 if history is INSUFFICIENT, binding is INSUFFICIENT with a response observation,
  or claim is INSUFFICIENT with one or more plugins supplied.
0 otherwise, including absent response observations and unconfigured claim evaluators.
"""

import importlib
import os
import sys
from base64 import b64encode
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager, redirect_stdout
from pathlib import Path
from secrets import token_bytes
from typing import TYPE_CHECKING, Annotated, cast, override
from uuid import uuid4

import typer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import TypeAdapter, ValidationError
from typer.core import TyperGroup

from verifiable_mas import core
from verifiable_mas.anchor import (
    AnchorBackend,
    CheckpointPolicy,
    EvmConfig,
    EvmIntegrityRegistryBackend,
    InMemoryAnchorBackend,
    compute_snapshot_pin,
    deploy_integrity_registry_detailed,
    normalize_snapshot,
)
from verifiable_mas.observe import ScopeRecorder, WitnessStore
from verifiable_mas.verify import (
    EventOpening,
    EvidenceBundle,
    TriAxisReport,
    VerifierPlugin,
    VerifierTrust,
    verify_all,
    verify_openings,
)

from .schemas import (
    CliDemoOutput,
    CliDemoScenarioResult,
    CliDeployOutput,
    CliInspectOutput,
    CliSnapshotOutput,
    CliVerifyOutput,
    DisclosureStats,
    RegistryArtifact,
    ScopeSummary,
)

if TYPE_CHECKING:
    from typer._click import Context


class _CommandGroup(TyperGroup):
    @override
    def invoke(self, ctx: "Context") -> object:
        try:
            return cast(object, super().invoke(ctx))
        except typer.TyperException as exc:
            typer.echo(exc.format_message(), err=True)
            raise typer.Exit(1) from None


app = typer.Typer(cls=_CommandGroup, pretty_exceptions_enable=False)
anchor_app = typer.Typer()
app.add_typer(anchor_app, name="anchor")
PathOption = Annotated[Path, typer.Option()]
StrOption = Annotated[str, typer.Option()]
IntOption = Annotated[int, typer.Option()]
_DEFAULT_ARTIFACT = Path("contracts/out/IntegrityRegistry.sol/IntegrityRegistry.json")


@contextmanager
def _command_errors() -> Generator[None]:
    try:
        yield
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_context=False):
            typer.echo(f"{error['loc']}: {error['msg']}", err=True)
        raise typer.Exit(1) from None
    except Exception as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None


def _plugin(spec: str) -> VerifierPlugin:
    module, sep, name = spec.partition(":")
    if not (sep and all(s.isidentifier() for s in module.split(".")) and name.isidentifier()):
        raise ValueError(f"Invalid plugin {spec!r}. Expected module.path:factory.")
    try:
        factory = cast(object, getattr(importlib.import_module(module), name))
        if not callable(factory):
            raise TypeError("expected a callable factory")
        result = cast(Callable[[], object], factory)()
        if not isinstance(result, VerifierPlugin):
            raise TypeError("factory must return VerifierPlugin")
    except Exception as exc:
        raise ValueError(f"Cannot load plugin {spec!r}: {exc}") from exc
    return result


@contextmanager
def _plugins(specs: list[str] | None) -> Generator[tuple[VerifierPlugin, ...]]:
    directory = str(Path.cwd())
    add_directory = bool(specs) and directory not in sys.path
    if add_directory:
        sys.path.append(directory)
    try:
        yield tuple(_plugin(spec) for spec in specs or ())
    finally:
        if add_directory:
            sys.path.remove(directory)


def _disclosure_stats(
    package: core.ExecutionPackage, openings: tuple[EventOpening, ...]
) -> DisclosureStats:
    opened, _ = verify_openings(package, openings)
    return DisclosureStats(
        total_events=sum(len(s.dag.nodes) for s in package.scopes),
        total_scopes=len(package.scopes),
        opened_events=len(opened),
        opened_bytes=sum(len(v.raw_bytes) for v in opened.values()),
    )


def _exit_code(
    report: TriAxisReport, evidence: EvidenceBundle, plugins: tuple[VerifierPlugin, ...]
) -> int:
    statuses = (report.v_hist.status, report.v_bind.status, report.v_claim.status)
    if core.Verdict.FALSIFIED in statuses:
        return 2
    if core.Verdict.ERROR in statuses:
        return 1
    if (
        report.v_hist.status == core.Verdict.INSUFFICIENT
        or (
            evidence.response_observation is not None
            and report.v_bind.status == core.Verdict.INSUFFICIENT
        )
        or (plugins and report.v_claim.status == core.Verdict.INSUFFICIENT)
    ):
        return 3
    return 0


@app.command()
def verify(
    bundle: PathOption,
    trust: PathOption,
    plugin: Annotated[
        list[str] | None,
        typer.Option(
            help="Load module.path:factory from installed modules or the cwd. Repeatable."
        ),
    ] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Emit JSON (the default).")] = False,
) -> None:
    """Verify offline evidence against separately supplied trust inputs."""
    del json_output
    with _command_errors():
        evidence = EvidenceBundle.model_validate_json(bundle.read_bytes())
        trusted = VerifierTrust.model_validate_json(trust.read_bytes())
        with redirect_stdout(sys.stderr), _plugins(plugin) as plugins:
            report = verify_all(evidence, trusted, plugins=plugins)
        output = CliVerifyOutput(
            report=report, disclosure_stats=_disclosure_stats(evidence.package, evidence.openings)
        )
        typer.echo(output.model_dump_json())
    raise typer.Exit(_exit_code(report, evidence, plugins))


@app.command()
def inspect(
    package: PathOption,
    openings: Annotated[
        Path | None, typer.Option(help="JSON array of EventOpening records.")
    ] = None,
) -> None:
    """Summarize the supplied scope proofs and selectively opened payloads."""
    with _command_errors():
        evidence = core.ExecutionPackage.model_validate_json(package.read_bytes())
        items = (
            ()
            if openings is None
            else TypeAdapter(tuple[EventOpening, ...]).validate_json(openings.read_bytes())
        )
        stats = _disclosure_stats(evidence, items)
        scopes = tuple(
            ScopeSummary(
                scope_id=p.scope.scope_id,
                parent_scope_id=p.scope.parent_scope_id,
                role=p.scope.role,
                actor_id=p.scope.actor_id,
                operation=p.scope.operation,
                event_count=len(p.dag.nodes),
                checkpoint_count=len(p.checkpoints),
            )
            for p in evidence.scopes
        )
        output = CliInspectOutput(
            task_id=evidence.task.task_id,
            execution_id=evidence.execution_id,
            root_scope_id=evidence.root_scope_id,
            event_count=stats.total_events,
            scope_count=len(scopes),
            scopes=scopes,
            checkpoint_count=sum(s.checkpoint_count for s in scopes),
            disclosure_stats=stats,
        )
        typer.echo(output.model_dump_json())


@anchor_app.command()
def deploy(
    rpc_url: StrOption,
    private_key_env: StrOption,
    artifact: PathOption = _DEFAULT_ARTIFACT,
    confirmations: Annotated[int, typer.Option(min=1)] = 1,
    timeout: Annotated[float, typer.Option()] = 60.0,
    poll_interval: Annotated[float, typer.Option()] = 0.5,
) -> None:
    """Deploy IntegrityRegistry using a signing key read from the environment."""
    with _command_errors():
        key = os.environ.get(private_key_env)
        if not key:
            raise ValueError("Missing signing key in the specified environment variable")
        try:
            build = RegistryArtifact.model_validate_json(artifact.read_bytes())
        except OSError:
            raise ValueError(
                "Cannot read registry artifact. Build it with forge build --root contracts."
            ) from None
        result = deploy_integrity_registry_detailed(
            rpc_url,
            key,
            build.bytecode,
            confirmations=confirmations,
            timeout_seconds=timeout,
            poll_interval_seconds=poll_interval,
        )
        expected = build.runtime_code_sha256
        if expected is not None and expected != result.runtime_code_sha256:
            raise ValueError("Deployed runtime differs from the registry artifact")
        typer.echo(CliDeployOutput.model_validate(result.model_dump()).model_dump_json())


@anchor_app.command()
def snapshot(
    rpc_url: StrOption,
    registry: StrOption,
    chain_id: IntOption,
    code_hash: StrOption,
    task_id: StrOption,
    out: PathOption,
    block_number: Annotated[int | None, typer.Option(min=0)] = None,
    from_block: Annotated[int, typer.Option(min=0)] = 0,
    confirmations: Annotated[int, typer.Option(min=1)] = 1,
    timeout: Annotated[float, typer.Option()] = 30.0,
    poll_interval: Annotated[float, typer.Option()] = 0.1,
    log_chunk_size: Annotated[int, typer.Option(min=1)] = 2000,
) -> None:
    """Fetch the task's registrations and pin the normalized snapshot."""
    with _command_errors():
        config = EvmConfig(
            rpc_url=rpc_url,
            registry_address=registry,
            chain_id=chain_id,
            runtime_code_sha256=code_hash.removeprefix("0x"),
            from_block=from_block,
            confirmations=confirmations,
            timeout_seconds=timeout,
            poll_interval_seconds=poll_interval,
            log_chunk_size=log_chunk_size,
        )
        backend = EvmIntegrityRegistryBackend(config)
        snap = normalize_snapshot(backend.snapshot(task_id, block_number=block_number))
        output = CliSnapshotOutput(
            task_id=task_id,
            block_number=snap.block_number,
            block_hash=snap.block_hash,
            registration_count=len(snap.registrations),
            ignored_registration_count=snap.ignored_registration_count,
            snapshot_pin=compute_snapshot_pin(snap),
            snapshot_path=str(out),
        )
        _ = out.write_bytes(core.canonical_bytes(snap))
        typer.echo(output.model_dump_json())


def _recorder(
    actor: str, store: WitnessStore, backend: AnchorBackend, policy: CheckpointPolicy
) -> ScopeRecorder:
    identity = core.ObserverIdentity(
        observer_id=actor,
        actor_id=actor,
        authenticated_subject=actor,
        control_domain=actor,
        observation_point="boundary",
    )
    signer = core.EventSigningKey(identity, "demo-key", Ed25519PrivateKey.generate())
    return ScopeRecorder(signer, store, backend, policy=policy)


def _record_demo(
    backend: AnchorBackend, policy: CheckpointPolicy
) -> tuple[EvidenceBundle, VerifierTrust]:
    task = core.TaskBinding(
        task_id=f"demo-{uuid4().hex}",
        plan_commitment=core.commit_bytes(b"echo").commitment,
        conversation_commitment=core.commit_bytes(b"demo").commitment,
    )
    context = core.RunContext(run_id="demo", policy_id=policy.value, policy_version=1)
    request, response = b"echo this message", b"this message"
    request_opening, response_opening = token_bytes(32), token_bytes(32)
    with closing(WitnessStore()) as parent_store, closing(WitnessStore()) as child_store:
        parent_actor = _recorder("caller", parent_store, backend, policy)
        child_actor = _recorder("worker", child_store, backend, policy)
        root = parent_actor.open_execution(task, context, "execution", "root", "run")
        declaration = root.declare_child(
            "worker", child_actor.registered_key.key_id, "child", "echo"
        )
        _ = root.record_exchange(
            "child", "request", "send", "worker", request, opening=request_opening
        )
        child = child_actor.open_invocation(
            task,
            context,
            "execution",
            "child",
            "echo",
            parent_scope_id="root",
            parent_declaration_digest=declaration.declaration_digest,
        )
        _ = child.record_exchange(
            "child", "request", "receive", "caller", request, opening=request_opening
        )
        sent = child.record_exchange(
            "child", "response", "send", "caller", response, opening=response_opening
        )
        result = core.ResultBinding(
            scope_id="child",
            event_id=sent.event.event_id,
            output_commitment=sent.event.raw_commitment,
            status_code=200,
            media_type="text/plain",
        )
        _ = child.record_event(core.EventKind.STATE, core.statement_bytes(result), statement=result)
        proof = child.close_scope()
        _ = root.record_exchange(
            "child", "response", "receive", "worker", response, opening=response_opening
        )
        closure = core.ScopeClosure(
            scope_id="child",
            actor_id="worker",
            checkpoint_digest=core.checkpoint_digest(proof.checkpoints[-1]),
        )
        root_proof = root.seal_and_close(result, (closure,))
        receipt = child.build_private_response_receipt(
            result.event_id, result, core.scope_proof_digest(proof)
        )
        stored = child_store.get_opening("child", result.event_id)
        opening = EventOpening.model_validate(stored.model_dump())
    package = core.ExecutionPackage(
        task=task,
        context=context,
        execution_id="execution",
        root_scope_id="root",
        scopes=(root_proof, proof),
    )
    observation = core.PrivateResponseObservation(
        expected_scope_id="child",
        receipt=receipt,
        body_base64=b64encode(response).decode("ascii"),
        status_code=200,
        media_type="text/plain",
    )
    snap = backend.snapshot(task.task_id)
    trust = VerifierTrust(
        task=task,
        context=context,
        execution_id=package.execution_id,
        root_scope_id=package.root_scope_id,
        root_actor_id="caller",
        registry=(parent_actor.registered_key, child_actor.registered_key),
        expected_snapshot_pin=compute_snapshot_pin(snap),
        domain=backend.domain,
        checkpoint_policy=policy,
    )
    return EvidenceBundle(
        package=package, snapshot=snap, response_observation=observation, openings=(opening,)
    ), trust


def _demo_scenarios(
    bundle: EvidenceBundle, trust: VerifierTrust
) -> tuple[CliDemoScenarioResult, ...]:
    root, child = bundle.package.scopes
    nodes = tuple(
        n.model_copy(update={"event": n.event.model_copy(update={"raw_commitment": "0" * 64})})
        if n.event.sequence == 1
        else n
        for n in root.dag.nodes
    )
    tampered = root.model_copy(
        update={
            "dag": root.dag.model_copy(update={"nodes": nodes}),
            "checkpoints": root.checkpoints[1:],
        }
    )
    results: list[CliDemoScenarioResult] = []
    verdict = core.Verdict
    for name, scopes, hist, bind in (
        ("normal", (root, child), verdict.VERIFIED, verdict.VERIFIED),
        ("history-tamper", (tampered, child), verdict.FALSIFIED, verdict.INSUFFICIENT),
        ("scope-omission", (root,), verdict.INSUFFICIENT, verdict.INSUFFICIENT),
    ):
        package = bundle.package.model_copy(update={"scopes": scopes})
        report = verify_all(bundle.model_copy(update={"package": package}), trust)
        results.append(
            CliDemoScenarioResult(
                scenario=name,
                report=report,
                checkpoint_count=sum(len(p.checkpoints) for p in scopes),
                expected_passed=(
                    report.v_hist.status == hist
                    and report.v_bind.status == bind
                    and report.v_claim.status == verdict.INSUFFICIENT
                    and report.v_claim.reason == "no_claim_evaluator"
                ),
            )
        )
    return tuple(results)


@app.command()
def demo(
    policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT,
    rpc_url: str | None = None,
    registry: str | None = None,
    chain_id: int | None = None,
    code_hash: str | None = None,
    private_key_env: str | None = None,
    export_dir: Path | None = None,
) -> None:
    """Record a two-actor exchange and verify three disclosures of the execution."""
    with _command_errors():
        backend: AnchorBackend
        if rpc_url is None:
            if any(x is not None for x in (registry, chain_id, code_hash, private_key_env)):
                raise ValueError("EVM options require --rpc-url")
            backend = InMemoryAnchorBackend()
        else:
            if registry is None or chain_id is None or code_hash is None or private_key_env is None:
                raise ValueError(
                    "EVM demo requires --registry, --chain-id, --code-hash and --private-key-env"
                )
            key = os.environ.get(private_key_env)
            if not key:
                raise ValueError(f"Missing signing key in environment variable {private_key_env}")
            backend = EvmIntegrityRegistryBackend(
                EvmConfig(
                    rpc_url=rpc_url,
                    registry_address=registry,
                    chain_id=chain_id,
                    runtime_code_sha256=code_hash.removeprefix("0x"),
                    private_key_hex=key,
                )
            )
        bundle, trust = _record_demo(backend, policy)
        scenarios = _demo_scenarios(bundle, trust)
        if export_dir is not None:
            directory = export_dir / "normal"
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            for name, model in (("bundle", bundle), ("trust", trust), ("package", bundle.package)):
                _ = (directory / f"{name}.json").write_text(
                    model.model_dump_json(), encoding="utf-8"
                )
        output = CliDemoOutput(
            backend="memory" if rpc_url is None else "evm",
            policy=policy,
            scenarios=scenarios,
            all_passed=all(s.expected_passed for s in scenarios),
        )
        typer.echo(output.model_dump_json())
    raise typer.Exit(0 if output.all_passed else 1)
