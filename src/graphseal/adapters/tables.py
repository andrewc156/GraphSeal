"""Explicit node and edge tables. Each CSV cell contains one v1 JSON value."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..canonical import wire
from ..io import array, fields, jcs, loads, publish, read_bytes, read_json, write_json
from ..models import MAX_RECORDS, Document, Graph, Invalid, require
from .native import FORMAT, from_native, to_native

NODE = ("id", "attributes")
EDGE = ("source", "target", "key", "attributes")
TABLE = "graphseal-tables-v1"


@dataclass(frozen=True)
class Tables:
    schema: Document
    nodes: list[list[Any]]
    edges: list[list[Any]]


def to_tables(graph: Graph) -> Tables:
    info = to_native(Graph(directed=graph.directed, multigraph=graph.multigraph, attrs=graph.attrs))
    del info["nodes"], info["edges"]
    info.update(
        format=TABLE,
        node_fields=list(NODE),
        edge_fields=list(EDGE),
        id_type="typed-id",
        attributes_type="typed-pairs",
        missing="omitted-pair",
    )
    return Tables(info, [wire(n)[1:] for n in graph.nodes], [wire(e)[1:] for e in graph.edges])


def from_tables(tables: Tables) -> Graph:
    meta = fields(
        tables.schema,
        "format directed multigraph attributes node_fields edge_fields "
        "id_type attributes_type missing",
        "table schema",
    )
    require(
        meta["format"] == TABLE
        and meta["node_fields"] == list(NODE)
        and meta["edge_fields"] == list(EDGE)
        and meta["id_type"] == "typed-id"
        and meta["attributes_type"] == "typed-pairs"
        and meta["missing"] == "omitted-pair",
        "unsupported table schema",
    )
    require(len(array(tables.nodes)) + len(array(tables.edges)) <= MAX_RECORDS, "too many records")
    return from_native(
        dict(
            format=FORMAT,
            directed=meta["directed"],
            multigraph=meta["multigraph"],
            attributes=meta["attributes"],
            nodes=[["node", *array(row, 2)] for row in tables.nodes],
            edges=[["edge", *array(row, 4)] for row in tables.edges],
        )
    )


def write_tables(directory: Path, graph: Graph) -> None:
    tables = to_tables(graph)
    for name, columns, rows in [("nodes", NODE, tables.nodes), ("edges", EDGE, tables.edges)]:
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(columns)
        for row in rows:
            cells = [jcs(cell).decode() for cell in row]
            require(all(len(c) <= csv.field_size_limit() for c in cells), "CSV field too long")
            writer.writerow(cells)
        publish(directory / f"{name}.csv", stream.getvalue().encode())
    write_json(directory / "schema.json", tables.schema)


def _read(path: Path, columns: tuple[str, ...]) -> list[list[Any]]:
    try:
        rows = csv.reader(io.StringIO(read_bytes(path).decode(), newline=""), strict=True)
        require(next(rows, None) == list(columns), "wrong table header")
        records: list[list[Any]] = []
        for row in rows:
            require(len(records) < MAX_RECORDS and len(row) == len(columns), "invalid table row")
            records.append([loads(cell.encode()) for cell in row])
        return records
    except (UnicodeError, csv.Error) as exc:
        raise Invalid("invalid CSV encoding or field size") from exc


def read_tables(directory: Path) -> Graph:
    return from_tables(
        Tables(
            read_json(directory / "schema.json"),
            _read(directory / "nodes.csv", NODE),
            _read(directory / "edges.csv", EDGE),
        )
    )
