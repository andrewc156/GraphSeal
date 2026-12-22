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


@given(graphs(), scalars)
def test_attribute_updates_preserve_typed_values(g, value):
    from dataclasses import replace

    from graphseal import Index, prepare_update, seal
    from graphseal.signatures import PrivateKey

    key = PrivateKey.generate()
    base = Index.build(g, seal(g, key, "properties"), key.public_key())
    edited = replace(g, nodes=tuple(Node(n.id, (("v", value),)) for n in reversed(g.nodes)))
    candidate = prepare_update(base, edited)
    assert candidate.strategy == "incremental"
    assert candidate.graph_root == graph_root(edited)


@given(graphs())
def test_sparse_roundtrip(g):
    from dataclasses import replace

    pytest.importorskip("scipy")
    from graphseal.adapters.sparse import from_sparse, to_sparse

    simple = replace(g, multigraph=False, edges=tuple(replace(e, key=None) for e in g.edges))
    for layout in ("coo", "csr"):
        assert graph_root(from_sparse(to_sparse(simple, weight=None, layout=layout))) == graph_root(
            simple
        )


@given(graphs())
def test_jcs_on_restricted_graph_domain(g):
    import json

    from graphseal.io import jcs

    native = to_native(g)
    assert (
        jcs(native)
        == json.dumps(native, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    )
