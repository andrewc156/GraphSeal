import json
import os
import random
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from graphseal.adapters.native import from_native, to_native
from graphseal.canonical import canonicalize, decode, decode_record, encode, framed, record_bytes
from graphseal.io import jcs, loads
from graphseal.merkle import Tree
from graphseal.models import Edge, Graph, Invalid, Node
from graphseal.river import river
from graphseal.roots import descriptor, graph_root

A = Node("A")
FIXTURES = json.loads((Path(__file__).parent / "fixtures/v1.json").read_bytes())


@pytest.mark.parametrize(
    "name,graph",
    [
        ("empty", Graph()),
        ("isolated", Graph((A,))),
        ("loop", Graph((A,), (Edge("A", "A"),))),
        ("parallel", Graph((A, Node("B")), (Edge("A", "B", "7"), Edge("A", "B", 7)), True, True)),
        ("river", river()),
    ],
)
def test_frozen(name, graph):
    expected = FIXTURES[name]
    records = canonicalize(graph)
    assert [r.decode() for r in records] == expected["records"]
    for data in records:
        assert (
            record_bytes(decode_record(data, directed=graph.directed, multigraph=graph.multigraph))
            == data
        )
    assert graph_root(graph) == expected["root"]
    assert descriptor(graph) == expected["descriptor"]
    tree = Tree.build(records)
    assert [[s.hex() for s in tree.path(i)] for i in range(len(records))] == expected["paths"]


def test_reorder_and_hash_seed():
    g = replace(river(), attrs=(("é", True), ("foo", 1.0)))
    obj = to_native(g)
    rng = random.Random(123)
    for _ in range(20):
        for key in ("nodes", "edges", "attributes"):
            rng.shuffle(obj[key])
        copy = from_native(loads(jcs(obj)))
        assert canonicalize(copy) == canonicalize(g)
        assert graph_root(copy) == graph_root(g)
    code = """from graphseal.models import Graph,Node
from graphseal.roots import graph_root
from graphseal.canonical import canonicalize
g=Graph(tuple(Node(s) for s in set('abcDξ🙂')))
print(graph_root(g),canonicalize(g))"""
    assert (
        len(
            {
                subprocess.check_output(
                    [sys.executable, "-c", code],
                    env=dict(
                        os.environ,
                        PYTHONHASHSEED=seed,
                        PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"),
                    ),
                )
                for seed in ("0", "1", "120", "random")
            }
        )
        == 1
    )


def test_types():
    vals = [
        0,
        -(1 << 63),
        (1 << 63) - 1,
        1,
        1.0,
        True,
        False,
        None,
        0.0,
        -0.0,
        "0",
        "é",
        "e\u0301",
        "\x00\n🙂",
    ]
    assert len({jcs(encode(v)) for v in vals}) == len(vals)
    assert encode(1.0) == ["f64", "3ff0000000000000"]
    assert [encode(decode(encode(v))) for v in vals] == [encode(v) for v in vals]
    assert (
        len(
            {graph_root(Graph((Node("a", attrs),))) for attrs in [(), *((("v", v),) for v in vals)]}
        )
        == len(vals) + 1
    )
    assert b"".join(framed([b"a", b"bc"])) == bytes.fromhex(
        "00000000000000016100000000000000026263"
    )


@pytest.mark.parametrize(
    "value",
    [["int", s] for s in ["-0", "+1", "01", " 1", "１２", "9223372036854775808"]]
    + [
        ["bool", 1],
        ["wat"],
        ["str", None],
        ["f64", "FFF0000000000000"],
        ["f64", "7ff0000000000000"],
        ["f64", "7ff8000000000000"],
        ["null", None],
        ["int", 1],
        ["str", "\ud800"],
        {},
        [],
    ],
)
def test_invalid_wire(value):
    with pytest.raises(Invalid):
        decode(value)


@pytest.mark.parametrize(
    "data",
    [
        b'{"a":1,"a":2}',
        b"1.0",
        b"NaN",
        b"00",
        b"\xff",
        b"[" * 33 + b"]" * 33,
        b"9007199254740992",
        b"-0",
    ],
)
def test_bad_json(data):
    with pytest.raises(Invalid):
        loads(data)


def test_semantics():
    g = river()
    reverse = replace(g, edges=(*g.edges[:-1], Edge("D", "C", attrs=g.edges[-1].attrs)))
    moved = replace(g, nodes=(*g.nodes[:2], Node("C"), Node("D", g.nodes[2].attrs), g.nodes[-1]))
    assert (
        len(
            {
                graph_root(v)
                for v in [
                    g,
                    river(451),
                    reverse,
                    moved,
                    replace(g, nodes=g.nodes[:-1]),
                    Graph(),
                    Graph(directed=True),
                ]
            }
        )
        == 7
    )
    assert graph_root(replace(g, directed=False)) == graph_root(replace(reverse, directed=False))
    assert graph_root(Graph((A,), (Edge("A", "A", 0),), multigraph=True)) != graph_root(
        Graph((A,), (Edge("A", "A", "0"),), multigraph=True)
    )


def test_jcs_crosscheck():
    for value in [to_native(river()), descriptor(river()), ["\x00\r\t🙂\u2028", 9007199254740991]]:
        assert (
            jcs(value)
            == json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        )


def test_transport_limits_and_jcs_subset(tmp_path):
    from graphseal.io import read_bytes
    from graphseal.models import MAX_TEXT

    p = tmp_path / "too-large"
    p.write_bytes(b"123")
    with pytest.raises(Invalid):
        read_bytes(p, 2)
    with pytest.raises(Invalid):
        loads(b'"' + (b"x" * (6 * MAX_TEXT + 1)) + b'"')
    with pytest.raises(Invalid):
        Node("é" * (MAX_TEXT // 2 + 1))
    for value in (1.0, {"é": 1}, 2**53, object()):
        with pytest.raises(Invalid):
            jcs(value)
    assert loads(jcs(['"\\[]{}', {"test": True}])) == ['"\\[]{}', {"test": True}]


def test_worked_example():
    import runpy

    root = Path(__file__).resolve().parents[1]
    generate = runpy.run_path(str(root / "tools/worked_example.py"))["example"]
    assert generate() == (root / "docs/worked-example.md").read_text(encoding="utf-8")
