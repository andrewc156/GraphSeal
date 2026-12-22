"""Re-create figures and seed-aware summaries from saved trial rows only."""

from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

from ..io import publish, read_bytes, read_json
from ..models import Document, require

GROUPS = [
    "experiment",
    "family",
    "nodes",
    "edges",
    "leaves",
    "representation",
    "operation",
    "method",
    "partition",
    "sample",
    "edit",
    "batch",
    "strategy",
]
PALETTE = ["#06655c", "#a94414", "#365c9c", "#70418d", "#785c07", "#8d375b"]


def measurements(run: Path) -> pd.DataFrame:
    data = pd.read_csv(io.BytesIO(read_bytes(run / "measurements.csv")), keep_default_na=False)
    require(
        set(
            GROUPS
            + [
                "seed",
                "trial",
                "time_ns",
                "status",
                "phase",
                "bytes",
                "peak_bytes",
                "bundle_bytes",
                "proof_bytes",
                "case",
            ]
        )
        <= set(data.columns),
        "unknown CSV schema",
    )
    for field in (
        "time_ns",
        "bytes",
        "peak_bytes",
        "bundle_bytes",
        "proof_bytes",
        "record_bytes",
        "manifest_bytes",
        "path_bytes",
        "hashes_recomputed",
        "maintenance_ns",
    ):
        data[field] = pd.to_numeric(data[field], errors="coerce")
    return data


