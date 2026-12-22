import json

from graphseal.cli import main


def test_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    def cli(args, status=0):
        assert main([*args.split(), "--json"]) == status
        out = capsys.readouterr()
        assert bool(out.err) == bool(status)
        return json.loads(out.out)

    demo = cli("demo --out demo")
    assert len(demo["cases"]) == 6 and all(r["matched"] for r in demo["cases"])
    assert len(list((tmp_path / "demo").glob("*.pem"))) == 1
    assert cli("inspect demo/original.json")["authentication"] == "not_checked"
    key = "--public-key demo/public.pem"
    options = f"--seal demo/seal.json {key}"
    assert cli(f"verify-manifest demo/seal.json {key}")["manifest"] == "verified"
    assert cli(f"verify demo/reordered.json {options}")["graph"] == "verified"
    assert cli(f"verify demo/edited.json {options}", 1)["signature"] == "verified"
    cli(f"verify demo/original.json {options} --min-revision 2", 1)
    cli(f"prove demo/original.json {options} --record demo/edge.json --out proof.json")
    (tmp_path / "demo" / "original.json").unlink()
    assert (
        cli(f"verify-proof proof.json {options} --expected demo/edge.json")["inclusion"]
        == "verified"
    )
    cli("verify", 2)
    cli("inspect missing", 3)
    cli("inspect demo/public.pem", 2)
    cli("demo --out demo", 3)
    monkeypatch.setattr("getpass.getpass", lambda _: "ephemeral")
    cli("keygen --private key.pem --public verify.pem")
    cli("seal demo/reordered.json --dataset basin --private-key key.pem --out signed.json")
    cli("verify demo/reordered.json --seal signed.json --public-key verify.pem")


def test_fingerprint_and_graphml(tmp_path, monkeypatch, capsys):
    from pathlib import Path

    from graphseal.signatures import fingerprint, load_public

    examples = Path(__file__).resolve().parents[1] / "examples"
    monkeypatch.chdir(tmp_path)
    assert main(["demo", "--out", "demo"]) == 0
    assert "as expected" in capsys.readouterr().out
    assert main(["--json", "fingerprint", "demo/public.pem"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["fingerprint"] == fingerprint(load_public(Path("demo/public.pem")))
    assert (
        main(
            [
                "import-graphml",
                str(examples / "river.graphml"),
                "--mapping",
                str(examples / "mapping.json"),
                "--out",
                "river.json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(
            [
                "verify",
                "river.json",
                "--seal",
                "demo/seal.json",
                "--public-key",
                "demo/public.pem",
                "--expected-dataset",
                "basin-demo",
                "--min-revision",
                "1",
            ]
        )
        == 0
    )
    assert "Full graph verified" in capsys.readouterr().out
