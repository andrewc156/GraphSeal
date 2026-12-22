"""Read-only Streamlit viewer for local native snapshots and saved trials."""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any

import networkx as nx
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from graphseal import (
    Edge,
    Graph,
    Index,
    Invalid,
    Node,
    diff,
    prove,
    record_bytes,
    snapshot_id,
    verify_graph,
    verify_proof,
)
from graphseal.adapters.native import read_graph
from graphseal.canonical import ordered
from graphseal.io import read_json
from graphseal.manifest import validate_body
from graphseal.merkle import trace
from graphseal.models import ID, Document, Record
from graphseal.research.report import measurements
from graphseal.signatures import PublicKey, fingerprint, load_public

TEAL = "#06655c"
COPPER = "#a54211"
INK = "#153449"


def label(record: Record) -> str:
    def show(x: ID) -> str:
        return json.dumps(x, ensure_ascii=False)

    if isinstance(record, Node):
        return f"Node {show(record.id)}"
    key = "" if record.key is None else f" · key {show(record.key)}"
    return f"Edge {show(record.source)} → {show(record.target)}{key}"


def neighborhood(graph: Graph, center: ID) -> tuple[list[Node], list[Edge]]:
    """Bound the displayed sample even for hubs and parallel edges."""
    if len(graph.nodes) <= 30 and len(graph.edges) <= 60:
        return list(graph.nodes), list(graph.edges)
    ids = {center}
    edges = []
    for edge in graph.edges:
        if center in (edge.source, edge.target):
            ids.update((edge.source, edge.target))
            edges.append(edge)
            if len(ids) >= 30 or len(edges) >= 60:
                break
    return [node for node in graph.nodes if node.id in ids], edges


def river_chart(nodes: list[Node], edges: list[Edge], directed: bool) -> go.Figure:
    model = nx.Graph()
    model.add_nodes_from(n.id for n in nodes)
    model.add_edges_from((e.source, e.target) for e in edges)
    layout: dict[Any, Any]
    if set(model) == set("ABCDE"):
        layout = {"A": (-1, 1), "B": (1, 1), "C": (0, 0), "D": (0, -1), "E": (1.8, -0.35)}
    else:
        layout = nx.spring_layout(model, seed=17)
    fig = go.Figure()
    for edge in edges:
        x, y = layout[edge.source]
        u, v = layout[edge.target]
        length = dict(edge.attrs).get("length_m")
        if edge.source == edge.target:
            fig.add_annotation(x=x, y=y, text="↻", showarrow=False, xshift=24, yshift=8)
            continue
        fig.add_annotation(
            x=u,
            y=v,
            ax=x,
            ay=y,
            axref="x",
            ayref="y",
            xref="x",
            yref="y",
            text="",
            showarrow=True,
            arrowsize=1.1,
            arrowwidth=2.3,
            arrowhead=3 if directed else 0,
            arrowcolor=TEAL,
            standoff=19,
            startstandoff=19,
        )
        if length is not None:
            fig.add_annotation(
                x=(x + u) / 2,
                y=(y + v) / 2,
                text=f"{html.escape(str(length))} m",
                showarrow=False,
                xshift=32 if x >= u else -32,
                bgcolor="#ffffff",
                font=dict(color=INK, size=13),
            )
    for station in (False, True):
        group = [n for n in nodes if ("station" in dict(n.attrs)) == station]
        if not group:
            continue
        fig.add_trace(
            go.Scatter(
                x=[layout[n.id][0] for n in group],
                y=[layout[n.id][1] for n in group],
                text=[html.escape(str(n.id)) for n in group],
                mode="markers+text",
                textposition="middle center",
                textfont=dict(color="white", size=13),
                marker=dict(
                    size=36,
                    color=COPPER if station else TEAL,
                    symbol="square" if station else "circle",
                ),
                name="Station" if station else "Junction",
                hovertemplate="%{text}<extra></extra>",
            )
        )
        if station:
            for n in group:
                fig.add_annotation(
                    x=layout[n.id][0],
                    y=layout[n.id][1],
                    showarrow=False,
                    yshift=34,
                    text=html.escape(str(dict(n.attrs)["station"])),
                    borderpad=3,
                    font=dict(color="#74320f", size=12),
                    bgcolor="#fff0dc",
                )
    fig.update_layout(
        height=420,
        margin=dict(l=10, r=10, t=10, b=10),
        plot_bgcolor="#f4f8f7",
        legend=dict(orientation="h", y=-0.03),
        showlegend=True,
    )
    fig.update_xaxes(
        visible=False, range=[-1.5, 2.25] if set(model) == set("ABCDE") else [-1.3, 1.3]
    )
    fig.update_yaxes(visible=False, range=[-1.32, 1.53])
    return fig