def summarize(data: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    warm = data[(data.status == "ok") & (data.phase == "warm") & (data.time_ns > 0)].copy()
    warm["throughput"] = warm["bytes"] * 1e9 / (warm.time_ns * 1024**2)
    within = warm.groupby([*GROUPS, "seed"], as_index=False, dropna=False).agg(
        repetitions=("time_ns", "size"),
        median_ns=("time_ns", "median"),
        q1_ns=("time_ns", lambda v: v.quantile(0.25)),
        q3_ns=("time_ns", lambda v: v.quantile(0.75)),
        median_mib_s=("throughput", "median"),
        record_stream_bytes=("bytes", "median"),
        proof_bytes=("proof_bytes", "median"),
        bundle_bytes=("bundle_bytes", "median"),
        hashes=("hashes_recomputed", "median"),
        maintenance_ns=("maintenance_ns", "median"),
    )
    within["iqr_ns"] = within.q3_ns - within.q1_ns
    across = within.groupby(GROUPS, as_index=False, dropna=False).agg(
        seeds=("seed", "size"),
        median_ns=("median_ns", "median"),
        min_ns=("median_ns", "min"),
        max_ns=("median_ns", "max"),
        median_mib_s=("median_mib_s", "median"),
        record_stream_bytes=("record_stream_bytes", "median"),
        proof_bytes=("proof_bytes", "median"),
        bundle_bytes=("bundle_bytes", "median"),
        hashes=("hashes", "median"),
    )
    return within, across


def pairs(data: pd.DataFrame) -> pd.DataFrame:
    """Match directly on the same seed, trial, topology and edit before reducing."""
    rows = data[(data.phase == "warm") & (data.status == "ok") & (data.time_ns > 0)]
    keys = ["case", "nodes", "seed", "trial", "operation", "edit", "batch"]
    ratios = []
    for experiment, column, baseline, methods in [
        ("verification", "method", "flat", ["merkle"]),
        ("update", "method", "rebuild", ["indexed"]),
        ("representation", "representation", "networkx", ["csr", "coo", "tables"]),
    ]:
        subset = rows[rows.experiment == experiment]
        if subset.empty:
            continue
        pivot = subset.pivot(index=keys, columns=column, values="time_ns")
        for method in methods:
            if baseline in pivot and method in pivot:
                pair = (pivot[method] / pivot[baseline]).dropna().rename("time_ratio").reset_index()
                pair["comparison"] = f"{method}/{baseline}"
                ratios.append(pair)
    if not ratios:
        return pd.DataFrame(columns=[*keys, "time_ratio", "comparison"])
    return pd.concat(ratios, ignore_index=True)


def _figure(
    directory: Path,
    name: str,
    title: str,
    xlabel: str,
    ylabel: str,
    frame: pd.DataFrame,
    x: str,
    y: str,
    group: str,
) -> None:
    from matplotlib.figure import Figure
    from matplotlib.ticker import StrMethodFormatter

    fig = Figure(figsize=(8.2, 4.9), layout="constrained")
    ax = fig.subplots()
    ax.set_title(title, loc="left", fontsize=15, fontweight="bold", pad=16, color="#142b39")
    ax.set_xlabel(xlabel, labelpad=9)
    ax.set_ylabel(ylabel, labelpad=9)
    ax.grid(axis="y", color="#d7e0e3", linewidth=0.7)
    ax.spines[["right", "top"]].set_visible(False)
    if frame.empty:
        ax.text(0.5, 0.5, "No eligible measurements", ha="center", transform=ax.transAxes)
    else:
        for i, (label, part) in enumerate(frame.groupby(group)):
            values = part.groupby(x, as_index=False)[y].median().sort_values(x)
            ax.plot(
                values[x],
                values[y],
                color=PALETTE[i % len(PALETTE)],
                marker=("o", "s", "^", "D", "v", "X")[i % 6],
                linestyle=("-", "--", ":", "-.")[i % 4],
                label=str(label).replace("_", " "),
                markersize=7,
                linewidth=2,
            )
        ticks = sorted(set(frame[x]))
        if len(ticks) > 1 and min(ticks) > 0 and max(ticks) / min(ticks) >= 10:
            ax.set_xscale("log")
            ax.set_xticks(ticks)
            ax.minorticks_off()
            ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        if len(ticks) == 1:
            ax.set_xticks(ticks)
        if len(frame) > 1 and frame[y].min() > 0 and frame[y].max() / frame[y].min() > 50:
            ax.set_yscale("log")
        else:
            ax.set_ylim(bottom=0)
        ax.legend(frameon=False, loc="best", fontsize=9, ncol=2)
    for ext in ("png", "svg", "pdf"):
        buf = io.BytesIO()
        fig.savefig(buf, format=ext, dpi=170)
        publish(directory / f"{name}.{ext}", buf.getvalue(), replace=True)


def figures(run: Path, data: pd.DataFrame, across: pd.DataFrame) -> None:
    directory = run / "figures"
    time = across[
        (across.experiment.isin(["topology", "river", "demo"])) & (across.operation == "seal")
    ].copy()
    time["ms"] = time.median_ns / 1e6
    _figure(
        directory,
        "runtime",
        "Sealing time by topology",
        "Nodes",
        "Median time (ms)",
        time,
        "nodes",
        "ms",
        "family",
    )
    loads = across[(across.experiment == "representation") & (across.operation == "load_and_seal")]
    _figure(
        directory,
        "throughput",
        "Adapter import and sealing throughput",
        "Nodes",
        "Canonical MiB / second",
        loads,
        "nodes",
        "median_mib_s",
        "representation",
    )
    proofs = across[(across.experiment == "proof") & (across.operation == "verify_proof")]
    sizes = proofs.melt(
        id_vars=["leaves"],
        value_vars=["proof_bytes", "bundle_bytes"],
        var_name="payload",
        value_name="size",
    )
    _figure(
        directory,
        "proof-size",
        "Single-record verification payload",
        "Tree leaves",
        "Median size (bytes)",
        sizes,
        "leaves",
        "size",
        "payload",
    )
    mem = data[
        (data.phase == "memory")
        & (data.status == "ok")
        & (data.operation == "memory_seal")
        & (data.experiment.isin(["topology", "river", "demo"]))
    ].copy()
    mem["mib"] = mem.peak_bytes / 1024**2
    _figure(
        directory,
        "memory",
        "Peak Python allocation during sealing",
        "Nodes",
        "Traced peak (MiB)",
        mem,
        "nodes",
        "mib",
        "family",
    )
    updates = across[(across.experiment == "update") & (across.edit == "weight")].copy()
    updates["ms"] = updates.median_ns / 1e6
    largest = int(updates.nodes.max()) if not updates.empty else 0
    updates["count"] = pd.to_numeric(updates.batch)
    _figure(
        directory,
        "updates",
        f"Weight edits and re-signing at {largest:,} nodes",
        "Changed weights",
        "Median time (ms)",
        updates[updates.nodes == largest],
        "count",
        "ms",
        "method",
    )


def _observations(across: pd.DataFrame, matched: pd.DataFrame) -> list[str]:
    lines = []
    for exp, op in [
        ("topology", "seal"),
        ("density", "seal"),
        ("representation", "load_and_seal"),
        ("verification", "verify_full"),
        ("river", "seal"),
        ("real", "seal"),
    ]:
        selected = across[(across.experiment == exp) & (across.operation == op)]
        if selected.empty:
            continue
        rows = selected[selected.nodes == selected.nodes.max()]
        lines.extend(
            [
                "",
                f"### {exp.title()} · {op.replace('_', ' ')}",
                "",
                "| Input | Nodes | Edges | Record bytes | Seeds | Median ms | Seed range ms |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for r in rows.itertuples():
            label = {"representation": r.representation, "verification": r.method}.get(
                exp, r.family
            )
            span = f"{r.min_ns / 1e6:.3f}–{r.max_ns / 1e6:.3f}" if r.seeds > 1 else "one seed"
            lines.append(
                f"| {label} | {r.nodes:,} | {r.edges:,} | {r.record_stream_bytes:,.0f} | "
                f"{r.seeds} | {r.median_ns / 1e6:.3f} | {span} |"
            )
    subset = across[across.experiment == "proof"]
    if not subset.empty:
        subset = subset[subset.nodes == subset.nodes.max()]
        proof = subset[subset.operation == "verify_proof"]
        whole = subset[subset.operation == "verify_full"]
        if not proof.empty and not whole.empty:
            lines.extend(
                [
                    "",
                    "### One record and the complete graph",
                    "",
                    f"At {int(proof.leaves.max()):,} leaves, the median across sampled position summaries "
                    f"was {proof.median_ns.median() / 1e6:.3f} ms to verify one record and "
                    f"{whole.median_ns.median() / 1e6:.3f} ms for the full graph. The proof occupied "
                    f"{proof.proof_bytes.median():,.0f} bytes, or {proof.bundle_bytes.median():,.0f} "
                    "with the signed statement and separate expected record. The recipient also needs "
                    "an independently trusted public key. The flat baseline has no record proof.",
                ]
            )
    if not matched.empty:
        lines.extend(
            [
                "",
                "### Matched comparisons",
                "",
                "Each ratio divides the first method’s time by the second’s in the same trial. "
                "Values below one favor the first. The table uses the largest size per comparison.",
                "",
                "| Methods | Operation | Edit | Batch | Pairs | Median of seed medians |",
                "|---|---|---|---:|---:|---:|",
            ]
        )
        for (comparison, op, edit, batch), group in matched.groupby(
            ["comparison", "operation", "edit", "batch"]
        ):
            subset = group[group.nodes == group.nodes.max()]
            ratio = subset.groupby("seed").time_ratio.median().median()
            lines.append(
                f"| {comparison} | {op} | {edit or '—'} | {batch or '—'} | {len(subset)} | {ratio:.3f} |"
            )
    return lines


def report(run: Path) -> Document:
    data = measurements(run)
    within, across = summarize(data)
    matched = pairs(data)
    events = read_json(run / "completion.json")
    config = read_json(run / "config.json")
    env = read_json(run / "environment.json")
    for name, table in [
        ("summary", within),
        ("across-seeds", across),
        ("paired", matched),
        ("excluded", data[data.status != "ok"]),
    ]:
        publish(run / f"{name}.csv", table.to_csv(index=False).encode(), replace=True)
    figures(run, data, across)
    count = sum(e["status"] == "complete" for e in events)
    design = ", ".join(
        sorted({e["case"].split("-")[0] for e in events if e["status"] == "complete"})
    )
    noun = "configuration" if count == 1 else "configurations"
    repeats = "repetition" if config["repetitions"] == 1 else "repetitions"
    lines = [
        f"# GraphSeal · {config['profile']} profile · {design or 'no completed trials'}",
        "",
        f"Run `{env['run_id']}` started {env['created_utc']} on {env['os']} {env['architecture']} "
        f"with Python {env['python']}. {count} {noun} completed.",
        "",
        "Inputs are synthetic except for an explicitly selected local GraphML case, if listed. "
        "Only successful warm trials enter timing summaries. The first operation pass follows "
        "correctness checks and is labeled cold. Warm-ups are retained separately.",
        "",
        f"Each configuration requested {config['repetitions']} measured {repeats} per seed. "
        "Within-seed medians, quartiles, IQRs and counts appear in [summary.csv](summary.csv). "
        "The [across-seed table](across-seeds.csv) weights seed medians equally. "
        "Repeats of one input do not supply independent graphs. No confidence intervals are inferred.",
        *_observations(across, matched),
        "",
        "## Interpreting costs",
        "",
        "For n nodes, m edges and B encoded record bytes, comparison sorting takes "
        "O(n log n + m log m) comparisons with bounded label widths. Hashing visits O(B + n + m) "
        "bytes and internal nodes. An indexed path has O(log(n + m)) siblings. "
        "Indexed weight updates still scan identities and copy arrays. Position changes trigger a rebuild. "
        "Update timings include child signing and in-memory index maintenance. Fresh validation follows timing.",
        "",
        "End-to-end timing starts at native bytes in memory and includes parsing, validation, sealing "
        "and full verification. Disk I/O is excluded. Memory rows use tracemalloc separately and omit "
        "some native allocations. Lines join measured points only. See the CSV files for exact sizes.",
        "",
        "## Checks and exclusions",
        "",
    ]
    lines.extend(
        f"- {e['case']} · {e['status']} · {e.get('reason', '')}"
        for e in events
        if e["status"] != "complete"
    )
    for (status, reason), rows in data[data.status != "ok"].groupby(["status", "reason"]):
        lines.append(f"- {status} · {reason} · {len(rows)} rows")
    lines += ["", "## Figures", ""]
    for label, name in [
        ("Sealing runtime", "runtime"),
        ("Throughput", "throughput"),
        ("Proof bytes", "proof-size"),
        ("Traced memory", "memory"),
        ("Weight updates", "updates"),
    ]:
        lines.extend([f"![{label}](figures/{name}.png)", ""])
    publish(run / "report.md", ("\n".join(lines) + "\n").encode(), replace=True)
    return dict(
        code="report_created",
        report=str(run / "report.md"),
        completed=count,
        summary_rows=len(within),
        pairs=len(matched),
    )
