from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from threading import Lock
from time import monotonic, sleep
from typing import TYPE_CHECKING, Annotated, Final, Literal, Protocol, cast, override

from pydantic import BaseModel, Field, JsonValue, TypeAdapter, ValidationError

from verifiable_mas.core import (
    ChainSnapshot,
    PackagePublication,
    RegisteredCheckpoint,
    RegistryDomain,
    SignedCheckpoint,
    WireModel,
    checkpoint_bytes,
    checkpoint_digest,
)
from verifiable_mas.core.models import Digest

from .memory import ConfirmableAnchorBackend, same_domain
from .protocol import AnchorError

if TYPE_CHECKING:
    import httpx
    from eth_account.signers.local import LocalAccount
    from eth_account.types import TransactionDictType

TASK_KEY_DOMAIN: Final = b"MAS/integrity/task/v1\x00"


def task_key(task_id: str) -> str:
    return sha256(TASK_KEY_DOMAIN + task_id.encode()).hexdigest()


type Address = Annotated[str, Field(pattern=r"^0x[a-fA-F0-9]{40}$")]
type Hash32 = Annotated[str, Field(pattern=r"^0x[a-fA-F0-9]{64}$")]
type Data = Annotated[str, Field(pattern=r"^0x(?:[a-fA-F0-9]{2})*$")]
type Quantity = Annotated[str, Field(pattern=r"^0x(?:0|[1-9a-fA-F][a-fA-F0-9]*)$")]


class _RpcOptions(WireModel):
    confirmations: int = Field(default=1, ge=1)
    timeout_seconds: float = Field(default=30.0, gt=0, allow_inf_nan=False)
    poll_interval_seconds: float = Field(default=0.1, gt=0, allow_inf_nan=False)
    max_rpc_retries: int = Field(default=3, ge=0)
    eip1559: bool = True


class EvmConfig(_RpcOptions):
    rpc_url: str = Field(repr=False)
    registry_address: Address
    chain_id: int = Field(gt=0)
    runtime_code_sha256: Digest
    private_key_hex: str | None = Field(default=None, repr=False)
    from_block: int = Field(default=0, ge=0)
    log_chunk_size: int = Field(default=2000, gt=0)


class DeployResult(WireModel):
    address: Address
    runtime_code_sha256: Digest
    chain_id: int = Field(gt=0)
    block_number: int = Field(ge=0)
    tx_hash: Hash32
    gas_used: int = Field(gt=0)


@dataclass(frozen=True)
class FeeQuote:
    max_fee_per_gas: int
    priority_fee_per_gas: int | None = None
    base_fee_per_gas: int | None = None


@dataclass(frozen=True)
class AccountQuote:
    chain_id: int
    balance_wei: int
    fees: FeeQuote


class TransactionMonitor(Protocol):
    """A scoped spending guard can refuse a signed transaction before it leaves the client."""

    def before_broadcast(
        self,
        tx_hash: str,
        *,
        chain_id: int,
        gas_limit: int,
        max_fee_per_gas: int,
        calldata_bytes: int,
    ) -> None: ...

    def confirmed(
        self,
        tx_hash: str,
        *,
        block_number: int,
        block_hash: str,
        gas_used: int,
        effective_gas_price: int | None,
    ) -> None: ...


_monitor: ContextVar[TransactionMonitor | None] = ContextVar("evm_monitor", default=None)


@contextmanager
def monitor_transactions(monitor: TransactionMonitor) -> Generator[None]:
    """Apply the same guard to deployment and to backends created by the calling workflow."""
    token = _monitor.set(monitor)
    try:
        yield
    finally:
        _monitor.reset(token)


class _Reply(WireModel):
    jsonrpc: Literal["2.0"]
    id: Literal[1]
    result: JsonValue


class _Failure(BaseModel):
    code: int
    message: str = ""

    @property
    def unsupported_method(self) -> bool:
        if self.code in (-32601, -32004):
            return True
        message = self.message.lower()
        return self.code == -32000 and any(
            phrase in message
            for phrase in (
                "method not found",
                "does not exist",
                "not supported",
                "unsupported method",
            )
        )


class _ErrorReply(WireModel):
    jsonrpc: Literal["2.0"]
    id: Literal[1]
    error: _Failure


class _UnsupportedMethod(AnchorError):
    pass


