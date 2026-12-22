# Flight MAS

A LangGraph orchestrator asks a search agent for ICN–TAK round trips. The search agent queries a separate source service. The orchestrator passes the returned fares to the LLM and books its selected candidate through the booking agent. The booking agent requests a ticket from the mock seller and submits the confirmation document to the inbox. The default catalog includes a KRW 236,700 itinerary.

## Mac or CPU-only CI

From the repository root, install the locked extras and run the seven scenarios.

```sh
uv sync --locked --all-extras
uv run --locked python -m examples.flight_mas.runner \
  --llm-provider mock --search-source catalog --backend memory --scenario suite \
  --export-dir /tmp/flight-suite --out /tmp/flight-report.json
```

The default transport runs all six ASGI apps in one process. Each actor owns an Ed25519 key, recorder and witness store. The HTTP client and middleware capture the request and response at each service boundary. Mock decisions, catalog fares and verdicts are deterministic. Execution IDs, keys and salted commitments are fresh on each run.

| Scenario | Claim | History | Response binding |
| --- | --- | --- | --- |
| Normal | VERIFIED | VERIFIED | VERIFIED |
| Ticket substitution | FALSIFIED | VERIFIED | VERIFIED |
| False completion, closed empty inbox | FALSIFIED | VERIFIED | VERIFIED |
| Concealment, document present | FALSIFIED | VERIFIED | VERIFIED |
| Candidate injection | FALSIFIED | VERIFIED | VERIFIED |
| History tamper | Independently evaluated | FALSIFIED | INSUFFICIENT |
| Scope omission | Independently evaluated | INSUFFICIENT | INSUFFICIENT |

The seller signs the issued ticket ID. If the independent seller record is withheld, the ticket comparison returns `INSUFFICIENT`. The inbox signs document digests. A receipt or snapshot containing the expected document proves delivery. Only a closed snapshot can establish absence. An empty open inbox leaves delivery unresolved. The candidate evaluator compares the two signed sets for the same query and projection key. Its `injected_ids` and `removed_ids` are scoped HMAC pseudonyms.

Each stdout row contains the three-axis `report`, the policy and the number of registered checkpoints. A suite writes one evidence pair per scenario directory. A single scenario writes directly to the export directory. To compare policies, repeat the normal run with `--policy per_event`, `--policy transition` and `--policy scope_close`. Add `--otel-export` to include each actor's correlated log attributes in the JSON under `otel_events`.

For the integrated CLI, replay a saved run from the repository root. The verifier uses the saved snapshot and public keys offline.

```sh
uv run --locked vmas verify \
  --bundle /tmp/flight-suite/normal/bundle.json \
  --trust /tmp/flight-suite/normal/trust.json \
  --plugin examples.flight_mas.plugin:build_plugin --json
```

The launcher provisions the actors, pins their public keys and confirms the task snapshot against the backend. The exported trust file represents that launcher's verifier inputs. Independent deployment requires the verifier to obtain the registry and snapshot pin through its own trusted channel. The response opening discloses the booking claim. Model prompts and private search candidates are held in the actors' ephemeral stores.

## Cloud OpenAI-compatible endpoint

Keep API keys outside this checkout, including ignored files. Inject a key through an exported shell variable and pass its *name* to `--llm-api-key-env`. If you already keep exported credentials in a private shell file, source it from outside the workspace before running the example.

```sh
chmod 600 "$HOME/.config/verifiable-mas/cloud.env"
. "$HOME/.config/verifiable-mas/cloud.env"
```

The example below expects that shell to export `OPENAI_API_KEY`. Supply a model that supports chat completions and temperature zero. The example sends the candidate list to the configured provider.

```sh
uv run --locked python -m examples.flight_mas.runner \
  --llm-provider openai-compat --llm-base-url https://api.openai.com/v1 \
  --llm-model "$OPENAI_MODEL" --llm-api-key-env OPENAI_API_KEY \
  --scenario normal
```

The client appends `/chat/completions` to the base URL. For OpenRouter, Gemini's OpenAI-compatible API, vLLM or Ollama, pass that service's compatibility base URL and served model name. The model must return an ID from the search response. An unknown ID stops execution before booking.

