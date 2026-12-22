import csv
import json
from dataclasses import replace
from pathlib import Path

import pytest

from graphseal import graph_root
from graphseal.io import write_json
from graphseal.models import Invalid
from graphseal.research import flat
from graphseal.research.design import Case, cases, configuration, generate, preflight, stats
from graphseal.river import provenance, river, synthetic_river
from graphseal.signatures import PrivateKey

ROOT = Path(__file__).resolve().parents[1]


def test_design():
    for profile in ("quick", "standard", "full"):
        c = configuration(profile)
        assert c == configuration(profile, ROOT / "experiments" / "configs" / f"{profile}.json")
        assert len({case.name for case in cases(c)}) == len(cases(c))
    trees = [
        generate(Case("topology", family, 30, 29, 1)) for family in ("path", "star", "random_tree")
    ]
    assert len({tree.nodes for tree in trees}) == 1
    assert {stats(g)["components"] for g in trees} == {1}
    assert len({graph_root(g) for g in trees}) == 3
    assert preflight(Case("density", "gnm", 10, 100, 1), 1024, 2**30)
    assert preflight(Case("river", "synthetic_river", 124000, 123999, 1), 10, 2**32)
    assert preflight(Case("x", "x", 3000000, 0, 1), 1024, 2**30)
    r = synthetic_river(100, 17, disconnected=True)
    assert r.directed and len(r.edges) == 98 and stats(r)["components"] == 2
    assert graph_root(r) == graph_root(synthetic_river(100, 17, disconnected=True))
    assert provenance("0" * 64, {"step": 3}, "v1")["transformation_version"] == "v1"


def test_flat():
    k = PrivateKey.generate()
    g = river()
    signed = flat.sign(g, k)
    assert flat.verify(replace(g, nodes=g.nodes[::-1]), signed, k.public_key())
    for changed in (river(451), replace(g, directed=False), replace(g, attrs=(("v", 1),))):
        assert not flat.verify(changed, signed, k.public_key())
    assert not flat.verify(g, signed, PrivateKey.generate().public_key())


def test_runner_resume_and_limits(tmp_path):
    pytest.importorskip("psutil")
    pytest.importorskip("scipy")
    from graphseal.research.runner import benchmark

    config = tmp_path / "config.json"
    write_json(
        config, configuration("quick") | dict(experiments=["demo"], warmups=0, repetitions=1)
    )
    out = tmp_path / "run"
    a = benchmark(out, config=config)
    assert a["completed"] == 1 and a["skipped"] == 1 and not a["failed"]
    content = (out / "measurements.csv").read_bytes()
    rows = list(csv.DictReader(content.decode().splitlines()))
    assert {r["phase"] for r in rows} == {"cold", "warm", "memory"}
    assert len({(r["phase"], r["operation"]) for r in rows}) == len(rows)
    (out / "measurements.csv").unlink()
    assert benchmark(out, config=config, resume=True) == a
    assert (out / "measurements.csv").read_bytes() == content
    fragment = next((out / "checkpoints").glob("*.csv"))
    fragment.write_bytes(b"truncated")
    assert benchmark(out, config=config, resume=True) == a
    assert b"truncated" not in (out / "measurements.csv").read_bytes()
    assert len(list(csv.DictReader((out / "measurements.csv").read_text().splitlines()))) == len(
        rows
    )
    with pytest.raises(Invalid):
        benchmark(out, config=config, resume=True, memory_mb=2)
    b = benchmark(out, config=config, memory_mb=1)
    assert b["run"] != a["run"] and b["skipped"] == 2
    c = benchmark(
        tmp_path / "fixture",
        config=config,
        real=ROOT / "examples/river.graphml",
        mapping=ROOT / "examples/mapping.json",
    )
    assert c["completed"] == 2
    assert str(ROOT) not in (tmp_path / "fixture" / "environment.json").read_text()
    assert (
        json.loads((tmp_path / "fixture" / "completion.json").read_bytes())[1]["status"]
        == "complete"
    )


@pytest.mark.parametrize(
    "exp", ["representation", "verification", "update", "proof", "density", "river"]
)
def test_operations(exp):
    pytest.importorskip("scipy")
    from graphseal.research.trials import Trial

    cfg = configuration("quick") | dict(
        experiments=[exp], warmups=0, repetitions=1, sizes=[30], river_nodes=30
    )
    case = cases(cfg)[0]
    rows = Trial(case, generate(case, cfg["disconnected"]), cfg).run()
    assert rows and any(r["phase"] == "warm" and r["status"] == "ok" for r in rows)
    if exp == "update":
        assert {r["strategy"] for r in rows if r["status"] == "ok"} == {"incremental", "rebuild"}
    if exp == "proof":
        assert all(
            r["bundle_bytes"] > r["proof_bytes"] for r in rows if r["operation"] == "verify_proof"
        )


def test_derivative_provenance():
    import runpy

    result = runpy.run_path(str(ROOT / "examples/derived.py"))["compare"]()
    assert result["source_id"] != result["derived_id"]
    assert result["original_root"] != result["derived_root"]
    assert result["provenance"]["source_snapshot_id"] != result["derived_snapshot_id"]
    assert result["before"] == 3 and result["after"] == 2
