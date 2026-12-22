"""GraphSeal v1 typed codecs and record order."""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable, Iterator
from typing import Any

from .io import array, hex_bytes, jcs, loads
from .models import (
    ID,
    MAX_ATTRIBUTES,
    Attributes,
    Edge,
    Graph,
    Invalid,
    Node,
    Record,
    Scalar,
    attributes,
    identifier,
    require,
    scalar,
    text,
)

type Wire = list[Any]
type Position = tuple[bytes, ...]


def encode(value: Scalar) -> Wire:
    scalar(value)
    if value is None:
        return ["null"]
    if type(value) is bool:
        return ["bool", value]
    if type(value) is int:
        return ["int", str(value)]
    if type(value) is float:
        return ["f64", struct.pack(">d", value).hex()]
    return ["str", value]


def decode(raw: Any) -> Scalar:
    arr = array(raw, 2)
    if arr == ["null"]:
        return None
    require(len(arr) == 2, "invalid typed value")
    tag, value = arr
    if tag == "int":
        require(
            type(value) is str
            and len(value) <= 20
            and re.fullmatch(r"0|-?[1-9][0-9]*", value) is not None,
            "invalid decimal integer",
        )
        return scalar(int(value))
    if tag == "f64":
        return scalar(struct.unpack(">d", hex_bytes(value, 8))[0])
    if tag == "bool" and type(value) is bool:
        return value
    if tag == "str":
        return text(value)
    raise Invalid("invalid scalar tag or payload")


def encode_attrs(attrs: Attributes) -> Wire:
    return [[k, encode(v)] for k, v in attrs]


def decode_attrs(raw: Any, *, ordered: bool = False) -> Attributes:
    pairs = []
    for pair in array(raw, MAX_ATTRIBUTES):
        require(len(array(pair, 2)) == 2, "invalid attribute pair")
        pairs.append((text(pair[0]), decode(pair[1])))
    result = attributes(tuple(pairs))
    if ordered:
        require(jcs(raw) == jcs(encode_attrs(result)), "noncanonical attributes")
    return result


def wire(record: Record) -> Wire:
    if isinstance(record, Node):
        return ["node", encode(record.id), encode_attrs(record.attrs)]
    return [
        "edge",
        encode(record.source),
        encode(record.target),
        None if record.key is None else encode(record.key),
        encode_attrs(record.attrs),
    ]


def parse_record(raw: Any, multigraph: bool) -> Record:
    arr = array(raw, 5)
    if len(arr) == 3 and arr[0] == "node":
        return Node(identifier(decode(arr[1])), decode_attrs(arr[2]))
    require(len(arr) == 5 and arr[0] == "edge", "invalid record")
    require((arr[3] is not None) == multigraph, "wrong key slot")
    return Edge(
        identifier(decode(arr[1])),
        identifier(decode(arr[2])),
        identifier(decode(arr[3])) if multigraph else None,
        decode_attrs(arr[4]),
    )


def id_bytes(value: ID) -> bytes:
    return jcs(encode(identifier(value)))


def orient(record: Record, directed: bool) -> Record:
    if (
        isinstance(record, Edge)
        and not directed
        and id_bytes(record.source) > id_bytes(record.target)
    ):
        return Edge(record.target, record.source, record.key, record.attrs)
    return record


def position(record: Record) -> Position:
    """Tuple length distinguishes nodes from edges. Supply oriented records."""
    if isinstance(record, Node):
        return (id_bytes(record.id),)
    return (
        id_bytes(record.source),
        id_bytes(record.target),
        b"null" if record.key is None else id_bytes(record.key),
    )


def ordered(graph: Graph) -> tuple[Record, ...]:
    nodes = sorted(graph.nodes, key=position)
    edges = sorted((orient(e, graph.directed) for e in graph.edges), key=position)
    return (*nodes, *edges)


def record_bytes(record: Record) -> bytes:
    return jcs(wire(record))


def decode_record(data: bytes, *, directed: bool, multigraph: bool) -> Record:
    record = orient(parse_record(loads(data), multigraph), directed)
    require(record_bytes(record) == data, "noncanonical record")
    return record


def canonicalize(graph: Graph) -> tuple[bytes, ...]:
    return tuple(map(record_bytes, ordered(graph)))


def framed(records: Iterable[bytes]) -> Iterator[bytes]:
    for record in records:
        yield len(record).to_bytes(8, "big")
        yield record
