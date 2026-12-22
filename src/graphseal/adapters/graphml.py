"""Conservative GraphML import for explicitly selected, trusted local files."""

from __future__ import annotations

import io
import re
from pathlib import Path
from xml.etree.ElementTree import Element, ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse

from ..canonical import decode
from ..io import fields, read_bytes
from ..models import (
    ID,
    MAX_ATTRIBUTES,
    MAX_RECORDS,
    Attributes,
    Document,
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

NS = "{http://graphml.graphdrawing.org/xmlns}"
SCHEMA = "{http://www.w3.org/2001/XMLSchema-instance}schemaLocation"
DEFAULT = {"id_type": "str", "key_type": "str", "multigraph": False, "fields": {}}


def _tree(path: Path) -> Element:
    try:
        events = iterparse(io.BytesIO(read_bytes(path)), events=("start", "end"), forbid_dtd=True)
        depth = count = 0
        for event, elem in events:
            if event == "start":
                depth += 1
                require(depth <= 4, "GraphML: nested or complex content unsupported")
                if elem.tag in (NS + "node", NS + "edge"):
                    count += 1
                    require(count <= MAX_RECORDS, "GraphML: too many records")
            else:
                require(not (elem.tail or "").strip(), "GraphML: stray text")
                if elem.tag != NS + "data":
                    require(not (elem.text or "").strip(), "GraphML: unexpected text")
                depth -= 1
        return events.root
    except (DefusedXmlException, ParseError, LookupError) as exc:
        raise Invalid("GraphML: invalid or unsafe XML") from exc


def _value(kind: str, value: str, field: str) -> Scalar:
    text(value, field)
    try:
        if kind in ("str", "string"):
            return value
        if kind in ("int", "long"):
            result = decode(["int", value])
            if kind == "int" and field not in ("node ID", "edge ID"):
                require(
                    type(result) is int and -(1 << 31) <= result < 1 << 31,
                    "int outside GraphML range",
                )
            return result
        if kind == "double":
            require(
                re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value)
                is not None,
                "expected binary64 decimal",
            )
            return scalar(float(value))
        if kind == "boolean" and value in ("true", "false", "1", "0"):
            return value in ("true", "1")
    except ValueError as exc:
        raise Invalid(f"GraphML {field}: invalid {kind}") from exc
    raise Invalid(f"GraphML {field}: invalid {kind}")


def read_graphml(path: Path, mapping: Document | None = None) -> Graph:
    config = fields(
        DEFAULT if mapping is None else mapping,
        "id_type key_type multigraph fields",
        "GraphML mapping",
    )
    multi = config["multigraph"]
    names = config["fields"]
    require(type(multi) is bool and type(names) is dict, "GraphML: invalid mapping")
    require(
        config["id_type"] in ("str", "int") and config["key_type"] in ("str", "int"),
        "GraphML: ID types must be str or int",
    )
    root = _tree(path)
    require(
        root.tag == NS + "graphml" and root.attrib.keys() <= {SCHEMA}, "GraphML: root or namespace"
    )
    keys: dict[str, tuple[str, str, str]] = {}
    graphs = []
    for child in root:
        if child.tag == NS + "graph":
            graphs.append(child)
            continue
        require(
            child.tag == NS + "key" and not len(child),
            "GraphML: unsupported element or key default",
        )
        a = fields(child.attrib, "id for attr.name attr.type", "GraphML key")
        k = a["id"]
        require(bool(k) and k not in keys, "GraphML: duplicate or missing key ID")
        scope = a["for"]
        kind = a["attr.type"]
        require(scope in ("graph", "node", "edge"), f"GraphML {k}: unsupported scope")
        require(
            kind in ("string", "int", "long", "boolean", "double"), f"GraphML {k}: unsupported type"
        )
        name = text(names.get(k, a["attr.name"]))
        require(
            all((s, n) != (scope, name) for s, n, _ in keys.values()),
            f"GraphML {k}: name collision",
        )
        require(len(keys) < 3 * MAX_ATTRIBUTES, "GraphML: too many keys")
        keys[k] = scope, name, kind
    require(names.keys() <= keys.keys(), "GraphML mapping references undeclared key")
    require(len(graphs) == 1, "GraphML: expected one graph")
    graph = graphs[0]
    fields(graph.attrib, "edgedefault", "GraphML graph")
    direction = graph.attrib["edgedefault"]
    require(direction in ("directed", "undirected"), "GraphML: invalid edgedefault")

    def attrs(element: Element, scope: str) -> Attributes:
        pairs: list[tuple[str, Scalar]] = []
        for item in element:
            if scope == "graph" and item.tag in (NS + "node", NS + "edge"):
                continue
            require(
                item.tag == NS + "data" and not len(item), f"GraphML {scope}: expected scalar data"
            )
            k = fields(item.attrib, "key", "GraphML data")["key"]
            require(k in keys and keys[k][0] == scope, f"GraphML {k}: wrong data scope")
            _, name, kind = keys[k]
            require(len(pairs) < MAX_ATTRIBUTES, "GraphML: too many data fields")
            pairs.append((name, _value(kind, item.text or "", k)))
        return tuple(pairs)

    def node_id(raw: str) -> ID:
        require(bool(raw), "GraphML: empty ID")
        return identifier(_value(config["id_type"], raw, "node ID"))

    nodes = []
    edges = []
    graph_attrs = attrs(graph, "graph")
    for item in graph:
        if item.tag == NS + "node":
            a = fields(item.attrib, "id", "GraphML node")
            nodes.append(Node(node_id(a["id"]), attrs(item, "node")))
        elif item.tag == NS + "edge":
            a = fields(
                item.attrib, "source target id" if multi else "source target", "GraphML edge"
            )
            if multi:
                require(bool(a["id"]), "GraphML: missing edge ID")
            key = identifier(_value(config["key_type"], a["id"], "edge ID")) if multi else None
            edges.append(Edge(node_id(a["source"]), node_id(a["target"]), key, attrs(item, "edge")))
    return Graph(tuple(nodes), tuple(edges), direction == "directed", multi, graph_attrs)
