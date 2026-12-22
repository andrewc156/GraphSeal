"""Sparse structural presence and exact scalar weights for simple graphs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from scipy import sparse

from ..canonical import encode
from ..models import MAX_RECORDS, Attributes, Edge, Graph, Invalid, Node, Scalar, require, text
from .networkx_io import convert

type Coord = tuple[int, int]


@dataclass(frozen=True)
class SparseInput:
    matrix: Any
    nodes: tuple[Node, ...]
    directed: bool
    weight: str | None
    mask: Any | None = None
    presence: Literal["mask", "stored"] = "mask"
    attrs: Attributes = ()
    sidecar: dict[Coord, Attributes] | None = None
    multigraph: bool = False


def _entries(matrix: Any, n: int) -> dict[Coord, Scalar]:
    require(sparse.issparse(matrix) and matrix.format in ("coo", "csr"), "expected CSR or COO")
    require(matrix.shape == (n, n), "shape and node order disagree")
    require(matrix.dtype.kind in "iufb" and matrix.dtype.itemsize <= 8, "unsupported sparse dtype")
    require(len(matrix.data) <= MAX_RECORDS * 2 and matrix.data.ndim == 1, "invalid sparse size")
    if matrix.format == "csr":
        p = matrix.indptr
        require(
            p.ndim == 1
            and p.dtype.kind in "iu"
            and len(p) == n + 1
            and p[0] == 0
            and p[-1] == len(matrix.indices) == len(matrix.data)
            and bool(np.all(p[:-1] <= p[1:])),
            "invalid CSR offsets",
        )
        rows = (i for i in range(n) for _ in range(int(p[i]), int(p[i + 1])))
        cols = matrix.indices
    else:
        require(
            len(matrix.row) == len(matrix.col) == len(matrix.data)
            and matrix.row.ndim == 1
            and matrix.row.dtype.kind in "iu",
            "invalid COO coordinates",
        )
        rows = iter(matrix.row)
        cols = matrix.col
    require(cols.ndim == 1 and cols.dtype.kind in "iu", "invalid column indices")
    entries: dict[Coord, Scalar] = {}
    for row, col, value in zip(rows, cols, matrix.data, strict=True):
        pos = int(row), int(col)
        require(0 <= pos[0] < n and 0 <= pos[1] < n, "coordinate out of range")
        require(pos not in entries, "duplicate sparse coordinate before summation")
        entries[pos] = convert(value)
    return entries


def from_sparse(data: SparseInput) -> Graph:
    require(type(data.directed) is bool, "invalid direction flag")
    require(data.multigraph is False, "multigraph projections lose keys")
    require(data.presence in ("mask", "stored"), "unknown presence convention")
    require(
        type(data.nodes) is tuple
        and len(data.nodes) <= MAX_RECORDS
        and all(type(v) is Node for v in data.nodes),
        "expected ordered nodes",
    )
    n = len(data.nodes)
    require(len({v.id for v in data.nodes}) == n, "node map must be bijective")
    if data.weight is not None:
        text(data.weight)
    values = _entries(data.matrix, n)
    if data.presence == "mask":
        require(data.mask is not None, "structural mask required")
        mask = _entries(data.mask, n)
        require(all(v == 1 for v in mask.values()), "mask entries must be one")
        require(values.keys() <= mask.keys(), "stored value outside structural mask")
        coords = mask.keys()
    else:
        require(data.mask is None, "conflicting presence conventions")
        coords = values.keys()
    zero = convert(data.matrix.dtype.type(0))
    side = data.sidecar if data.sidecar is not None else {}
    require(type(side) is dict and side.keys() <= coords, "sidecar outside edge set")
    require(
        all(type(c) is tuple and len(c) == 2 and all(type(i) is int for i in c) for c in side),
        "invalid sidecar coordinates",
    )
    require(
        n + len(coords) <= (MAX_RECORDS if data.directed else 2 * MAX_RECORDS - n),
        "too many coordinates",
    )
    edges = []
    for i, j in coords:
        value = values.get((i, j), zero)
        if not data.directed:
            require(
                (j, i) in coords and encode(value) == encode(values.get((j, i), zero)),
                "asymmetric presence or weight",
            )
            if i > j:
                require((i, j) not in side, "undirected sidecar belongs in upper triangle")
                continue
        attrs = side.get((i, j), ())
        require(type(attrs) is tuple, "invalid edge sidecar")
        if data.weight is None:
            require(value == 1, "unweighted entries must be one")
        else:
            require(type(value) in (int, float), "expected numeric weight")
            attrs = (*attrs, (data.weight, value))
        edges.append(Edge(data.nodes[i].id, data.nodes[j].id, attrs=attrs))
    return Graph(data.nodes, tuple(edges), data.directed, False, data.attrs)


def to_sparse(
    graph: Graph, *, weight: str | None = "weight", layout: Literal["csr", "coo"] = "csr"
) -> SparseInput:
    require(not graph.multigraph, "multigraph projections lose keys")
    require(layout in ("csr", "coo"), "expected CSR or COO")
    if weight is not None:
        text(weight)
    n = len(graph.nodes)
    order = {v.id: i for i, v in enumerate(graph.nodes)}
    rows: list[int] = []
    cols: list[int] = []
    values: list[int | float] = []
    side: dict[Coord, Attributes] = {}
    for edge in graph.edges:
        i, j = order[edge.source], order[edge.target]
        if not graph.directed and i > j:
            i, j = j, i
        attrs = dict(edge.attrs)
        v = 1 if weight is None else attrs.pop(weight, None)
        if not isinstance(v, int | float) or isinstance(v, bool):
            raise Invalid("missing or nonnumeric weight")
        require(not values or type(v) is type(values[0]), "mixed weight types would lose identity")
        if attrs:
            side[i, j] = tuple(attrs.items())
        rows.append(i)
        cols.append(j)
        values.append(v)
        if not graph.directed and i != j:
            rows.append(j)
            cols.append(i)
            values.append(v)
    dtype = np.float64 if values and type(values[0]) is float else np.int64
    matrix = sparse.coo_array((np.asarray(values, dtype=dtype), (rows, cols)), shape=(n, n))
    mask = sparse.coo_array((np.ones(len(rows), dtype=bool), (rows, cols)), shape=(n, n))
    return SparseInput(
        matrix.asformat(layout),
        graph.nodes,
        graph.directed,
        weight,
        mask.asformat(layout),
        attrs=graph.attrs,
        sidecar=side,
    )
