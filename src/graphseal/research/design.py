"""Deterministic, matched designs. No Cartesian product across experiments."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, replace
from importlib.resources import files
from pathlib import Path

import networkx as nx

from ..io import fields, read_json, uint
from ..models import MAX_RECORDS, Document, Edge, Graph, Node, require
from ..river import river, synthetic_river


@dataclass(frozen=True)
class Case:
    experiment: str
    family: str
    n: int
    m: int
    seed: int

    @property
    def name(self) -> str:
        return f"{self.experiment}-{self.family}-{self.n}-{self.m}-{self.seed}"


def configuration(profile: str, path: Path | None = None) -> Document:
    require(profile in ("quick", "standard", "full"), "unknown profile")
    raw = (
        read_json(path)
        if path
        else json.loads(files(__package__).joinpath(f"configs/{profile}.json").read_bytes())
    )
    c = fields(
        raw,
        "profile sizes seeds warmups repetitions memory_mb timeout_s river_nodes disconnected "
        "experiments batches",
        "configuration",
    )
    require(c["profile"] == profile, "profile does not match configuration")
    for name, minimum in [("sizes", 3), ("seeds", 0), ("batches", 1)]:
        values = c[name]
        require(type(values) is list and 0 < len(values) <= 100, "invalid configuration list")
        for value in values:
            uint(value, minimum)
        require(len(set(values)) == len(values), "repeated profile parameter")
    require(type(c["disconnected"]) is bool, "invalid disconnected flag")
    n = uint(c["river_nodes"])
    require(n == 0 or n >= 3, "river_nodes must be 0 or at least 3")
    require(
        uint(c["warmups"]) <= 100 and uint(c["repetitions"], 1) <= 1000, "invalid repetition count"
    )
    uint(c["memory_mb"], 1)
    uint(c["timeout_s"], 1)
    experiments = c["experiments"]
    allowed = {
        "demo",
        "topology",
        "density",
        "representation",
        "verification",
        "proof",
        "update",
        "river",
    }
    require(
        type(experiments) is list
        and bool(experiments)
        and all(type(v) is str and v in allowed for v in experiments)
        and len(set(experiments)) == len(experiments),
        "invalid experiments",
    )
    return c


def cases(config: Document) -> list[Case]:
    result = []
    for seed in config["seeds"]:
        for exp in config["experiments"]:
            if exp == "demo":
                result.append(Case(exp, "tiny_river", 5, 3, seed))
            elif exp == "river":
                n = config["river_nodes"]
                if n:
                    result.append(
                        Case(exp, "synthetic_river", n, n - 1 - int(config["disconnected"]), seed)
                    )
            else:
                for n in config["sizes"]:
                    if exp == "topology":
                        result.extend(
                            Case(exp, family, n, n - 1, seed)
                            for family in ("path", "star", "random_tree")
                        )
                    elif exp == "density":
                        result.extend(Case(exp, "gnm", n, d * n, seed) for d in (2, 5, 10))
                    else:
                        result.append(Case(exp, "random_tree", n, n - 1, seed))
    return result


def preflight(case: Case, memory_mb: int, available: int) -> str | None:
    if case.n + case.m > MAX_RECORDS:
        return "record limit exceeded"
    if case.m > case.n * (case.n - 1) // 2 and case.family == "gnm":
        return "infeasible simple edge count"
    estimate = 128 * 1024**2 + 4608 * (case.n + case.m)
    if estimate > min(memory_mb * 1024**2, available * 0.85):
        return "estimated working set exceeds budget or available memory"
    return None


def generate(case: Case, disconnected: bool = False) -> Graph:
    n = case.n
    if case.family == "tiny_river":
        return river()
    if case.family == "synthetic_river":
        return synthetic_river(n, case.seed, disconnected=disconnected)
    rng = random.Random(case.seed)
    labels = [f"N{i:08d}" for i in range(n)]
    rng.shuffle(labels)
    if case.family == "path":
        topology = nx.path_graph(n)
    elif case.family == "star":
        topology = nx.star_graph(n - 1)
    elif case.family == "gnm":
        topology = nx.gnm_random_graph(n, case.m, seed=case.seed)
    else:
        topology = nx.from_prufer_sequence([rng.randrange(n) for _ in range(n - 2)])
    return Graph(
        tuple(Node(s) for s in labels),
        tuple(
            Edge(labels[u], labels[v], attrs=(("weight", 100 + i % 900),))
            for i, (u, v) in enumerate(topology.edges)
        ),
    )


def stats(graph: Graph) -> Document:
    n, m = len(graph.nodes), len(graph.edges)
    topology = nx.Graph()
    topology.add_nodes_from(node.id for node in graph.nodes)
    topology.add_edges_from((edge.source, edge.target) for edge in graph.edges)
    degrees = dict.fromkeys(topology, 0)
    for edge in graph.edges:
        degrees[edge.source] += 1
        degrees[edge.target] += 1
    return dict(
        nodes=n,
        edges=m,
        leaves=n + m,
        degree_min=min(degrees.values(), default=0),
        degree_max=max(degrees.values(), default=0),
        degree_mean=2 * m / n if n else 0,
        components=nx.number_connected_components(topology),
        density=(1 if graph.directed else 2) * m / (n * (n - 1)) if n > 1 else 0,
    )


def edit(graph: Graph, kind: str, batch: int, seed: int) -> Graph | None:
    """Each batch starts from the same immutable tree. Insert distinct non-loop edges."""
    rng = random.Random(seed)
    edges = list(graph.edges)
    if kind == "insert":
        n = len(graph.nodes)
        if batch > n * (n - 1) // 2 - len(edges):
            return None
        seen = {frozenset((e.source, e.target)) for e in edges}
        for i in range(batch):
            while True:
                u, v = rng.sample(graph.nodes, 2)
                key = frozenset((u.id, v.id))
                if key not in seen:
                    break
            seen.add(key)
            edges.append(Edge(u.id, v.id, attrs=(("weight", 100 + i % 900),)))
    else:
        if batch > len(edges):
            return None
        for i in sorted(rng.sample(range(len(edges)), batch), reverse=True):
            if kind == "delete":
                edges.pop(i)
            else:
                edges[i] = replace(edges[i], attrs=(("weight", 1000 + i),))
    return replace(graph, edges=tuple(edges))
