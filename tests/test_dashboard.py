from pathlib import Path

import pytest

from graphseal.demo import demo
from graphseal.river import synthetic_river

pytest.importorskip("streamlit")
pytest.importorskip("plotly")


def app(path: Path):
    from streamlit.testing.v1 import AppTest

    return AppTest.from_string(
        f"from graphseal.dashboard import render\nfrom pathlib import Path\nrender(Path({str(path)!r}))",
        default_timeout=30,
    ).run()


def test_headless(tmp_path):
    empty = app(tmp_path)
    assert not empty.exception and len(empty.info) == 2
    demo(tmp_path / "river")
    page = app(tmp_path)
    assert not page.exception and not page.error
    assert not page.success and any("unchecked" in msg.value for msg in page.info)
    page.checkbox[0].check().run()
    assert not page.exception and page.success[0].value == "Record inclusion verified"
    assert len(page.dataframe) == 2
    assert page.dataframe[-1].value["Field"].iloc[0] == "length_m"
    assert "451" in page.dataframe[-1].value["After"].iloc[0]
    page.selectbox[1].select(0).run()
    assert not page.exception and page.success[0].value == "Record inclusion verified"
    assert any("S-01" in el.value for el in page.code)


def test_sample():
    from graphseal.dashboard import neighborhood

    graph = synthetic_river(124)
    nodes, edges = neighborhood(graph, graph.nodes[0].id)
    assert len(nodes) == 3 and len(edges) == 2


def test_trial_filters(tmp_path):
    pytest.importorskip("psutil")
    pytest.importorskip("scipy")
    from graphseal.io import write_json
    from graphseal.research.design import configuration
    from graphseal.research.runner import benchmark

    config = tmp_path / "config.json"
    write_json(
        config, configuration("quick") | dict(experiments=["demo"], warmups=0, repetitions=1)
    )
    benchmark(tmp_path / "saved", config=config)
    page = app(tmp_path)
    assert not page.exception and len(page.multiselect) == 5
    page.multiselect[2].select("seal").run()
    assert not page.exception and set(page.dataframe[-1].value.operation) == {"seal"}
    assert len(page.get("download_button")) == 1
