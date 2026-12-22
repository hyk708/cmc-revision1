import os
import re
import subprocess
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from pydantic import BaseModel

from verifiable_mas.anchor import EvmConfig, deploy_integrity_registry


class _Accounts(BaseModel):
    private_keys: list[str]


class _Code(BaseModel):
    object: str


class _Artifact(BaseModel):
    bytecode: _Code
    deployedBytecode: _Code


@contextmanager
def anvil_registry(*, ephemeral: bool = False) -> Generator[EvmConfig]:
    with ExitStack() as stack:
        tmp = Path(stack.enter_context(TemporaryDirectory()))
        url = None if ephemeral else os.getenv("VMAS_ANVIL_URL")
        if url is None:
            config = tmp / "accounts.json"
            path = tmp / "anvil.log"
            log = stack.enter_context(path.open("w"))
            process = stack.enter_context(
                subprocess.Popen(
                    [
                        "anvil",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "0",
                        "--accounts",
                        "1",
                        "--mnemonic-random",
                        "--config-out",
                        str(config),
                    ],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            )
            _ = stack.callback(process.terminate)
            deadline = monotonic() + 15
            while not (match := re.search(r"Listening on (127\.0\.0\.1:\d+)", path.read_text())):
                if process.poll() is not None or monotonic() >= deadline:
                    raise RuntimeError("Anvil failed to start its RPC listener")
                sleep(0.05)
            url = "http://" + match[1]
            key = _Accounts.model_validate_json(config.read_bytes()).private_keys[0]
        else:
            key = os.environ["VMAS_ANVIL_PRIVATE_KEY"]
        root = Path(__file__).resolve().parents[2] / "contracts"
        _ = subprocess.run(
            [
                "forge",
                "build",
                "--root",
                str(root),
                "--out",
                str(tmp / "out"),
                "--cache-path",
                str(tmp / "cache"),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        artifact = _Artifact.model_validate_json(
            (tmp / "out/IntegrityRegistry.sol/IntegrityRegistry.json").read_bytes()
        )
        address, code_hash, chain = deploy_integrity_registry(url, key, artifact.bytecode.object)
        if (
            code_hash
            != sha256(
                bytes.fromhex(artifact.deployedBytecode.object.removeprefix("0x"))
            ).hexdigest()
        ):
            raise RuntimeError("deployed runtime differs from local IntegrityRegistry.sol")
        yield EvmConfig(
            rpc_url=url,
            private_key_hex=key,
            chain_id=chain,
            registry_address=address,
            runtime_code_sha256=code_hash,
        )
