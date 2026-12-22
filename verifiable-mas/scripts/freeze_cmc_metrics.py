"""Rebuild the CMC results from the checked-in evidence, without running experiments.

Run with uv run --locked python scripts/freeze_cmc_metrics.py. The capture commit
comes from the archived reports, so a new checkout produces the same output.
"""

import json
import math
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path
from statistics import mean, median, quantiles, stdev
from typing import cast

ROOT = Path(__file__).resolve().parents[1] / "reproducibility"
SEPOLIA = "sepolia-11155111"
POLICIES = ("per_event", "transition", "scope_close")
AXES = ("v_claim", "v_hist", "v_bind")
METRICS = (
    "checkpoint_count",
    "total_gas_used",
    "total_calldata_bytes",
    "llm_ms",
    "offchain_record_ms",
    "onchain_anchor_ms",
    "offline_verify_ms",
    "total_ms",
)
REFERENCE = "mock_anvil_asgi_n10"
QWEN = "qwen35_5090_tcp_anvil_n5"
CLOUD = "cloud_gemini_tcp_anvil_n5"
BENCHMARKS = {
    REFERENCE: "reports/bench_mock_n10.json",
    "mock_anvil_asgi_mac_n5": "bench.json",
    QWEN: "qwen35-5090/bench.json",
    CLOUD: "cloud-llm/bench.json",
}
type Row = dict[str, object]
type Stats = dict[str, float]


def obj(value: object) -> Row:
    if not isinstance(value, dict):
        raise TypeError("Expected a JSON object")
    return cast(Row, value)


def rows(value: object) -> list[Row]:
    if not isinstance(value, list) or not value:
        raise ValueError("Expected a nonempty JSON array")
    return [obj(item) for item in cast(list[object], value)]


def read(name: str) -> Row:
    source = (ROOT / name).resolve()
    if not source.is_relative_to(ROOT):
        raise ValueError("Source outside evidence directory")
    return obj(cast(object, json.loads(source.read_bytes())))


def select(row: Row, *keys: str) -> Row:
    return {k: row[k] for k in keys}


def num(x: object) -> float:
    if isinstance(x, bool) or not isinstance(x, (float, int)) or not math.isfinite(x):
        raise ValueError("Expected a finite measurement")
    return x


def integer(x: object) -> int:
    if type(x) is not int:
        raise ValueError("Expected an integer")
    return x


def check(actual: object, expected: object, context: str) -> None:
    if actual != expected:
        raise ValueError(f"{context} mismatch: {actual} vs {expected}")


def common[T](items: list[T], label: str) -> T:
    for item in items[1:]:
        check(item, items[0], label)
    return items[0]


def distribution(values: Iterable[float], archived: object = None) -> Stats:
    xs = list(values)
    q1, _, q3 = quantiles(xs, n=4, method="inclusive")
    stats: Stats = {
        "n": len(xs),
        "mean": mean(xs),
        "std": stdev(xs),
        "median": median(xs),
        "iqr": q3 - q1,
        "min": min(xs),
        "max": max(xs),
    }
    if archived is not None:
        for key, old in obj(archived).items():
            if not math.isclose(stats[key], num(old), rel_tol=1e-12, abs_tol=1e-12):
                raise ValueError(f"Archived {key} differs from the raw observations")
    return stats


def axes(run: Row) -> dict[str, Row]:
    report = obj(run["report"])
    return {axis: select(obj(report[axis]), "status", "reason") for axis in AXES}


def verified_exit(run: Row, directory: str) -> int:
    expected = read(f"{directory}/expected.json")
    for axis, result in axes(run).items():
        check(result["status"], expected[axis], f"{directory} {axis}")
    return integer(expected["exit_code"])


def pair_count() -> int:
    names = ("expected.json", "trust.json", "bundle.json")
    dirs = {f.parent for name in names for f in ROOT.rglob(name)}
    for directory in dirs:
        if not all((directory / name).is_file() for name in names):
            raise ValueError(f"Incomplete replay set in {directory.relative_to(ROOT)}")
    return len(dirs)


def reduction(gas: float, reference: float) -> float:
    return 100 * (reference - gas) / reference


