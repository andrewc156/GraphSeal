"""Per-configuration trials. Correctness checks run outside measured intervals."""

from __future__ import annotations

import random
import tracemalloc
from collections.abc import Callable
from functools import partial
from itertools import chain
from time import perf_counter_ns
from typing import Any

from ..adapters.native import from_native, to_native
from ..adapters.networkx_io import from_networkx, to_networkx
from ..adapters.sparse import from_sparse, to_sparse
from ..adapters.tables import from_tables, to_tables
from ..canonical import canonicalize, ordered, orient, position, record_bytes, wire
from ..io import jcs, loads
from ..manifest import _sign, seal, snapshot_id
from ..merkle import Tree
from ..models import Document, Graph, Record
from ..proofs import Index, prove
from ..roots import descriptor, descriptor_root, graph_root
from ..signatures import PrivateKey
from ..snapshots import prepare_update
from ..verification import verify_graph, verify_manifest, verify_proof
from . import flat
from .design import Case, edit, stats

COLUMNS = """case experiment family nodes edges leaves density components degree_min degree_max
degree_mean representation seed phase trial operation method partition sample leaf_index edit batch
strategy changed_leaves hashes_recomputed maintenance_ns time_ns bytes record_bytes proof_bytes
path_bytes manifest_bytes bundle_bytes peak_bytes status reason""".split()


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def timed[T](fn: Callable[[], T]) -> tuple[int, T]:
    start = perf_counter_ns()
    result = fn()
    return perf_counter_ns() - start, result


def inputs(graph: Graph) -> dict[str, Callable[[], Graph]]:
    nxg = to_networkx(graph)
    tables = to_tables(graph)
    csr = to_sparse(graph)
    coo = to_sparse(graph, layout="coo")
    return {
        "networkx": lambda: from_networkx(nxg),
        "tables": lambda: from_tables(tables),
        "csr": lambda: from_sparse(csr),
        "coo": lambda: from_sparse(coo),
    }


def peak_bytes(fn: Callable[[], Any]) -> int:
    tracemalloc.start()
    try:
        value = fn()
        peak = tracemalloc.get_traced_memory()[1]
        del value
        return peak
    finally:
        tracemalloc.stop()


