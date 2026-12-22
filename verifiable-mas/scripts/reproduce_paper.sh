#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  --offline)
    if [[ $# != 1 ]]; then echo 'usage: reproduce_paper.sh --offline' >&2; exit 2; fi
    export UV_OFFLINE=1
    ;;
  --local)
    if [[ $# == 1 ]]; then
      evidence=$(mktemp -d)
      trap 'rm -rf -- "$evidence"' EXIT
    elif [[ $# == 2 ]]; then
      mkdir -- "$2"
      evidence=$(cd -- "$2" && pwd)
    else
      echo 'usage: reproduce_paper.sh --local [new-output-directory]' >&2
      exit 2
    fi
    ;;
  *)
    echo 'usage: reproduce_paper.sh --offline | --local [new-output-directory]' >&2
    exit 2
    ;;
esac

cd "$(dirname "$0")/.."
if [[ $1 == --local ]]; then
  export PATH="$PATH:$HOME/.foundry/bin"
  unset VMAS_ANVIL_URL VMAS_ANVIL_PRIVATE_KEY
  common=(--llm-provider mock --search-source catalog --backend anvil --transport asgi)
  echo 'Running 7 scenarios on Anvil (mock LLM, local catalog)'
  uv run --locked python -m examples.flight_mas.runner "${common[@]}" \
    --scenario suite --export-dir "$evidence/scenarios" --out "$evidence/suite.json" >/dev/null
  echo 'Running 3 checkpoint policies, 5 repetitions each'
  uv run --locked python -m examples.flight_mas.bench "${common[@]}" \
    --policies per_event,transition,scope_close --repetitions 5 \
    --export-dir "$evidence/policies" --out "$evidence/bench.json" >/dev/null
  uv run --locked python - "$evidence" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
verified, falsified, insufficient = "VERIFIED", "FALSIFIED", "INSUFFICIENT"
normal = (verified, verified, verified, 0)
claim_mismatch = (verified, verified, falsified, 2)
scenarios = {
    "normal": normal,
    "ticket-substitution": claim_mismatch,
    "false-completion": claim_mismatch,
    "concealment": claim_mismatch,
    "candidate-injection": claim_mismatch,
    "history-tamper": (falsified, insufficient, verified, 2),
    "scope-omission": (insufficient, insufficient, verified, 3),
}
axes = ("v_hist", "v_bind", "v_claim")


def store_expected(directory, expected):
    data = dict(zip((*axes, "exit_code"), expected, strict=True))
    (directory / "expected.json").write_text(json.dumps(data, indent=2) + "\n")


def check_report(report, expected, name):
    statuses = tuple(report[axis]["status"] for axis in axes)
    if statuses != expected[:3]:
        sys.exit(f"{name}: expected {expected[:3]}, got {statuses}")


suite = json.loads((root / "suite.json").read_bytes())
if sorted(row["scenario"] for row in suite) != sorted(scenarios):
    sys.exit("Incomplete scenario suite")
for row in suite:
    name = row["scenario"]
    check_report(row["report"], scenarios[name], name)
    store_expected(root / "scenarios" / name, scenarios[name])

policies = json.loads((root / "bench.json").read_bytes())["policies"]
order = ("per_event", "transition", "scope_close")
if set(policies) != set(order):
    sys.exit("Incomplete policy benchmark")
for name in order:
    runs = policies[name]["runs"]
    if len(runs) != 5:
        sys.exit(f"{name}: expected 5 repetitions")
    for run in runs:
        check_report(run["report"], normal, name)
        for metric in ("checkpoint_count", "total_gas_used", "total_calldata_bytes",
                       "llm_ms", "offchain_record_ms", "onchain_anchor_ms", "offline_verify_ms",
                       "total_ms"):
            if not run[metric] > 0:
                sys.exit(f"{name}: expected a positive {metric}")
    store_expected(root / "policies" / name, normal)
for repetition in zip(*(policies[name]["runs"] for name in order), strict=True):
    for metric in ("checkpoint_count", "total_gas_used", "total_calldata_bytes"):
        dense, transition, sparse = (run[metric] for run in repetition)
        if not dense > transition > sparse:
            sys.exit(f"Unexpected policy ordering for {metric}: {dense}, {transition}, {sparse}")
print("Verified 7 scenario reports and 15 policy runs")
PY
  uv run --locked python scripts/sanitize_repro.py "$evidence"
else
  evidence=reproducibility
fi

uv run --locked python scripts/sanitize_repro.py --check "$evidence"
uv run --locked python - "$evidence" <<'PY'
import json
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
names = ("bundle.json", "trust.json", "expected.json")
axes = ("v_hist", "v_bind", "v_claim")
directories = sorted({path.parent for name in names for path in root.rglob(name)})
if not directories:
    sys.exit("No offline evidence pairs found")
for directory in directories:
    relative = directory.relative_to(root)
    bundle, trust, expectation = (directory / name for name in names)
    if not all(path.is_file() for path in (bundle, trust, expectation)):
        sys.exit(f"Incomplete evidence pair or missing expectation: {relative}")
    expected = json.loads(expectation.read_bytes())
    if not isinstance(expected, dict) or type(expected.get("exit_code")) is not int:
        sys.exit(f"Invalid expectation: {relative}")
    process = subprocess.run(
        ["uv", "run", "--locked", "vmas", "verify", "--bundle", str(bundle),
         "--trust", str(trust), "--plugin", "examples.flight_mas.plugin:build_plugin", "--json"],
        stdout=subprocess.PIPE,
    )
    if process.returncode != expected["exit_code"]:
        sys.exit(f"{relative}: expected exit {expected['exit_code']}, got {process.returncode}")
    output = json.loads(process.stdout)
    actual = {axis: output["report"][axis]["status"] for axis in axes}
    actual["exit_code"] = process.returncode
    if output["schema_version"] != 1 or actual != expected:
        sys.exit(f"{relative}: expected {expected}, got {actual}")
    print(f"{relative}: history={actual['v_hist']}, binding={actual['v_bind']}, "
          f"claim={actual['v_claim']}, exit={process.returncode}")
print(f"Offline verification matched {len(directories)}/{len(directories)} evidence pairs")
PY
