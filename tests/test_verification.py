from copy import deepcopy

import pytest

from graphseal import (
    Edge,
    Graph,
    Index,
    Invalid,
    Mismatch,
    Node,
    Policy,
    prove,
    seal,
    snapshot_id,
    verify_graph,
    verify_manifest,
    verify_proof,
)
from graphseal.manifest import signed_bytes
from graphseal.river import river
from graphseal.signatures import PrivateKey


@pytest.fixture
def sample():
    k = PrivateKey.generate()
    g = river()
    m = seal(g, k, "basin", created_utc="2026-01-02T03:04:05Z")
    return k, g, m, prove(g, m, k.public_key(), g.edges[-1])


def test_scope(sample):
    k, g, m, p = sample
    pub = k.public_key()
    assert m == seal(g, k, "basin", created_utc="2026-01-02T03:04:05Z")
    sid = snapshot_id(m)
    policy = Policy("basin", sid, 1)
    assert verify_manifest(m, pub, policy).graph == "not_checked"
    assert verify_graph(g, m, pub, policy).inclusion == "not_checked"
    assert verify_graph(river(451), m, pub).signature == "verified"
    assert verify_graph(river(451), m, pub).code == "graph_mismatch"
    rec = g.edges[-1]
    r = verify_proof(p, m, pub, rec, policy)
    assert r.ok and r.graph == "not_checked" and r.record == p["record"] and r.snapshot_id == sid
    assert r.graph_root == m["body"]["graph_root"]
    assert verify_proof(p, m, pub, river(451).edges[-1]).code == "record_mismatch"
    assert verify_proof(p, m, pub, Edge("D", "C", attrs=rec.attrs)).code == "record_mismatch"
    assert verify_manifest(m, PrivateKey.generate().public_key()).code == "wrong_key"
    for bad in [Policy("other"), Policy(snapshot_id="0" * 64), Policy(min_revision=2)]:
        assert verify_proof(p, m, pub, rec, bad).policy == "failed"
        assert verify_graph(g, m, pub, bad).graph == "not_checked"
    other = seal(g, k, "new")
    assert verify_proof(p, other, pub, rec).code == "snapshot_mismatch"
    with pytest.raises(Invalid, match="another snapshot"):
        prove(Index.build(g, m, pub), other, pub, rec)
    with pytest.raises(Invalid, match="lookup"):
        prove(g, m, pub, Node("Z"))
    with pytest.raises(Mismatch):
        prove(river(451), m, pub, rec)


@pytest.mark.parametrize(
    "g",
    [
        Graph((Node(1),)),
        Graph((Node(1), Node("1")), (Edge(1, "1", 1), Edge(1, "1", "1")), multigraph=True),
        river(),
    ],
)
def test_every_record(g):
    k = PrivateKey.generate()
    pub = k.public_key()
    m = seal(g, k, "data")
    idx = Index.build(g, m, pub)
    for rec in idx.records:
        p = prove(idx, m, pub, rec)
        assert verify_proof(p, m, pub, rec).ok
        if isinstance(rec, Edge) and g.multigraph:
            assert verify_proof(p, m, pub, Edge(rec.target, rec.source, rec.key)).ok
            assert not verify_proof(p, m, pub, Edge(rec.source, rec.target, 2)).ok


@pytest.mark.parametrize(
    "change",
    [
        {"format": "v2"},
        {"extra": 1},
        {"revision": True},
        {"revision": 0},
        {"dataset_id": ""},
        {"algorithm": "other"},
        {"created_utc": "2026-02-30T00:00:00Z"},
        {"created_utc": "2026-01-01"},
        {"parent_snapshot_id": "0" * 64},
        {"revision": 2},
        {"signer_key_id": "A" * 64},
        {"graph_root": "abcd"},
    ],
)
def test_bad_body(sample, change):
    k, _, m, _ = sample
    m["body"].update(change)
    assert verify_manifest(m, k.public_key()).exit_code == 2


def test_manifest_tampering(sample):
    k, _, m, _ = sample
    pub = k.public_key()
    for edits in ({"extra": 1}, {"signature_hex": "ab"}, {"signature_hex": "0" * 127 + "X"}):
        assert verify_manifest(m | edits, pub).code == "invalid_manifest"
    for edits in (
        {"node_count": -1},
        {"node_count": 2**53 - 1},
        {"edge_count": 26},
        {"tree": "bad"},
        {"directed": 1},
        {"format": "bad"},
        {"attributes": [["z", ["null"]], ["a", ["null"]]]},
    ):
        modified = deepcopy(m)
        modified["body"]["descriptor"].update(edits)
        assert verify_manifest(modified, pub).code == "invalid_manifest"
    m["body"]["dataset_id"] = "edited"
    assert verify_manifest(m, pub).code == "invalid_signature"
    m["body"]["graph_root"] = "0" * 64
    m["signature_hex"] = k.sign(signed_bytes(m["body"])).hex()
    assert verify_manifest(m, pub).code == "descriptor_mismatch"


def test_bad_path(sample):
    k, g, m, p = sample
    path = p["siblings"]
    for edits in (
        {"future": 0},
        {"format": "v2"},
        {"leaf_index": True},
        {"leaf_index": 8},
        {"leaf_index": 6},
        {"leaf_index": 0},
        {"tree_size": 0},
        {"tree_size": 9},
        {"siblings": path[::-1]},
        {"siblings": path[:2]},
        {"siblings": path * 2},
        {"siblings": path * 18},
        {"siblings": ["X" * 64]},
        {"record": ["node", ["str", "B"], []]},
    ):
        assert not verify_proof(p | edits, m, k.public_key(), g.edges[-1]).ok


def test_inconsistent_position_lookup(sample):
    from dataclasses import replace

    from graphseal.canonical import position

    k, g, m, _ = sample
    idx = Index.build(g, m, k.public_key())
    for wrong in (2, -1, 999):
        bad = replace(idx, positions={position(g.nodes[0]): wrong})
        with pytest.raises(Invalid, match="inconsistent"):
            prove(bad, m, k.public_key(), g.nodes[0])