def show_diff(before: Graph, after: Graph) -> None:
    changes = diff(before, after)
    rows = []
    for category, items in changes.items():
        for item in items:
            if isinstance(item, list):
                value = json.dumps(item, ensure_ascii=False)
                added = category.startswith("added")
                rows.append(
                    {
                        "Change": category.replace("_", " "),
                        "Record": item[0],
                        "Field": "identity",
                        "Before": "missing" if added else value,
                        "After": value if added else "missing",
                    }
                )
            else:
                rows.append(
                    {
                        "Change": category,
                        "Record": json.dumps(item.get("identity", "graph")),
                        "Field": item["field"],
                        "Before": json.dumps(item["before"]),
                        "After": json.dumps(item["after"]),
                    }
                )
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    else:
        st.info("No differences between these sources.")


def proof_panel(index: Index, statement: Document, key: PublicKey, record: Record) -> None:
    proof = prove(index, statement, key, record)
    checked = verify_proof(proof, statement, key, record)
    checked.check()
    st.success(checked.claim)
    st.caption(
        "The expected record comes from the selected graph. The proof discloses this record, "
        "its position and sibling hashes. Other neighbors remain unchecked."
    )
    hashes = trace(
        record_bytes(record),
        proof["leaf_index"],
        proof["tree_size"],
        [bytes.fromhex(x) for x in proof["siblings"]],
    )
    st.dataframe(
        [
            {
                "Step": "Leaf" if i == 0 else f"Parent {i}",
                "Sibling": proof["siblings"][i - 1] if i else "—",
                "Digest": h.hex(),
            }
            for i, h in enumerate(hashes)
        ],
        hide_index=True,
        width="stretch",
    )
    st.text("Computed tree root")
    st.code(hashes[-1].hex())
    st.text(
        "Signed tree root · match"
        if hashes[-1].hex() == statement["body"]["descriptor"]["tree_root"]
        else "Signed tree root · mismatch"
    )
    st.code(statement["body"]["descriptor"]["tree_root"])


def snapshot(directory: Path, key_path: Path | None) -> None:
    statement = read_json(directory / "seal.json")
    body = validate_body(statement["body"])
    sid = snapshot_id(statement)
    graph = read_graph(directory / "original.json")
    d = body["descriptor"]
    st.subheader("Snapshot overview")
    st.text(f"{body['dataset_id']}  ·  Revision {body['revision']}  ·  {body['created_utc']}")
    cols = st.columns(4)
    for col, title, value in zip(
        cols,
        ["Nodes", "Edges", "Direction", "Multiplicity"],
        [
            d["node_count"],
            d["edge_count"],
            "Directed" if d["directed"] else "Undirected",
            "Keyed" if d["multigraph"] else "Simple",
        ],
        strict=True,
    ):
        col.metric(title, value)
    for title, value in [
        ("Snapshot ID", sid),
        ("Graph root", body["graph_root"]),
        ("Claimed signer fingerprint", body["signer_key_id"]),
    ]:
        st.caption(title)
        st.code(value, language=None)
    key = None
    if key_path:
        key = load_public(key_path)
        st.text("Selected trusted fingerprint " + fingerprint(key))
    elif (directory / "public.pem").is_file():
        bundled = load_public(directory / "public.pem")
        st.caption("Local example key · " + fingerprint(bundled))
        if st.checkbox(
            "Use this key for local demonstration checks only",
            key=f"trust-{sid}-{fingerprint(bundled)}",
        ):
            key = bundled
    checked = verify_graph(graph, statement, key) if key is not None else None
    if checked:
        st.write(
            f"Signature **{checked.signature}** · Manifest **{checked.manifest}** · "
            f"Full graph **{checked.graph}**"
        )
        if not checked.ok:
            st.error(checked.claim)
    else:
        st.info(
            "Signature, manifest, full graph and inclusion unchecked. Select a trusted key to verify."
        )
    st.divider()
    st.subheader("Graph explorer")
    records = ordered(graph)
    if records:
        center = graph.nodes[0].id
        if len(graph.nodes) > 30 or len(graph.edges) > 60:
            st.caption("Sample · one incident neighborhood, up to 30 nodes and 60 edges")
            center = graph.nodes[
                int(st.number_input("Center node row", 0, len(graph.nodes) - 1, 0))
            ].id
        nodes, edges = neighborhood(graph, center)
        shown = {n.id for n in nodes}
        choices = [
            i
            for i, r in enumerate(records)
            if (isinstance(r, Node) and r.id in shown)
            or (isinstance(r, Edge) and r.source in shown and r.target in shown)
        ]
        st.plotly_chart(river_chart(nodes, edges, graph.directed), width="stretch")
        row = st.selectbox(
            "Canonical record",
            choices[:90],
            format_func=lambda i: label(records[i]),
            index=min(7, len(choices) - 1),
        )
        record = records[row]
        encoded = record_bytes(record)
        st.caption(f"Leaf {row} of {len(records)} (zero based) · {len(encoded)} UTF-8 bytes")
        st.code(encoded.decode(), language="json")
        with st.expander("Canonical bytes in hexadecimal"):
            st.code(encoded.hex())
        st.subheader("Inclusion proof")
        if key and checked and checked.ok:
            proof_panel(Index.build(graph, statement, key), statement, key, record)
        else:
            st.info("Inclusion unchecked. Verify the source first.")
    else:
        st.info("Empty tree. No membership proof is possible.")
    if (directory / "edited.json").is_file():
        st.divider()
        st.subheader("Snapshot diff")
        other = read_graph(directory / "edited.json")
        state = verify_graph(other, statement, key).graph if key else "not_checked"
        st.caption(
            f"Original against seal · {checked.graph if checked else 'not_checked'}   /   "
            f"Edited against the same seal · {state}"
        )
        show_diff(graph, other)


