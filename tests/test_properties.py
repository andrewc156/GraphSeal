import pytest

pytest.importorskip("hypothesis")
from hypothesis import given
from hypothesis import strategies as st

from graphseal.adapters.native import from_native, to_native
from graphseal.canonical import canonicalize
from graphseal.models import Edge, Graph, Node
from graphseal.roots import graph_root

identifiers = st.integers(-(1 << 63), (1 << 63) - 1) | st.text(max_size=10)
scalars = identifiers | st.booleans() | st.none() | st.floats(allow_nan=False, allow_infinity=False)


@st.composite
def graphs(draw):
    ids = draw(st.lists(identifiers, max_size=12, unique=True))
    nodes = tuple(Node(i, (("v", draw(scalars)),)) for i in ids)
    multi = draw(st.booleans())
    edges = tuple(
        Edge(u, v, i if multi else None, (("w", draw(scalars)),))
        for i, (u, v) in enumerate(zip(ids, ids[1:], strict=False))
    )
    return Graph(nodes, edges, draw(st.booleans()), multi)


@given(graphs(), st.data())
def test_roundtrip(g, data):
    raw = to_native(g)
    for part in ("nodes", "edges"):
        raw[part] = list(data.draw(st.permutations(raw[part])))
    restored = from_native(raw)
    assert canonicalize(restored) == canonicalize(g)
    assert graph_root(restored) == graph_root(g)


@given(graphs())
def test_adapter_roundtrip(g):
    from graphseal.adapters.networkx_io import from_networkx, to_networkx
    from graphseal.adapters.tables import from_tables, to_tables

    assert graph_root(from_networkx(to_networkx(g))) == graph_root(g)
    assert graph_root(from_tables(to_tables(g))) == graph_root(g)
