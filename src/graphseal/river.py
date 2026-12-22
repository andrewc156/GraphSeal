"""Public synthetic RiverNets fixtures."""

from .models import Edge, Graph, Node


def river(length: int = 450) -> Graph:
    return Graph(
        nodes=(
            Node("A", (("station", "S-01"),)),
            Node("B"),
            Node("C", (("station", "S-17"),)),
            Node("D"),
            Node("E", (("station", "S-22"),)),
        ),
        edges=tuple(
            Edge(u, v, attrs=(("length_m", m),))
            for u, v, m in (("A", "C", 320), ("B", "C", 280), ("C", "D", length))
        ),
        directed=True,
    )
