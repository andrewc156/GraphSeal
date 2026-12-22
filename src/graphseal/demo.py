"""Self-checking, ephemeral RiverNets walkthrough."""

from dataclasses import replace
from pathlib import Path

from .adapters.native import read_graph, write_graph
from .adapters.networkx_io import from_networkx, to_networkx
from .canonical import parse_record, wire
from .io import publish, read_json, write_json
from .manifest import seal
from .models import Document
from .proofs import prove
from .river import river
from .signatures import PrivateKey, load_public, public_bytes
from .verification import verify_graph, verify_proof


def demo(out: Path) -> Document:
    out.mkdir(parents=True, exist_ok=True)
    graph = river()
    key = PrivateKey.generate()
    publish(out / "public.pem", public_bytes(key.public_key()))
    public = load_public(out / "public.pem")
    write_graph(out / "original.json", graph)
    collaborator = from_networkx(to_networkx(read_graph(out / "original.json")))
    shuffled = replace(collaborator, nodes=collaborator.nodes[::-1], edges=collaborator.edges[::-1])
    write_graph(out / "reordered.json", shuffled)
    write_graph(out / "edited.json", river(451))
    write_json(out / "seal.json", seal(graph, key, "basin-demo"))
    del key
    manifest = read_json(out / "seal.json")
    write_json(out / "edge.json", wire(graph.edges[-1]))
    expected = parse_record(read_json(out / "edge.json"), False)
    original = read_graph(out / "original.json")
    write_json(out / "proof.json", prove(original, manifest, public, expected))
    proof = read_json(out / "proof.json")
    cases = [
        ("Original", verify_graph(original, manifest, public), "verified", "graph"),
        (
            "Reordered",
            verify_graph(read_graph(out / "reordered.json"), manifest, public),
            "verified",
            "graph",
        ),
        (
            "Edited",
            verify_graph(read_graph(out / "edited.json"), manifest, public),
            "graph_mismatch",
            "graph",
        ),
        ("C → D", verify_proof(proof, manifest, public, expected), "verified", "inclusion"),
        (
            "Changed length",
            verify_proof(proof, manifest, public, river(451).edges[-1]),
            "record_mismatch",
            "inclusion",
        ),
        (
            "Other key",
            verify_graph(original, manifest, PrivateKey.generate().public_key()),
            "wrong_key",
            "signature",
        ),
    ]
    rows = []
    for label, result, code, scope in cases:
        matched = (
            result.code == code
            and getattr(result, scope) == ("verified" if code == "verified" else "failed")
            and result.signature == ("failed" if code == "wrong_key" else "verified")
        )
        rows.append(dict(case=label, expected=code, matched=matched, **result.as_dict()))
    explanation = (
        "The signature authenticates the original manifest. Changing 450 m to 451 m "
        "changes the supplied graph root while the signed statement stays intact. "
        "This bundled public key is for the local demo only."
    )
    artifacts = [
        str(out / name)
        for name in (
            "public.pem",
            "original.json",
            "reordered.json",
            "edited.json",
            "seal.json",
            "edge.json",
            "proof.json",
            "summary.txt",
        )
    ]
    lines = [
        f"{row['case']} — {row['claim']} ({'as expected' if row['matched'] else 'UNEXPECTED'})"
        for row in rows
    ]
    summary = "\n".join(
        [*lines, explanation, "Graph root " + manifest["body"]["graph_root"], *artifacts]
    )
    publish(out / "summary.txt", (summary + "\n").encode())
    return dict(
        code="demo_passed" if all(r["matched"] for r in rows) else "demo_failed",
        cases=rows,
        artifacts=artifacts,
        summary=summary,
    )