class _FeeBlock(BaseModel):
    baseFeePerGas: Quantity | None = None


class _Block(BaseModel):
    number: Quantity
    hash: Hash32


class _Log(BaseModel):
    address: Address
    topics: tuple[Hash32, ...]
    data: Data
    transactionHash: Hash32
    blockHash: Hash32
    blockNumber: Quantity
    logIndex: Quantity
    removed: bool = False


class _Receipt(BaseModel):
    transactionHash: Hash32
    blockHash: Hash32
    blockNumber: Quantity
    status: Quantity
    contractAddress: Address | None
    logs: tuple[_Log, ...]
    gasUsed: Quantity | None = None
    effectiveGasPrice: Quantity | None = None


_REPLY = TypeAdapter(_Reply | _ErrorReply)
_FEE_BLOCK = TypeAdapter(_FeeBlock)
_QUANTITY = TypeAdapter[str](Quantity)
_DATA = TypeAdapter[str](Data)
_HASH = TypeAdapter[str](Hash32)
_BLOCK = TypeAdapter(_Block | None)
_RECEIPT = TypeAdapter(_Receipt | None)
_LOGS = TypeAdapter(list[_Log])


def _account(key: str) -> LocalAccount:
    from eth_account import Account

    try:
        return cast("LocalAccount", Account.from_key(bytes.fromhex(key.removeprefix("0x"))))
    except ValueError:
        raise AnchorError("invalid_signing_key") from None