class Trial:
    def __init__(self, case: Case, graph: Graph, config: Document):
        self.case = case
        self.graph = graph
        self.config = config
        self.rng = random.Random(case.seed)
        self.key = PrivateKey.generate()
        self.pub = self.key.public_key()
        self.manifest = seal(graph, self.key, "benchmark")
        self.desc = self.manifest["body"]["descriptor"]
        self.root = self.manifest["body"]["graph_root"]
        self.rows: list[Document] = []
        self.meta = dict(
            case=case.name,
            experiment=case.experiment,
            family=case.family,
            seed=case.seed,
            representation="native",
            method="merkle",
            bytes=sum(map(len, canonicalize(graph))),
            **stats(graph),
        )
        check(verify_graph(graph, self.manifest, self.pub).ok, "preflight verification failed")
        self.representations = inputs(graph) if case.experiment == "representation" else {}
        for load in self.representations.values():
            check(graph_root(load()) == self.root, "representation changed graph")
        if case.experiment == "update":
            self.index = Index.build(graph, self.manifest, self.pub)
        if case.experiment == "verification":
            self.flat = flat.sign(graph, self.key)
            check(flat.verify(graph, self.flat, self.pub), "flat verification failed")
        if case.experiment in ("topology", "density", "demo", "river", "real"):
            self.native = to_native(graph)
            self.raw = jcs(self.native)
            self.sorted = ordered(graph)
            self.encoded = tuple(map(record_bytes, self.sorted))
            self.items = self.keys()
            self.rng.shuffle(self.items)

    def keys(self) -> list[tuple[tuple[bytes, ...], Record]]:
        result = []
        for raw in chain[Record](self.graph.nodes, self.graph.edges):
            rec = orient(raw, self.graph.directed)
            result.append((position(rec), rec))
        return result

    def add(self, operation: str, elapsed: int | None, **extra: Any) -> None:
        self.rows.append(
            self.meta | dict(operation=operation, time_ns=elapsed, status="ok") | extra
        )

    def pipeline(self) -> None:
        graph = self.graph

        def end_to_end() -> bool:
            parsed = from_native(loads(self.raw))
            signed = seal(parsed, self.key, "benchmark")
            return (
                verify_graph(parsed, signed, self.pub).ok
                and signed["body"]["graph_root"] == self.root
            )

        actions: list[tuple[str, Callable[[], Any]]] = [
            ("parse", lambda: loads(self.raw)),
            ("validate", lambda: from_native(self.native)),
            ("canonicalize", self.keys),
            ("sort", lambda: sorted(self.items, key=lambda item: (len(item[0]), item[0]))),
            ("encode", lambda: tuple(map(record_bytes, self.sorted))),
            ("tree", lambda: Tree.build(self.encoded)),
            ("sign", lambda: _sign(self.desc, self.key, "benchmark", None)),
            ("verify_manifest", lambda: verify_manifest(self.manifest, self.pub).ok),
            ("verify_full", lambda: verify_graph(graph, self.manifest, self.pub).ok),
            ("seal", lambda: seal(graph, self.key, "benchmark")),
            ("end_to_end", end_to_end),
        ]
        self.rng.shuffle(actions)
        for name, fn in actions:
            elapsed, result = timed(fn)
            if name == "tree":
                check(result.root.hex() == self.desc["tree_root"], "tree mismatch")
            elif name == "sort":
                check(tuple(r for _, r in result) == self.sorted, "sort mismatch")
            elif name in ("sign", "seal"):
                check(
                    verify_manifest(result, self.pub).ok
                    and result["body"]["graph_root"] == self.root,
                    "signing mismatch",
                )
            elif name in ("verify_manifest", "verify_full", "end_to_end"):
                check(result is True, "verification mismatch")
            elif name == "validate":
                check(graph_root(result) == self.root, "validated content mismatch")
            self.add(name, elapsed)
            del result

    def load_and_seal(self, load: Callable[[], Graph]) -> Document:
        return seal(load(), self.key, "benchmark")

    def representation(self) -> None:
        names = list(self.representations)
        self.rng.shuffle(names)
        for name in names:
            load = self.representations[name]
            elapsed, graph = timed(load)
            check(graph_root(graph) == self.root, "adapter failed fidelity check")
            self.add("load", elapsed, representation=name)
            elapsed, manifest = timed(partial(self.load_and_seal, load))
            check(manifest["body"]["graph_root"] == self.root, "representation mismatch")
            self.add("load_and_seal", elapsed, representation=name)

    def verification(self) -> None:
        actions: list[tuple[str, str, Callable[[], Any]]] = [
            ("merkle", "seal", lambda: seal(self.graph, self.key, "benchmark")),
            ("flat", "seal", lambda: flat.sign(self.graph, self.key)),
            ("merkle", "verify_full", lambda: verify_graph(self.graph, self.manifest, self.pub).ok),
            ("flat", "verify_full", lambda: flat.verify(self.graph, self.flat, self.pub)),
        ]
        self.rng.shuffle(actions)
        for method, name, fn in actions:
            elapsed, result = timed(fn)
            if name == "seal":
                valid = (
                    flat.verify(self.graph, result, self.pub)
                    if method == "flat"
                    else verify_graph(self.graph, result, self.pub).ok
                )
            else:
                valid = result is True
            check(valid, "verification comparison failed")
            self.add(name, elapsed, method=method)
        self.add(
            "verify_proof", None, method="flat", status="unsupported", reason="no membership proof"
        )

    def proof(self) -> None:
        elapsed, idx = timed(lambda: Index.build(self.graph, self.manifest, self.pub))
        self.add("build_index", elapsed)
        elapsed, verified = timed(lambda: verify_graph(self.graph, self.manifest, self.pub))
        check(verified.ok, "proof baseline failed")
        self.add("verify_full", elapsed)
        n, m = len(self.graph.nodes), len(self.graph.edges)
        selections = []
        for part, start, size in (("node", 0, n), ("edge", n, m)):
            for label, i in [
                ("first", 0),
                ("middle", size // 2),
                ("last", size - 1),
                ("random", self.rng.randrange(size)),
            ]:
                selections.append((part, label, start + i))
        self.rng.shuffle(selections)
        for part, label, row in selections:
            expected = idx.records[row]
            gen, p = timed(partial(prove, idx, self.manifest, self.pub, expected))
            elapsed, result = timed(partial(verify_proof, p, self.manifest, self.pub, expected))
            check(result.ok and p["leaf_index"] == row, "proof mismatch")
            pb = len(jcs(p))
            mb = len(jcs(self.manifest))
            rb = len(jcs(wire(expected)))
            extra = dict(
                partition=part,
                sample=label,
                leaf_index=row,
                record_bytes=rb,
                proof_bytes=pb,
                path_bytes=len(jcs({k: v for k, v in p.items() if k != "record"})),
                manifest_bytes=mb,
                bundle_bytes=pb + mb + rb,
            )
            self.add("generate_proof", gen, **extra)
            self.add("verify_proof", elapsed, **extra)

    def updates(self) -> None:
        batches = [
            (kind, b) for kind in ("weight", "insert", "delete") for b in self.config["batches"]
        ]
        self.rng.shuffle(batches)
        for kind, batch in batches:
            graph = edit(self.graph, kind, batch, self.case.seed)
            if graph is None:
                self.add(
                    "update",
                    None,
                    edit=kind,
                    batch=batch,
                    status="skipped",
                    reason="infeasible batch",
                )
                continue
            methods = ["indexed", "rebuild"]
            self.rng.shuffle(methods)
            for method in methods:
                start = perf_counter_ns()
                change = prepare_update(self.index, graph, rebuild=method == "rebuild")
                child = _sign(
                    change.descriptor, self.key, "benchmark", None, 2, self.index.snapshot_id
                )
                sid = snapshot_id(child)
                elapsed = perf_counter_ns() - start
                fresh = descriptor_root(descriptor(graph))
                check(
                    change.graph_root == fresh
                    and verify_manifest(child, self.pub).snapshot_id == sid,
                    "update differs from fresh rebuild",
                )
                self.add(
                    "update", elapsed, method=method, edit=kind, batch=batch, **change.metrics()
                )

    def run(self) -> list[Document]:
        operation = {
            "representation": self.representation,
            "verification": self.verification,
            "proof": self.proof,
            "update": self.updates,
        }.get(self.case.experiment, self.pipeline)
        for phase, count in [
            ("cold", 1),
            ("warmup", self.config["warmups"]),
            ("warm", self.config["repetitions"]),
        ]:
            for i in range(count):
                self.meta.update(phase=phase, trial=i)
                operation()
        self.meta.update(phase="memory", trial=0)
        if self.representations:
            for name, loader in self.representations.items():
                peak = peak_bytes(partial(self.load_and_seal, loader))
                self.add("memory_load_and_seal", None, representation=name, peak_bytes=peak)
        elif self.case.experiment in ("topology", "density", "demo", "river", "real"):
            self.add(
                "memory_seal",
                None,
                peak_bytes=peak_bytes(lambda: seal(self.graph, self.key, "benchmark")),
            )
        return self.rows
