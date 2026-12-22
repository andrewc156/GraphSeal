"""Terminal interface. No passphrases in argv or result documents."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
import warnings
from pathlib import Path
from typing import Never

from .adapters.native import read_graph
from .canonical import parse_record
from .demo import demo
from .io import read_json, write_json
from .manifest import Policy, seal, snapshot_id
from .models import Document, Invalid, require
from .proofs import Index, prove
from .roots import descriptor, descriptor_root
from .signatures import generate_keys, load_private, load_public
from .snapshots import cache_document, diff, load_index, update, verify_chain
from .verification import Mismatch, Result, verify_graph, verify_manifest, verify_proof

LIMITS = (
    "Select a trusted public key independently. Signatures cannot establish freshness, "
    "data quality or key ownership. Inclusion cannot establish a complete neighborhood."
)
STATEMENT_LIMIT = 40 * 1024 * 1024


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        raise Invalid(message, "usage_error")


def parser() -> Parser:
    root = Parser(prog="graphseal", description="Verify labeled graph snapshots.", epilog=LIMITS)
    sub = root.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        cmd = sub.add_parser(name, help=help_text, description=help_text, epilog=LIMITS)
        cmd.add_argument("--json", action="store_true", help="Machine-readable output")
        return cmd

    def output(cmd: argparse.ArgumentParser) -> None:
        cmd.add_argument("--out", type=Path, required=True, help="New output path")

    def trust(cmd: argparse.ArgumentParser) -> None:
        cmd.add_argument("--public-key", required=True, type=Path, help="Independently trusted PEM")
        cmd.add_argument("--expected-dataset", "--expected-dataset-id")
        cmd.add_argument("--expected-snapshot", "--expected-snapshot-id")
        cmd.add_argument("--min-revision", type=int)

    output(command("demo", "Generate and check six synthetic river cases in a fresh directory."))
    command("inspect", "Parse native JSON without authentication.").add_argument("graph", type=Path)
    cmd = command("fingerprint", "Show SHA-256 of a public key for out-of-band comparison.")
    cmd.add_argument("key", type=Path)
    cmd = command("keygen", "Generate a passphrase-protected Ed25519 key pair.")
    for flag in ("--private", "--public"):
        cmd.add_argument(flag, type=Path, required=True)
    cmd = command("seal", "Sign a new dataset at revision 1.")
    cmd.add_argument("graph", type=Path)
    cmd.add_argument("--dataset", required=True)
    cmd.add_argument("--private-key", type=Path, required=True)
    output(cmd)
    cmd = command("verify-manifest", "Authenticate a signed statement only.")
    cmd.add_argument("seal", type=Path)
    trust(cmd)
    for name, description in [
        ("verify", "Authenticate the complete graph."),
        ("prove", "Prove a typed identity against a verified graph."),
        ("verify-proof", "Verify the expected typed record without the graph."),
    ]:
        cmd = command(name, description)
        trust(cmd)
        cmd.add_argument("--seal", required=True, type=Path)
        cmd.add_argument("proof" if name == "verify-proof" else "graph", type=Path)
        if name == "prove":
            cmd.add_argument("--record", type=Path, required=True)
            output(cmd)
        elif name == "verify-proof":
            cmd.add_argument("--expected", type=Path, required=True)
    cmd = command(
        "import-graphml", "Convert a trusted local GraphML file to native JSON. Never use uploads."
    )
    cmd.add_argument("source", type=Path)
    cmd.add_argument("--mapping", type=Path, required=True)
    output(cmd)
    cmd = command("diff", "Compare both complete sources. Authentication is optional per side.")
    for side in ("before", "after"):
        cmd.add_argument(side, type=Path)
        cmd.add_argument(f"--{side}-seal", type=Path)
        cmd.add_argument(f"--{side}-key", type=Path)
    cmd = command("update", "Verify the parent and sign a new consecutive revision.")
    cmd.add_argument("graph", type=Path)
    cmd.add_argument("--parent", type=Path, required=True)
    cmd.add_argument("--private-key", type=Path, required=True)
    cmd.add_argument("--base", type=Path, help="Original graph for indexed updates")
    cmd.add_argument("--index", type=Path, help="Disposable parent cache. Requires --base.")
    cmd.add_argument("--index-out", type=Path, help="New child cache")
    trust(cmd)
    output(cmd)
    cmd = command("verify-chain", "Verify a complete local history from revision one.")
    cmd.add_argument("manifests", nargs="+", type=Path)
    trust(cmd)
    cmd = command("benchmark", "Run bounded local trials. Requires graphseal[research].")
    cmd.add_argument("--profile", choices=["quick", "standard", "full"], default="quick")
    cmd.add_argument("--config", type=Path)
    cmd.add_argument("--resume", action="store_true")
    cmd.add_argument("--memory-mb", type=int)
    cmd.add_argument("--timeout-s", type=int)
    cmd.add_argument("--graphml", type=Path, help="Explicit trusted local GraphML only")
    cmd.add_argument("--mapping", type=Path)
    output(cmd)
    cmd = command("report", "Analyze saved measurements. Requires graphseal[research].")
    cmd.add_argument("run", type=Path)
    cmd = command(
        "dashboard", "Launch the loopback-only read-only viewer. Requires graphseal[dashboard]."
    )
    cmd.add_argument("--runs", type=Path, default=Path("runs"))
    cmd.add_argument("--public-key", type=Path, help="Independently trusted public PEM")
    cmd.add_argument("--port", type=int, default=8501)
    return root


def password(confirm: bool = False) -> bytes:
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            value = getpass.getpass("Signing key passphrase: ")
            require(bool(value), "empty passphrase")
            if confirm:
                require(value == getpass.getpass("Repeat passphrase: "), "passphrases differ")
            return value.encode()
        except (EOFError, getpass.GetPassWarning) as exc:
            raise Invalid("a protected interactive terminal is required") from exc


def outcome(result: Result) -> tuple[Document, int]:
    return result.as_dict(), result.exit_code


def run(args: argparse.Namespace) -> tuple[Document, int]:
    cmd = args.command
    if cmd == "dashboard":
        import importlib.util
        import subprocess

        if any(importlib.util.find_spec(dep) is None for dep in ("streamlit", "plotly", "pandas")):
            raise ImportError("install graphseal[dashboard]")
        require(0 < args.port < 65536, "invalid port")
        params = ["--runs", str(args.runs.resolve())]
        if args.public_key:
            params += ["--public-key", str(args.public_key.resolve())]
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(Path(__file__).with_name("dashboard.py")),
                "--server.address=127.0.0.1",
                "--server.headless=true",
                "--browser.gatherUsageStats=false",
                f"--server.port={args.port}",
                "--",
                *params,
            ],
            stdout=sys.stderr,
            check=False,
        )
        if process.returncode:
            raise RuntimeError("dashboard stopped unexpectedly")
        return dict(code="dashboard_stopped"), 0
    if cmd in ("benchmark", "report"):
        from importlib.util import find_spec

        deps = ("pandas", "matplotlib") if cmd == "report" else ("scipy", "psutil")
        if any(find_spec(dep) is None for dep in deps):
            raise ImportError("install graphseal[research]")
    if cmd == "report":
        from .research.report import report as analyze

        return analyze(args.run), 0
    if cmd == "benchmark":
        from .research.runner import benchmark

        report = benchmark(
            args.out,
            args.profile,
            config=args.config,
            resume=args.resume,
            memory_mb=args.memory_mb,
            timeout_s=args.timeout_s,
            real=args.graphml,
            mapping=args.mapping,
            quiet=args.json,
        )
        return report, 3 if report["failed"] else 0
    if cmd == "import-graphml":
        from .adapters.graphml import read_graphml
        from .adapters.native import write_graph

        imported = read_graphml(args.source, read_json(args.mapping))
        write_graph(args.out, imported)
        return dict(
            code="parsed",
            authentication="not_checked",
            nodes=len(imported.nodes),
            edges=len(imported.edges),
            out=str(args.out),
        ), 0
    if cmd == "demo":
        report = demo(args.out)
        return report, 0 if report["code"] == "demo_passed" else 1
    if cmd == "fingerprint":
        from .signatures import fingerprint

        return dict(
            code="parsed",
            authentication="not_checked",
            fingerprint=fingerprint(load_public(args.key)),
        ), 0
    if cmd == "keygen":
        kid = generate_keys(args.private, args.public, password(True))
        return dict(code="created", fingerprint=kid), 0
    if cmd == "inspect":
        desc = descriptor(read_graph(args.graph))
        return dict(
            code="parsed",
            authentication="not_checked",
            descriptor=desc,
            graph_root=descriptor_root(desc),
        ), 0
    if cmd == "seal":
        graph = read_graph(args.graph)
        manifest = seal(graph, load_private(args.private_key, password()), args.dataset)
        write_json(args.out, manifest)
        return dict(code="sealed", snapshot_id=snapshot_id(manifest), out=str(args.out)), 0
    if cmd == "diff":
        before, after = read_graph(args.before), read_graph(args.after)
        states: Document = {}
        for name, source in [("before", before), ("after", after)]:
            statement = getattr(args, name + "_seal")
            trust_path = getattr(args, name + "_key")
            require(bool(statement) == bool(trust_path), f"{name} needs both seal and trusted key")
            states[name] = (
                verify_graph(
                    source, read_json(statement, STATEMENT_LIMIT), load_public(trust_path)
                ).as_dict()
                if statement
                else {"graph": "not_checked", "manifest": "not_checked", "signature": "not_checked"}
            )
        return dict(code="compared", verification=states, changes=diff(before, after)), 0
    key = load_public(args.public_key)
    policy = Policy(args.expected_dataset, args.expected_snapshot, args.min_revision)
    if cmd == "verify-chain":
        return outcome(
            verify_chain([read_json(p, STATEMENT_LIMIT) for p in args.manifests], key, policy)
        )
    if cmd == "update":
        parent = read_json(args.parent, STATEMENT_LIMIT)
        verify_manifest(parent, key, policy).check()
        require(args.base is not None or args.index is None, "--index requires --base")
        base = None
        cache_status = "not_checked"
        if args.base is not None:
            original = read_graph(args.base)
            if args.index:
                protected = [
                    args.base,
                    args.parent,
                    args.graph,
                    args.private_key,
                    args.public_key,
                    args.out,
                    args.index_out,
                ]
                require(
                    all(p is None or p.resolve() != args.index.resolve() for p in protected),
                    "index must be a separate file",
                )
                base, cache_status = load_index(args.index, original, parent, key)
            else:
                base = Index.build(original, parent, key)
        child, change = update(
            read_graph(args.graph),
            parent,
            key,
            load_private(args.private_key, password()),
            base=base,
            policy=policy,
        )
        write_json(args.out, child)
        if args.index_out:
            write_json(args.index_out, cache_document(change.index))
        return dict(
            code="sealed",
            snapshot_id=snapshot_id(child),
            out=str(args.out),
            cache=cache_status,
            **change.metrics(),
        ), 0
    manifest = read_json(args.seal, STATEMENT_LIMIT)
    checked = verify_manifest(manifest, key, policy)
    if not checked.ok or cmd == "verify-manifest":
        return outcome(checked)
    if cmd == "verify":
        return outcome(verify_graph(read_graph(args.graph), manifest, key, policy))
    multi = manifest["body"]["descriptor"]["multigraph"]
    if cmd == "prove":
        requested = parse_record(read_json(args.record, STATEMENT_LIMIT), multi)
        proof = prove(read_graph(args.graph), manifest, key, requested, policy)
        write_json(args.out, proof)
        return dict(code="proof_created", snapshot_id=checked.snapshot_id, out=str(args.out)), 0
    expected = parse_record(read_json(args.expected, STATEMENT_LIMIT), multi)
    return outcome(
        verify_proof(read_json(args.proof, STATEMENT_LIMIT), manifest, key, expected, policy)
    )


def main(argv: list[str] | None = None) -> int:
    tokens = sys.argv[1:] if argv is None else argv
    machine = "--json" in tokens
    if tokens[:1] == ["--json"]:
        tokens = [*tokens[1:], "--json"]
    try:
        result, status = run(parser().parse_args(tokens))
    except Mismatch as exc:
        result, status = outcome(exc.result)
    except Invalid as exc:
        result, status = dict(code=exc.code, status="error", message=str(exc)), 2
    except (ValueError, KeyError) as exc:
        result, status = dict(code="invalid_input", status="error", message=str(exc)), 2
    except (OSError, ImportError, RuntimeError) as exc:
        result, status = dict(code="execution_error", status="error", message=str(exc)), 3
    if status:
        print(result.get("message", result.get("claim", result["code"])), file=sys.stderr)
    if machine:
        print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    elif "summary" in result:
        print(
            result["summary"]
            .encode(sys.stdout.encoding or "utf-8", "backslashreplace")
            .decode(sys.stdout.encoding or "utf-8")
        )
    elif "claim" in result:
        print(result["claim"])
        print(
            " · ".join(
                f"{s}={result[s]}"
                for s in ("signature", "manifest", "policy", "graph", "inclusion", "chain")
            )
        )
        if result["snapshot_id"]:
            print("Snapshot", result["snapshot_id"])
        print(LIMITS)
    elif not status:
        print(json.dumps(result, indent=2))
    return status