def benchmarks(runs: list[Path]) -> None:
    st.subheader("Benchmark measurements")
    if not runs:
        st.info("No trial data yet. Generate a quick run from the terminal.")
        st.code("graphseal benchmark --profile quick --out runs/quick")
        return
    selected = st.selectbox("Run", runs, format_func=lambda p: p.name)
    data = measurements(selected)
    st.caption(
        "Successful warm trials only. Each point summarizes repetitions within one seed. "
        "Synthetic inputs unless labeled local_graphml."
    )
    rows = data[(data.status == "ok") & (data.phase == "warm")].copy()
    for col, (field, title) in zip(
        st.columns(5),
        [
            ("family", "Topology"),
            ("representation", "Input"),
            ("operation", "Operation"),
            ("nodes", "Nodes"),
            ("seed", "Seed"),
        ],
        strict=True,
    ):
        opts = sorted(rows[field].unique())
        chosen = col.multiselect(title, opts)
        if chosen:
            rows = rows[rows[field].isin(chosen)]
    if rows.empty:
        st.info("No successful warm trials match these filters.")
        return
    keys = [
        "case",
        "family",
        "nodes",
        "operation",
        "representation",
        "method",
        "seed",
        "partition",
        "sample",
        "edit",
        "batch",
    ]
    stats = rows.groupby(keys, as_index=False, dropna=False).time_ns.median()
    stats["Median time (ms)"] = stats.time_ns / 1e6
    chart = px.scatter(
        stats,
        x="nodes",
        y="Median time (ms)",
        color="operation",
        symbol="representation",
        hover_data=keys,
        labels={"nodes": "Nodes", "operation": "Operation", "representation": "Input"},
        log_y=True,
        color_discrete_sequence=[TEAL, COPPER, "#504b98", "#287093", "#924966"],
    )
    st.plotly_chart(chart, width="stretch")
    st.download_button(
        "Download filtered CSV", rows.to_csv(index=False).encode(), "graphseal.csv", "text/csv"
    )
    st.dataframe(rows, hide_index=True, width="stretch")


def render(root: Path, key_path: Path | None = None) -> None:
    st.set_page_config(page_title="GraphSeal · local snapshots", layout="wide")
    st.title("GraphSeal")
    st.caption(
        "Local, read-only viewer · A signature cannot establish freshness, data quality or key ownership. "
        "A proof checks one record and cannot establish a complete neighborhood."
    )
    directories = [root, *sorted(p for p in root.glob("*") if p.is_dir() and not p.is_symlink())]
    snapshots = [
        p for p in directories if (p / "original.json").is_file() and (p / "seal.json").is_file()
    ]
    trials = [
        p
        for p in directories
        if (p / "measurements.csv").is_file() and (p / "completion.json").is_file()
    ]
    first, second = st.tabs(["Snapshots", "Benchmarks"])
    with first:
        if snapshots:
            try:
                snapshot(
                    st.selectbox("Snapshot folder", snapshots, format_func=lambda p: p.name),
                    key_path,
                )
            except (OSError, Invalid, KeyError, TypeError) as exc:
                st.error(f"Snapshot unavailable or malformed · {type(exc).__name__}")
        else:
            st.info("No local snapshot found. Generate the river example from the terminal.")
            st.code("graphseal demo --out runs/demo")
    with second:
        try:
            benchmarks(trials)
        except (OSError, ValueError, KeyError) as exc:
            st.error(f"Run unavailable or malformed · {type(exc).__name__}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    parser.add_argument("--public-key", type=Path)
    args, _ = parser.parse_known_args(sys.argv[1:])
    render(args.runs, args.public_key)