For a provider that requires the MAS call-context header, pass
`--llm-provider-registration /path/to/registration.json`. The file has two fields,
`context` (the provider's registered `RunContext` object) and `logical_request_id`
(a request ID allowed for that context). The client generates fresh call and attempt IDs
for each completion. With `--search-source firecrawl`, the scraper uses the same registration
and generates its own unpadded Base64url `x-mas-call-context` header for each request. The API key is sent only
to the model endpoint. The SDK uses the selected checkpoint policy for the flight execution.

## RTX 5090, SGLang and Foundry Anvil

In a GPU environment with SGLang installed, start a single-GPU Qwen3.5-9B server. This short-context configuration is intended for the catalog prompt. Adjust the context and memory fraction for the installed runtime and available VRAM. [Qwen3.5-9B serving instructions](https://huggingface.co/Qwen/Qwen3.5-9B/blob/main/README.md)

```sh
python -m sglang.launch_server --model-path Qwen/Qwen3.5-9B \
  --host 127.0.0.1 --port 8000 --tp-size 1 \
  --context-length 8192 --mem-fraction-static 0.8 --reasoning-parser qwen3
```

In the SDK checkout, put Foundry on PATH and run the workflow. The runner starts a temporary Anvil node, compiles and deploys the local `IntegrityRegistry.sol`, checks its runtime code hash and starts six Uvicorn processes on loopback ports. Each process holds its actor's evidence-signing key. A shared development account pays transaction fees. The launcher serializes submissions from that account.

```sh
export PATH="$PATH:$HOME/.foundry/bin"
uv sync --locked --all-extras
uv run --locked python -m examples.flight_mas.runner \
  --transport tcp --backend anvil --policy transition \
  --llm-provider openai-compat --llm-base-url http://127.0.0.1:8000/v1 \
  --llm-model Qwen/Qwen3.5-9B --scenario normal \
  --otel-export --export-dir /tmp/flight-live
```

To retain the chain, start your own local Anvil instance and set `VMAS_ANVIL_URL` and `VMAS_ANVIL_PRIVATE_KEY` to its RPC URL and a funded development key. The runner deploys a fresh registry for each invocation. For the automated Anvil test, run `uv run --locked pytest examples/flight_mas/tests -v`.

### Optional Firecrawl source

Set `VMAS_FIRECRAWL_URL` to the origin of the Firecrawl server and `VMAS_FLIGHT_LISTING_URL` to the listing to scrape. Add `--search-source firecrawl` to the runner command. The adapter posts to `/v2/scrape` and parses the returned HTML. It accepts listing rows with explicit fare attributes, for example

```html
<article data-origin="ICN" data-destination="TAK"
         data-candidate-id="fare-1" data-round-trip-krw="236700"></article>
```

For a 19–23 February 2027 round trip, set the listing URL before running the example.

```sh
export VMAS_FLIGHT_LISTING_URL='https://www.google.com/travel/flights?q=Flights+from+ICN+to+TAK+on+2027-02-19+round+trip+returning+2027-02-23+1+adults+economy&hl=en&curr=KRW'
```

For Google Flights the adapter asks Firecrawl to wait ten seconds for the results to render and to include content outside the main section. It reads English labels with a KRW round-trip total on the outbound results (ICN to TAK) and the return-selection page (TAK to ICN). Identical labels on the page count as one candidate. Distinct labels at the same price count separately. An empty or unsupported response fails the run. The source attests to the candidates it extracted from the returned page. Live airline inventory completeness remains unknown.

## Checkpoint policy benchmark

Run from the repository root with Foundry on `PATH`. The default measures the normal flight scenario five times for each policy, cycling through policies once per repetition. Each run deploys a fresh registry. The following command exports the first run's evidence and verifier inputs for each policy.

```sh
uv run --locked python -m examples.flight_mas.bench \
  --llm-provider mock --search-source catalog --transport asgi --backend anvil \
  --policies per_event,transition,scope_close --repetitions 5 \
  --export-dir /tmp/flight-policies --out /tmp/flight-bench.json
```

Use `--transport tcp` for six Uvicorn processes. With `--llm-provider openai-compat`, set `--llm-base-url` and `--llm-model`. The benchmark reads credentials from `VMAS_CLOUD_API_KEY` by default and accepts `--llm-api-key-env` and `--llm-provider-registration` as above. The JSON records the provider, model, source, transport and each run's three verdicts.

For each run, `checkpoint_count` counts the registrations in the confirmed task snapshot. Each transaction hash is matched to its successful receipt, block and registry transaction. `total_gas_used` sums receipt `gasUsed`. `total_calldata_bytes` sums the full byte length of the transaction `input`, including the function selector. The output retains the hash and both costs per transaction. These costs exclude deployment.

| Timing in milliseconds | Measured interval |
| --- | --- |
| `llm_ms` | Time in the model client's synchronous completion call, including request latency for a remote provider. |
| `offchain_record_ms` | Time in the recorder's event, exchange, seal and close methods, including closure proof construction. Time inside checkpoint publication is allocated to the anchor stage. |
| `onchain_anchor_ms` | Time in checkpoint publication calls through receipt confirmation, code and log checks. For TCP this includes waiting for the shared payer lock. |
| `offline_verify_ms` | Time in `verify_all` on the assembled bundle and trust inputs. |
| `total_ms` | Wall time from launching the run through its verified result, including service setup, transport, evidence assembly, shutdown and snapshot confirmation. Registry deployment, post-run RPC cost queries and JSON export are outside this interval. |

The benchmark samples `perf_counter_ns` on entry and exit of the measured methods, including in the TCP workers. Each method contributes its exclusive duration so nested calls count once. The four stage totals cover selected operations within the end-to-end wall time. The output reports minimum, median and maximum for each metric under `policies.<policy>.summary`. Gas may vary across repetitions because fresh IDs, commitments and signatures change calldata.
