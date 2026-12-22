# Contributing

Start with the river demo and the [wire contract](docs/format-v1.md).
Preserve the v1 vectors. A change to authenticated bytes needs a new version,
its own fixtures, and a compatibility explanation.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,sparse,research,dashboard]"
python -m pytest -q --cov=graphseal --cov-branch --cov-report=term-missing
ruff check src tests tools experiments
ruff format --check src tests tools experiments
mypy src
python -m build
```

Use Python 3.12 or 3.13. The quality job pins Ruff 0.12.0 and mypy 1.17.1.
The core coverage gate includes models, I/O, canonicalization, tree, roots,
signatures, manifests, proofs, verification and revision handling. Review the
complete coverage report as well as the gate. Optional tests require the
corresponding extras. Run the desktop viewer and the
[quick profile](docs/reproducibility.md) before changing benchmark behavior.

To exercise the distribution in isolation from the checkout on POSIX, use
a fresh temporary directory and the wheel just built.

```bash
clean=$(mktemp -d)
python -m venv "$clean/env"
"$clean/env/bin/python" -m pip install dist/graphseal-0.1.0-py3-none-any.whl
"$clean/env/bin/python" -I tools/wheel_smoke.py
```

Tests read the fixed bytes in `tests/fixtures/v1.json`. The manual reference
generator is `node tools/fixtures.mjs`. Review its hand-written records and
the expected hashes before changing any vector. The separate
`python tools/worked_example.py` command checks the proof and renders
the walkthrough from that file.

Use synthetic samples and ephemeral keys. Keep local research inputs, key
material, caches and generated runs out of commits. Review metadata and
permissions before distributing results. The repository owner needs to select
a license before public release.