def legacy() -> Row:
    archive = read("reports/legacy_8bundles_report.json")
    runs = rows(archive["runs"])
    trials = [str(r["trial"]) for r in runs]
    check(len(set(trials)), len(runs), "unique trials")
    policies: Row = {}
    gas: dict[str, float] = {}
    for name, summary in obj(archive["dispersion"]).items():
        costs = [obj(obj(r["costs"])[name]) for r in runs]
        metrics = {
            m: distribution((num(c[m]) for c in costs), obj(summary)[m])
            for m in ("calldata_bytes", "gas_used")
        }
        gas[name] = metrics["gas_used"]["median"]
        policies[name] = {
            "n": len(runs),
            "transaction_count": common([c["transactions"] for c in costs], name),
            **metrics,
        }
    matrix: Row = {}
    for key in ("per_event", "scope_close", "scope_close_as_per_event"):
        verdicts = [select(obj(obj(r["verdicts"])[key]), "status", "reason") for r in runs]
        published, _, required = key.partition("_as_")
        matrix[key] = {
            "published": published,
            "required": required or published,
            "count": len(verdicts),
            "n": len(runs),
            **common(verdicts, key),
        }
    return {
        "method": archive["method"],
        "trials": trials,
        "n": len(runs),
        "policies": policies,
        "verification_matrix": matrix,
        "scope_close_gas_reduction_pct": reduction(gas["scope_close"], gas["per_event"]),
        "first_counter_write_delta_gas": gas["scope_close"] - gas["archived_terminal_subset"],
    }


def suite(prefix: str) -> Row:
    cases: Row = {}
    source = f"{prefix}suite.json"
    records = rows(cast(object, json.loads((ROOT / source).read_bytes())))
    for run in records:
        name = str(run["scenario"])
        directory = f"{prefix}scenarios/{name}"
        snapshot = obj(read(f"{directory}/bundle.json")["snapshot"])
        registered = len(rows(snapshot["registrations"]))
        check(registered, run["checkpoint_count"], directory)
        cases[name] = {
            **select(run, "policy", "backend", "checkpoint_count"),
            "registration_count": registered,
            **axes(run),
            "exit_code": verified_exit(run, directory),
        }
    check(len(cases), len(records), "unique suite scenarios")
    check(
        set(cases),
        {p.parent.name for p in (ROOT / prefix / "scenarios").glob("*/expected.json")},
        source,
    )
    result: Row = {"source": source, "n": len(records), "scenarios": cases}
    if prefix:
        result["actor_count"] = common([len(obj(r["otel_events"])) for r in records], source)
    return result


def policy_stats(group: Row, n: int, reference: object) -> Row:
    runs = rows(group["runs"])
    check(sorted(integer(r["repetition"]) for r in runs), list(range(1, n + 1)), "repetitions")
    for run in runs:
        txs = rows(run["transactions"])
        check(len(txs), run["checkpoint_count"], "registrations")
        for metric in ("gas_used", "calldata_bytes"):
            check(sum(integer(t[metric]) for t in txs), run["total_" + metric], metric)
    summary = obj(group["summary"])
    stats = {key: distribution((num(r[key]) for r in runs), summary[key]) for key in METRICS}
    if reference is not None:
        check(stats, obj(reference)["summary"], "Qwen dispersion")
    record = [num(r["offchain_record_ms"]) + num(r["offline_verify_ms"]) for r in runs]
    residual = [
        num(r["total_ms"]) - num(r["llm_ms"]) - num(r["onchain_anchor_ms"]) - elapsed
        for r, elapsed in zip(runs, record, strict=True)
    ]
    return {
        **stats,
        "record_and_verify_ms": distribution(record),
        "runtime_residual_ms": distribution(residual),
        "verdicts": common([axes(r) for r in runs], "benchmark verdicts"),
    }


def benchmark(key: str, source: str) -> Row:
    data = read(source)
    groups = obj(data["policies"])
    check(set(groups), set(POLICIES), source)
    ref = obj(read("reports/qwen35_5090_dispersion.json")["policies"]) if key == QWEN else {}
    n = integer(data["repetitions"])
    check(key.rsplit("_", 1)[-1], f"n{n}", "benchmark sample size")
    if key == QWEN:
        check(set(ref), set(groups), "Qwen dispersion policies")
    result: Row = {
        "source": source,
        "model_id": data["llm_model"],
        **select(data, "llm_provider", "backend", "transport", "search_source", "repetitions"),
        "policies": {p: policy_stats(obj(groups[p]), n, ref.get(p)) for p in POLICIES},
    }
    if key == CLOUD:
        result["collection_note"] = (
            "The collector reported three transient retries. The archived successful runs "
            "do not include retry logs or the duration of failed attempts."
        )
        result["scope_close_timings"] = [
            select(r, "repetition", "llm_ms", "total_ms")
            for r in rows(obj(groups["scope_close"])["runs"])
        ]
    return result


