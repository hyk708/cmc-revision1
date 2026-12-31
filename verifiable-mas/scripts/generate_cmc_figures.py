"""Render both CMC manuscript figures from the frozen JSON.

uv run --with matplotlib --no-project python scripts/generate_cmc_figures.py
"""

import argparse
import json
from math import log10
from pathlib import Path

from matplotlib import rc_context
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "reproducibility" / "cmc_metrics_frozen.json"
OUTPUT = ROOT.parent / "paper" / "cmc_final" / "figures"
POLICIES = {"per_event": "Per-Event", "transition": "Transition", "scope_close": "Scope-Close"}
BLUE, ORANGE, GREEN, GOLD = "#0072B2", "#D55E00", "#007456", "#E69F00"
INK, MUTED, RULE, TRACK = "#152936", "#415668", "#C4CFD6", "#E8EEF1"
WIDTH, HEIGHT = 504, 230.4


class Plate:
    """Use typographic points from the top left for reproducible print layout."""

    def __init__(self, divider):
        self.fig = Figure(figsize=(WIDTH / 72, HEIGHT / 72), dpi=300)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set(xlim=(0, WIDTH), ylim=(HEIGHT, 0))
        self.ax.set_axis_off()
        self.rule(divider, 8, divider, HEIGHT - 8)

    def label(self, x, y, text, size=8, *, color=INK, align="left", bold=False, mask=False):
        self.ax.text(
            x,
            y,
            text,
            ha=align,
            va="center",
            color=color,
            fontsize=size,
            fontweight="bold" if bold else "normal",
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.45} if mask else None,
        )

    def rule(self, x, y, x2, y2, color=RULE, width=0.55):
        self.ax.add_line(Line2D([x, x2], [y, y2], lw=width, color=color, zorder=0))

    def rect(self, x, y, width, height, color):
        self.ax.add_patch(Rectangle((x, y), width, height, facecolor=color, lw=0))

    def heading(self, x, title, detail):
        self.label(x, 13, title, 10.4, bold=True)
        self.label(x, 28, detail, 8, color=MUTED)

    def key(self, x, y, color, text):
        self.rect(x, y - 3.3, 6.6, 6.6, color)
        self.label(x + 10, y, text, 7.7)

    def save(self, path):
        self.fig.savefig(
            path, format="pdf", dpi=300, metadata={"CreationDate": None, "ModDate": None}
        )


def legacy_panel(plate, legacy):
    costs = legacy["policies"]
    matrix = legacy["verification_matrix"]
    plate.heading(
        9, "(a)  Legacy booking bundles", f"Local Anvil   /   medians across {legacy['n']} bundles"
    )
    labels = {
        "full_package": "Full Package",
        "per_event": "Per-Event",
        "scope_close": "Scope-Close",
    }
    plate.label(9, 48, "Publication", 7.8, bold=True)
    for x, title in [(91, "Calldata (kB)"), (162, "Gas (M)")]:
        plate.label(x, 48, title, 7.8, bold=True)
    plate.rule(9, 57, 222, 57)
    for i, (name, label) in enumerate(labels.items()):
        y = 72 + 42 * i
        policy = costs[name]
        plate.label(9, y, label, 8.1, bold=True)
        tx = policy["transaction_count"]
        plate.label(9, y + 13, f"{tx} tx", 7.7, color=MUTED)
        if name in matrix:
            m = matrix[name]
            badge = f"{m['count']}/{m['n']} {m['status'][0]}"
            plate.rect(39, y + 6.5, 35, 13, "#E0F2EB")
            plate.label(56.5, y + 13, badge, 7.6, color=GREEN, bold=True, align="center")
        for metric, x, scale, color in [
            ("calldata_bytes", 91, 1e3, MUTED),
            ("gas_used", 162, 1e6, BLUE),
        ]:
            value = policy[metric]["median"]
            peak = max(costs[k][metric]["median"] for k in labels)
            plate.label(x, y, f"{value / scale:.3f}", 8.5)
            plate.rect(x, y + 9, 59, 7, TRACK)
            plate.rect(x, y + 9, 59 * value / peak, 7, color)
    plate.rule(9, 181, 222, 181)
    change = legacy["scope_close_gas_reduction_pct"]
    plate.label(
        9, 199, f"Scope-Close vs Per-Event    −{change:.1f}% gas", 8.4, bold=True, color=BLUE
    )
    plate.label(9, 215, "V = verified under the matching policy.", 7.8, color=MUTED)


