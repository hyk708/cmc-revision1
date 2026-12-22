# Verifiable MAS

Research artifact for *Blockchain-Anchored Hierarchical Execution Evidence for Trust-Minimized Multi-Agent AI Systems*, submitted to *Computers, Materials & Continua* (CMC #98212). A booking agent can return a ticket ID that the seller never issued. This Python SDK lets an auditor check the claim, the execution history, and the response bytes separately, using signed observations and a snapshot of blockchain checkpoints.

| Verdict | Question | Evidence the verifier checks |
| --- | --- | --- |
| `V_claim` | Did the seller issue the reported ticket? | A domain plugin compares the opened booking response with the seller's signed observation for this execution. |
| `V_hist` | Does the submitted history cover the declared scopes and agree with the registry? | Signed events, dependencies, exchanges, scope closures, and the execution seal against the pinned checkpoint policy and snapshot. |
| `V_bind` | Did the user receive the bytes committed in the sealed result? | The private response observation, receipt, and opening, conditional on verified history. |

[**For Humans**](#for-humans) · [**For Agents**](#for-agents) · [Evidence archive](reproducibility/README.md) · [MIT license](LICENSE)

## For Humans

[Replay the archive](#quickstart-and-one-command-offline-reproduction) · [Trace the paper to the code](#paper-to-artifact-traceability) · [Read the results](#verified-results) · [Add a domain plugin](#extend-the-verifier-to-another-domain)

### Quickstart and one-command offline reproduction

From the repository root, use Python 3.12 or later and uv. Install the locked dependencies once, then replay the archive on a CPU. The replay needs no Foundry, GPU, model service, RPC connection, or credentials.

```sh
uv sync --locked --all-extras
./scripts/reproduce_paper.sh --offline
```

Expect these lines with one result per case between them.

```text
SHA-256 verified for 114 files
Offline verification matched 30/30 evidence pairs
```

The [replay script](scripts/reproduce_paper.sh) screens 114 sanitized files and checks each SHA-256 digest. It compares each bundle's three verdicts and CLI exit code with `expected.json`. **30/30 means every expectation matched**, including disputed cases with exits 2 and 3. Replay uses the archived trust inputs. It neither remeasures latency nor obtains an independent registry view.

For the full implementation check, install Forge and Anvil, make Solidity 0.8.30 available, and use a Git checkout with a local `main` branch and shared history.

```sh
./scripts/verify_gate.sh
```

The [gate](scripts/verify_gate.sh) checks the Stage 0 files, lint, formatting, and types. The release run passed **216 pytest tests and 3 Foundry tests**. The Anvil end-to-end demo checked three scenarios and matched the snapshot pin across 15 registrations. Its echo task has no claim evaluator, so the normal demo reports `INSUFFICIENT` for the claim.

To collect fresh mock bookings on local Anvil, run `./scripts/reproduce_paper.sh --local`. Add a new output directory after `--local` to keep the results. Keys, transaction hashes, and timings vary.

### Architecture overview

```mermaid
flowchart TB
    A["Application actors · both sides of an HTTP call"]
    O["2 · observe<br/>HTTP client, ASGI middleware, scope recorder"]
    C["1 · core<br/>salted commitments, Ed25519 receipts, DAG and prefix trees"]
    W["Private witness store per actor<br/>raw bytes and openings"]
    P["Off-chain execution package<br/>scope proofs and signed events"]
    H["3 · anchor<br/>publish signed checkpoints and read snapshots"]
    R["EVM · IntegrityRegistry.publishPackage"]
    T["Verifier-controlled trust inputs<br/>task, keys, policy, registry domain and snapshot pin"]
    V["4 · verify<br/>history, response binding and claim checks"]
    F["Domain plugin and counterparty observations"]
    U["5 · cli<br/>demo, inspect, anchor deploy, anchor snapshot, verify"]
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

Each observer signs event receipts with Ed25519. The [canonical JSON profile](src/verifiable_mas/core/canonical.py) uses compact UTF-8, sorted keys and bounded integers. It rejects duplicate keys and non-integer numbers. [Salted commitments](src/verifiable_mas/core/commitment.py) bind the exact payload bytes and length to a 32-byte opening. Each actor keeps the bytes and opening in its witness store until disclosure.

The [Merkle-DAG](src/verifiable_mas/core/dag.py) records declared dependencies. A separate [Merkle tree](src/verifiable_mas/core/merkle.py) commits to each ordered prefix of event and receipt pairs. The verifier reconstructs the roots. Under `transition` it also checks RFC 9162 §2.1 consistency proofs between successive registered prefixes.

[IntegrityRegistry.sol](contracts/src/IntegrityRegistry.sol) stores a digest and emits the signed checkpoint bytes through `publishPackage`. The verifier checks signatures and the boundaries required by `VerifierTrust.checkpoint_policy` off-chain. The [trust_pin module](src/verifiable_mas/verify/trust_pin.py) binds the expected task, context, execution, root, keys, registry domain, policy, and snapshot pin. A controller can retain `compute_trust_pin(trust)` before a dispute and call `verify_trust_pin` before admitting supplied inputs. Authenticate plugin `claim_context` separately. The CLI accepts the supplied `--trust` file directly.

### Paper-to-artifact traceability

Run commands from the repository root. For the optional `jq` queries, first set `M=reproducibility/cmc_metrics_frozen.json` in the same shell. The [frozen results](reproducibility/cmc_metrics_frozen.json) supply the values below. For conceptual figures and the literature comparison, the table points to related code. The [figure commands](#single-source-of-truth-for-cmc-metrics) regenerate the cost and latency plots.

| CMC submission | Artifact | Command or query |
| --- | --- | --- |
| §§1–2, Table 1. Audit questions and comparison scope | [Baseline checks](examples/flight_mas/baselines.py) and [design decisions](docs/decisions.md) | `cat docs/decisions.md` |
| §3.1, Tables 2–4. Notation, evidence, and threats | [Wire types](src/verifiable_mas/core/models.py), [trust inputs](src/verifiable_mas/verify/models.py), [trust pin](src/verifiable_mas/verify/trust_pin.py) | `uv run --locked pytest -q tests/verify/test_security_properties.py` |
| §3.2, Fig. 1. System overview | [Recorder](src/verifiable_mas/observe/recorder.py) and [registry](contracts/src/IntegrityRegistry.sol) | `./scripts/verify_gate.sh` |
| §3.3, Fig. 2 and Table 5. Scope hierarchy | [DAG and checkpoint tests](tests/core/test_dag_and_checkpoint.py) | `uv run --locked pytest -q tests/core/test_dag_and_checkpoint.py` |
| §3.4, Fig. 3 and Table 6. Domains, roots, and checkpoints | [Checkpoint format](src/verifiable_mas/core/checkpoint.py), [Merkle tree](src/verifiable_mas/core/merkle.py), [golden vectors](tests/golden/thesis_v2_vectors.json) | `./scripts/verify_gate.sh --stage 0` |
| §3.5, Algorithm 1. Offline audit | [Verifier](src/verifiable_mas/verify/engine.py) and [flight plugin](examples/flight_mas/plugin.py) | `uv run --locked pytest -q tests/verify/test_tri_axis_matrix.py` |
| §3.6, Table 7. Security cases | [Property tests](tests/verify/test_security_properties.py) and [13 recorded outcomes](reproducibility/reports/security_properties_unit_tests.json) | `uv run --locked pytest tests/verify/test_security_properties.py -v` |
| §4.1, Table 8. Setup and scenarios | [Mac environment](reproducibility/environment.json), [mock suite](reproducibility/suite.json), [RTX 5090 runs](reproducibility/qwen35-5090/) | `jq '.metadata' "$M"` |
| §4.2, Table 9. Seven scenarios | [Qwen suite](reproducibility/qwen35-5090/suite.json) and [Mac suite](reproducibility/suite.json) | `jq '.modern_suite_qwen5090.scenarios, .modern_suite_mac_mock.scenarios' "$M"` |
| §4.2, Table 10. Delivery and inbox evidence | [Inbox evaluator](examples/flight_mas/plugin.py) and [scenario tests](examples/flight_mas/tests/test_attack_matrix.py) | [Run all 20 cells in memory](reproducibility/README.md#recompute-the-inbox-matrix) or run the related tests with `uv run --locked pytest -q examples/flight_mas/tests/test_attack_matrix.py` |
| §4.2. Model and source checks | [Cloud Gemini](reproducibility/cloud-llm/) and [Firecrawl](reproducibility/firecrawl-5090/) | `jq '.cloud_and_firecrawl_cross_validation' "$M"` |
| §4.3, Table 11. Same-key edits and omission | [Local comparison](reproducibility/reports/same_key_comparison_local.json) and [Sepolia comparison](reproducibility/sepolia-11155111/same_key_rewrite/comparison.json) | `jq '.same_key_comparison' "$M"` |
| §4.4. Selective disclosure | [Disclosure audit](reproducibility/reports/disclosure_audit.json) | `jq '.selective_disclosure' "$M"` |
| §4.5, Table 12 and Fig. 4. Policy compatibility and cost | [Legacy report](reproducibility/reports/legacy_8bundles_report.json), [Anvil reference](reproducibility/reports/bench_mock_n10.json), [Sepolia receipts](reproducibility/sepolia-11155111/) | `jq '.legacy_8bundles, .sepolia_11155111' "$M"` |
| §4.6, Table 13 and Fig. 5. Latency breakdown | [Mac](reproducibility/bench.json), [Qwen](reproducibility/qwen35-5090/bench.json), [Gemini](reproducibility/cloud-llm/bench.json), [Sepolia](reproducibility/sepolia-11155111/summary.json), [figure generator](scripts/generate_cmc_figures.py) | `jq '.modern_policy_benchmarks, .legacy_replay_latency' "$M"` |
| §§5–6. Scope and conclusions | [Evidence guide](reproducibility/README.md) and [file manifest](reproducibility/manifest.json) | `./scripts/reproduce_paper.sh --offline` |

### Verified results

#### Attack detection across seven scenarios

Both the Mac mock and RTX 5090 Qwen suites used `per_event`. The six actors are the orchestrator, search agent, source, booking agent, seller, and inbox. The seller and inbox are simulated throughout. Each row lists **claim / history / response binding** in that order. V means `VERIFIED`, F means `FALSIFIED`, and I means `INSUFFICIENT`.

| Scenario | Registrations | Verdicts | Decisive reason | CLI exit |
| --- | ---: | --- | --- | ---: |
| `normal` | 79 | V/V/V | `ticket_match` | 0 |
| `ticket-substitution` | 79 | F/V/V | `ticket_mismatch` | 2 |
| `false-completion` | 67 | F/V/V | `delivery_mismatch` | 2 |
| `concealment` | 79 | F/V/V | `delivery_mismatch` | 2 |
| `candidate-injection` | 79 | F/V/V | `candidate_set_difference` | 2 |
| `history-tamper` | 79 | V/F/I | `dag_mismatch` | 2 |
| `scope-omission` | 79 | V/I/I | `missing_declared_scope` | 3 |

For candidate injection, the source signed two candidate IDs and the receiver signed three. The submitted history faithfully records the discrepancy. The [disclosure audit](reproducibility/reports/disclosure_audit.json) counts one opened booking event out of 79, or 138 bytes, and zero opened raw search bytes. The two public candidate statements still expose pseudonymous sets. The archive lacks unopened payload lengths, so the private byte fraction is unknown.

#### Same-key full-history rewrite and single edit

The operator kept the signing keys and either rewrote the booking history or changed one fare decision and re-signed the affected records. Only the original execution published checkpoints. The [OpenTelemetry (OTel) baseline](examples/flight_mas/baselines.py) checks actor presence and correlation of unsigned records. Signed Log checks pinned keys, signatures, DAG closure, openings, scopes, and the seal. Proposed checks `V_hist` against the retained registry reference. V means that the submission passed the respective check. Neither baseline had an independently retained copy of the original history.

| Submitted evidence | OTel | Signed Log | Proposed | Proposed reason |
| --- | --- | --- | --- | --- |
| Original | V | V | V | `public_execution_integrity_verified` |
| Full rewrite | V | V | F | `checkpoint_equivocation` |
| Single edit | V | V | F | `checkpoint_equivocation` |
| Declared scope withheld, telemetry retained | V | I | I | `missing_declared_scope` |

These results held on **Anvil under all three policies** and **Ethereum Sepolia under `scope_close`**. The Sepolia comparison used the original live registrations for both edits. The full rewrite returned F/F/I in manuscript order (claim, history, binding). The replay script prints F/I/F in its display order (history, binding, claim), with exit 2. Substituting the original checkpoints into either edited history produced `prefix_root_mismatch`. The ticket claim failed only in the full rewrite. Binding remained unresolved in both edits.

#### Checkpoint policy cost and live Ethereum Sepolia

The [deployment record](reproducibility/sepolia-11155111/deployment.json) identifies `chain_id=11155111`, registry `0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92`, and deployment transaction `0x1ca325ffea73def4f80a21855bf70472fe4dd9a5091a69129ef42e9d834190a3`. Transactions span blocks `12390415`–`12390732`. Reconciliation used block `12390733`.

The `per_event` policy registers every event prefix. The `transition` policy covers opening, lifecycle and domain statements, exchanges, and closure. The `scope_close` policy registers one terminal prefix per scope.

| Policy or case | Tx | Anvil median gas (n = 10) | Sepolia gas | Sepolia input (B) | Confirmation (s) | Wall (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `per_event` | 79 | 13,938,193 | 48,757,551 | 120,156 | 2,066.607 | 2,101.997 |
| `transition` | 53 | 9,411,900 | 32,763,700 | 82,772 | 1,400.402 | 1,427.303 |
| `scope_close` | 7 | 1,236,983 | 4,306,411 | 10,076 | 158.484 | 163.522 |
| Separate rewrite control | 7 | n/a | 4,306,435 | 10,076 | 172.659 | 177.049 |

The last four columns report Sepolia measurements. Confirmation sums the waits for two confirmations per transaction. The Sepolia runs used a mock selector and catalog. Each normal policy ran once and verified on all three axes. The rewrite control used a separate set of seven `scope_close` registrations.

The [completed evaluation](reproducibility/sepolia-11155111/summary.json) used 146 transactions, 223,080 B of input and 90,134,097 gas. Confirmation waits totaled 3,798.152 s across 3,870.965 s of wall time. The runs cost 0.00005274 testnet ETH. Deployment (2,243,020 gas, 1,344 B) and three interrupted writes bring the reconciled count to 150 transactions and the total spend to 0.00005981 ETH, leaving 0.04994019 ETH.

The [ten-run Anvil benchmark](reproducibility/reports/bench_mock_n10.json) used 119,964, 82,772 and 10,076 B of input for `per_event`, `transition` and `scope_close`, respectively. Relative to per-event publication, transition and scope closure reduced gas by 32.5% and 91.1% on Anvil and by 32.8% and 91.2% on Sepolia. Observed Sepolia gas was 3.48–3.50 times the corresponding Anvil median. The deployments and per-event calldata differ, so these ratios cannot isolate a network upgrade effect. Terminal anchoring leaves intermediate ordering to the off-chain evidence.

#### Latency boundaries

The TCP benchmarks paired local Anvil with `Qwen/Qwen3.5-9B` on an RTX 5090 or cloud `gemini-3.1-flash-lite-preview`. Each model completed five bookings per policy (n = 5). Each cell is a median in milliseconds. Recording plus verification took **about 51–80 ms**, calculated by adding both durations within each run before taking the median.

| Model | Policy | Record + verify | Model call | Anvil anchoring | Total workflow |
| --- | --- | ---: | ---: | ---: | ---: |
| Local Qwen | `per_event` | 80.0 | 2,503.8 | 6,045.1 | 9,633.0 |
| Local Qwen | `transition` | 72.5 | 2,541.7 | 2,997.2 | 6,880.5 |
| Local Qwen | `scope_close` | 51.1 | 2,519.9 | 549.9 | 4,298.3 |
| Cloud Gemini | `per_event` | 79.1 | 949.2 | 5,781.8 | 7,994.7 |
| Cloud Gemini | `transition` | 69.8 | 1,273.5 | 3,067.2 | 5,481.4 |
| Cloud Gemini | `scope_close` | 51.1 | 2,806.0 | 540.9 | 4,633.0 |

[Workflow time](examples/flight_mas/README.md#checkpoint-policy-benchmark) includes setup, transport, shutdown, and snapshot confirmation. It excludes registry deployment and post-run receipt queries. Two successful cloud calls under `scope_close` took 23.10 and 27.75 s. Measurements omit failed attempts during three reported retries. Sepolia waits are separate public-chain measurements in seconds.

#### Legacy eight-bundle reconciliation

For `N-01` through `N-04` and `F_A-01` through `F_A-04`, history was `VERIFIED` in **8/8** cases under each matching policy (`per_event` or `scope_close`). Requiring `per_event` from a terminal-only snapshot produced **8/8 `INSUFFICIENT`** with `missing_checkpoint`. The terminal root agrees, but the required intermediate registrations are missing. The [legacy report](reproducibility/reports/legacy_8bundles_report.json) covers history only. Its eight trials are separate from the 30 replay pairs.

### Extend the verifier to another domain

Keep `core`, `observe`, `anchor`, `verify.history`, and `verify.binding` unchanged. To adapt `V_claim` for procurement, follow the [flight plugin](examples/flight_mas/plugin.py). In this example, `ClaimPlugin` is your class implementing the SDK's [ClaimEvaluator protocol](src/verifiable_mas/verify/models.py).

1. Define a precise claim, such as "the supplier accepted this purchase order." Identify an independently signed supplier record for the same request. Finance, healthcare, and DevOps workflows can use settlement, lab, or deployment receipts.
2. Give the evaluator a `name` and implement `evaluate(bundle, trust, openings)`. Authenticate the counterpart, task, and execution. Compare its value with a verified opening. Return an `AxisVerdict` with a reason. For conclusive results, [the claim checks](src/verifiable_mas/verify/claims.py) require `details={"applicable": True, "evidence_status": "valid"}`.
3. Return `VerifierPlugin(claim_evaluators=(ClaimPlugin(),))` from a zero-argument factory. Register a statement validator if your domain adds a statement kind. Load the factory with `--plugin my_domain.plugin:build_plugin`.
4. Test agreement, contradiction, missing observations, and rejected evidence. Expect `VERIFIED`, `FALSIFIED`, `INSUFFICIENT`, and `ERROR`, respectively.

### Standards scope and residual trust assumptions

The SDK uses its own integer JSON profile and makes no full RFC 8785 JCS claim. RFC 9162 §2.1 coverage is limited to Merkle tree, inclusion, and consistency operations. The SDK does not implement a Certificate Transparency service.

| Assumption | What must hold |
| --- | --- |
| A1. Counterpart observation | An independent counterpart accurately observes the outcome or source set for the request and protects its signing key. |
| A2. User-side capture | The user recorder faithfully retains the disputed report, received bytes, observations, and required openings. |
| A3. Prior reference | The controller independently authenticates the context, keys, registry domain, and policy, then pins the relevant snapshot before a dispute. |
| A4. Verification environment | The readback is authentic and complete through the confirmed block. The verifier runs outside operator control and relies on collision resistance and signature security. |

A signature authenticates a recorded statement. A dishonest capture source can still sign a false observation, and an unobserved action can leave no evidence. The archive alone cannot establish independent custody of the supplied trust files.

## For Agents

Start automated evaluation, review, or coding in the repository root. Treat the [Stage 0 rules](AGENTS.md) and [import boundaries](tests/architecture/test_boundaries.py) as constraints on changes.

### Machine-readable repository map

Paths are repository-relative. `stage_0_locked` lists every path the integrated gate checks against `main...HEAD` and the working tree. Extend the SDK outside those paths. Keep framework adapters out of `core`, network access out of `verify`, and domain code in applications.

```json
{
  "stage_0_locked": [
    "src/verifiable_mas/core/",
    "src/verifiable_mas/anchor/protocol.py",
    "src/verifiable_mas/anchor/snapshot.py",
    "src/verifiable_mas/verify/models.py",
    "tests/golden/",
    "tests/architecture/"
  ],
  "layers": {
    "core": "src/verifiable_mas/core/",
    "observe": "src/verifiable_mas/observe/",
    "anchor": "src/verifiable_mas/anchor/",
    "verify": "src/verifiable_mas/verify/",
    "cli": "src/verifiable_mas/cli/"
  },
  "extension_points": {
    "http": "src/verifiable_mas/observe/http_middleware.py",
    "telemetry": "src/verifiable_mas/observe/otel.py",
    "backends": ["src/verifiable_mas/anchor/memory.py", "src/verifiable_mas/anchor/evm.py"],
    "domain": "examples/flight_mas/plugin.py"
  },
  "contracts": ["contracts/src/IntegrityRegistry.sol", "contracts/test/IntegrityRegistry.t.sol"],
  "tests": ["tests/core/", "tests/observe/", "tests/anchor/", "tests/verify/", "tests/cli/", "examples/flight_mas/tests/"],
  "project": ["pyproject.toml", "uv.lock", "AGENTS.md", "briefs/", "docs/"],
  "automation": ["scripts/", ".github/workflows/ci.yml"],
  "evidence": "reproducibility/",
  "metrics": "reproducibility/cmc_metrics_frozen.json",
  "manifest": "reproducibility/manifest.json"
}
```

### Deterministic non-interactive verification

Use Bash with the full gate prerequisites above. The [CI workflow](.github/workflows/ci.yml) uses Python 3.12 and Foundry 1.7.1. Run the sequence in a subshell to stop at the first failed check. A full pass exits 0.

```bash
(
  set -euo pipefail
  unset VMAS_ANVIL_URL VMAS_ANVIL_PRIVATE_KEY
  uv sync --locked --all-extras
  ./scripts/reproduce_paper.sh --offline
  uv run --locked python scripts/sanitize_repro.py --check reproducibility
  uv run --locked pytest tests/verify/test_security_properties.py -v
  ./scripts/verify_gate.sh
)
```

Assert 114 indexed files, 30 matching pairs, and 13 security tests. The gate includes those 13 in its 216 Python tests. Compare verdicts, counts, and the snapshot pin match. Fresh Anvil keys, hashes, gas, and runtimes can differ. For an offline-only job, provision the dependencies first and run the replay and manifest check without the gate.

### CLI contracts and exit codes

Run `uv run --locked vmas` followed by a subcommand. See the [command definitions](src/verifiable_mas/cli/main.py) and [output schemas](src/verifiable_mas/cli/schemas.py). Each successful invocation writes JSON to stdout. Only `verify` accepts `--json`, which is already the default.

| Subcommand | Arguments | Output and side effects |
| --- | --- | --- |
| `demo` | Optional `--policy`, `--export-dir`. EVM mode requires `--rpc-url`, `--registry`, `--chain-id`, `--code-hash`, and `--private-key-env` together. | In-memory by default. Reports `backend`, `policy`, `scenarios`, `all_passed`. Exports the normal case if requested. |
| `inspect` | `--package FILE` and optional `--openings FILE` | Scope, event, checkpoint, and disclosure counts for a package. |
| `anchor deploy` | `--rpc-url URL --private-key-env NAME` and optional `--artifact FILE` | Broadcasts a deployment and returns `address`, `runtime_code_sha256`, `chain_id`, `block_number`, `tx_hash`, and `gas_used`. Build the default artifact with `forge build --root contracts`. |
| `anchor snapshot` | `--rpc-url URL --registry ADDRESS --chain-id ID --code-hash SHA256 --task-id ID --out FILE` | Reads registrations, writes a normalized snapshot, and prints block identity, counts, and `snapshot_pin`. |
| `verify` | `--bundle FILE --trust FILE`, repeatable `--plugin module.path:factory`, optional `--json` | Verifies offline. A completed evaluation emits a report even when the verdict requires a nonzero exit. |

For `verify`, read `schema_version` (1) and these exact JSON paths. Each verdict contains `status`, `reason`, `checks`, and `details`.

| Meaning | JSON path |
| --- | --- |
| `claim` | `report.v_claim` |
| `history` | `report.v_hist` |
| `response_binding` | `report.v_bind` |
| `disclosure_stats` | `disclosure_stats` with `total_events`, `total_scopes`, `opened_events`, `opened_bytes` |

Invalid arguments, unreadable inputs, and plugin loading failures exit 1 and can leave stdout empty. For a completed `verify` report, apply the first matching rule in this order.

| Exit | Condition |
| ---: | --- |
| 2 | Any axis is `FALSIFIED`, even if another axis reports an error. |
| 1 | Any axis is `ERROR`. |
| 3 | History is `INSUFFICIENT`, binding is `INSUFFICIENT` with a response observation, or claim is `INSUFFICIENT` with at least one plugin supplied. |
| 0 | All remaining cases. An absent response observation or an unconfigured claim evaluator can leave an axis unresolved. |

The other subcommands return 0 on success and 1 on handled errors. `demo` also exits 1 when `all_passed` is false. Read all three statuses before asserting a fully verified execution.

### Single source of truth for CMC metrics

Use [cmc_metrics_frozen.json](reproducibility/cmc_metrics_frozen.json) for paper values. The [generator](scripts/freeze_cmc_metrics.py) recomputes the summary from archived evidence without rerunning the experiments.

| Top-level keys | Contents |
| --- | --- |
| `metadata` | Schema version, capture revision, hosts, axis order, replay count, and timing definitions |
| `modern_suite_mac_mock`, `modern_suite_qwen5090` | `scenarios` keyed by name, with checkpoint counts, three verdicts and reasons, and expected exit |
| `modern_policy_benchmarks` | Dataset, then `policies.<policy>.<metric>` with `n`, `mean`, sample `std`, `median`, inclusive `iqr`, `min`, and `max` |
| `cloud_and_firecrawl_cross_validation`, `same_key_comparison` | Collection attempts, local policy cases, and the Sepolia comparison |
| `sepolia_11155111` | Deployment, per-policy transactions and timing totals, fees, reconciliation, and gas comparisons |
| `legacy_8bundles`, `legacy_replay_latency` | Policy matrix, costs, and availability of original timing logs |
| `selective_disclosure`, `security_properties_unit_tests` | Opened bytes, public projections, and recorded test outcomes |

For an intentional rebuild in a clean checkout, run the commands below. The first command rewrites the frozen JSON. If the manifest check fails, stop and investigate the change. The last command puts both PDFs in `build/figures`. Omitting `--output-dir` targets the sibling manuscript directory.

```sh
uv run --locked python scripts/freeze_cmc_metrics.py
uv run --locked python scripts/sanitize_repro.py --check reproducibility
uv run --with matplotlib --no-project python scripts/generate_cmc_figures.py --output-dir build/figures
```

The [figure generator](scripts/generate_cmc_figures.py) reads only the frozen JSON. It writes `october-booking-cost.pdf` and `latency-boundary-breakdown.pdf`.

### Safety and credentials

- Never contact an external RPC, model API, or scraping service without explicit authorization. The replay uses local files. The gate provisions a loopback Anvil node.
- Pass credential **environment variable names** such as `--llm-api-key-env VMAS_CLOUD_API_KEY` or `--private-key-env VMAS_SIGNING_KEY`. Keep values and credential-bearing URLs out of commands, logs, and bundles.
- Load only trusted plugin factories. They execute Python code. Authenticate the trust inputs independently for a real dispute.
- Keep new bundles outside the published archive. Screen a new directory with `uv run --locked python scripts/sanitize_repro.py "$OUT"` to create its manifest. Always run `uv run --locked python scripts/sanitize_repro.py --check "$OUT"` before publishing. Review disclosed data manually as well. Never overwrite a published manifest to silence a failed check.
