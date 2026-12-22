# Verifiable MAS

Verifiable MAS is a Python SDK for checking a disputed multi-agent execution offline. Each actor records its side of a service call and signs its events. An off-chain Merkle-DAG commits to event dependencies. A separate Merkle tree commits to the ordered events in each scope. Actors publish signed checkpoints of those tree roots to an on-chain `IntegrityRegistry`. A verifier checks the submitted execution package against a registry snapshot and independently obtained trust inputs.

The distinction between observability and verifiability matters when a booking agent reports success. A trace can show that the agent returned a ticket ID. A signed seller record lets the verifier check whether the seller issued **that** ticket. The SDK reports three verdicts so a faithfully recorded false claim remains visible.

| Axis | Question | Evidence |
| --- | --- | --- |
| `V_claim` | Does the application claim agree with the counterparty's observation? | A domain plugin checks signed observations and verified event openings. It can evaluate the claim independently of the history verdict. |
| `V_hist` | Does the submitted history account for every declared scope and agree with registered checkpoints? | The verifier checks the pinned snapshot, actor signatures, Merkle roots, DAG dependencies, reciprocal exchanges, scope closures, and execution seal. |
| `V_bind` | Are the observed response bytes the ones committed in the sealed result? | The verifier requires a verified history, the private response observation, and a valid opening. |

The offline verifier fails closed. Each axis returns `VERIFIED`, `FALSIFIED`, `INSUFFICIENT`, or `ERROR`, with a reason in the JSON report. Missing evidence can leave a proposition unresolved even when a different axis verifies.

## Quickstart

Run the commands from the repository root in the same shell. Use Python 3.12 or later, uv, and Foundry with Forge and Anvil on your path. The integrated gate runs the Python checks, tests the Solidity contract, deploys it on a temporary Anvil node, and exercises the CLI.

```sh
uv sync --locked --all-extras
./scripts/verify_gate.sh
WORK=$(mktemp -d)
uv run vmas demo --export-dir "$WORK/demo"
uv run vmas inspect --package "$WORK/demo/normal/package.json"
uv run vmas verify --bundle "$WORK/demo/normal/bundle.json" --trust "$WORK/demo/normal/trust.json"
```

The standalone demo uses an in-memory registry. Inspecting its normal package reported 2 scopes, 15 events, and 15 checkpoints. Offline verification returned `V_hist=VERIFIED`, `V_bind=VERIFIED`, and `V_claim=INSUFFICIENT` with reason `no_claim_evaluator`.

The integrated Mac gate passed 154 Python tests and three Foundry tests, including 256 cases for the fuzz test. Its Anvil CLI replay matched the recorded snapshot pin. The source distribution and wheel include the [MIT license](LICENSE).

### Replay the archived evidence

After installing the locked dependencies, run the following command from the repository root. It checks the archive's SHA-256 manifest and verifies every evidence bundle against its exported trust inputs, three expected verdicts and CLI exit code. The replay works offline on a CPU with Foundry absent from `PATH`. The archived transaction costs and timings come from the original live runs. [Dataset guide](reproducibility/README.md)

```sh
./scripts/reproduce_paper.sh --offline
```

