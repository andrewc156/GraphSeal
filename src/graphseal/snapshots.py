"""Snapshot links, typed source comparisons and immutable position updates."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import chain
from pathlib import Path
from time import perf_counter_ns
from types import MappingProxyType

from .canonical import encode, encode_attrs, ordered, orient, position, record_bytes, wire
from .io import jcs, read_json, write_json
from .manifest import Policy, _sign, snapshot_id
from .merkle import Tree
from .models import Attributes, Document, Graph, Invalid, Record, require
from .proofs import Index
from .roots import describe, descriptor, descriptor_root
from .signatures import PrivateKey, PublicKey
from .verification import Result, verify_manifest


def _edits(before: Attributes, after: Attributes) -> list[Document]:
    left = {k: encode(v) for k, v in before}
    right = {k: encode(v) for k, v in after}
    return [
        dict(field=k, before=left.get(k, ["missing"]), after=right.get(k, ["missing"]))
        for k in sorted(left.keys() | right.keys())
        if left.get(k) != right.get(k)
    ]


def diff(before: Graph, after: Graph) -> Document:
    """Compare supplied records. No authentication is implied by this operation."""
    left = {position(r): r for r in ordered(before)}
    right = {position(r): r for r in ordered(after)}
    flags = [
        dict(field=k, before=getattr(before, k), after=getattr(after, k))
        for k in ("directed", "multigraph")
        if getattr(before, k) != getattr(after, k)
    ]
    changes: Document = dict(flags=flags, metadata=_edits(before.attrs, after.attrs), attributes=[])
    for name, a, b in [("removed", left, right), ("added", right, left)]:
        for kind in ("node", "edge"):
            changes[f"{name}_{kind}s"] = []
        for k in sorted(a.keys() - b.keys()):
            row = wire(a[k])
            changes[f"{name}_{row[0]}s"].append(row)
    for k in sorted(left.keys() & right.keys()):
        for edit in _edits(left[k].attrs, right[k].attrs):
            changes["attributes"].append(dict(identity=wire(left[k])[:-1], **edit))
    return changes


def verify_chain(
    history: Sequence[Document], public_key: PublicKey, policy: Policy | None = None
) -> Result:
    """Require a complete consecutive history from revision one. Apply policy at its tip."""
    require(bool(history), "empty history")
    previous = None
    for i, manifest in enumerate(history, 1):
        result = verify_manifest(manifest, public_key, policy if i == len(history) else None)
        if not result.ok:
            return result
        body = manifest["body"]
        if (
            body["revision"] != i
            or body["parent_snapshot_id"] != previous
            or body["dataset_id"] != history[0]["body"]["dataset_id"]
        ):
            return replace(
                result, code="chain_mismatch", claim="Invalid revision link", chain="failed"
            )
        previous = result.snapshot_id
    return replace(result, claim="Local manifest chain verified", chain="verified")


def cache_document(index: Index) -> Document:
    return dict(
        format="graphseal-index-v1",
        snapshot_id=index.snapshot_id,
        records=[wire(r) for r in index.records],
        levels=[[v.hex() for v in level] for level in index.tree.levels],
    )


def load_index(path: Path, graph: Graph, manifest: Document, key: PublicKey) -> tuple[Index, str]:
    """Re-derive all commitments at the file trust boundary. Never accept unchecked paths."""
    index = Index.build(graph, manifest, key)
    expected = cache_document(index)
    try:
        cached = read_json(path)
        if jcs(cached) == jcs(expected):
            return index, "validated"
        if type(cached) is not dict or cached.get("format") != "graphseal-index-v1":
            return index, "rebuilt_in_memory"
        write_json(path, expected, replace=True)
    except Invalid:
        return index, "rebuilt_in_memory"
    except FileNotFoundError:
        write_json(path, expected)
    return index, "rebuilt"


@dataclass(frozen=True, slots=True)
class Update:
    index: Index
    descriptor: Document
    strategy: str
    changed_leaves: int
    hashes_recomputed: int
    maintenance_ns: int

    @property
    def graph_root(self) -> str:
        return descriptor_root(self.descriptor)

    def metrics(self) -> Document:
        return dict(
            strategy=self.strategy,
            changed_leaves=self.changed_leaves,
            hashes_recomputed=self.hashes_recomputed,
            maintenance_ns=self.maintenance_ns,
        )


def prepare_update(base: Index | None, graph: Graph, *, rebuild: bool = False) -> Update:
    """Prepare an unsigned candidate. Timings cover traversal, sorting, encoding and tree upkeep."""
    start = perf_counter_ns()
    if (
        base is not None
        and not rebuild
        and len(base.records) == len(graph.nodes) + len(graph.edges)
    ):
        replaced = list(base.records)
        changes: dict[int, bytes] = {}
        for original in chain[Record](graph.nodes, graph.edges):
            r = orient(original, graph.directed)
            i = base.positions.get(position(r))
            if i is None:
                break
            if encode_attrs(base.records[i].attrs) != encode_attrs(r.attrs):
                changes[i] = record_bytes(r)
                replaced[i] = r
        else:
            tree, count = base.tree.replace(changes)
            candidate = Index(tuple(replaced), base.positions, tree, "")
            return Update(
                candidate,
                describe(graph, tree),
                "incremental",
                len(changes),
                count,
                perf_counter_ns() - start,
            )
    records = ordered(graph)
    tree = Tree.build(map(record_bytes, records))
    count = max(1, 2 * len(records) - 1)
    positions = MappingProxyType({position(r): i for i, r in enumerate(records)})
    strategy = "rebuild"
    changed = len(records)
    if base is not None:
        changed = max(len(records), len(base.records)) - sum(
            a == b for a, b in zip(tree.levels[0], base.tree.levels[0], strict=False)
        )
    candidate = Index(records, positions, tree, "")
    return Update(
        candidate, describe(graph, tree), strategy, changed, count, perf_counter_ns() - start
    )


def update(
    graph: Graph,
    parent: Document,
    public_key: PublicKey,
    private_key: PrivateKey,
    *,
    base: Index | None = None,
    created_utc: str | None = None,
    policy: Policy | None = None,
) -> tuple[Document, Update]:
    checked = verify_manifest(parent, public_key, policy)
    checked.check()
    require(
        public_key.public_bytes_raw() == private_key.public_key().public_bytes_raw(),
        "signing key differs from parent signer",
    )
    if base is not None and base.snapshot_id != checked.snapshot_id:
        base = None
    change = prepare_update(base, graph)
    fresh = descriptor(graph)
    require(jcs(fresh) == jcs(change.descriptor), "update failed independent validation")
    body = parent["body"]
    child = _sign(
        fresh,
        private_key,
        body["dataset_id"],
        created_utc,
        body["revision"] + 1,
        checked.snapshot_id,
    )
    return child, replace(change, index=replace(change.index, snapshot_id=snapshot_id(child)))
