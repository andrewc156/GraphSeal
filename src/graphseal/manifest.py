from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from .io import fields, hex_bytes, jcs, uint
from .models import Document, Graph, Invalid, require, text
from .roots import descriptor, descriptor_root, validate_descriptor
from .signatures import PrivateKey, fingerprint

FORMAT = "graphseal-manifest-v1"
PREFIX = b"GraphSeal/manifest/v1\0"


@dataclass(frozen=True, slots=True)
class Policy:
    dataset_id: str | None = None
    snapshot_id: str | None = None
    min_revision: int | None = None

    def __post_init__(self) -> None:
        if self.dataset_id is not None:
            require(bool(text(self.dataset_id)), "empty dataset")
        if self.snapshot_id is not None:
            hex_bytes(self.snapshot_id)
        if self.min_revision is not None:
            uint(self.min_revision, 1)


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_body(raw: Any) -> Document:
    body = fields(
        raw,
        "format algorithm dataset_id revision created_utc parent_snapshot_id "
        "signer_key_id descriptor graph_root",
        "manifest body",
    )
    require(
        body["format"] == FORMAT and body["algorithm"] == "Ed25519", "unknown manifest or algorithm"
    )
    require(bool(text(body["dataset_id"])), "empty dataset")
    rev = uint(body["revision"], 1)
    created = text(body["created_utc"])
    require(
        re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", created)
        is not None,
        "expected UTC timestamp with second precision",
    )
    try:
        datetime.fromisoformat(created)
    except ValueError as exc:
        raise Invalid("invalid UTC timestamp") from exc
    if rev == 1:
        require(body["parent_snapshot_id"] is None, "revision 1 has no parent")
    else:
        hex_bytes(body["parent_snapshot_id"])
    hex_bytes(body["signer_key_id"])
    hex_bytes(body["graph_root"])
    validate_descriptor(body["descriptor"])
    return body


def signed_bytes(body: Document) -> bytes:
    return PREFIX + jcs(validate_body(body))


def snapshot_id(manifest: Document) -> str:
    envelope = fields(manifest, "body signature_hex", "manifest")
    hex_bytes(envelope["signature_hex"], 64)
    return sha256(signed_bytes(envelope["body"])).hexdigest()


def _sign(
    desc: Document,
    key: PrivateKey,
    dataset_id: str,
    created_utc: str | None,
    revision: int = 1,
    parent: str | None = None,
) -> Document:
    body = dict(
        format=FORMAT,
        algorithm="Ed25519",
        dataset_id=dataset_id,
        revision=revision,
        created_utc=timestamp() if created_utc is None else created_utc,
        parent_snapshot_id=parent,
        signer_key_id=fingerprint(key.public_key()),
        descriptor=desc,
        graph_root=descriptor_root(desc),
    )
    return {"body": body, "signature_hex": key.sign(signed_bytes(body)).hex()}


def seal(
    graph: Graph, key: PrivateKey, dataset_id: str, *, created_utc: str | None = None
) -> Document:
    return _sign(descriptor(graph), key, dataset_id, created_utc)
