import pytest

from graphseal.models import Edge, Graph, Invalid, Node
from graphseal.river import river


def test_fixture():
    g = river()
    assert len(g.nodes) == 5 and len(g.edges) == 3
    assert g.edges[-1] == Edge("C", "D", attrs=(("length_m", 450),))
    assert Graph((Node(7), Node("7")), (Edge(7, 7),)).nodes[0].id == 7


@pytest.mark.parametrize(
    "factory",
    [
        lambda: Node(True),
        lambda: Node(2**63),
        lambda: Node("\ud800"),
        lambda: Node("bad", (("x", 1), ("x", None))),
        lambda: Node(1, (("x", float("nan")),)),
        lambda: Graph((Node(1), Node(1))),
        lambda: Graph(edges=(Edge(1, 2),)),
        lambda: Graph((Node(1),), (Edge(1, 1),), multigraph=True),
        lambda: Graph((Node(1), Node(2)), (Edge(1, 2), Edge(2, 1))),
        lambda: Graph((Node(1),), (Edge(1, 1, 0), Edge(1, 1, 0)), multigraph=True),
        lambda: Graph((Node(1),), (Edge(1, 1, 0),)),
        lambda: Graph(directed=1),
    ],
)
def test_rejected(factory):
    with pytest.raises(Invalid):
        factory()
