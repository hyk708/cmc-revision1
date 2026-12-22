#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
stage=2
if (( $# )); then
  if [[ $# != 2 || $1 != --stage || ! $2 =~ ^[012]$ ]]; then
    echo 'usage: verify_gate.sh [--stage 0|1|2]' >&2
    exit 2
  fi
  stage=$2
fi
suites=(tests/architecture tests/golden tests/core)
if (( stage >= 1 )); then
  locked=(tests/architecture tests/golden src/verifiable_mas/core
          src/verifiable_mas/anchor/{protocol,snapshot}.py src/verifiable_mas/verify/models.py)
  git diff --exit-code --name-only main...HEAD -- "${locked[@]}"
  pending=$(git status --porcelain --untracked-files=all -- "${locked[@]}")
  if [[ -n $pending ]]; then
    echo "Changes to locked Stage 0 assets:" >&2
    echo "$pending" >&2
    exit 1
  fi
  suites+=(tests/observe tests/anchor tests/verify)
fi
if (( stage == 2 )); then
  suites+=(tests/cli)
  if [[ -d examples/flight_mas/tests ]]; then suites+=(examples/flight_mas/tests); fi
fi
if ! command -v forge >/dev/null; then export PATH="$PATH:$HOME/.foundry/bin"; fi
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked basedpyright --project pyproject.toml
uv run --locked pytest "${suites[@]}" -q
if (( stage < 2 )); then
  (cd contracts && forge test -vvv)
  exit 0
fi

work=$(mktemp -d)
anvil_pid=
cleanup() {
  if [[ -n $anvil_pid ]]; then
    kill "$anvil_pid" 2>/dev/null || true
    wait "$anvil_pid" 2>/dev/null || true
  fi
  rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
export FOUNDRY_OUT="$work/out" FOUNDRY_CACHE_PATH="$work/cache"
(cd contracts && forge test -vvv)

anvil --host 127.0.0.1 --port 0 --accounts 1 --mnemonic-random --config-out "$work/anvil.json" >"$work/anvil.log" 2>&1 &
anvil_pid=$!
for ((i=0; i<200; i++)); do
  listener=$(sed -nE 's/.*Listening on (127\.0\.0\.1:[0-9]+).*/\1/p' "$work/anvil.log")
  if [[ -n $listener ]]; then break; fi
  if ! kill -0 "$anvil_pid" 2>/dev/null; then break; fi
  sleep 0.05
done
if [[ -z $listener ]]; then echo 'Anvil failed to start its RPC listener' >&2; exit 1; fi
rpc="http://$listener"
VMAS_GATE_KEY=$(uv run --locked python -c 'import json, sys; print(json.load(sys.stdin)["private_keys"][0])' < "$work/anvil.json")
export VMAS_GATE_KEY
uv run --locked python - "$rpc" "$work" >"$work/domain" <<'PY'
import json
import os
import sys
from pathlib import Path

from verifiable_mas.anchor import deploy_integrity_registry

artifact = Path(sys.argv[2]) / "out/IntegrityRegistry.sol/IntegrityRegistry.json"
bytecode = json.loads(artifact.read_bytes())["bytecode"]["object"]
print(*deploy_integrity_registry(sys.argv[1], os.environ["VMAS_GATE_KEY"], bytecode))
PY
read -r registry code_hash chain_id < "$work/domain"
evm=(--rpc-url "$rpc" --registry "$registry" --code-hash "$code_hash" --chain-id "$chain_id")
uv run --locked vmas demo "${evm[@]}" --private-key-env VMAS_GATE_KEY --export-dir "$work" >"$work/demo.json"
task_id=$(uv run --locked python - "$work/normal/trust.json" <<'PY'
import sys
from pathlib import Path
from verifiable_mas.verify import VerifierTrust

print(VerifierTrust.model_validate_json(Path(sys.argv[1]).read_bytes()).task.task_id)
PY
)
uv run --locked vmas anchor snapshot "${evm[@]}" --task-id "$task_id" --out "$work/snapshot.json" >"$work/summary.json"
uv run --locked vmas verify --bundle "$work/normal/bundle.json" --trust "$work/normal/trust.json" >"$work/verify.json"
uv run --locked vmas inspect --package "$work/normal/package.json" >"$work/inspect.json"

uv run --locked python - "$work" <<'PY'
import sys
from pathlib import Path

from verifiable_mas.anchor import compute_snapshot_pin
from verifiable_mas.cli.schemas import CliDemoOutput, CliInspectOutput, CliSnapshotOutput, CliVerifyOutput
from verifiable_mas.core import ChainSnapshot, Verdict
from verifiable_mas.verify import VerifierTrust

work = Path(sys.argv[1])
demo = CliDemoOutput.model_validate_json((work / "demo.json").read_bytes())
assert demo.backend == "evm" and demo.all_passed
snapshot = CliSnapshotOutput.model_validate_json((work / "summary.json").read_bytes())
chain = ChainSnapshot.model_validate_json((work / "snapshot.json").read_bytes())
trust = VerifierTrust.model_validate_json((work / "normal/trust.json").read_bytes())
assert snapshot.snapshot_pin == compute_snapshot_pin(chain) == trust.expected_snapshot_pin
verified = CliVerifyOutput.model_validate_json((work / "verify.json").read_bytes())
assert verified.report.v_hist.status == verified.report.v_bind.status == Verdict.VERIFIED
info = CliInspectOutput.model_validate_json((work / "inspect.json").read_bytes())
assert info.task_id == snapshot.task_id == trust.task.task_id
assert info.scope_count == 2 and info.event_count == verified.disclosure_stats.total_events
assert info.checkpoint_count == snapshot.registration_count == len(chain.registrations) > 0
print(f"Anvil E2E passed: {len(demo.scenarios)} scenarios, {snapshot.registration_count} registrations, snapshot pin matched")
print(f"Offline verify: history={verified.report.v_hist.status.value}, binding={verified.report.v_bind.status.value}, claim={verified.report.v_claim.status.value}")
print(f"Inspect: {info.scope_count} scopes, {info.event_count} events, {info.checkpoint_count} checkpoints")
PY
