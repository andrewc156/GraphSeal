"""Bounded local workers with atomic, per-configuration CSV checkpoints."""

from __future__ import annotations

import csv
import io
import multiprocessing as mp
import platform
import subprocess
import sys
import time
from hashlib import sha256
from importlib import metadata
from pathlib import Path
from uuid import uuid4

import psutil

from ..adapters.graphml import read_graphml
from ..io import jcs, publish, read_bytes, read_json, write_json
from ..manifest import timestamp
from ..models import Document, Invalid, require
from .design import Case, cases, configuration, generate, preflight
from .trials import COLUMNS, Trial


def environment() -> Document:
    versions: dict[str, str | None] = {}
    for package in (
        "graphseal",
        "networkx",
        "cryptography",
        "defusedxml",
        "numpy",
        "scipy",
        "psutil",
        "pandas",
        "matplotlib",
        "jupyter",
        "streamlit",
        "plotly",
        "rfc8785",
    ):
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = None
    implementation = sha256()
    package_root = Path(__file__).resolve().parents[1]
    for module in sorted(package_root.rglob("*.py")):
        implementation.update(module.relative_to(package_root).as_posix().encode() + b"\0")
        implementation.update(sha256(module.read_bytes()).digest())
    git: Document = {"revision": None, "dirty": None}
    source = Path(__file__).resolve().parents[3]
    if (source / ".git").exists():
        try:

            def query(*args: str) -> str:
                return subprocess.check_output(
                    ["git", *args], cwd=source, stderr=subprocess.DEVNULL, text=True, timeout=5
                ).strip()

            git = dict(
                revision=query("rev-parse", "HEAD"), dirty=bool(query("status", "--porcelain"))
            )
        except (OSError, subprocess.SubprocessError):
            pass
    return dict(
        created_utc=timestamp(),
        python=platform.python_version(),
        os=platform.system(),
        release=platform.release(),
        architecture=platform.machine(),
        cpu=platform.processor(),
        logical_cpus=psutil.cpu_count(),
        ram_bytes=psutil.virtual_memory().total,
        dependencies=versions,
        implementation_sha256=implementation.hexdigest(),
        git=git,
        format="graphseal-graph-v1",
        run_id=uuid4().hex,
    )


def csv_bytes(rows: list[Document], header: bool = True) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=COLUMNS)
    if header:
        writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def _worker(
    case: Case, config: Document, directory: Path, real: Path | None, mapping: Path | None
) -> None:
    try:
        graph = (
            read_graphml(real, read_json(mapping))
            if real and mapping
            else generate(case, config["disconnected"])
        )
        rows = Trial(case, graph, config).run()
        fragment = csv_bytes(rows, False)
        publish(directory / f"{case.name}.csv", fragment, replace=True)
        event = dict(
            case=case.name, status="complete", rows=len(rows), sha256=sha256(fragment).hexdigest()
        )
    except MemoryError:
        event = dict(case=case.name, status="skipped", reason="worker memory limit")
    except Exception as exc:
        # Explicitly suppress paths and GraphML field contents in shareable results.
        reason = type(exc).__name__
        if not real and isinstance(exc, Invalid | RuntimeError):
            reason += f" {exc}"
        event = dict(case=case.name, status="failed", reason=reason)
    write_json(directory / f"{case.name}.json", event, replace=True)


