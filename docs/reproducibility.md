# Reproducing a run

## Environment

Use CPython 3.13.9 to match the local research environment. The direct
research and dashboard dependencies are pinned in
[requirements-research.txt](../requirements-research.txt). These are version
constraints for the measured environment. Platform wheels, transitive packages
and system libraries can differ across hosts.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install ".[research,dashboard,dev]" -c requirements-research.txt
python -m pytest -q
graphseal benchmark --profile quick --out runs/quick
graphseal report runs/quick
jupyter nbconvert --to notebook --execute --output-dir runs/quick notebooks/graphseal_analysis.ipynb
```

The notebook defaults to `runs/quick`. To use another run, export
`GRAPHSEAL_RUN` as its absolute directory before launching Jupyter.
Reprocessing replaces derived summaries, figures and Markdown for the
selected run. The source trials and configuration remain intact.

Local checks used CPython 3.12.7 with NetworkX 3.7, cryptography 51.0.1,
NumPy 2.0.0 and SciPy 1.14.1, and CPython 3.13.9 with NetworkX 3.5,
cryptography 46.0.3, NumPy 2.3.5 and SciPy 1.16.3 on macOS arm64.
These checks do not establish behavior on other platforms.

## Select a design

| Profile | Sizes | Seeds | Warm-ups | Measured repeats | Worker budget | Timeout per configuration |
|---|---|---:|---:|---:|---:|---:|
| quick | demo, 100, 1,000 | 1 | 1 | 3 | 1 GiB | 180 s |
| standard | demo, 1,000, 10,000 | 3 | 2 | 5 | 2 GiB | 1,800 s |
| full | demo, 1,000, 10,000, 100,000 and synthetic river at 124,000 | 5 | 2 | 10 | 8 GiB | 14,400 s |

Each worker also records one first pass. Copy a file from
[experiments/configs](../experiments/configs), edit the sizes, seeds,
batches, experiments or limits and pass `--config my-design.json` with the
matching `--profile`. Packaged defaults live under
`src/graphseal/research/configs`. Tests require both copies to agree.
The [river smoke configuration](../experiments/configs/river-smoke.json)
runs only the large synthetic basin and uses fewer trials than the full design.

## Checkpoint and resume

Start a full run on a Linux host in a terminal multiplexer if desired.

```bash
tmux new -s graphseal
source .venv/bin/activate
graphseal benchmark --profile full --out runs/full --memory-mb 8192 --timeout-s 14400
```

Detach with **Ctrl+B**, then **D**. Reattach with `tmux attach -t graphseal`.
After an interruption, use the actual run directory printed by the command.

```bash
graphseal benchmark --profile full --out runs/full --memory-mb 8192 --timeout-s 14400 --resume
graphseal report runs/full
```

A fresh run takes the requested directory if unused or adds a unique suffix.
Run one writer per directory. Resume requires matching configuration, package source fingerprint, Python
version, OS family, architecture and recorded dependencies. Each completed
fragment carries a SHA-256 checksum. Missing or damaged fragments are retried.
These checks detect accidental changes and provide no signer authentication. Use the same code, machine, local input and
mapping. Changes to data or code warrant a fresh run. The parent writes a
checkpoint after each configuration, reuses completed fragments, retries
incomplete cases and assembles the CSV once in design order. Interrupted
configurations restart from their first trial.

Preflight estimates 128 MiB plus 4,608 bytes per record and checks the worker
budget and 85% of available memory. Local XML has an additional file-size
estimate. The parent samples worker RSS approximately every 50 ms and stops
over-budget cases. This sampling may miss short spikes. Use OS isolation for
hard quotas. Infeasible sizes and skipped cases appear in the log. This design
does not allocate dense adjacency matrices.

## Reading the output

- `config.json` and `environment.json` identify inputs, implementation versions,
  host properties, run ID, UTC start, and Git state when run from a checkout.
- `checkpoints/` contains atomic status files and per-case CSV fragments.
  `completion.json` separates successes, skips and failures.
- `measurements.csv` retains individual operations and phases. Durations are
  nanoseconds, storage is bytes and batch sizes are edited edge counts.
- `summary.csv` contains per-seed warm medians, quartiles, IQR and sample counts.
  `across-seeds.csv` and `paired.csv` support comparisons. `excluded.csv` lists
  unsupported and infeasible rows. Failed workers contribute no timing rows.
- `report.md` and `figures/` contain the derived analysis and PNG, SVG and PDF
  versions of each chart. See [methodology](methodology.md) for boundaries.

The experiment scripts are thin wrappers around the installed commands.
`python experiments/run.py --profile quick --out runs/quick` and
`python experiments/analyze.py runs/quick` follow the same rules.
