# Flight MAS evidence archive

Run these commands from the repository root. Install the locked dependencies once with `uv sync --locked --all-extras`. With that environment installed, replay needs only the checkout, Python and uv.

```sh
./scripts/reproduce_paper.sh --offline
```

The script checks the SHA-256 digest of every listed file, then invokes `vmas verify` with the flight plugin for all 23 evidence pairs. It compares the three verdicts and the process exit code to the adjacent `expected.json`. Exit 2 identifies a falsified proposition and exit 3 an unresolved proposition in these cases. A matching negative case counts as a successful replay.

To inspect the evidence behind one row, set `case_dir` to its directory and run the same verifier directly.

```sh
case_dir=reproducibility/scenarios/normal
uv run --offline --locked vmas verify \
  --bundle "$case_dir/bundle.json" --trust "$case_dir/trust.json" \
  --plugin examples.flight_mas.plugin:build_plugin --json
```

## Reading the files

| File | Contents |
| --- | --- |
| `bundle.json` | Execution package, registry snapshot, disclosed openings and counterparty observations. |
| `trust.json` | Task, actor public keys, policy, registry domain and expected snapshot pin used by the launcher. In an independent deployment the verifier obtains these through its own trusted channel. |
| `expected.json` | Expected `v_hist`, `v_bind`, `v_claim` and CLI `exit_code` for this scenario. |
| `suite.json` / `runner.json` | Reports from the original suite or individual run. Runs with OpenTelemetry enabled also retain per-actor event attributes. |
| `bench.json` | Five normal executions per policy. Each execution includes its ID, report, receipt gas, calldata byte count for each registration, and timings. Each policy exports its first execution's bundle and trust inputs. |
| `manifest.json` | SHA-256 digests keyed by archive-relative filename, excluding the manifest itself. |

## Mac mock baseline

The top-level [suite](suite.json) contains one normal booking and six disputed cases. [Policy runs](bench.json) use a deterministic mock selector, catalog fares, ASGI transport and Anvil. The seven [scenario pairs](scenarios/) and three [policy pairs](policies/) can all be replayed offline. The [environment record](environment.json) identifies the measurement host. To generate fresh mock measurements with Foundry installed, use `./scripts/reproduce_paper.sh --local`.

## RTX 5090 catalog runs

The [suite](qwen35-5090/suite.json) and [policy benchmark](qwen35-5090/bench.json) use the model gateway, six TCP actors and Anvil on one host. The [environment record](qwen35-5090/environment.json) identifies the hardware and software. Source commit `034cf50c23e0e1dd3d9cfbf083c03d2017f585c0` defines the runner, timing boundaries and verifier for these measurements.

To repeat collection on that host, run the commands below in Bash with the existing SGLang service running. Set `VMAS_PROVIDER_REGISTRATION` to the external JSON file for a registered gateway context and logical request ID. The commands create fresh evidence outside this archive.

```bash
out=$(mktemp -d)
model=(--llm-provider openai-compat --llm-base-url http://127.0.0.1:30000/v1
       --llm-model Qwen/Qwen3.5-9B --llm-provider-registration "${VMAS_PROVIDER_REGISTRATION:?}"
       --transport tcp --backend anvil)
uv run --locked python -m examples.flight_mas.runner "${model[@]}" \
  --search-source catalog --policy per_event --scenario suite --otel-export \
  --export-dir "$out/scenarios" --out "$out/suite.json"
uv run --locked python -m examples.flight_mas.bench "${model[@]}" \
  --search-source catalog --policies per_event,transition,scope_close --repetitions 5 \
  --export-dir "$out/policies" --out "$out/bench.json"
```

The benchmark cycles through the three policies five times, creating a fresh registry for every execution. Gas and calldata cover successful registration transactions. Total latency covers actor startup through local verification. Registry deployment and the post-run receipt queries fall outside that timer. The four instrumented stages accumulate exclusive time in selected methods. [Timing boundaries](../examples/flight_mas/README.md#checkpoint-policy-benchmark)

## Cloud model

The Mac runner sent the catalog candidates to Google's OpenAI-compatible endpoint using `gemini-3.1-flash-lite-preview`. Both runs used six TCP actors, Anvil, the `transition` policy and OpenTelemetry export. The collection commit was `2f8838f44fc5086468a2161e4b01cc8a0af29f58`. [Model ID, execution IDs and collection times](cloud-llm/summary.json)

| Evidence | History | Response binding | Claim | Checkpoints | Verifier CLI exit |
| --- | --- | --- | --- | ---: | ---: |
| [Normal booking](cloud-llm/normal/) | VERIFIED | VERIFIED | VERIFIED | 53 | 0 |
| [Ticket substitution](cloud-llm/ticket-substitution/) | VERIFIED | VERIFIED | FALSIFIED | 53 | 2 |

Both collection commands exited 0 and wrote their evidence. During replay, the verifier found that the substituted ticket ID in the booking response disagreed with the seller's signed issuance record. [Collection command](../README.md#cloud-and-firecrawl-results)

## Firecrawl on the 5090

On 10 December 2026, Firecrawl returned the English Google Flights results for one adult in economy, departing ICN on 19 February 2027 and returning from TAK on 23 February. The scrape returned HTTP 200 and reported HTTP 200 for the upstream page. The page displayed ten fare labels. Each of the five distinct labels appeared twice. Qwen selected a KRW 393,600 round trip with a nonstop Air Seoul outbound leg, departing ICN at 08:45 and arriving at TAK at 10:30. These observations describe the page at collection time. [Google Flights query](https://www.google.com/travel/flights?q=Flights+from+ICN+to+TAK+on+2027-02-19+round+trip+returning+2027-02-23+1+adults+economy&hl=en&curr=KRW)

The signed source and receiver observations both contain five candidates. A temporary collection observer read the Firecrawl and model responses for this run. The selected label hashes to the candidate ID. The execution ID and selected flight reproduce the ticket ID in both the mock seller's signed issuance record and the opened booking response. The verifier returned `VERIFIED` on all three axes, with 53 checkpoints and exit 0. The fare describes a listed offer, and the source marks upstream inventory completeness as unknown. [Run summary, fare label and three earlier failures](firecrawl-5090/summary.json) · [Offline evidence](firecrawl-5090/)

To repeat the successful run at commit `0b0a807526f455171da75ff215785737ecd0cee4`, use the Bash `model` and `out` variables from the 5090 catalog commands above. The scraper and the model client share the gateway registration and generate a fresh call header for each request.

```bash
export VMAS_FIRECRAWL_URL=http://127.0.0.1:3002
export VMAS_FLIGHT_LISTING_URL='https://www.google.com/travel/flights?q=Flights+from+ICN+to+TAK+on+2027-02-19+round+trip+returning+2027-02-23+1+adults+economy&hl=en&curr=KRW'
uv run --locked python -m examples.flight_mas.runner "${model[@]}" \
  --search-source firecrawl --policy transition --scenario normal --otel-export \
  --export-dir "$out/firecrawl" --out "$out/firecrawl/runner.json"
```
