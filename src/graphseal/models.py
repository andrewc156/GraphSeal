"""Immutable inputs. Validation precedes any library that might merge records."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

type ID = int | str
type Scalar = ID | bool | float | None
type Attributes = tuple[tuple[str, Scalar], ...]
type Document = dict[str, Any]

SAFE = (1 << 53) - 1
MAX_RECORDS = 2_000_000
MAX_TEXT = 65_536
MAX_ATTRIBUTES = 256
MAX_FILE = 256 * 1024 * 1024


class Invalid(ValueError):
    """Malformed input, distinct from a well-formed but mismatched claim."""

    def __init__(self, message: str, code: str = "invalid_input") -> None:
        super().__init__(message)
        self.code = code


def require(condition: bool, message: str, code: str = "invalid_input") -> None:
    if not condition:
        raise Invalid(message, code)


def text(value: Any, field: str = "string") -> str:
    require(type(value) is str and len(value) <= MAX_TEXT, f"{field}: expected bounded text")
    try:
        require(len(value.encode("utf-8")) <= MAX_TEXT, f"{field}: too long")
    except UnicodeEncodeError as exc:
        raise Invalid(f"{field}: invalid Unicode") from exc
    return value


def scalar(value: Any) -> Scalar:
    if type(value) is str:
        return text(value)
    if type(value) is int:
        require(-(1 << 63) <= value < 1 << 63, "integer outside int64")
    elif type(value) is float:
        require(math.isfinite(value), "expected finite binary64")
    elif value is not None and type(value) is not bool:
        raise Invalid("unsupported scalar type")
    return value


def identifier(value: Any) -> ID:
    require(type(value) in (int, str), "ID or key must be integer or string")
    scalar(value)
    return value


def attributes(items: Attributes) -> Attributes:
    require(type(items) is tuple and len(items) <= MAX_ATTRIBUTES, "invalid attributes")
    seen: set[str] = set()
    for pair in items:
        require(type(pair) is tuple and len(pair) == 2, "expected (name, value)")
        name = text(pair[0], "attribute name")
        require(name not in seen, "duplicate attribute")
        seen.add(name)
        scalar(pair[1])
    return tuple(sorted(items, key=lambda pair: pair[0].encode()))


@dataclass(frozen=True, slots=True)
class Node:
    id: ID
    attrs: Attributes = ()

    def __post_init__(self) -> None:
        identifier(self.id)
        object.__setattr__(self, "attrs", attributes(self.attrs))


@dataclass(frozen=True, slots=True)
class Edge:
    source: ID
    target: ID
    key: ID | None = None
    attrs: Attributes = ()

    def __post_init__(self) -> None:
        identifier(self.source)
        identifier(self.target)
        if self.key is not None:
            identifier(self.key)
        object.__setattr__(self, "attrs", attributes(self.attrs))


type Record = Node | Edge


@dataclass(frozen=True, slots=True)
class Graph:
    nodes: tuple[Node, ...] = ()
    edges: tuple[Edge, ...] = ()
    directed: bool = False
    multigraph: bool = False
    attrs: Attributes = ()

    def __post_init__(self) -> None:
        require(type(self.directed) is bool and type(self.multigraph) is bool, "invalid flags")
        require(type(self.nodes) is tuple and type(self.edges) is tuple, "expected record tuples")
        require(len(self.nodes) + len(self.edges) <= MAX_RECORDS, "record limit exceeded")
        object.__setattr__(self, "attrs", attributes(self.attrs))
        ids: set[ID] = set()
        for node in self.nodes:
            require(type(node) is Node, "invalid node")
            require(node.id not in ids, "duplicate node ID")
            ids.add(node.id)
        seen: set[tuple[ID, ID, ID | None]] = set()
        for edge in self.edges:
            require(type(edge) is Edge, "invalid edge")
            u, v = edge.source, edge.target
            require(u in ids and v in ids, "undeclared endpoint")
            require((edge.key is not None) == self.multigraph, "wrong edge key for graph flags")
            require(
                (u, v, edge.key) not in seen and (self.directed or (v, u, edge.key) not in seen),
                "duplicate edge identity",
            )
            seen.add((u, v, edge.key))
