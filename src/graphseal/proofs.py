from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .canonical import Position, ordered, orient, position, record_bytes, wire
from .io import jcs
from .manifest import Policy, snapshot_id
from .merkle import Tree
from .models import Document, Graph, Invalid, Record
from .roots import describe
from .signatures import PublicKey
from .verification import PROOF_FORMAT, Mismatch, Result, verify_manifest, verify_proof


@dataclass(frozen=True, slots=True)
class Index:
    records: tuple[Record, ...]
    positions: Mapping[Position, int]
    tree: Tree
    snapshot_id: str

    @classmethod
    def build(
        cls, graph: Graph, manifest: Document, public_key: PublicKey, policy: Policy | None = None
    ) -> Index:
        result = verify_manifest(manifest, public_key, policy)
        result.check()
        records = ordered(graph)
        tree = Tree.build(map(record_bytes, records))
        if jcs(describe(graph, tree)) != jcs(manifest["body"]["descriptor"]):
            raise Mismatch(
                Result(
                    "graph_mismatch",
                    "Signature valid, graph content mismatch",
                    signature="verified",
                    manifest="verified",
                    graph="failed",
                )
            )
        positions = MappingProxyType({position(r): i for i, r in enumerate(records)})
        return cls(records, positions, tree, snapshot_id(manifest))


def prove(
    source: Graph | Index,
    manifest: Document,
    public_key: PublicKey,
    requested: Record,
    policy: Policy | None = None,
) -> Document:
    """Look up by identity. The verifier independently supplies all expected attributes."""
    if isinstance(source, Graph):
        index = Index.build(source, manifest, public_key, policy)
    else:
        index = source
        result = verify_manifest(manifest, public_key, policy)
        result.check()
        if index.snapshot_id != result.snapshot_id:
            raise Invalid("index belongs to another snapshot", "stale_index")
    d = manifest["body"]["descriptor"]
    identity = position(orient(requested, d["directed"]))
    row = index.positions.get(identity)
    if row is None:
        raise Invalid("record lookup failed, absence is unproven", "lookup_failed")
    if (
        type(row) is not int
        or not 0 <= row < len(index.records)
        or position(index.records[row]) != identity
        or not index.tree.levels
        or len(index.tree.levels[0]) != len(index.records)
        or index.tree.root.hex() != d["tree_root"]
    ):
        raise Invalid("inconsistent record index", "stale_index")
    record = index.records[row]
    proof = dict(
        format=PROOF_FORMAT,
        snapshot_id=index.snapshot_id,
        record=wire(record),
        leaf_index=row,
        tree_size=len(index.records),
        siblings=[s.hex() for s in index.tree.path(row)],
    )
    verify_proof(proof, manifest, public_key, record, policy).check()
    return proof
