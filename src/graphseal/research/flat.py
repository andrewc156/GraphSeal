"""Independent signed flat baseline for experiment inputs only. No inclusion support."""

from __future__ import annotations

from hashlib import sha256

from cryptography.exceptions import InvalidSignature

from ..canonical import canonicalize, encode_attrs, framed
from ..io import jcs
from ..models import Document, Graph
from ..signatures import PrivateKey, PublicKey, fingerprint

PREFIX = b"GraphSeal/flat-manifest/v1\0"


def statement(graph: Graph, key: PublicKey) -> bytes:
    digest = sha256(b"GraphSeal/flat-records/v1\0")
    for part in framed(canonicalize(graph)):
        digest.update(part)
    meta = dict(
        format="graphseal-flat-v1",
        algorithm="Ed25519",
        signer_key_id=fingerprint(key),
        directed=graph.directed,
        multigraph=graph.multigraph,
        attributes=encode_attrs(graph.attrs),
        node_count=len(graph.nodes),
        edge_count=len(graph.edges),
        digest=digest.hexdigest(),
    )
    return PREFIX + jcs(meta)


def sign(graph: Graph, key: PrivateKey) -> Document:
    data = statement(graph, key.public_key())
    return dict(statement=data, signature=key.sign(data))


def verify(graph: Graph, envelope: Document, key: PublicKey) -> bool:
    try:
        key.verify(envelope["signature"], envelope["statement"])
    except InvalidSignature:
        return False
    return statement(graph, key) == envelope["statement"]