def _execute(
    case: Case, cfg: Document, directory: Path, real: Path | None, mapping: Path | None
) -> Document:
    checkpoint = directory / f"{case.name}.json"
    reason = preflight(case, cfg["memory_mb"], psutil.virtual_memory().available)
    if real and real.stat().st_size * 20 > cfg["memory_mb"] * 1024**2:
        reason = "GraphML allocation estimate exceeds memory budget"
    if reason:
        return dict(case=case.name, status="skipped", reason=reason)
    proc = mp.get_context("spawn").Process(
        target=_worker, args=(case, cfg, directory, real, mapping)
    )
    start = time.monotonic()
    proc.start()
    try:
        while proc.is_alive():
            proc.join(0.05)
            if not proc.is_alive():
                break
            try:
                rss = psutil.Process(proc.pid).memory_info().rss
            except psutil.NoSuchProcess:
                break
            if rss > cfg["memory_mb"] * 1024**2 or time.monotonic() - start > cfg["timeout_s"]:
                reason = "RSS limit" if rss > cfg["memory_mb"] * 1024**2 else "wall time limit"
                return dict(case=case.name, status="skipped", reason=reason)
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join()
    if proc.exitcode or not checkpoint.exists():
        return dict(case=case.name, status="failed", reason=f"worker exit {proc.exitcode}")
    return read_json(checkpoint)


def _completed(case: Case, directory: Path) -> Document | None:
    try:
        event = read_json(directory / f"{case.name}.json")
        if (
            type(event) is dict
            and event.get("case") == case.name
            and event.get("status") == "complete"
            and sha256(read_bytes(directory / f"{case.name}.csv")).hexdigest()
            == event.get("sha256")
        ):
            return event
    except (Invalid, FileNotFoundError):
        pass
    return None


def benchmark(
    out: Path,
    profile: str = "quick",
    *,
    config: Path | None = None,
    resume: bool = False,
    memory_mb: int | None = None,
    timeout_s: int | None = None,
    real: Path | None = None,
    mapping: Path | None = None,
    quiet: bool = False,
) -> Document:
    require((real is None) == (mapping is None), "provide both --graphml and --mapping")
    cfg = configuration(profile, config)
    for name, value in (("memory_mb", memory_mb), ("timeout_s", timeout_s)):
        if value is not None:
            require(value > 0, "resource limits must be positive")
            cfg[name] = value
    cfg["real_selected"] = real is not None
    if resume:
        require(jcs(read_json(out / "config.json")) == jcs(cfg), "resume configuration mismatch")
        previous = read_json(out / "environment.json")
        current = environment()
        require(
            previous["dependencies"] == current["dependencies"]
            and previous["python"] == current["python"]
            and previous.get("implementation_sha256") == current["implementation_sha256"]
            and previous["architecture"] == current["architecture"]
            and previous["os"] == current["os"],
            "resume environment mismatch",
        )
    else:
        if out.exists():
            out = out.with_name(f"{out.name}-{uuid4().hex[:10]}")
        out.mkdir(parents=True)
        write_json(out / "config.json", cfg)
        write_json(out / "environment.json", environment())
    directory = out / "checkpoints"
    directory.mkdir(exist_ok=True)
    events = []
    plan = cases(cfg)
    plan.append(Case("real", "local_graphml", 0, 0, 0))
    complete = []
    for case in plan:
        checkpoint = directory / f"{case.name}.json"
        fragment = directory / f"{case.name}.csv"
        is_real = case.experiment == "real"
        prior = _completed(case, directory) if resume else None
        if prior is not None:
            event = prior
        elif is_real and not real:
            event = dict(
                case=case.name, status="skipped", reason="no real GraphML explicitly selected"
            )
        else:
            event = _execute(
                case, cfg, directory, real if is_real else None, mapping if is_real else None
            )
        if event["status"] == "complete":
            complete.append(fragment)
        write_json(checkpoint, event, replace=True)
        events.append(event)
        write_json(out / "completion.json", events, replace=True)
        if not quiet:
            print(case.name, event["status"], event.get("reason", ""), file=sys.stderr, flush=True)
    publish(
        out / "measurements.csv",
        csv_bytes([]) + b"".join(read_bytes(p) for p in complete),
        replace=True,
    )
    failures = sum(e["status"] == "failed" for e in events)
    return dict(
        code="benchmark_failed" if failures else "benchmark_complete",
        run=str(out),
        completed=len(complete),
        skipped=len(events) - len(complete) - failures,
        failed=failures,
    )