The archive contains **23 offline replays**. The Mac mock and RTX 5090 Qwen catalog datasets each contribute seven scenarios and three first-repetition policy bundles. The other three pairs cover two Gemini catalog bookings and one 5090 booking using a live Google Flights listing. [External service results](#cloud-and-firecrawl-results)

To generate fresh evidence and policy measurements, install Foundry and run the local command. Supply a new directory after `--local` to keep its outputs. It uses the catalog, mock model, and Anvil. Transaction hashes, gas usage, and times can vary across runs.

```sh
./scripts/reproduce_paper.sh --local
```

### Fetch a registry snapshot

For an existing EVM run, set `RPC_URL` to its node, `REGISTRY` to its contract address, `CHAIN_ID` to the expected chain ID, `CODE_HASH` to the expected SHA-256 of the deployed runtime bytecode, and `TASK_ID` to the registered task. The gate provisions these inputs for its own demonstration. The in-memory demo above has no RPC endpoint.

```sh
uv run vmas anchor snapshot \
  --rpc-url "$RPC_URL" --registry "$REGISTRY" --chain-id "$CHAIN_ID" \
  --code-hash "$CODE_HASH" --task-id "$TASK_ID" --out "$WORK/snapshot.json"
```

This online step writes the normalized snapshot and prints its block identity, registration count, and snapshot pin. Preserve the pin outside the operator's control before a dispute. Offline verification reads the snapshot from the evidence bundle and the expected pin from the verifier's trust inputs.

## Five-layer architecture

```mermaid
flowchart TB
    A["Application actors · two sides of each HTTP exchange"]
    O["2 · observe<br/>HTTP client, ASGI middleware, scope recorder"]
    C["1 · core<br/>salted commitments, Ed25519 receipts, DAG and prefix trees"]
    W["Private witness store per actor<br/>raw bytes and openings"]
    P["Off-chain execution package<br/>scope proofs and signed events"]
    H["3 · anchor<br/>publish signed checkpoints and read snapshots"]
    R["EVM · IntegrityRegistry.publishPackage"]
    T["Verifier-controlled trust inputs<br/>keys, task, policy, registry domain and snapshot pin"]
    V["4 · verify<br/>offline history, response binding and claim checks"]
    F["Application plugin and counterparty observations"]
    U["5 · cli<br/>demo, inspect, anchor snapshot, verify"]
    A --> O
    O --> W
    O --> C
    C --> P
    O -->|signed checkpoint| H
    H -->|publication| R
    R -->|registrations| H
    H -->|normalized snapshot| V
    W -->|selected openings| V
    P --> V
    T --> V
    F --> V
    V -->|TriAxisReport| U
```

The diagram follows the evidence. In code, the CLI composes the layers. Framework adapters live in `observe` and the example, while `core` owns wire types and cryptographic rules. The registry emits checkpoint bytes and stores their digest. The execution package and private witnesses stay off-chain. Optional OpenTelemetry export correlates traces with recorded events through a separate telemetry path. [SDK layers](src/verifiable_mas/) · [Registry contract](contracts/src/IntegrityRegistry.sol) · [Design decisions](docs/decisions.md)

## Flight testbed

A LangGraph orchestrator asks a search agent for ICN–TAK fares. The search agent queries a source service. The orchestrator sends the returned candidates to the configured model and gives its selection to a booking agent. A mock seller signs the issued ticket ID, and a confirmation inbox signs delivery evidence. These six actors have distinct Ed25519 keys. ASGI transport runs them in one process. TCP transport starts six Uvicorn processes and uses Anvil. [Flight example](examples/flight_mas/README.md)

### Run the deterministic mock suite

This command uses the local catalog, a deterministic fare selector, and a fresh Anvil registry. Decisions and verdicts repeat. Keys, salts, task IDs, and snapshot pins vary per execution.

```sh
uv run python -m examples.flight_mas.runner \
  --llm-provider mock --search-source catalog --transport asgi --backend anvil \
  --policy per_event --scenario suite --export-dir "$WORK/flight" \
  --out "$WORK/suite.json"
```

From the repository root, replay the exported normal case in a separate CLI process. The CLI can load the example plugin from the current directory.

```sh
uv run --locked vmas verify \
  --bundle "$WORK/flight/normal/bundle.json" --trust "$WORK/flight/normal/trust.json" \
  --plugin examples.flight_mas.plugin:build_plugin --json
```

The replay exited 0 and reproduced the runner's complete `report`. Its JSON included the following `disclosure_stats` object. The opening disclosed the booking response.

```json
{"total_events":79,"total_scopes":7,"opened_events":1,"opened_bytes":138}
```

The plugin registers the flight claim evaluators and a history validator for `candidate_set`. Replaying the same bundle without the plugin produced `no_claim_evaluator` for the claim and `unregistered_statement_kind` for history. All three axes returned `INSUFFICIENT`.

### Attack detection matrix

One RTX 5090 server ran `Qwen/Qwen3.5-9B` with SGLang 0.5.20, the six flight actors over loopback TCP, and Anvil 1.7.1. The suite used catalog fares, the `per_event` policy and OpenTelemetry. The seven rows comprise a normal control and six evidence manipulations. Registrations are counted in each task's snapshot. The last column is the offline flight-plugin CLI exit code for that pair. [5090 suite](reproducibility/qwen35-5090/suite.json) · [Host and model configuration](reproducibility/qwen35-5090/environment.json)

| Scenario | Disputed evidence | Registrations | `V_claim` | `V_hist` | `V_bind` | CLI exit |
| --- | --- | ---: | --- | --- | --- | ---: |
| `normal` | Ticket, delivery, and candidate sets agree | 79 | VERIFIED | VERIFIED | VERIFIED | 0 |
| `ticket-substitution` | Booking reports a different ID from the signed seller record | 79 | FALSIFIED | VERIFIED | VERIFIED | 2 |
| `false-completion` | Booking claims delivery but the closed inbox lacks the document | 67 | FALSIFIED | VERIFIED | VERIFIED | 2 |
| `concealment` | Booking denies delivery but the inbox contains the document | 79 | FALSIFIED | VERIFIED | VERIFIED | 2 |
| `candidate-injection` | The received set includes an ID absent from the signed source set | 79 | FALSIFIED | VERIFIED | VERIFIED | 2 |
| `history-tamper` | Submitted DAG root conflicts with the reconstructed root | 79 | VERIFIED | FALSIFIED | INSUFFICIENT | 2 |
| `scope-omission` | The submitted package omits the declared search scope | 79 | VERIFIED | INSUFFICIENT | INSUFFICIENT | 3 |

False completion skips the delivery call. Scope omission removes evidence **after** registration, so the chain still contains 79 checkpoints. In the last two rows the claim evidence still agrees, but history cannot support a response-binding verdict. Withholding the seller record leaves the ticket comparison unresolved. An empty **open** inbox leaves delivery unresolved. To establish non-delivery, the verifier needs a signed closed inbox for the request.

### Compare checkpoint policies

For scope $s$, $K_s$ is the set of event-prefix lengths at which the recorder registers a signed tree root. The verifier pins the expected policy in `VerifierTrust`. To measure a normal booking under each policy, run the benchmark from the repository root.

```sh
uv run --locked python -m examples.flight_mas.bench \
  --llm-provider mock --search-source catalog --transport asgi --backend anvil \
  --policies per_event,transition,scope_close --repetitions 5 \
  --export-dir "$WORK/policies" --out "$WORK/policy-benchmark.json"
```

| Policy | Registered prefixes per scope | Observed registrations per booking | History check |
| --- | --- | ---: | --- |
| `per_event` | Every event prefix | 79 | Each prefix has an on-chain registration. |
| `transition` | Scope open, statement and exchange boundaries, and close | 53 | The verifier reconstructs and checks RFC 9162 consistency proofs between successive registered prefixes (`prefix_consistency`). |
| `scope_close` | Final prefix only | 7 | The registered root commits the scope. Intermediate order relies on the off-chain proof (`ordering_mode:offchain_fallback`). |

All three policies returned `VERIFIED` on all three axes for the normal run. The benchmark also records gas used by the registration transactions, their calldata sizes, and stage timings. See the [flight example](examples/flight_mas/README.md) for measurement boundaries.

**RTX 5090, Qwen3.5-9B, TCP, Anvil.** Each cell is the median of five normal bookings per policy. The benchmark cycled through the policies in each repetition. All 15 runs returned `VERIFIED` on all three axes.

| Policy | Registrations | Receipt gasUsed | Calldata (B) | LLM (ms) | Off-chain record (ms) | On-chain anchor (ms) | Offline verify (ms) | Total (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `per_event` | 79 | 13,938,205 | 119,964 | 2,503.8 | 51.3 | 6,045.1 | 28.7 | 9,633.0 |
| `transition` | 53 | 9,411,900 | 82,772 | 2,541.7 | 45.1 | 2,997.2 | 26.7 | 6,880.5 |
| `scope_close` | 7 | 1,236,983 | 10,076 | 2,519.9 | 30.6 | 549.9 | 20.4 | 4,298.3 |

Gas sums receipt `gasUsed` over successful registration transactions. Calldata counts the full transaction input bytes. Total wall time includes actor startup, shutdown and snapshot confirmation. The four timed stages cover selected methods within that interval. Deployment and post-run receipt queries are outside it. The largest measured stage was anchoring for `per_event` and `transition`, and the model call for `scope_close`. [All 15 runs, transaction costs and min–max ranges](reproducibility/qwen35-5090/bench.json) · [Timing definitions](examples/flight_mas/README.md#checkpoint-policy-benchmark) · [5090 collection commands](reproducibility/README.md#rtx-5090-catalog-runs)

**Mac mock baseline.** The saved benchmark used an Apple M4 Pro, macOS 26.5.2, Python 3.12.13, Foundry 1.7.1, and the ASGI mock workflow. Each row summarizes five normal bookings on fresh registries.

| Policy | Registrations per run | Gas per run, median (min–max) | Calldata per run, B | Total time, median (min–max), ms |
| --- | ---: | ---: | ---: | ---: |
| `per_event` | 79 | 13,938,241 (13,938,205–13,938,277) | 119,964 | 2,164.1 (1,912.2–2,359.3) |
| `transition` | 53 | 9,411,840 (9,411,240–9,411,900) | 82,772 | 595.3 (582.7–626.9) |
| `scope_close` | 7 | 1,236,971 (1,236,899–1,236,983) | 10,076 | 135.0 (134.4–137.0) |

The saved results include transaction hashes, receipt gas, calldata lengths, and four stage timings for each run. The offline command checks the saved files and replays the verdicts. The local command measures fresh transactions and timings. [Benchmark data](reproducibility/bench.json) · [Measurement environment](reproducibility/environment.json) · [SHA-256 manifest](reproducibility/manifest.json) · [Timing definitions](examples/flight_mas/README.md#checkpoint-policy-benchmark)

### Cloud and Firecrawl results

The cloud runs used the local catalog on the Mac. On the 5090, Firecrawl read Google Flights and Qwen3.5-9B selected a fare from the extracted candidates. All three executions used six TCP actors, Anvil, the `transition` policy and OpenTelemetry export. The testbed's mock seller issued the tickets.

| Service and input | Observed result | Offline evidence |
| --- | --- | --- |
| Gemini OpenAI-compatible API, `gemini-3.1-flash-lite-preview`, local catalog | Normal booking verified on all three axes (CLI exit 0). Ticket substitution preserved history and response binding and falsified the claim (exit 2). Each execution registered 53 checkpoints. | [Normal](reproducibility/cloud-llm/normal/) · [Ticket substitution](reproducibility/cloud-llm/ticket-substitution/) · [Model and execution IDs](reproducibility/cloud-llm/summary.json) |
| Firecrawl, ICN–TAK round trip, 19–23 February 2027 | The page displayed 10 fare labels for 5 distinct candidates. Qwen selected a KRW 393,600 round trip with a nonstop Air Seoul outbound leg. All three axes verified with 53 checkpoints (CLI exit 0). | [Evidence pair](reproducibility/firecrawl-5090/) · [Listing URL, selected label and collection attempts](reproducibility/firecrawl-5090/summary.json) |

To repeat the two cloud cases, export the endpoint and credential in the calling shell. The command defaults to the archived model ID and passes the **name** of the credential variable to the runner.

```sh
for scenario in normal ticket-substitution; do
  uv run --locked python -m examples.flight_mas.runner \
    --llm-provider openai-compat --llm-base-url "$VMAS_CLOUD_BASE_URL" \
    --llm-model "${VMAS_CLOUD_MODEL:-gemini-3.1-flash-lite-preview}" --llm-api-key-env VMAS_CLOUD_API_KEY \
    --search-source catalog --transport tcp --backend anvil --policy transition \
    --scenario "$scenario" --otel-export --export-dir "$WORK/cloud/$scenario" \
    --out "$WORK/cloud/$scenario/runner.json"
done
```

## Standards scope and residual trust

Canonical JSON uses a strict, integer-only numeric profile, UTF-8 encoding, and sorted object keys. The encoder rejects duplicate keys and floating-point numbers. The SDK does **not** claim RFC 8785 JCS conformance. [Encoder](src/verifiable_mas/core/canonical.py) · [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html)

The Merkle tree, inclusion proof, and consistency proof primitives implement RFC 9162 §2.1 rules. The SDK does **not** claim full Certificate Transparency log-server protocol conformance. [Merkle implementation](src/verifiable_mas/core/merkle.py) · [RFC 9162 §2.1](https://www.rfc-editor.org/rfc/rfc9162.html#section-2.1)

Cryptographic verification establishes post-registration integrity, completeness within declared scopes, and consistency with counterpart observations under A1–A4. Capture-time oracle truth remains an assumption. For example, if a seller signs a stale ticket record, its signature can verify even though its original observation was wrong.

| Assumption | What the verifier relies on |
| --- | --- |
| A1 · Accurate first observation | Each counterparty correctly observes the finalized state of the specified request and protects its signing key. Establishing absence requires a matching request and a closed observation boundary. |
| A2 · Faithful user-side capture | The user-side recorder retains reports, counterparty observations, and private openings that reach it without omission or alteration. |
| A3 · Pre-dispute reference | Outside the operator's control, the user-side controller preserves the expected task and request context, trusted public keys, registry domain, and snapshot pin before a dispute. |
| A4 · Verification environment | Hashes and signatures remain secure, the controller obtains authentic ledger results, and the verifier runs in an environment outside the operator's control. |

The testbed launcher provisions all actors and exports both the bundle and `trust.json`. This makes local replay reproducible. An independent verifier needs its own provenance for the trust file and plugin code.

## KICS implementation paper (D track) traceability

Run the commands from the repository root. The rows identify the paper tables and figures by subject.

| Paper table or figure | Source | Reproduction command |
| --- | --- | --- |
| 시스템 환경 표 · GPU host and software | [5090 environment](reproducibility/qwen35-5090/environment.json) | `cat reproducibility/qwen35-5090/environment.json` |
| H/W·S/W 구조도 · Actors, registry and verifier | [Five-layer diagram](#five-layer-architecture) · [TCP runtime](examples/flight_mas/runtime.py) | `uv run --offline --locked pytest -q tests/architecture` checks the package boundaries depicted in the diagram. |
| 동작 절차 및 CLI 결과 그림 · From capture to the three verdicts | [CLI schemas](src/verifiable_mas/cli/schemas.py) · [Example replay](reproducibility/README.md) | `d=reproducibility/qwen35-5090/scenarios/normal; uv run --offline --locked vmas verify --bundle "$d/bundle.json" --trust "$d/trust.json" --plugin examples.flight_mas.plugin:build_plugin --json` |
| 시나리오 검증 결과 표 · Control and six disputes | [Attack matrix](#attack-detection-matrix) · [5090 suite](reproducibility/qwen35-5090/suite.json) | `./scripts/reproduce_paper.sh --offline` prints the three verdicts and exit code for each row. |
| 정책 비용·지연 표 · Registration costs and stage medians | [5090 benchmark](reproducibility/qwen35-5090/bench.json) | `jq '.policies[].summary' reproducibility/qwen35-5090/bench.json` prints medians and ranges. The same file contains all 15 runs. |
| 모델·검색 소스 교차 검증 표 · External services | [Cloud and Firecrawl results](#cloud-and-firecrawl-results) | `cat reproducibility/{cloud-llm,firecrawl-5090}/summary.json` shows collection details. `./scripts/reproduce_paper.sh --offline` replays the three cases. |
| 선행 논문 대비 구현 차별점 · CMC and thesis | The thesis supplies the three-axis method and reference vectors. CMC compares anchoring policies. This implementation checks successive `transition` roots using RFC 9162 consistency proofs and loads a domain plugin for flight claims. [Policy-aware verifier](src/verifiable_mas/verify/history.py) · [Flight plugin](examples/flight_mas/plugin.py) | `uv run --offline --locked pytest -q tests/golden tests/verify` |
