# CMC #98212 evidence archive

This archive contains **30 offline evidence pairs** and **114 SHA-256-indexed files** for the [Verifiable MAS paper artifact](../README.md). The [manifest](manifest.json) includes this guide and the [frozen CMC results](cmc_metrics_frozen.json). It excludes itself.

## Replay the archive

From the repository root, install the locked environment once with Python 3.12 or later and uv. The second command runs offline on a CPU without Foundry, credentials, or model access.

```sh
uv sync --locked --all-extras
./scripts/reproduce_paper.sh --offline
```

The [script](../scripts/reproduce_paper.sh) checks the file inventory, screens the contents, and compares all SHA-256 digests. It then launches the flight verifier once per pair. Expect `SHA-256 verified for 114 files` and `Offline verification matched 30/30 evidence pairs`. Exits 2 and 3 count as matches only when the recorded verdicts and expected exit also agree.

A matching replay establishes that the archived inputs reproduce the expected outcomes. The operator could supply both the package and the trust file. For an independent audit, obtain and retain the [trust inputs](../README.md#standards-scope-and-residual-trust-assumptions) outside operator control. Replay uses saved snapshots and measurements. It does not repeat live inference, scraping, or transaction submission.

### Inspect a single dispute

This example replays candidate injection and checks the expected nonzero exit. Replace the directory and expected exit together to examine another case.

```sh
case_dir=reproducibility/qwen35-5090/scenarios/candidate-injection
cat "$case_dir/expected.json"
verify_exit=0
uv run --offline --locked vmas verify \
  --bundle "$case_dir/bundle.json" --trust "$case_dir/trust.json" \
  --plugin examples.flight_mas.plugin:build_plugin --json || verify_exit=$?
test "$verify_exit" -eq 2
```

Look for `candidate_set_difference` in `report.v_claim.reason`. History and response binding both verify. See the [CLI contract](../README.md#cli-contracts-and-exit-codes) for the complete exit rules.

| File in a case directory | Role |
| --- | --- |
| `bundle.json` | Execution package, snapshot, response observation, selected openings, and counterparty evidence |
| `trust.json` | Task, context, actor public keys, registry domain, policy, expected snapshot pin, and domain-specific claim context |
| `expected.json` | Expected `v_claim`, `v_hist`, `v_bind`, and `exit_code` for the flight plugin |

The bundle and trust file form one pair. Each pair has one expectation file. Together these account for 90 of the 114 indexed files.

### Recompute the inbox matrix

Table 10 varies which inbox observations the verifier receives. The [flight plugin](../examples/flight_mas/plugin.py) accepts a positive receipt or a snapshot containing the document. Only a closed snapshot establishes absence. This command creates fresh in-memory mock cases using the [flight runner](../examples/flight_mas/runner.py). These cases are separate from the 30 archived pairs.

```sh
uv run --offline --locked python - <<'PY'
import asyncio
from examples.flight_mas.attacks import Scenario
from examples.flight_mas.plugin import build_plugin
from examples.flight_mas.runner import run_case
from verifiable_mas.verify import verify_all

print("case | full | closed only | receipt only | open only | report only")
for case, scenario, absent in [
    ("honest delivery", Scenario.NORMAL, False),
    ("honest non-delivery", Scenario.NORMAL, True),
    ("false completion", Scenario.FALSE_COMPLETION, False),
    ("concealment", Scenario.CONCEALMENT, False),
]:
    closed = asyncio.run(run_case(scenario, honest_non_delivery=absent))
    opened = asyncio.run(run_case(scenario, close_inbox=False, honest_non_delivery=absent))
    results = []
    for run, keep in [
        (closed, "both"), (closed, "inbox_snapshot"), (closed, "inbox_receipt"),
        (opened, "inbox_snapshot"), (closed, "none"),
    ]:
        observations = tuple(o for o in run.bundle.external_observations
                             if o.observer_id != "inbox" or keep in ("both", o.kind))
        bundle = run.bundle.model_copy(update={"external_observations": observations})
        report = verify_all(bundle, run.trust, plugins=(build_plugin(),))
        results.append(report.v_claim.status.value)
    print(case, *results, sep=" | ")
PY
```

## Directory index

| Collection | Scenario or comparison pairs | Normal policy pairs | Total |
| --- | ---: | ---: | ---: |
| [Mac mock](scenarios/) | 7 | 3 | 10 |
| [RTX 5090 Qwen](qwen35-5090/) | 7 | 3 | 10 |
| [Cloud Gemini](cloud-llm/) | 2 | 3 | 5 |
| [Live Firecrawl](firecrawl-5090/) | 1 | 0 | 1 |
| [Ethereum Sepolia](sepolia-11155111/) | 1 | 3 | 4 |
| **Total** | **18** | **12** | **30** |

Each `policies/` directory contains `per_event/`, `transition/`, and `scope_close/`. Each Anvil `bench.json` includes all repetitions, per-run transaction costs, and stage timings. The Anvil policy pairs retain the first repetition per policy. The [timing definitions](../examples/flight_mas/README.md#checkpoint-policy-benchmark) describe which operations contribute to each interval.

### Mac mock baseline

[environment.json](environment.json) describes the Apple M4 Pro host. The [suite](suite.json) uses an ASGI workflow, deterministic mock selector, catalog fares, and local Anvil. The [scenarios](scenarios/) cover `normal`, `ticket-substitution`, `false-completion`, `concealment`, `candidate-injection`, `history-tamper`, and `scope-omission`. The [benchmark](bench.json) has five normal runs per policy and [three exported pairs](policies/).

With Foundry installed, run `./scripts/reproduce_paper.sh --local` for fresh mock data. Supply a new directory after `--local` to retain the output. The separate ten-run series in [reports](reports/) supplies the Anvil reference for the cost figure.

### RTX 5090 catalog runs

The [host record](qwen35-5090/environment.json) identifies the GPU, model revision, and SGLang configuration. Six TCP actors used `Qwen/Qwen3.5-9B` and Anvil on the same host. The [suite](qwen35-5090/suite.json) covers the same [seven scenarios](qwen35-5090/scenarios/) as the Mac. The [benchmark](qwen35-5090/bench.json) records five normal bookings per policy. Its [policy exports](qwen35-5090/policies/) provide three pairs.

### Cloud Gemini

The [collection summary](cloud-llm/summary.json) covers two catalog runs with `gemini-3.1-flash-lite-preview`, TCP, Anvil, and `transition`. Both used 53 registrations. The verifier returned 0 for the [normal booking](cloud-llm/normal/), which verified on all axes. It returned 2 for [ticket substitution](cloud-llm/ticket-substitution/), which falsified the ticket claim. Each directory also contains its original `runner.json`.

The separate [cloud benchmark](cloud-llm/bench.json) records five successful runs per policy (n = 5) and adds [three policy pairs](cloud-llm/policies/). The recorded times exclude failed attempts during three reported retries. The archive contains no retry logs.

### Live Firecrawl on the RTX 5090

[summary.json](firecrawl-5090/summary.json) records three failed attempts and one completed Google Flights collection for ICN–TAK. Ten displayed fare labels yielded five distinct candidates. Qwen selected a KRW 393,600 round trip. The [runner report](firecrawl-5090/runner.json) and [evidence pair](firecrawl-5090/) cover the successful `transition` run with 53 registrations and exit 0. The source attests to the extracted listing. Airline inventory completeness remains unknown, and a mock seller issued the ticket.

### Live Ethereum Sepolia, chain 11155111

| Path | What to inspect |
| --- | --- |
| [deployment.json](sepolia-11155111/deployment.json) | Registry, deployment transaction, three transactions from an interrupted run, and the reconciliation at block 12390733 |
| [summary.json](sepolia-11155111/summary.json) | Completed evaluation of 146 transactions, including hashes, receipt gas, calldata, fees, and confirmation waits |
| [policies/per_event](sepolia-11155111/policies/per_event/), [policies/transition](sepolia-11155111/policies/transition/), [policies/scope_close](sepolia-11155111/policies/scope_close/) | One live normal execution per policy, with 79, 53, and 7 registrations respectively |
| [same_key_rewrite](sepolia-11155111/same_key_rewrite/) | One additional `scope_close` reference with seven registrations. The full rewrite replays as `FALSIFIED` for claim and history, `INSUFFICIENT` for binding, exit 2. |
| [same_key_rewrite/comparison.json](sepolia-11155111/same_key_rewrite/comparison.json) | Original, full rewrite, single edit, and omitted scope checked against the same reference. Only the full rewrite has a separate replay pair. |
| [manifest.json](sepolia-11155111/manifest.json) | Nested SHA-256 inventory for the Sepolia files |

The completed evaluation excludes deployment and the interrupted run. [Checkpoint costs and confirmation times](../README.md#checkpoint-policy-cost-and-live-ethereum-sepolia) use the completed transactions. The deployment record reconciles all 150 transactions.

## Consolidated reports and frozen metrics

[reports/](reports/) holds six summaries or measurement records. They add no offline pairs.

| Report | Scope |
| --- | --- |
| [bench_mock_n10.json](reports/bench_mock_n10.json) | Mock ASGI and Anvil, ten repetitions per policy for the gas comparison |
| [qwen35_5090_dispersion.json](reports/qwen35_5090_dispersion.json) | Dispersion across the five Qwen repetitions per policy |
| [same_key_comparison_local.json](reports/same_key_comparison_local.json) | OTel, Signed Log, and anchored history for all three Anvil policies |
| [legacy_8bundles_report.json](reports/legacy_8bundles_report.json) | Eight historical trials. Each matching policy verified 8/8 histories. Requiring per-event coverage from terminal registrations yielded `INSUFFICIENT` with `missing_checkpoint` in 8/8. |
| [disclosure_audit.json](reports/disclosure_audit.json) | Opened events and payload bytes, public candidate statements, and separate historical witness totals. A null byte fraction means the denominator is unknown. |
| [security_properties_unit_tests.json](reports/security_properties_unit_tests.json) | Recorded assertions for the [13 security tests](../tests/verify/test_security_properties.py) |

The historical report uses archived trust material. The raw historical bundles, private witness archive, and original replay timing logs are outside this release. The [legacy adapter test](../tests/verify/test_legacy_8bundles_adapter.py) uses synthetic inputs.

To check current code against the recorded cases, use the following commands with Foundry available for the same-key tests. The disclosure command recomputes the public portion only.

```sh
uv run --locked pytest tests/verify/test_security_properties.py -v
uv run --locked pytest -q tests/verify/test_legacy_8bundles_adapter.py
uv run --locked pytest -q examples/flight_mas/tests/test_same_key_rewrite.py
uv run --locked python scripts/audit_selective_disclosure.py
```

Use [cmc_metrics_frozen.json](cmc_metrics_frozen.json) as the source for manuscript values. The [schema and regeneration commands](../README.md#single-source-of-truth-for-cmc-metrics) cover the summary and both figures. To check the existing archive without rebuilding anything, run the [sanitizer](../scripts/sanitize_repro.py) in check mode.

```sh
uv run --locked python scripts/sanitize_repro.py --check reproducibility
```
