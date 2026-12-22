"""Public entry points for recording, anchoring, and verifying an execution."""

from .anchor import (
    AnchorBackend,
    CheckpointPolicy,
    EvmConfig,
    EvmIntegrityRegistryBackend,
    InMemoryAnchorBackend,
    compute_snapshot_pin,
)
from .core import (
    ChainSnapshot,
    EventKind,
    EventSigningKey,
    ExecutionPackage,
    ObserverIdentity,
    RegistryDomain,
    ResultBinding,
    RunContext,
    ScopeProof,
    TaskBinding,
    Verdict,
)
from .observe import ScopeRecorder, WitnessStore, observed_invocation, observed_scope
from .verify import EvidenceBundle, TriAxisReport, VerifierPlugin, VerifierTrust, verify_all

__all__ = [
    "AnchorBackend",
    "ChainSnapshot",
    "CheckpointPolicy",
    "EventKind",
    "EventSigningKey",
    "EvidenceBundle",
    "EvmConfig",
    "EvmIntegrityRegistryBackend",
    "ExecutionPackage",
    "InMemoryAnchorBackend",
    "ObserverIdentity",
    "RegistryDomain",
    "ResultBinding",
    "RunContext",
    "ScopeProof",
    "ScopeRecorder",
    "TaskBinding",
    "TriAxisReport",
    "Verdict",
    "VerifierPlugin",
    "VerifierTrust",
    "WitnessStore",
    "compute_snapshot_pin",
    "observed_invocation",
    "observed_scope",
    "verify_all",
]
