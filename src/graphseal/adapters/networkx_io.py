"""Copy NetworkX graphs without using keyword attributes or implicit endpoints."""

from __future__ import annotations

from typing import Any

import networkx as nx

from ..models import (
    MAX_RECORDS,
    Attributes,
    Edge,
    Graph,
    Invalid,
    Node,
    Scalar,
    identifier,
    require,
    scalar,
    text,
)


def convert(value: Any) -> Scalar:
    if type(value).__module__.split(".")[0] == "numpy":
        import numpy as np

        if isinstance(value, np.bool_):
            return bool(value)
        if isinstance(value, np.integer) and value.dtype.kind in "iu":
            return scalar(int(value))
        if isinstance(value, np.floating) and value.dtype.itemsize <= 8:
            return scalar(float(value))
        if isinstance(value, np.str_):
            return text(str(value))
        raise Invalid("unsupported or lossy NumPy scalar conversion")
    return scalar(value)


def _attrs(raw: dict[Any, Any]) -> Attributes:
    return tuple((text(k), convert(v)) for k, v in raw.items())


def from_networkx(graph: nx.Graph) -> Graph:
    require(isinstance(graph, nx.Graph), "expected NetworkX graph")
    require(len(graph) + graph.number_of_edges() <= MAX_RECORDS, "too many records")
    nodes = tuple(Node(identifier(convert(u)), _attrs(a)) for u, a in graph.nodes(data=True))
    if graph.is_multigraph():
        edges = tuple(
            Edge(identifier(convert(u)), identifier(convert(v)), identifier(convert(k)), _attrs(a))
            for u, v, k, a in graph.edges(keys=True, data=True)
        )
    else:
        edges = tuple(
            Edge(identifier(convert(u)), identifier(convert(v)), None, _attrs(a))
            for u, v, a in graph.edges(data=True)
        )
    return Graph(nodes, edges, graph.is_directed(), graph.is_multigraph(), _attrs(graph.graph))


def to_networkx(graph: Graph) -> nx.Graph:
    classes = {
        (False, False): nx.Graph,
        (False, True): nx.MultiGraph,
        (True, False): nx.DiGraph,
        (True, True): nx.MultiDiGraph,
    }
    result = classes[graph.directed, graph.multigraph]()
    result.graph.update(graph.attrs)
    for node in graph.nodes:
        result.add_node(node.id)
        result.nodes[node.id].update(node.attrs)
    for edge in graph.edges:
        u, v = edge.source, edge.target
        if edge.key is None:
            result.add_edge(u, v)
            result[u][v].update(edge.attrs)
        else:
            result.add_edge(u, v, key=edge.key)
            result[u][v][edge.key].update(edge.attrs)
    return result
