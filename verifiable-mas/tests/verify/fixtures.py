from base64 import b64encode
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from verifiable_mas import core
from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.anchor.snapshot import compute_snapshot_pin
from verifiable_mas.verify.models import EventOpening, EvidenceBundle, VerifierTrust

SALT = bytes(range(32))
BODY = b"booked\x00\xff"
TASK = core.TaskBinding(task_id="task", plan_commitment="a" * 64, conversation_commitment="b" * 64)
CONTEXT = core.RunContext(run_id="run", policy_id="policy", policy_version=1)
DOMAIN = core.RegistryDomain(chain_id=1, registry_address="0x" + "11" * 20, code_hash="a" * 64)


def signer(actor: str, seed: int) -> core.EventSigningKey:
    identity = core.ObserverIdentity(
        observer_id=actor,
        actor_id=actor,
        authenticated_subject=actor,
        control_domain=actor,
        observation_point="test",
    )
    return core.EventSigningKey(
        identity, "key", Ed25519PrivateKey.from_private_bytes(bytes([seed]) * 32)
    )


ROOT_KEY = signer("root", 1)
CHILD_KEY = signer("child", 2)
REGISTRY = tuple(
    core.RegisteredKey(
        observer=k.observer,
        key_id=k.key_id,
        public_key_hex=k.private_key.public_key().public_bytes_raw().hex(),
    )
    for k in (ROOT_KEY, CHILD_KEY)
)


@dataclass
class Stream:
    scope: core.ScopeDescriptor
    key: core.EventSigningKey
    policy: CheckpointPolicy
    ledger: list[core.RegisteredCheckpoint]
    events: list[tuple[core.PublicEvent, core.SignedEvent]] = field(default_factory=list)
    checkpoints: list[core.SignedCheckpoint] = field(default_factory=list)
    statements: list[core.StatementDisclosure] = field(default_factory=list)
    exchanges: list[core.ExchangeDisclosure] = field(default_factory=list)

    def append(
        self, kind: core.EventKind, raw: bytes | core.PublicStatement | core.ExchangeStatement
    ) -> core.SignedCheckpoint:
        seq = len(self.events) + 1
        event_id = f"{self.scope.scope_id}.{seq}"
        statement = None
        if isinstance(raw, bytes):
            body = raw
        elif isinstance(raw, core.ExchangeStatement):
            body = core.canonical_bytes(raw)
            self.exchanges.append(
                core.ExchangeDisclosure(event_id=event_id, statement=raw, opening_hex=SALT.hex())
            )
        else:
            statement = raw
            body = core.statement_bytes(raw)
            self.statements.append(
                core.StatementDisclosure(event_id=event_id, statement=raw, opening_hex=SALT.hex())
            )
        closed = kind == core.EventKind.CLOSURE
        event = core.PublicEvent(
            context=CONTEXT,
            event_id=event_id,
            call_id=self.scope.scope_id,
            attempt_id="attempt",
            logical_request_id="request",
            observer=self.key.observer,
            sequence=seq,
            parent_event_ids=(self.events[-1][0].event_id,) if self.events else (),
            kind=kind,
            representation=core.Representation.RAW
            if isinstance(raw, bytes)
            else core.Representation.NORMALIZED,
            outcome=core.Outcome.SUCCESS,
            raw_commitment=core.commit_bytes(body, opening=SALT).commitment,
            closure=core.ObservationClosure(
                context=CONTEXT,
                observer_id=self.key.observer.observer_id,
                logical_request_id="request",
                event_count=seq - 1,
                last_sequence=seq - 1,
                complete=True,
            )
            if closed
            else None,
        )
        self.events.append((event, self.key.sign_event(event)))
        cp = core.sign_checkpoint(
            core.CheckpointHeader(
                domain=DOMAIN,
                scope=self.scope,
                tree_size=seq,
                tree_root=core.tree_root(
                    tuple(core.public_leaf_bytes(*pair) for pair in self.events)
                ),
                last_event_id=event_id,
                closed=closed,
                statement=statement,
            ),
            self.key.private_key,
        )
        anchored = (
            closed
            or self.policy == CheckpointPolicy.PER_EVENT
            or self.policy == CheckpointPolicy.TRANSITION
            and not isinstance(raw, bytes)
        )
        if anchored:
            index = len(self.ledger)
            pub = core.PackagePublication(
                tx_hash="0x" + f"{index:064x}",
                block_number=1,
                log_index=index,
                index=index,
                block_hash="0x" + "aa" * 32,
            )
            self.ledger.append(core.RegisteredCheckpoint(checkpoint=cp, publication=pub))
            self.checkpoints.append(cp)
        return cp

    def proof(self) -> core.ScopeProof:
        return core.ScopeProof(
            scope=self.scope,
            dag=core.build_dag(tuple(self.events), CONTEXT, REGISTRY),
            checkpoints=tuple(self.checkpoints),
            statements=tuple(self.statements),
            exchanges=tuple(self.exchanges),
        )