@dataclass(repr=False)
class _Rpc:
    http: httpx.Client
    url: str
    timeout: float
    poll_interval_seconds: float = 0.1
    max_rpc_retries: int = 3
    eip1559: bool = True

    def call[T](
        self,
        method: str,
        params: list[object],
        schema: TypeAdapter[T],
        *,
        deadline: float | None = None,
    ) -> T:
        import httpx

        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        failure = f"rpc_failed:{method}"
        delay = 0.1
        if deadline is None:
            deadline = monotonic() + self.timeout
        for attempt in range(self.max_rpc_retries + 1):
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            try:
                response = self.http.post(self.url, json=payload, timeout=remaining)
                _ = response.raise_for_status()
                reply = _REPLY.validate_json(response.content)
                if isinstance(reply, _ErrorReply):
                    if reply.error.unsupported_method:
                        raise _UnsupportedMethod(failure, status="INSUFFICIENT")
                    raise AnchorError(failure, status="INSUFFICIENT")
                return schema.validate_python(reply.result)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in (429, 502, 503, 504):
                    break
            except httpx.TransportError:
                pass
            except (httpx.HTTPError, httpx.InvalidURL, ValidationError):
                break
            if attempt == self.max_rpc_retries or monotonic() + delay >= deadline:
                break
            sleep(delay)
            delay = min(delay * 2, 4.0)
        raise AnchorError(failure, status="INSUFFICIENT") from None

    def quantity(self, method: str, params: list[object], *, deadline: float | None = None) -> int:
        return int(self.call(method, params, _QUANTITY, deadline=deadline), 16)

    def fees(self) -> FeeQuote:
        if self.eip1559:
            block = self.call("eth_getBlockByNumber", ["latest", False], _FEE_BLOCK)
            if block.baseFeePerGas is not None:
                base = int(block.baseFeePerGas, 16)
                try:
                    priority = self.quantity("eth_maxPriorityFeePerGas", [])
                except _UnsupportedMethod:
                    priority = 1_000_000_000
                return FeeQuote(2 * base + priority, priority, base)
        return FeeQuote(self.quantity("eth_gasPrice", []))

    def block_hash(self, number: int, *, deadline: float | None = None) -> str:
        block = self.call("eth_getBlockByNumber", [hex(number), False], _BLOCK, deadline=deadline)
        if block is None:
            raise AnchorError("block_unavailable", status="INSUFFICIENT")
        if int(block.number, 16) != number:
            raise AnchorError("block_number_mismatch", status="FALSIFIED")
        return block.hash.lower()

    def code_hash(self, address: str, block: str) -> str:
        code = self.call("eth_getCode", [address, block], _DATA)
        if code == "0x":
            raise AnchorError("registry_code_missing", status="FALSIFIED")
        return sha256(bytes.fromhex(code[2:])).hexdigest()

    def send(
        self, key: str, chain: int, to: str | None, data: bytes, *, min_nonce: int | None = None
    ) -> tuple[str, int]:
        account = _account(key)
        request = {"from": account.address, "data": "0x" + data.hex()}
        if to is not None:
            request["to"] = to
        gas = self.quantity("eth_estimateGas", [request])
        gas_limit = gas + gas // 5
        pending = self.quantity("eth_getTransactionCount", [account.address, "pending"])
        nonce = max(pending, min_nonce or 0)
        fees = self.fees()
        tx: TransactionDictType = {
            "chainId": chain,
            "nonce": nonce,
            "gas": gas_limit,
            "value": 0,
            "data": data,
        }
        if fees.priority_fee_per_gas is None:
            tx["gasPrice"] = fees.max_fee_per_gas
        else:
            tx["type"] = 2
            tx["maxFeePerGas"] = fees.max_fee_per_gas
            tx["maxPriorityFeePerGas"] = fees.priority_fee_per_gas
        if to is not None:
            tx["to"] = bytes.fromhex(to[2:])
        signed = account.sign_transaction(tx)
        tx_hash = "0x" + signed.hash.hex()
        monitor = _monitor.get()
        if monitor is not None:
            monitor.before_broadcast(
                tx_hash,
                chain_id=chain,
                gas_limit=gas_limit,
                max_fee_per_gas=fees.max_fee_per_gas,
                calldata_bytes=len(data),
            )
        returned = self.call("eth_sendRawTransaction", ["0x" + signed.raw_transaction.hex()], _HASH)
        if returned.lower() != tx_hash:
            raise AnchorError("submitted_transaction_hash_mismatch", status="FALSIFIED")
        return tx_hash, nonce

    def wait(self, tx_hash: str, confirmations: int) -> _Receipt:
        deadline = monotonic() + self.timeout
        while monotonic() < deadline:
            receipt = self.call("eth_getTransactionReceipt", [tx_hash], _RECEIPT, deadline=deadline)
            if receipt is not None:
                if receipt.transactionHash.lower() != tx_hash or receipt.status != "0x1":
                    raise AnchorError("receipt_hash_or_status_mismatch", status="FALSIFIED")
                height = int(receipt.blockNumber, 16)
                if (
                    self.quantity("eth_blockNumber", [], deadline=deadline)
                    >= height + confirmations - 1
                    and self.block_hash(height, deadline=deadline) == receipt.blockHash.lower()
                ):
                    monitor = _monitor.get()
                    if monitor is not None:
                        if receipt.gasUsed is None:
                            raise AnchorError("missing_gas_used", status="INSUFFICIENT")
                        price = receipt.effectiveGasPrice
                        monitor.confirmed(
                            tx_hash,
                            block_number=height,
                            block_hash=receipt.blockHash.lower(),
                            gas_used=int(receipt.gasUsed, 16),
                            effective_gas_price=int(price, 16) if price is not None else None,
                        )
                    return receipt
            sleep(min(self.poll_interval_seconds, max(0.0, deadline - monotonic())))
        raise AnchorError(f"receipt_unconfirmed:{tx_hash}", status="INSUFFICIENT")


@contextmanager
def _connect(url: str, options: _RpcOptions) -> Generator[_Rpc, None, None]:
    import httpx

    with httpx.Client(timeout=options.timeout_seconds, trust_env=False) as http:
        yield _Rpc(
            http,
            url,
            options.timeout_seconds,
            poll_interval_seconds=options.poll_interval_seconds,
            max_rpc_retries=options.max_rpc_retries,
            eip1559=options.eip1559,
        )


def account_quote(
    rpc_url: str, private_key_hex: str, *, timeout_seconds: float = 30.0
) -> AccountQuote:
    """Price the same fee cap used for signing, without sending a transaction."""
    account = _account(private_key_hex)
    with _connect(rpc_url, _RpcOptions(timeout_seconds=timeout_seconds)) as rpc:
        return AccountQuote(
            chain_id=rpc.quantity("eth_chainId", []),
            balance_wei=rpc.quantity("eth_getBalance", [account.address, "pending"]),
            fees=rpc.fees(),
        )


