from pathlib import Path
from typing import Any

from ..canonical import decode_attrs, encode_attrs, parse_record, wire
from ..io import array, fields, read_json, write_json
from ..models import MAX_RECORDS, Document, Edge, Graph, Node, require

FORMAT = "graphseal-native-v1"


def to_native(graph: Graph) -> Document:
    return dict(
        format=FORMAT,
        directed=graph.directed,
        multigraph=graph.multigraph,
        attributes=encode_attrs(graph.attrs),
        nodes=[wire(n) for n in graph.nodes],
        edges=[wire(e) for e in graph.edges],
    )


def from_native(raw: Any) -> Graph:
    obj = fields(raw, "format directed multigraph attributes nodes edges", "native")
    require(obj["format"] == FORMAT, "unsupported native format")
    multi = obj["multigraph"]
    require(type(multi) is bool and type(obj["directed"]) is bool, "invalid flags")
    require(len(array(obj["nodes"])) + len(array(obj["edges"])) <= MAX_RECORDS, "too many records")
    attrs = decode_attrs(obj["attributes"])
    nodes: list[Node] = []
    edges: list[Edge] = []
    for row in obj["nodes"]:
        node = parse_record(row, multi)
        if not isinstance(node, Node):
            from ..models import Invalid

            raise Invalid("edge in node array")
        nodes.append(node)
    for row in obj["edges"]:
        edge = parse_record(row, multi)
        if not isinstance(edge, Edge):
            from ..models import Invalid

            raise Invalid("node in edge array")
        edges.append(edge)
    return Graph(tuple(nodes), tuple(edges), obj["directed"], multi, attrs)


def read_graph(path: Path) -> Graph:
    return from_native(read_json(path))


def write_graph(path: Path, graph: Graph) -> None:
    write_json(path, to_native(graph))