def evidence(
    policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT, *, domain_kind: str | None = None
) -> tuple[EvidenceBundle, VerifierTrust]:
    ledger: list[core.RegisteredCheckpoint] = []
    root = Stream(
        core.ScopeDescriptor(
            task=TASK,
            context=CONTEXT,
            execution_id="exec",
            actor_id="root",
            key_id="key",
            scope_id="root",
            operation="run",
            role="execution",
        ),
        ROOT_KEY,
        policy,
        ledger,
    )
    kind = core.EventKind
    _ = root.append(kind.STATE, core.ExecutionOpen())
    _ = root.append(kind.PROCESS, b"internal")
    decl = root.append(
        kind.STATE,
        core.ChildDeclaration(
            child_actor_id="child", child_key_id="key", child_scope_id="child", operation="book"
        ),
    )
    req = core.ExchangeStatement(
        task_id="task",
        exchange_id="child",
        phase="request",
        direction="send",
        sender_actor="root",
        receiver_actor="child",
        payload_commitment="f" * 64,
    )
    _ = root.append(kind.SEND, req)
    child = Stream(
        core.ScopeDescriptor(
            task=TASK,
            context=CONTEXT,
            execution_id="exec",
            actor_id="child",
            key_id="key",
            scope_id="child",
            operation="book",
            role="invocation",
            parent_scope_id="root",
            parent_declaration_digest=(
                root.events[2][1].event_commitment
                if policy == CheckpointPolicy.SCOPE_CLOSE
                else core.checkpoint_digest(decl)
            ),
        ),
        CHILD_KEY,
        policy,
        ledger,
    )
    _ = child.append(kind.STATE, core.InvocationOpen())
    _ = child.append(kind.RECEIVE, req.model_copy(update={"direction": "receive"}))
    output = child.append(kind.SEND, BODY)
    result = core.ResultBinding(
        scope_id="child",
        event_id=output.header.last_event_id,
        output_commitment=core.commit_bytes(BODY, opening=SALT).commitment,
        status_code=201,
        media_type="application/octet-stream",
    )
    _ = child.append(kind.STATE, result)
    resp = core.ExchangeStatement(
        task_id="task",
        exchange_id="child",
        phase="response",
        direction="send",
        sender_actor="child",
        receiver_actor="root",
        payload_commitment=result.output_commitment,
    )
    _ = child.append(kind.SEND, resp)
    close = child.append(kind.CLOSURE, b"")
    _ = root.append(kind.RECEIVE, resp.model_copy(update={"direction": "receive"}))
    if domain_kind:
        _ = root.append(kind.STATE, core.DomainStatement(kind=domain_kind))
    _ = root.append(
        kind.STATE,
        core.ExecutionSeal(
            closures=(
                core.ScopeClosure(
                    scope_id="child",
                    actor_id="child",
                    checkpoint_digest=core.checkpoint_digest(close),
                ),
            ),
            result=result,
        ),
    )
    _ = root.append(kind.CLOSURE, b"")
    proof = child.proof()
    package = core.ExecutionPackage(
        task=TASK,
        context=CONTEXT,
        execution_id="exec",
        root_scope_id="root",
        scopes=(root.proof(), proof),
    )
    snapshot = core.ChainSnapshot(
        domain=DOMAIN, registrations=tuple(ledger), block_number=1, block_hash="0x" + "aa" * 32
    )
    receipt = core.PrivateResponseReceipt(
        task=TASK,
        execution_id="exec",
        scope_id="child",
        proof_id=core.scope_proof_digest(proof),
        result=result,
        opening_hex=SALT.hex(),
    )
    obs = core.PrivateResponseObservation(
        expected_scope_id="child",
        receipt=receipt,
        body_base64=b64encode(BODY).decode(),
        status_code=201,
        media_type="application/octet-stream",
    )
    opening = EventOpening(
        scope_id="child",
        event_id=result.event_id,
        opening_hex=SALT.hex(),
        raw_base64=obs.body_base64,
    )
    trust = VerifierTrust(
        task=TASK,
        context=CONTEXT,
        execution_id="exec",
        root_scope_id="root",
        root_actor_id="root",
        registry=REGISTRY,
        domain=DOMAIN,
        expected_snapshot_pin=compute_snapshot_pin(snapshot),
        checkpoint_policy=policy,
    )
    return EvidenceBundle(
        package=package, snapshot=snapshot, response_observation=obs, openings=(opening,)
    ), trust