def deploy_integrity_registry_detailed(
    rpc_url: str,
    private_key_hex: str,
    bytecode_hex: str,
    *,
    confirmations: int = 1,
    timeout_seconds: float = 60.0,
    poll_interval_seconds: float = 0.1,
    max_rpc_retries: int = 3,
    eip1559: bool = True,
) -> DeployResult:
    options = _RpcOptions(
        confirmations=confirmations,
        timeout_seconds=timeout_seconds,
        poll_interval_seconds=poll_interval_seconds,
        max_rpc_retries=max_rpc_retries,
        eip1559=eip1559,
    )
    bytecode = bytes.fromhex(bytecode_hex.removeprefix("0x"))
    if not bytecode:
        raise AnchorError("missing_deployment_bytecode")
    with _connect(rpc_url, options) as rpc:
        chain = rpc.quantity("eth_chainId", [])
        tx_hash, _ = rpc.send(private_key_hex, chain, None, bytecode)
        receipt = rpc.wait(tx_hash, confirmations)
        if receipt.contractAddress is None:
            raise AnchorError("missing_contract_address")
        if receipt.gasUsed is None:
            raise AnchorError("missing_gas_used", status="INSUFFICIENT")
        address = receipt.contractAddress.lower()
        return DeployResult(
            address=address,
            runtime_code_sha256=rpc.code_hash(address, receipt.blockNumber),
            chain_id=chain,
            block_number=int(receipt.blockNumber, 16),
            tx_hash=tx_hash,
            gas_used=int(receipt.gasUsed, 16),
        )


def deploy_integrity_registry(
    rpc_url: str, private_key_hex: str, bytecode_hex: str
) -> tuple[str, str, int]:
    result = deploy_integrity_registry_detailed(
        rpc_url, private_key_hex, bytecode_hex, timeout_seconds=30.0
    )
    return result.address, result.runtime_code_sha256, result.chain_id


def _publication_topic() -> str:
    from eth_hash.auto import keccak

    return "0x" + keccak(b"PackagePublished(uint256,address,bytes32,bytes32,bytes)").hex()


def _checkpoint_from_log(
    log: _Log, task_id: str, domain: RegistryDomain
) -> RegisteredCheckpoint | None:
    from eth_abi.abi import decode
    from eth_abi.exceptions import DecodingError

    if (
        log.removed
        or log.address.lower() != domain.registry_address.lower()
        or len(log.topics) != 4
        or log.topics[0].lower() != _publication_topic()
        or log.topics[2][2:26] != "00" * 12
        or log.topics[3].lower() != "0x" + task_key(task_id)
    ):
        raise AnchorError("unexpected_registry_log", status="FALSIFIED")
    try:
        digest, proof = cast(
            tuple[bytes, bytes], decode(["bytes32", "bytes"], bytes.fromhex(log.data[2:]))
        )
    except DecodingError as exc:
        raise AnchorError("malformed_registry_log", status="FALSIFIED") from exc
    try:
        cp = SignedCheckpoint.model_validate_json(proof)
        if (
            cp.header.scope.task.task_id != task_id
            or not same_domain(cp.header.domain, domain)
            or proof != checkpoint_bytes(cp)
            or digest.hex() != checkpoint_digest(cp)
        ):
            return None
    except ValueError:
        return None
    return RegisteredCheckpoint(
        checkpoint=cp,
        publication=PackagePublication(
            index=int(log.topics[1], 16),
            tx_hash=log.transactionHash.lower(),
            log_index=int(log.logIndex, 16),
            block_hash=log.blockHash.lower(),
            block_number=int(log.blockNumber, 16),
        ),
    )


