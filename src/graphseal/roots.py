from hashlib import sha256
from typing import Any

from .canonical import canonicalize, decode_attrs, encode_attrs
from .io import fields, hex_bytes, jcs, uint
from .merkle import Tree
from .models import SAFE, Document, Graph, require

FORMAT = "graphseal-graph-v1"
TREE = "rfc9162-sha256"


def describe(graph: Graph, tree: Tree) -> Document:
    return dict(
        format=FORMAT,
        directed=graph.directed,
        multigraph=graph.multigraph,
        node_count=len(graph.nodes),
        edge_count=len(graph.edges),
        attributes=encode_attrs(graph.attrs),
        tree=TREE,
        tree_root=tree.root.hex(),
    )


def validate_descriptor(raw: Any) -> Document:
    d = fields(
        raw,
        "format directed multigraph node_count edge_count attributes tree tree_root",
        "descriptor",
    )
    require(d["format"] == FORMAT and d["tree"] == TREE, "unsupported graph format or tree")
    require(type(d["directed"]) is bool and type(d["multigraph"]) is bool, "invalid graph flags")
    n, m = uint(d["node_count"]), uint(d["edge_count"])
    require(n + m <= SAFE and (n > 0 or m == 0), "impossible graph counts")
    if not d["multigraph"]:
        require(m <= (n * n if d["directed"] else n * (n + 1) // 2), "too many simple edges")
    decode_attrs(d["attributes"], ordered=True)
    root = hex_bytes(d["tree_root"])
    require(n + m > 0 or root == sha256(b"").digest(), "invalid empty root")
    return d


def descriptor_root(descriptor: Document) -> str:
    return sha256(b"GraphSeal/graph/v1\x00" + jcs(validate_descriptor(descriptor))).hexdigest()


def descriptor(graph: Graph) -> Document:
    return describe(graph, Tree.build(canonicalize(graph)))


def graph_root(graph: Graph) -> str:
    return descriptor_root(descriptor(graph))
