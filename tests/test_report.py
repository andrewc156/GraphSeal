from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip("matplotlib")
pytest.importorskip("psutil")
pytest.importorskip("scipy")


def test_reports_and_matching(tmp_path: Path):
    from graphseal.io import write_json
    from graphseal.research.design import configuration
    from graphseal.research.report import measurements, pairs, report, summarize
    from graphseal.research.runner import benchmark

    cfg = configuration("quick") | dict(
        experiments=["verification"], sizes=[25], warmups=0, repetitions=2
    )
    path = tmp_path / "mini.json"
    write_json(path, cfg)
    run = tmp_path / "small"
    benchmark(run, config=path)
    data = measurements(run)
    row = (
        data[(data.phase == "warm") & (data.operation == "seal") & (data.method == "merkle")]
        .iloc[[0]]
        .copy()
    )
    row["status"] = "failed"
    row["time_ns"] = 10**14
    with_failure = pd.concat([data, row])
    within, across = summarize(with_failure)
    assert set(within.repetitions) == {2} and set(across.seeds) == {1}
    assert within.median_ns.max() < 10**14
    assert len(pairs(with_failure)) == 4
    result = report(run)
    assert result["summary_rows"] == 4 and len(list((run / "figures").iterdir())) == 15
    assert "no membership proof" in (run / "report.md").read_text()


def test_skipped_experiment(tmp_path):
    from graphseal.research.report import report
    from graphseal.research.runner import benchmark

    benchmark(tmp_path / "skip", memory_mb=1)
    result = report(tmp_path / "skip")
    assert result["completed"] == 0 and result["summary_rows"] == 0