class EvmIntegrityRegistryBackend(ConfirmableAnchorBackend):
    def __init__(self, config: EvmConfig) -> None:
        super().__init__()
        self._config: EvmConfig = config
        self._domain: RegistryDomain = RegistryDomain(
            chain_id=config.chain_id,
            registry_address=config.registry_address.lower(),
            code_hash=config.runtime_code_sha256,
        )
        self._submit_lock: Lock = Lock()
        self._next_nonce: int | None = None
        with _connect(config.rpc_url, config) as rpc:
            self._verify_registry(rpc)

    @property
    @override
    def domain(self) -> RegistryDomain:
        return self._domain

    def _verify_registry(self, rpc: _Rpc, block: str = "latest") -> None:
        if rpc.quantity("eth_chainId", []) != self.domain.chain_id:
            raise AnchorError("chain_id_mismatch", status="FALSIFIED")
        if rpc.code_hash(self.domain.registry_address, block) != self.domain.code_hash:
            raise AnchorError("runtime_code_mismatch", status="FALSIFIED")

    @override
    def publish_checkpoint(self, checkpoint: SignedCheckpoint) -> RegisteredCheckpoint:
        from eth_abi.abi import encode
        from eth_hash.auto import keccak

        config = self._config
        if config.private_key_hex is None:
            raise AnchorError("signing_key_required")
        if not same_domain(checkpoint.header.domain, self.domain):
            raise AnchorError("checkpoint_domain_mismatch", status="FALSIFIED")
        checkpoint = checkpoint.model_copy(deep=True)
        task_id = checkpoint.header.scope.task.task_id
        proof = checkpoint_bytes(checkpoint)
        data = keccak(b"publishPackage(bytes32,bytes32,bytes)")[:4] + encode(
            ["bytes32", "bytes32", "bytes"],
            [
                bytes.fromhex(task_key(task_id)),
                bytes.fromhex(checkpoint_digest(checkpoint)),
                proof,
            ],
        )
        with _connect(config.rpc_url, config) as rpc:
            with self._submit_lock:
                self._verify_registry(rpc)
                try:
                    tx, used_nonce = rpc.send(
                        config.private_key_hex,
                        config.chain_id,
                        self.domain.registry_address,
                        data,
                        min_nonce=self._next_nonce,
                    )
                except Exception:
                    self._next_nonce = None
                    raise
                self._next_nonce = used_nonce + 1
            receipt = rpc.wait(tx, config.confirmations)
            self._verify_registry(rpc, receipt.blockNumber)
        if len(receipt.logs) != 1:
            raise AnchorError("missing_or_ambiguous_publication", status="FALSIFIED")
        log = receipt.logs[0]
        record = _checkpoint_from_log(log, task_id, self.domain)
        if (
            record is None
            or checkpoint_bytes(record.checkpoint) != proof
            or log.transactionHash.lower() != tx
            or log.blockHash.lower() != receipt.blockHash.lower()
            or log.blockNumber != receipt.blockNumber
        ):
            raise AnchorError("publication_mismatch", status="FALSIFIED")
        return record

    @override
    def snapshot(self, task_id: str, *, block_number: int | None = None) -> ChainSnapshot:
        config = self._config
        with _connect(config.rpc_url, config) as rpc:
            self._verify_registry(rpc)
            confirmed = rpc.quantity("eth_blockNumber", []) - config.confirmations + 1
            height = confirmed if block_number is None else block_number
            if not 0 <= height <= confirmed:
                raise AnchorError("block_unconfirmed", status="INSUFFICIENT")
            block_hash = rpc.block_hash(height)
            records: list[RegisteredCheckpoint] = []
            indices: set[int] = set()
            if config.from_block <= height:
                self._verify_registry(rpc, hex(height))
            for start in range(config.from_block, height + 1, config.log_chunk_size):
                end = min(start + config.log_chunk_size - 1, height)
                logs = rpc.call(
                    "eth_getLogs",
                    [
                        {
                            "address": self.domain.registry_address,
                            "fromBlock": hex(start),
                            "toBlock": hex(end),
                            "topics": [_publication_topic(), None, None, "0x" + task_key(task_id)],
                        }
                    ],
                    _LOGS,
                )
                for log in logs:
                    record = _checkpoint_from_log(log, task_id, self.domain)
                    index = int(log.topics[1], 16)
                    number = int(log.blockNumber, 16)
                    if (
                        not max(1, start) <= number <= end
                        or index in indices
                        or (number == height and log.blockHash.lower() != block_hash)
                    ):
                        raise AnchorError("invalid_publication_location", status="FALSIFIED")
                    indices.add(index)
                    if record is not None:
                        records.append(record)
            if rpc.block_hash(height) != block_hash:
                raise AnchorError("snapshot_reorganized", status="INSUFFICIENT")
        records.sort(key=lambda r: (r.publication.block_number, r.publication.index))
        return self._remember_query(
            ChainSnapshot(
                domain=self.domain,
                block_number=height,
                block_hash=block_hash,
                registrations=tuple(records),
                ignored_registration_count=len(indices) - len(records),
            ),
            task_id,
        )
