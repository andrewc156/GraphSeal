"""Sign a synthetic source and a separately identified, filtered network."""

from __future__ import annotations

import json
from dataclasses import replace

from graphseal import seal, snapshot_id, verify_graph
from graphseal.io import jcs
from graphseal.models import Document
from graphseal.river import provenance, river
from graphseal.signatures import PrivateKey


def compare() -> Document:
    key = PrivateKey.generate()
    public = key.public_key()
    original = river()
    source = seal(original, key, "synthetic-original")
    verify_graph(original, source, public).check()
    cutoff = 300
    settings = provenance(
        snapshot_id(source), {"minimum_length_m": cutoff}, "filter-short-reaches-v1"
    )
    remaining = []
    for edge in original.edges:
        length = dict(edge.attrs)["length_m"]
        if isinstance(length, int) and length >= cutoff:
            remaining.append(edge)
    filtered = replace(
        original, edges=tuple(remaining), attrs=(("provenance", jcs(settings).decode()),)
    )
    derived = seal(filtered, key, "synthetic-filtered")
    verify_graph(filtered, derived, public).check()
    return dict(
        provenance=settings,
        source_id=source["body"]["dataset_id"],
        derived_id=derived["body"]["dataset_id"],
        derived_snapshot_id=snapshot_id(derived),
        original_root=source["body"]["graph_root"],
        derived_root=derived["body"]["graph_root"],
        before=len(original.edges),
        after=len(filtered.edges),
    )


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
