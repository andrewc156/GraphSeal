"""Separate claims for the signed statement, the full graph and one inclusion."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from typing import Literal

from cryptography.exceptions import InvalidSignature

from .canonical import Wire, orient, parse_record, record_bytes, wire
from .io import array, fields, hex_bytes, jcs, uint
from .manifest import Policy, signed_bytes
from .merkle import trace
from .models import Document, Graph, Invalid, Record, require
from .roots import descriptor, descriptor_root
from .signatures import PublicKey, fingerprint

type State = Literal["verified", "failed", "not_checked", "error"]
PROOF_FORMAT = "graphseal-proof-v1"


@dataclass(frozen=True, slots=True)
class Result:
    code: str
    claim: str
    signature: State = "not_checked"
    manifest: State = "not_checked"
    policy: State = "not_checked"
    graph: State = "not_checked"
    inclusion: State = "not_checked"
    chain: State = "not_checked"
    snapshot_id: str | None = None
    graph_root: str | None = None
    record: Wire | None = None

    @property
    def ok(self) -> bool:
        return self.code == "verified"

    @property
    def exit_code(self) -> int:
        if self.ok:
            return 0
        return (
            2
            if "error"
            in (self.signature, self.manifest, self.policy, self.graph, self.inclusion, self.chain)
            else 1
        )

    def as_dict(self) -> Document:
        return asdict(self)

    def check(self) -> None:
        if not self.ok:
            raise Mismatch(self) if self.exit_code == 1 else Invalid(self.claim, self.code)


class Mismatch(Exception):
    def __init__(self, result: Result) -> None:
        super().__init__(result.claim)
        self.result = result


def verify_manifest(
    manifest: Document, public_key: PublicKey, policy: Policy | None = None
) -> Result:
    try:
        envelope = fields(manifest, "body signature_hex", "manifest")
        body = envelope["body"]
        data = signed_bytes(body)
        signature = hex_bytes(envelope["signature_hex"], 64)
    except Invalid as exc:
        return Result("invalid_manifest", str(exc), manifest="error")
    if fingerprint(public_key) != body["signer_key_id"]:
        return Result(
            "wrong_key", "Signer verification failed", signature="failed", manifest="failed"
        )
    try:
        public_key.verify(signature, data)
    except InvalidSignature:
        return Result(
            "invalid_signature", "Signature failed", signature="failed", manifest="failed"
        )
    root = descriptor_root(body["descriptor"])
    if root != body["graph_root"]:
        return Result(
            "descriptor_mismatch",
            "Signed descriptor and graph root disagree",
            signature="verified",
            manifest="failed",
        )
    sid = sha256(data).hexdigest()
    result = Result(
        "verified",
        "Signed manifest verified",
        signature="verified",
        manifest="verified",
        graph_root=root,
        snapshot_id=sid,
    )
    if policy is None or policy == Policy():
        return result
    if (
        (policy.dataset_id is not None and policy.dataset_id != body["dataset_id"])
        or (policy.snapshot_id is not None and policy.snapshot_id != sid)
        or (policy.min_revision is not None and policy.min_revision > body["revision"])
    ):
        return replace(
            result, code="policy_mismatch", claim="Snapshot policy failed", policy="failed"
        )
    return replace(result, policy="verified")


def verify_graph(
    graph: Graph, manifest: Document, public_key: PublicKey, policy: Policy | None = None
) -> Result:
    result = verify_manifest(manifest, public_key, policy)
    if not result.ok:
        return result
    actual = descriptor(graph)
    if (
        jcs(actual) != jcs(manifest["body"]["descriptor"])
        or descriptor_root(actual) != result.graph_root
    ):
        return replace(
            result,
            code="graph_mismatch",
            claim="Signature valid, graph content mismatch",
            graph="failed",
        )
    return replace(result, claim="Full graph verified", graph="verified")


def verify_proof(
    proof: Document,
    manifest: Document,
    public_key: PublicKey,
    expected: Record,
    policy: Policy | None = None,
) -> Result:
    result = verify_manifest(manifest, public_key, policy)
    if not result.ok:
        return result
    d = manifest["body"]["descriptor"]
    try:
        p = fields(proof, "format snapshot_id record leaf_index tree_size siblings", "proof")
        require(p["format"] == PROOF_FORMAT, "unsupported proof")
        hex_bytes(p["snapshot_id"])
        size = uint(p["tree_size"], 1)
        index = uint(p["leaf_index"])
        require(index < size, "index out of range")
        siblings = [hex_bytes(s) for s in array(p["siblings"], 53)]
        record = orient(parse_record(p["record"], d["multigraph"]), d["directed"])
        encoded = record_bytes(record)
        require(jcs(p["record"]) == encoded, "noncanonical proof record")
        if p["snapshot_id"] != result.snapshot_id or size != d["node_count"] + d["edge_count"]:
            return replace(
                result, code="snapshot_mismatch", claim="Wrong snapshot or size", inclusion="failed"
            )
        if (index < d["node_count"]) != (p["record"][0] == "node"):
            return replace(
                result,
                code="partition_mismatch",
                claim="Wrong record partition",
                inclusion="failed",
            )
        if record_bytes(orient(expected, d["directed"])) != encoded:
            return replace(
                result, code="record_mismatch", claim="Record mismatch", inclusion="failed"
            )
        root = trace(encoded, index, size, siblings)[-1]
    except Invalid as exc:
        return replace(result, code="invalid_proof", claim=str(exc), inclusion="error")
    if root.hex() != d["tree_root"]:
        return replace(
            result, code="path_mismatch", claim="Proof root mismatch", inclusion="failed"
        )
    return replace(
        result, claim="Record inclusion verified", record=wire(record), inclusion="verified"
    )
