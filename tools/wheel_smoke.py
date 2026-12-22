"""Run with the wheel environment's Python, without a checkout on the search path."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def smoke(directory: Path) -> None:
    cli = Path(sys.executable).parent / (
        "graphseal.exe" if sys.platform == "win32" else "graphseal"
    )

    def call(command: str, code: int = 0) -> dict:
        result = subprocess.run(
            [str(cli), *command.split(), "--json"],
            cwd=directory,
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
        )
        if result.returncode != code:
            raise RuntimeError(f"{command} exited {result.returncode} · {result.stderr}")
        return json.loads(result.stdout)

    demo = call("demo --out runs/demo")
    assert len(demo["cases"]) == 6 and all(row["matched"] for row in demo["cases"])
    assert call("inspect runs/demo/original.json")["descriptor"]["node_count"] == 5
    trust = "--public-key runs/demo/public.pem"
    opts = f"--seal runs/demo/seal.json {trust}"
    assert call(f"verify-manifest runs/demo/seal.json {trust}")["graph"] == "not_checked"
    assert call(f"verify runs/demo/reordered.json {opts}")["graph"] == "verified"
    assert call(f"verify runs/demo/edited.json {opts}", 1)["code"] == "graph_mismatch"
    call(
        f"prove runs/demo/original.json {opts} --record runs/demo/edge.json --out runs/demo/fresh-proof.json"
    )
    delta = call("diff runs/demo/original.json runs/demo/edited.json")
    assert delta["changes"]["attributes"][0]["after"] == ["int", "451"]
    for name in ("original", "reordered", "edited"):
        (directory / f"runs/demo/{name}.json").unlink()
    assert (
        call(f"verify-proof runs/demo/fresh-proof.json {opts} --expected runs/demo/edge.json")[
            "inclusion"
        ]
        == "verified"
    )
    subprocess.run(
        [sys.executable, "-I", "-m", "graphseal", "--help"],
        cwd=directory,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "from graphseal.research.design import configuration; assert configuration('quick')['seeds']",
        ],
        cwd=directory,
        check=True,
    )
    print(
        "Wheel passed the demo, inspection, manifest, full graph, mismatch, proof, diff and package data checks."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        smoke(Path(directory))
