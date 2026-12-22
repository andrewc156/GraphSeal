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


def synthetic_river(n: int = 124_000, seed: int = 17, *, disconnected: bool = False) -> Graph:
    """Orient children to binary-heap parents, optionally starting a second basin."""
    from random import Random

    from .models import MAX_RECORDS, require

    require(3 <= n <= MAX_RECORDS // 2, "invalid river size")
    rng = Random(seed)
    labels = [f"R{i:08d}" for i in range(n)]
    nodes = tuple(
        Node(label, (("station", f"ST-{i:08d}"),) if i % 23 == 0 else ())
        for i, label in enumerate(labels)
    )
    split = n * 3 // 4 if disconnected else n
    edges = []
    for i, label in enumerate(labels):
        start = 0 if i < split else split
        if i > start:
            parent = start + (i - start - 1) // 2
            edges.append(
                Edge(label, labels[parent], attrs=(("length_m", rng.randrange(100, 1000)),))
            )
    return Graph(nodes, tuple(edges), directed=True)


def provenance(
    source_snapshot_id: str, settings: dict[str, str | int | bool], version: str
) -> dict[str, object]:
    from .io import hex_bytes, jcs
    from .models import require, text

    hex_bytes(source_snapshot_id)
    require(bool(text(version)), "missing transformation version")
    jcs(settings)
    return dict(
        source_snapshot_id=source_snapshot_id,
        compression_settings=dict(settings),
        transformation_version=version,
    )