def modern_panel(plate, data):
    chain = data["sepolia_11155111"]
    comparison = chain["gas_comparison"]
    ref = comparison["figure_reference"]
    anvil = comparison["anvil"][ref]
    benchmark = data["modern_policy_benchmarks"][ref]
    n = benchmark["repetitions"]
    actors = data["modern_suite_qwen5090"]["actor_count"]
    ratios = anvil["sepolia_over_anvil"].values()
    plate.heading(
        244,
        f"(b)  Modern policies with {actors} actors",
        f"Gas (millions)   /   Sepolia to Anvil ratio {min(ratios):.2f}–{max(ratios):.2f}×",
    )
    plate.key(244, 44, BLUE, f"Anvil median (n = {n})")
    plate.key(365, 44, ORANGE, f"Sepolia ({chain['chain_id']})")
    baseline = 146
    for tick in (0, 20, 40):
        y = baseline - tick * 1.62
        plate.rule(261, y, 494, y)
        plate.label(256, y, str(tick), 7.3, color=MUTED, align="right")
    for i, (policy, label) in enumerate(POLICIES.items()):
        x = 299 + i * 78
        row = chain["policies"][policy]
        gas = [anvil["median_gas"][policy], row["total_gas_used"]]
        for center, value, color in zip((x - 14, x + 14), gas, (BLUE, ORANGE), strict=True):
            height = value / 1e6 * 1.62
            plate.rect(center - 11.8, baseline - height, 23.6, height, color)
            plate.label(
                center, baseline - height - 6, f"{value / 1e6:.2f}", 7.6, align="center", mask=True
            )
        plate.label(x, 156, label, 8, bold=True, align="center")
        verdicts = row["verdicts"]
        if verdicts != benchmark["policies"][policy]["verdicts"]:
            raise ValueError("Cannot use a common verdict label")
        codes = "/".join(verdicts[k]["status"][0] for k in data["metadata"]["axis_order"])
        plate.label(
            x, 169, f"{row['transaction_count']} tx   {codes}", 7.7, color=MUTED, align="center"
        )
    plate.rule(244, 181, 494, 181)
    plate.label(244, 191, "Gas vs Per-Event", 7.8, bold=True)
    plate.label(244, 204, "Anvil", 7.8, color=BLUE, bold=True)
    plate.label(244, 217, "Sepolia", 7.8, color=ORANGE, bold=True)
    for x, name in [(377, "transition"), (455, "scope_close")]:
        a = anvil["reduction_pct_vs_per_event"][name]
        s = comparison["sepolia_reduction_pct_vs_per_event"][name]
        plate.label(x, 191, POLICIES[name], 7.8, bold=True, align="center")
        plate.label(x, 204, f"−{a:.1f}%", 8, color=BLUE, bold=True, align="center")
        plate.label(x, 217, f"−{s:.1f}%", 8, color=ORANGE, bold=True, align="center")


