import json
from copy import deepcopy
from dataclasses import replace

import pytest

from graphseal import (
    Edge,
    Graph,
    Index,
    Invalid,
    Mismatch,
    Node,
    Policy,
    diff,
    graph_root,
    load_index,
    prepare_update,
    prove,
    seal,
    snapshot_id,
    update,
    verify_chain,
    verify_graph,
    verify_proof,
)
from graphseal.cli import main
from graphseal.io import write_json
from graphseal.river import river
from graphseal.signatures import PrivateKey


@pytest.fixture
def base():
    key = PrivateKey.generate()
    g = river()
    parent = seal(g, key, "basin")
    return key, parent, Index.build(g, parent, key.public_key())


def test_history(base):
    k, m, idx = base
    original = deepcopy(m)
    pub = k.public_key()
    child, c = update(river(451), m, pub, k, base=idx)
    assert c.strategy == "incremental" and c.changed_leaves == 1 and c.hashes_recomputed == 4
    assert c.graph_root == graph_root(river(451))
    assert c.index.tree == Index.build(river(451), child, pub).tree
    assert m == original and verify_graph(river(), m, pub).ok
    assert child["body"]["parent_snapshot_id"] == snapshot_id(m)
    assert verify_chain([m, child], pub, Policy("basin", snapshot_id(child), 2)).ok
    assert not verify_chain([child], pub).ok
    assert not verify_chain([seal(river(), k, "other"), child], pub).ok
    assert not verify_chain([m, child], PrivateKey.generate().public_key()).ok
    with pytest.raises(Invalid):
        verify_chain([], pub)
    with pytest.raises(Invalid):
        update(river(), m, pub, PrivateKey.generate())
    with pytest.raises(Mismatch):
        update(river(), m, pub, k, policy=Policy(min_revision=2))
    grandchild, rebuilt = update(river(452), child, pub, k, base=idx)
    assert rebuilt.strategy == "rebuild" and verify_chain([m, child, grandchild], pub).ok
    assert not verify_chain([m, grandchild], pub).ok
    expected = river(451).edges[-1]
    assert verify_proof(prove(c.index, child, pub, expected), child, pub, expected).ok


def test_updates(base):
    _, _, idx = base
    g = river()
    edits = replace(
        g, edges=tuple(replace(e, attrs=(("length_m", i),)) for i, e in enumerate(g.edges))
    )
    assert prepare_update(idx, edits).hashes_recomputed == 7
    for graph, strategy in [
        (replace(g, nodes=g.nodes[::-1]), "incremental"),
        (edits, "incremental"),
        (replace(g, attrs=(("x", None),)), "incremental"),
        (replace(g, nodes=(*g.nodes, Node("0"))), "rebuild"),
        (replace(g, edges=g.edges[1:]), "rebuild"),
        (replace(edits, edges=(Edge("C", "A"), *edits.edges[1:])), "rebuild"),
        (Graph(), "rebuild"),
    ]:
        actual = prepare_update(idx, graph)
        assert actual.strategy == strategy
        assert (
            actual.graph_root
            == graph_root(graph)
            == prepare_update(idx, graph, rebuild=True).graph_root
        )
        assert actual.maintenance_ns > 0
    assert idx.tree.root.hex() == base[1]["body"]["descriptor"]["tree_root"]


def test_cache_validation(tmp_path, base):
    k, m, index = base
    path = tmp_path / "cache"
    assert load_index(path, river(), m, k.public_key()) == (index, "rebuilt")
    assert load_index(path, river(), m, k.public_key()) == (index, "validated")
    raw = json.loads(path.read_bytes())
    raw["levels"][0][1] = "0" * 64
    write_json(path, raw, replace=True)
    assert load_index(path, river(), m, k.public_key()) == (index, "rebuilt")
    with pytest.raises(Mismatch):
        load_index(path, river(451), m, k.public_key())
    path.write_bytes(b"unrecognized")
    assert load_index(path, river(), m, k.public_key()) == (index, "rebuilt_in_memory")
    assert path.read_bytes() == b"unrecognized"


def test_diff():
    left = Graph(
        (Node("a", (("x", 1), ("k", 0.0))), Node("b")), (Edge("a", "b"),), attrs=(("meta", None),)
    )
    right = Graph(
        (Node("a", (("x", True), ("k", -0.0), ("v", None))), Node("c")), (Edge("c", "a"),), True
    )
    d = diff(left, right)
    assert all(d.values())
    assert len(d["attributes"]) == 3
    assert d["metadata"] == [{"field": "meta", "before": ["null"], "after": ["missing"]}]
    assert not any(diff(left, left).values())


def test_revision_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("getpass.getpass", lambda _: "ephemeral")

    def cli(args):
        assert main([*args.split(), "--json"]) == 0
        return json.loads(capsys.readouterr().out)

    cli("demo --out demo")
    cli("keygen --private sk --public pk")
    cli("seal demo/original.json --dataset data --private-key sk --out v1")
    before = (tmp_path / "v1").read_bytes()
    args = "update demo/edited.json --parent v1 --public-key pk --private-key sk"
    assert cli(args + " --out v2")["strategy"] == "rebuild"
    assert (
        cli(args + " --base demo/original.json --index cache --index-out next --out alt")[
            "strategy"
        ]
        == "incremental"
    )
    assert (tmp_path / "v1").read_bytes() == before
    assert cli("verify-chain v1 v2 --public-key pk")["chain"] == "verified"
    result = cli(
        "diff demo/original.json demo/edited.json --before-key pk --after-key pk --before-seal v1 --after-seal v1"
    )
    assert result["verification"]["before"]["graph"] == "verified"
    assert result["verification"]["after"]["graph"] == "failed"
