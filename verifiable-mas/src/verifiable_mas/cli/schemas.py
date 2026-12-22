"""Version 1 of the public CLI output contracts."""

from hashlib import sha256
from typing import Annotated, Literal

from pydantic import AliasPath, BaseModel, Field

from verifiable_mas.anchor import CheckpointPolicy, DeployResult
from verifiable_mas.core import WireModel
from verifiable_mas.core.models import Digest, Identifier, NonNegativeInt
from verifiable_mas.verify import TriAxisReport


class DisclosureStats(WireModel):
    """Counts unique verified event openings and their decoded payload bytes."""

    total_events: NonNegativeInt
    total_scopes: NonNegativeInt
    opened_events: NonNegativeInt
    opened_bytes: NonNegativeInt


class CliVerifyOutput(WireModel):
    schema_version: Literal[1] = 1
    report: TriAxisReport
    disclosure_stats: DisclosureStats


class ScopeSummary(WireModel):
    scope_id: Identifier
    parent_scope_id: Identifier | None
    actor_id: Identifier
    operation: str
    role: Literal["execution", "invocation"]
    event_count: NonNegativeInt
    checkpoint_count: NonNegativeInt


class CliInspectOutput(WireModel):
    schema_version: Literal[1] = 1
    task_id: Identifier
    execution_id: Identifier
    root_scope_id: Identifier
    scope_count: NonNegativeInt
    event_count: NonNegativeInt
    checkpoint_count: NonNegativeInt
    scopes: tuple[ScopeSummary, ...]
    disclosure_stats: DisclosureStats


class RegistryArtifact(BaseModel):
    """Creation and optional runtime bytecode from a Foundry build artifact."""

    bytecode: str = Field(
        validation_alias=AliasPath("bytecode", "object"), pattern=r"^(?:0x)?(?:[a-fA-F0-9]{2})+$"
    )
    runtime: str | None = Field(
        default=None,
        validation_alias=AliasPath("deployedBytecode", "object"),
        pattern=r"^(?:0x)?(?:[a-fA-F0-9]{2})+$",
    )

    @property
    def runtime_code_sha256(self) -> str | None:
        if self.runtime is None:
            return None
        return sha256(bytes.fromhex(self.runtime.removeprefix("0x"))).hexdigest()


class CliDeployOutput(DeployResult):
    schema_version: Literal[1] = 1


class CliSnapshotOutput(WireModel):
    schema_version: Literal[1] = 1
    task_id: Identifier
    block_number: NonNegativeInt
    block_hash: Annotated[str, Field(pattern=r"^0x[a-fA-F0-9]{64}$")]
    registration_count: NonNegativeInt
    ignored_registration_count: NonNegativeInt
    snapshot_pin: Digest
    snapshot_path: str


class CliDemoScenarioResult(WireModel):
    scenario: str
    report: TriAxisReport
    checkpoint_count: NonNegativeInt
    expected_passed: bool


class CliDemoOutput(WireModel):
    schema_version: Literal[1] = 1
    backend: Literal["memory", "evm"]
    policy: CheckpointPolicy
    scenarios: tuple[CliDemoScenarioResult, ...]
    all_passed: bool
