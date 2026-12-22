from dataclasses import replace
from pathlib import Path

import pytest

from graphseal import Edge, Graph, Invalid, Node, graph_root
from graphseal.adapters.graphml import read_graphml
from graphseal.adapters.native import from_native, to_native
from graphseal.adapters.networkx_io import from_networkx, to_networkx
from graphseal.adapters.tables import from_tables, read_tables, to_tables, write_tables
from graphseal.io import read_json
from graphseal.river import river

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize("directed", [True, False])
@pytest.mark.parametrize("multi", [True, False])
def test_fidelity(tmp_path, directed, multi):
    nodes = (Node(7, (("node_for_adding", None),)), Node("7"), Node("isolate"))
    edges = (
        Edge(7, "7", "a" if multi else None, (("key", False),)),
        Edge("7", "7", 0 if multi else None),
    )
    if multi:
        edges += (Edge(7, "7", 1),)
    graph = Graph(nodes, edges, directed, multi, (("note", "a,\nb"),))
    nxg = to_networkx(graph)
    copy = from_networkx(nxg)
    assert graph_root(copy) == graph_root(graph)
    nxg.nodes[7]["x"] = True
    assert graph_root(copy) == graph_root(graph)
    write_tables(tmp_path, graph)
    assert graph_root(read_tables(tmp_path)) == graph_root(graph)
    tables = to_tables(graph)
    tables.nodes.reverse()
    tables.edges.reverse()
    assert graph_root(from_tables(tables)) == graph_root(graph)
    tables.nodes[0][0] = 7
    with pytest.raises(Invalid):
        from_tables(tables)


def test_invalid_native():
    raw = to_native(river())
    for edit in (
        {"nodes": raw["edges"]},
        {"edges": raw["nodes"]},
        {"directed": 1},
        {"multigraph": True},
        {"nodes": []},
        {"format": "new"},
        {"future": 1},
        {"edges": raw["edges"] * 2},
    ):
        with pytest.raises(Invalid):
            from_native(raw | edit)


def test_graphml(tmp_path):
    fixture = EXAMPLES / "river.graphml"
    mapping = read_json(EXAMPLES / "mapping.json")
    assert graph_root(read_graphml(fixture, mapping)) == graph_root(river())
    for old, new in [
        ('<node id="D"/>', '<node id="A"/>'),
        ("450", "1.2"),
        ('key="m"', 'key="s"'),
        ('attr.type="long"/>', 'attr.type="long"><default>1</default></key>'),
        ("<edge source", '<edge id="1" source'),
        ("directed", "mixed"),
        ('<node id="B"/>', '<node id="B"><port/></node>'),
        ("<graphml", "<!DOCTYPE graphml><graphml"),
    ]:
        path = tmp_path / "bad.graphml"
        path.write_text(fixture.read_text().replace(old, new))
        with pytest.raises(Invalid):
            read_graphml(path, mapping)


def test_keyed_graphml(tmp_path):
    path = tmp_path / "a.graphml"
    path.write_text("""<graphml xmlns="http://graphml.graphdrawing.org/xmlns">
    <key id="a" for="graph" attr.name="g" attr.type="boolean"/>
    <key id="w" for="edge" attr.name="weight" attr.type="double"/>
    <graph edgedefault="undirected"><data key="a">true</data>
    <node id="7"/><edge id="7" source="7" target="7"><data key="w">-0.0</data></edge>
    </graph></graphml>""")
    graph = read_graphml(
        path, dict(multigraph=True, key_type="str", id_type="int", fields={"w": "x"})
    )
    assert graph_root(graph) == graph_root(
        Graph((Node(7),), (Edge(7, 7, "7", (("x", -0.0),)),), False, True, (("g", True),))
    )


@pytest.mark.parametrize("layout", ["coo", "csr"])
@pytest.mark.parametrize("directed", [True, False])
def test_sparse(layout, directed):
    pytest.importorskip("scipy")
    from graphseal.adapters.sparse import from_sparse, to_sparse

    g = Graph(
        (Node(1), Node("q"), Node(2)),
        (
            Edge("q", 1, attrs=(("weight", -0.0), ("remark", "x"))),
            Edge(1, 1, attrs=(("weight", 1.5),)),
        ),
        directed,
        False,
        (("note", 1),),
    )
    data = to_sparse(g, layout=layout)
    assert graph_root(from_sparse(data)) == graph_root(g)
    assert graph_root(from_sparse(replace(data, mask=None, presence="stored"))) == graph_root(g)
    for wrong in [
        dict(mask=None),
        dict(nodes=g.nodes[:2]),
        dict(nodes=(Node(1),) * 3),
        dict(multigraph=True),
    ]:
        with pytest.raises(Invalid):
            from_sparse(replace(data, **wrong))
    assert graph_root(from_sparse(to_sparse(Graph(), layout=layout))) == graph_root(Graph())
    assert graph_root(from_sparse(to_sparse(river(), weight=None, layout=layout))) == graph_root(
        river()
    )
    if layout == "coo":
        from scipy.sparse import coo_array

        a = data.matrix
        rev = coo_array((a.data[::-1], (a.row[::-1], a.col[::-1])), shape=a.shape)
        assert graph_root(from_sparse(replace(data, matrix=rev))) == graph_root(g)


def test_ambiguous_sparse():
    np = pytest.importorskip("numpy")
    s = pytest.importorskip("scipy.sparse")
    from graphseal.adapters.networkx_io import convert
    from graphseal.adapters.sparse import SparseInput, from_sparse, to_sparse

    nodes = (Node(1), Node(2))
    mask = s.coo_array(([1], ([0], [1])), shape=(2, 2))
    empty = s.coo_array((2, 2), dtype=np.int64)
    data = SparseInput(empty, nodes, True, "weight", mask)
    assert from_sparse(data).edges == (Edge(1, 2, attrs=(("weight", 0),)),)
    assert graph_root(from_sparse(data)) != graph_root(Graph(nodes, directed=True))
    for bad in (
        replace(data, directed=False),
        replace(data, matrix=mask, mask=empty),
        replace(data, matrix=s.coo_array(([1, 2], ([0, 0], [1, 1])), shape=(2, 2))),
        replace(data, matrix=s.csr_array(([1, 2], [1, 1], [0, 2, 2]), shape=(2, 2))),
        replace(
            data, directed=False, matrix=s.coo_array([[0, 1], [2, 0]]), mask=None, presence="stored"
        ),
    ):
        with pytest.raises(Invalid):
            from_sparse(bad)
    for g in [
        Graph(multigraph=True),
        river(),
        Graph(nodes, (Edge(1, 1, attrs=(("weight", 1),)), Edge(1, 2, attrs=(("weight", 1.0),)))),
    ]:
        with pytest.raises(Invalid):
            to_sparse(g)
    for a in (np.int32(1), np.uint64(2**63 - 1), np.float32(1.25), np.bool_(True), np.str_("a")):
        assert convert(a) == a.item() and type(convert(a)) is type(a.item())
    for a in (np.uint64(2**63), np.datetime64("2021"), np.complex128(1), np.float64(np.nan)):
        with pytest.raises(Invalid):
            convert(a)