def gas_comparison(benchmarks: dict[str, Row], policies: Row) -> Row:
    live = {p: integer(obj(policies[p])["total_gas_used"]) for p in POLICIES}
    comparisons: Row = {}
    for name, bench in benchmarks.items():
        groups = obj(bench["policies"])
        medians = {p: num(obj(obj(groups[p])["total_gas_used"])["median"]) for p in POLICIES}
        comparisons[name] = {
            "median_gas": medians,
            "sepolia_over_anvil": {p: live[p] / medians[p] for p in POLICIES},
            "reduction_pct_vs_per_event": {
                p: reduction(medians[p], medians["per_event"]) for p in POLICIES[1:]
            },
        }
    return {
        "figure_reference": REFERENCE,
        "anvil": comparisons,
        "sepolia_reduction_pct_vs_per_event": {
            p: reduction(live[p], live["per_event"]) for p in POLICIES[1:]
        },
        "scope": (
            "Observed Sepolia gas divided by Anvil median gas. The deployments differ, "
            "including per-event calldata size. These runs do not isolate a hardfork effect."
        ),
    }


def eth(wei: object) -> str:
    return format(Decimal(integer(wei)).scaleb(-18), "f")


def sepolia(benchmarks: dict[str, Row]) -> Row:
    data = read(f"{SEPOLIA}/summary.json")
    deploy = read(f"{SEPOLIA}/deployment.json")
    identity = ("chain_id", "registry_address", "runtime_code_sha256", "from_block")
    check(select(data, *identity), select(deploy, *identity), "registry")
    receipt = obj(deploy["deployment"])
    interrupted = obj(deploy["interrupted_scope_close"])
    account = obj(deploy["reconciliation"])
    totals = obj(data["totals"])
    blocks = [integer(tx["block_number"]) for tx in [receipt, *rows(interrupted["transactions"])]]
    check(receipt["block_number"], data["from_block"], "deployment block")
    groups = {**obj(data["policies"]), "same_key_rewrite": data["same_key_rewrite"]}
    fields = ("transaction_count", "total_gas_used", "total_calldata_bytes", "total_fee_wei")
    policies: Row = {}
    for name, group in groups.items():
        row = obj(group)
        txs = rows(row["transactions"])
        blocks.extend(integer(tx["block_number"]) for tx in txs)
        check(len(txs), row["transaction_count"], name)
        for field in ("gas_used", "calldata_bytes"):
            check(sum(integer(t[field]) for t in txs), row["total_" + field], name)
        fees = sum(integer(t["gas_used"]) * integer(t["effective_gas_price_wei"]) for t in txs)
        check(fees, row["total_fee_wei"], name)
        seconds = num(row["confirmation_seconds"])
        if not math.isclose(sum(num(t["confirmation_seconds"]) for t in txs), seconds):
            raise ValueError(f"Unreconciled {name} confirmation time")
        location = "same_key_rewrite" if name == "same_key_rewrite" else f"policies/{name}"
        policies[name] = {
            **select(
                row, *fields, "confirmation_seconds", "wall_seconds", "offline_verify_seconds"
            ),
            "policy": row.get("policy", name),
            "mean_confirmation_seconds_per_tx": seconds / len(txs),
            "verdicts": axes(row),
            "exit_code": verified_exit(row, f"{SEPOLIA}/{location}"),
        }
    for field in fields:
        check(sum(integer(obj(g)[field]) for g in groups.values()), totals[field], field)
    check(
        totals["transaction_count"],
        account["completed_evaluation_transactions"],
        "completed transactions",
    )
    check(len(blocks), account["total_transactions"], "transaction count including prior spend")
    check(totals["total_fee_wei"], account["completed_evaluation_fee_wei"], "evaluation fee")
    prior = integer(receipt["fee_wei"]) + integer(interrupted["total_fee_wei"])
    check(prior, deploy["prior_fee_wei"], "deployment and interrupted run fees")
    check(
        integer(deploy["initial_balance_wei"]) - prior,
        deploy["balance_before_evaluation_wei"],
        "balance before evaluation",
    )
    spent = prior + integer(totals["total_fee_wei"])
    check(spent, account["total_fee_wei"], "total fees")
    check(
        integer(deploy["initial_balance_wei"]) - spent, account["remaining_balance_wei"], "balance"
    )
    return {
        **select(data, *identity, "backend", "confirmations", "poll_interval_seconds"),
        "transaction_block_range": [min(blocks), max(blocks)],
        **select(
            deploy,
            "deployment",
            "deployment_revision",
            "evaluation_revision",
            "provenance",
            "initial_balance_wei",
            "balance_before_evaluation_wei",
            "reconciliation",
        ),
        "interrupted_scope_close": {
            **select(interrupted, "excluded_from_policy_results", "total_fee_wei"),
            "transaction_count": len(rows(interrupted["transactions"])),
        },
        "policies": policies,
        "completed_evaluation_totals": totals,
        "completed_evaluation_fee_eth": eth(totals["total_fee_wei"]),
        "total_spent_eth": eth(spent),
        "remaining_balance_eth": eth(account["remaining_balance_wei"]),
        "gas_comparison": gas_comparison(benchmarks, policies),
    }


