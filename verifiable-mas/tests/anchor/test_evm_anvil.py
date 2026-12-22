import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterator
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep

import pytest
from pydantic import BaseModel, TypeAdapter

from verifiable_mas.anchor import (
    AnchorError,
    EvmConfig,
    EvmIntegrityRegistryBackend,
    deploy_integrity_registry,
    task_key,
)
from verifiable_mas.core import (
    RegistryDomain,
    SignedCheckpoint,
    checkpoint_bytes,
    checkpoint_digest,
)

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"


class Bytecode(BaseModel):
    object: str


class Artifact(BaseModel):
    bytecode: Bytecode
    deployedBytecode: Bytecode


def foundry(name: str) -> str:
    return shutil.which(name) or str(Path.home() / ".foundry/bin" / name)


@pytest.fixture
def registry(tmp_path: Path) -> Iterator[EvmConfig]:
    relative = Path("IntegrityRegistry.sol/IntegrityRegistry.json")
    path = CONTRACTS / "out" / relative
    if not path.exists():
        _ = subprocess.run(
            [
                foundry("forge"),
                "build",
                "--root",
                str(CONTRACTS),
                "--out",
                str(tmp_path / "out"),
                "--cache-path",
                str(tmp_path / "cache"),
            ],
            check=True,
        )
        path = tmp_path / "out" / relative
    artifact = Artifact.model_validate_json(path.read_bytes())
    log = tmp_path / "anvil.log"
    with log.open("w") as stream:
        proc = subprocess.Popen(
            [
                foundry("anvil"),
                "--host",
                "127.0.0.1",
                "--port",
                "0",
                "--accounts",
                "1",
                "--mnemonic-random",
            ],
            stdout=stream,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = monotonic() + 10
            while not (match := re.search(r"Listening on (127\.0\.0\.1:\d+)", log.read_text())):
                if proc.poll() is not None or monotonic() >= deadline:
                    pytest.fail("Anvil failed to start its RPC listener")
                sleep(0.05)
            url = "http://" + match[1]
            key = re.search(r"^\(0\) (0x[0-9a-fA-F]{64})$", log.read_text(), re.MULTILINE)
            if key is None:
                pytest.fail("Anvil did not provide the ephemeral test account")
            address, code_hash, chain = deploy_integrity_registry(
                url, key[1], artifact.bytecode.object
            )
            expected = bytes.fromhex(artifact.deployedBytecode.object.removeprefix("0x"))
            assert code_hash == sha256(expected).hexdigest()
            yield EvmConfig(
                rpc_url=url,
                registry_address=address,
                runtime_code_sha256=code_hash,
                chain_id=chain,
                private_key_hex=key[1],
            )
        finally:
            proc.terminate()
            try:
                _ = proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                _ = proc.wait()
            log.unlink(missing_ok=True)


def test_real_registry(
    registry: EvmConfig,
    checkpoint: Callable[[RegistryDomain, str, int], SignedCheckpoint],
) -> None:
    backend = EvmIntegrityRegistryBackend(registry)
    reader = EvmIntegrityRegistryBackend(registry.model_copy(update={"private_key_hex": None}))
    assert task_key("task-1") == sha256(b"MAS/integrity/task/v1\0task-1").hexdigest()
    signed = tuple(checkpoint(backend.domain, "task-1", i) for i in range(1, 4))
    records = tuple(backend.publish_checkpoint(cp) for cp in signed)
    assert [r.publication.index for r in records] == [0, 1, 2]
    snap = reader.snapshot("task-1")
    assert snap.registrations == records and snap.ignored_registration_count == 0
    assert [checkpoint_bytes(r.checkpoint) for r in snap.registrations] == [
        checkpoint_bytes(cp) for cp in signed
    ]
    reader.confirm_snapshot(snap)
    assert (
        reader.snapshot("task-1", block_number=records[1].publication.block_number).registrations
        == records[:2]
    )
    with pytest.raises(AnchorError):
        reader.confirm_snapshot(snap.model_copy(update={"registrations": records[1:]}))
    empty = reader.snapshot("other")
    assert empty.registrations == ()
    reader.confirm_snapshot(empty)
    other_task = checkpoint(backend.domain, "other", 1)
    other_domain = checkpoint(backend.domain.model_copy(update={"chain_id": 1}), "task-1", 1)
    accounts = subprocess.check_output(
        [foundry("cast"), "rpc", "--rpc-url", registry.rpc_url, "eth_accounts"],
        env=dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"),
        timeout=10,
    )
    (payer,) = TypeAdapter(tuple[str]).validate_json(accounts)
    for digest, payload in (
        ("00" * 32, b"unrelated"),
        (checkpoint_digest(other_task), checkpoint_bytes(other_task)),
        (checkpoint_digest(other_domain), checkpoint_bytes(other_domain)),
        ("00" * 32, checkpoint_bytes(signed[0])),
        (checkpoint_digest(signed[0]), checkpoint_bytes(signed[0]) + b" "),
    ):
        _ = subprocess.run(
            [
                foundry("cast"),
                "send",
                "--rpc-url",
                registry.rpc_url,
                "--unlocked",
                "--from",
                payer,
                registry.registry_address,
                "publishPackage(bytes32,bytes32,bytes)",
                "0x" + task_key("task-1"),
                "0x" + digest,
                "0x" + payload.hex(),
            ],
            check=True,
            env=dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"),
            capture_output=True,
            timeout=20,
        )
    latest = reader.snapshot("task-1")
    assert latest.registrations == records and latest.ignored_registration_count == 5
    reader.confirm_snapshot(latest)
    reader.confirm_snapshot(snap)
    for update in ({"runtime_code_sha256": "ff" * 32}, {"chain_id": registry.chain_id + 1}):
        with pytest.raises(AnchorError):
            _ = EvmIntegrityRegistryBackend(registry.model_copy(update=update)).snapshot("task-1")

    confirmed = EvmIntegrityRegistryBackend(registry.model_copy(update={"confirmations": 2}))
    assert confirmed.snapshot("task-1").block_number == latest.block_number - 1
    with pytest.raises(AnchorError, match="block_unconfirmed"):
        confirmed.confirm_snapshot(latest)
    with pytest.raises(AnchorError, match="signing_key_required"):
        _ = reader.publish_checkpoint(signed[0])
    with pytest.raises(AnchorError, match="snapshot_block_hash_mismatch"):
        reader.confirm_snapshot(snap.model_copy(update={"block_hash": "0x" + "ff" * 32}))


def test_confirm_rechecks_deployed_code(registry: EvmConfig) -> None:
    reader = EvmIntegrityRegistryBackend(registry)
    snap = reader.snapshot("empty")
    _ = subprocess.run(
        [
            foundry("cast"),
            "rpc",
            "--rpc-url",
            registry.rpc_url,
            "anvil_setCode",
            registry.registry_address,
            "0x00",
        ],
        env=dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"),
        check=True,
        capture_output=True,
        timeout=10,
    )
    with pytest.raises(AnchorError, match="runtime_code_mismatch") as error:
        reader.confirm_snapshot(snap)
    assert error.value.status == "FALSIFIED"
