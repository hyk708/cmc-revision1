"""Run with the frozen sibling repository's mas-experiment/.venv/bin/python."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ARCHIVE = Path(__file__).resolve().parents[2] / "mas-transcript-proof"
COMMIT = "8c84f7c0631fe7e5d50e3edf17a8dc4d840f1e3a"


def export():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from masproof.evidence import commitment
    from masproof.evidence.candidate_sets import CandidateObservation, sign_observation
    from masproof.evidence.dag import build_dag
    from masproof.evidence.signatures import EventSigningKey, RegisteredKey, event_digest
    from masproof.method.v2 import crypto, merkle, models
    from masproof.method.v2.package import (
        package_bytes,
        package_digest,
        scope_proof_bytes,
        scope_proof_digest,
    )
    from masproof.protocol import (
        EventKind,
        ObservationClosure,
        ObserverIdentity,
        Outcome,
        PublicEvent,
        Representation,
        RunContext,
    )
    from masproof.protocol.search import QueryStatus

    cases = []
    for raw in ["42", '{"z":[null,true,-1],"a":"한글🍐"}', "1.0", "-0.0", "NaN", '{"x":1,"x":2}']:
        try:
            expected = commitment.canonical_json(raw.encode()).hex()
        except commitment.CommitmentError:
            expected = None
        cases.append({"raw": raw, "canonical_hex": expected})
    commitments = []
    for i, raw in enumerate([b"", b"a\x00b", "입력".encode()], start=1):
        value = commitment.commit_bytes(raw, opening=bytes([i]) * 32)
        commitments.append(
            {
                "raw_hex": raw.hex(),
                "opening_hex": value.opening.hex(),
                "commitment": value.commitment,
            }
        )
    trees = []
    for size in range(18):
        leaves = tuple(bytes([i]) for i in range(size))
        trees.append(
            {
                "leaves": [x.hex() for x in leaves],
                "root": merkle.tree_root(leaves),
                "inclusion": [merkle.inclusion_proof(leaves, i) for i in range(size)],
                "consistency": [merkle.consistency_proof(leaves, i) for i in range(size + 1)],
            }
        )
    seed = bytes([7]) * 32
    key = Ed25519PrivateKey.from_private_bytes(seed)
    context = RunContext(run_id="r", policy_id="p", policy_version=1)
    observer = ObserverIdentity(
        observer_id="o",
        actor_id="actor",
        authenticated_subject="subject",
        control_domain="local",
        observation_point="boundary",
    )
    signer = EventSigningKey(observer, "key", key)
    registered = RegisteredKey(
        observer=observer, key_id="key", public_key_hex=key.public_key().public_bytes_raw().hex()
    )
    task = models.TaskBinding(
        task_id="task", plan_commitment="a" * 64, conversation_commitment="b" * 64
    )
    scope = models.ScopeDescriptor(
        task=task,
        context=context,
        execution_id="exec",
        actor_id="actor",
        key_id="key",
        scope_id="scope",
        operation="run",
        role="execution",
    )
    domain = models.RegistryDomain(
        chain_id=1, registry_address="0x" + "ab" * 20, code_hash="c" * 64
    )
    closure = ObservationClosure(
        context=context,
        observer_id="o",
        logical_request_id="req",
        event_count=2,
        last_sequence=2,
        complete=True,
    )
    events, receipts, event_cases, leaves = [], [], [], []
    for i, parents in enumerate([(), (), ("e2", "e1")], start=1):
        event = PublicEvent(
            context=context,
            observer=observer,
            event_id=f"e{i}",
            sequence=i,
            call_id="c",
            attempt_id="a",
            logical_request_id="req",
            raw_commitment=commitments[i - 1]["commitment"],
            parent_event_ids=parents,
            kind=EventKind.CLOSURE if i == 3 else EventKind.PROCESS,
            representation=Representation.RAW,
            outcome=Outcome.SUCCESS,
            closure=closure if i == 3 else None,
        )
        receipt = signer.sign_event(event)
        leaf = crypto.public_leaf_bytes(event, receipt)
        events.append(event)
        receipts.append(receipt)
        leaves.append(leaf)
        event_cases.append(
            {
                "event": event.model_dump(mode="json"),
                "seed_hex": seed.hex(),
                "registered": registered.model_dump(mode="json"),
                "event_digest": event_digest(event),
                "receipt": receipt.model_dump(mode="json"),
                "leaf_hex": leaf.hex(),
            }
        )
    dag = build_dag(tuple(events), tuple(receipts), (registered,), context)
    result = models.ResultBinding(
        scope_id="scope",
        event_id="e2",
        output_commitment=events[1].raw_commitment,
        status_code=200,
        media_type="text/plain",
    )
    observation = CandidateObservation(
        context=context,
        task=task,
        execution_id="exec",
        invocation_id="inv",
        query_id="q",
        source_id="s",
        observer_actor="actor",
        key_id="key",
        peer_actor="peer",
        receiver_actor="actor",
        boundary="peer_response",
        call_id="c",
        raw_commitment=events[1].raw_commitment,
        raw_event_id="e2",
        projection_key_id="d" * 64,
        candidate_ids=("e" * 64,),
        candidate_count=1,
        status=QueryStatus.SUCCESS,
        query_complete=True,
        upstream_complete=True,
    )
    statements = [
        models.ExecutionOpen(),
        models.ChildDeclaration(
            child_actor_id="peer", child_key_id="peer-key", child_scope_id="inv", operation="call"
        ),
        result,
        models.ExecutionSeal(closures=(), result=result),
        models.CandidateSetStatement(receipt=sign_observation(observation, key)),
    ]
    checkpoint_cases = []
    for statement in statements:
        header = models.CheckpointHeader(
            domain=domain,
            scope=scope,
            tree_size=3,
            tree_root=merkle.tree_root(tuple(leaves)),
            last_event_id="e3",
            closed=True,
            statement=statement,
        )
        cp = crypto.sign_checkpoint(header, key)
        checkpoint_cases.append(
            {
                "checkpoint": cp.model_dump(mode="json"),
                "header_hex": crypto.header_bytes(header).hex(),
                "checkpoint_hex": crypto.checkpoint_bytes(cp).hex(),
                "digest": crypto.checkpoint_digest(cp),
            }
        )
    proof = models.ScopeProof(scope=scope, dag=dag, checkpoints=(cp,))
    package = models.ExecutionPackage(
        task=task, context=context, execution_id="exec", root_scope_id="scope", scopes=(proof,)
    )
    return {
        "source_commit": COMMIT,
        "canonical_json_cases": cases,
        "commitment_cases": commitments,
        "event_receipt_cases": event_cases,
        "dag_cases": [{"bundle": dag.model_dump(mode="json"), "root_hash": dag.root_hash}],
        "merkle_cases": trees,
        "checkpoint_cases": checkpoint_cases[:-1],
        "candidate_statement_case": checkpoint_cases[-1],
        "package_case": {
            "package": package.model_dump(mode="json"),
            "package_hex": package_bytes(package).hex(),
            "digest": package_digest(package),
            "scope_hex": scope_proof_bytes(proof).hex(),
            "scope_digest": scope_proof_digest(proof),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output.resolve()
    if output.is_relative_to(ARCHIVE.resolve()):
        parser.error("output must be outside the frozen archive")
    git = ["git", "--no-optional-locks", "-C", str(ARCHIVE)]
    if subprocess.check_output(
        [*git, "rev-parse", "HEAD"], text=True
    ).strip() != COMMIT or subprocess.check_output([*git, "status", "--porcelain"]):
        parser.error("expected a clean archive at " + COMMIT)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ARCHIVE / "mas-experiment/src"))
    site = (
        Path(__file__).resolve().parents[1]
        / ".venv/lib"
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages"
    )
    sys.path.append(str(site))
    output.write_text(
        json.dumps(export(), ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