def disclosure() -> Row:
    audit = read("reports/disclosure_audit.json")
    modern: Row = {}
    for name, item in obj(audit["bundles"]).items():
        bundle = obj(item)
        search = obj(bundle["search"])
        projections = obj(search["projections"])
        modern[name] = {
            **select(
                bundle,
                "total_events",
                "opened_events",
                "opened_event_percentage",
                "total_private_bytes",
                "opened_bytes",
                "opened_percentage",
                "booking",
            ),
            "raw_search_opened_bytes": search["opened_bytes"],
            "public_hmac_candidate_set": {
                boundary: select(obj(projection), "public_statement_bytes", "candidate_count")
                for boundary, projection in projections.items()
            },
            "public_projection_bytes": sum(
                integer(obj(p)["public_statement_bytes"]) for p in projections.values()
            ),
        }
    groups: dict[str, list[Row]] = {}
    for trial, item in obj(audit["legacy"]).items():
        groups.setdefault(trial.split("-")[0], []).append(obj(item))
    return {
        "method": audit["method"],
        "modern": modern,
        "legacy": {k: {"n": len(group), **common(group, k)} for k, group in groups.items()},
    }


def comparison(local: Row, network: Row) -> Row:
    live = read(f"{SEPOLIA}/same_key_rewrite/comparison.json")
    rewrite = obj(obj(network["policies"])["same_key_rewrite"])
    check(live["checkpoint_count"], rewrite["transaction_count"], "rewrite registrations")
    check(live["policy"], rewrite["policy"], "rewrite policy")
    group = obj(local["policies"])
    check(set(group), set(POLICIES), "local comparison policies")
    for result in [live, *(obj(group[p]) for p in POLICIES)]:
        cases = obj(result["cases"])
        check(
            set(cases),
            {"normal", "same-key-rewrite", "same-key-single-edit", "scope-omission"},
            "comparison cases",
        )
        check(result["same_public_keys"], True, "same keys")
        check(result["root_hashes_differ"], True, "distinct roots")
        for name in ("same-key-rewrite", "same-key-single-edit"):
            _ = obj(cases[name])["original_checkpoints_replay"]
    check(
        obj(obj(live["cases"])["same-key-rewrite"])["proposed"],
        obj(rewrite["verdicts"])["v_hist"],
        "rewrite history",
    )
    return {
        "local": local,
        "sepolia_11155111": {**live, "execution": rewrite},
        "diagnostic_scope": "Original checkpoints were replayed for the two edits only.",
    }


def freeze() -> Row:
    tests = read("reports/security_properties_unit_tests.json")
    cases = obj(tests["cases"])
    local = read("reports/same_key_comparison_local.json")
    check(local["source_commit"], tests["source_commit"], "capture revision")
    benchmarks = {k: benchmark(k, path) for k, path in BENCHMARKS.items()}
    network = sepolia(benchmarks)
    latency = "reports/legacy_replay_latency_summary.json"
    return {
        "metadata": {
            "schema_version": read("bench.json")["schema_version"],
            "source_commit": local["source_commit"],
            "generator": "scripts/freeze_cmc_metrics.py",
            "offline_replay_pair_count": pair_count(),
            "statistics": "Sample standard deviation and inclusive quartiles over repetitions.",
            "timing": (
                "Record and verify are added per run. Runtime residual is elapsed time less "
                "record, verify, LLM and anchor durations. It includes uninstrumented work."
            ),
            "axis_order": AXES,
            "mac_environment": read("environment.json"),
            "qwen_environment": read("qwen35-5090/environment.json"),
        },
        "legacy_8bundles": legacy(),
        "legacy_replay_latency": read(latency)
        if (ROOT / latency).is_file()
        else {
            "source": "original_manuscript_v1_only",
            "raw_logs_found": False,
        },
        "modern_suite_qwen5090": suite("qwen35-5090/"),
        "modern_suite_mac_mock": suite(""),
        "modern_policy_benchmarks": benchmarks,
        "cloud_and_firecrawl_cross_validation": {
            "cloud": read("cloud-llm/summary.json"),
            "firecrawl": read("firecrawl-5090/summary.json"),
        },
        "same_key_comparison": comparison(local, network),
        "sepolia_11155111": network,
        "selective_disclosure": disclosure(),
        "security_properties_unit_tests": {
            **tests,
            "n": len(cases),
            "passed": sum(obj(c)["result"] == "passed" for c in cases.values()),
        },
    }


if __name__ == "__main__":
    payload = json.dumps(freeze(), indent=2, sort_keys=True, allow_nan=False)
    _ = (ROOT / "cmc_metrics_frozen.json").write_text(payload + "\n", encoding="utf-8")