def stage_panel(plate, qwen, cloud):
    n = qwen["repetitions"]
    plate.heading(
        9,
        "(a)  Live inference over TCP",
        f"Anvil   /   medians of {n} runs per policy   /   seconds",
    )
    plate.key(9, 44, INK, "Record + verify")
    plate.key(92, 44, BLUE, "LLM")
    plate.key(129, 44, GOLD, "Anchor")
    plate.key(179, 44, "#91A5B3", "Runtime / IPC")
    left, span = 67, 155
    for t in (0, 2, 4, 6, 8, 10):
        x = left + t * span / 10
        plate.rule(x, 68, x, 108, TRACK)
        plate.rule(x, 131, x, 171, TRACK)
        plate.label(x, 182, str(t), 7.3, color=MUTED, align="center")
    for index, bench in enumerate([qwen, cloud]):
        header = 60 + 63 * index
        model = bench["model_id"].split("/")[-1]
        plate.label(9, header, f"{'Cloud' if index else 'Local'}   /   {model}", 8, bold=True)
        for i, (policy, label) in enumerate(POLICIES.items()):
            y = header + 13 + i * 15
            summary = bench["policies"][policy]
            total = summary["total_ms"]["median"]
            stages = [
                summary[k]["median"]
                for k in ("record_and_verify_ms", "llm_ms", "onchain_anchor_ms")
            ]
            # Stage medians are not additive. The residual here reconciles the bar to the
            # elapsed median, unlike the separate distribution of per-run residuals.
            stages.append(total - sum(stages))
            if min(stages) < 0:
                raise ValueError("Negative median residual")
            plate.label(9, y, label, 7.6)
            start = left
            for value, color in zip(stages, (INK, BLUE, GOLD, "#91A5B3"), strict=True):
                width = value * span / 10000
                plate.rect(start, y - 4.6, width, 9.2, color)
                start += width
            plate.label(start + 4, y, f"{total / 1000:.2f}", 7.6, bold=True, mask=True)
    plate.rule(9, 192, 249, 192)
    tail = cloud["policies"]["scope_close"]["llm_ms"]["max"] / 1000
    plate.label(
        9, 202, f"Cloud Scope-Close peak inference    {tail:.1f} s", 8.1, color=ORANGE, bold=True
    )
    plate.label(9, 216, "Runtime / IPC is the residual of the medians.", 7.6, color=MUTED)


def boundary_panel(plate, mock, qwen, cloud, chain):
    plate.heading(
        269, "(b)  Measurement boundaries", "Range across policies   /   seconds on a log scale"
    )
    live = [qwen, cloud]

    def medians(benches, key):
        return [b["policies"][p][key]["median"] / 1000 for b in benches for p in POLICIES]

    samples = [
        ("Record + verify", medians(live, "record_and_verify_ms"), INK, 3),
        ("Mock + Anvil", medians([mock], "total_ms"), GREEN, 2),
        ("Live LLM + Anvil", medians(live, "total_ms"), BLUE, 2),
        ("Sepolia wall time", [chain["policies"][p]["wall_seconds"] for p in POLICIES], ORANGE, 1),
    ]

    def position(value):
        return 279 + (log10(value) + 2) * 33.5

    for power in range(-2, 5):
        x = position(10**power)
        for i in range(len(samples)):
            y = 59 + 35 * i
            plate.rule(x, y - 7, x, y + 7)
        plate.label(x, 182, f"{10**power:,}", 7.3, color=MUTED, align="center")
    for i, (label, values, color, digits) in enumerate(samples):
        y = 59 + 35 * i
        low, high = min(values), max(values)
        plate.label(269, y - 15, label, 8.1, bold=True)
        plate.label(494, y - 15, f"{low:,.{digits}f}–{high:,.{digits}f} s", 8.1, align="right")
        plate.rule(position(0.01), y, position(10000), y, TRACK, 1.4)
        plate.ax.plot(
            [position(low), position(high)], [y, y], color=color, lw=2.5, marker="o", ms=4.5
        )
    plate.rule(269, 192, 494, 192)
    plate.label(
        269,
        202,
        f"Sepolia {chain['chain_id']}   /   {chain['confirmations']} confirmations",
        8.1,
        bold=True,
    )
    plate.label(269, 216, "Anvil medians and individual Sepolia runs.", 7.6, color=MUTED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    output = parser.parse_args().output_dir
    data = json.loads(DATA.read_bytes())
    output.mkdir(exist_ok=True, parents=True)
    with rc_context({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "text.color": INK}):
        cost = Plate(233)
        legacy_panel(cost, data["legacy_8bundles"])
        modern_panel(cost, data)
        cost.save(output / "october-booking-cost.pdf")
        benches = data["modern_policy_benchmarks"]
        qwen = benches["qwen35_5090_tcp_anvil_n5"]
        cloud = benches["cloud_gemini_tcp_anvil_n5"]
        latency = Plate(259)
        stage_panel(latency, qwen, cloud)
        boundary_panel(
            latency, benches["mock_anvil_asgi_n10"], qwen, cloud, data["sepolia_11155111"]
        )
        latency.save(output / "latency-boundary-breakdown.pdf")


if __name__ == "__main__":
    main()
