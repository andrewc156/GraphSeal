# GraphSeal

A collaborator sorts the rows of a river network, exports it again, and sends it back.
Did anything change? GraphSeal verifies that the labeled graph still matches a signed
snapshot. In the five-node example, row order can change freely. Editing the length of
reach C → D from 450 to 451 meters fails the check.

## Try the river example

From this checkout, use Python 3.12 or 3.13 and a fresh output directory.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install .
graphseal demo --out runs/demo
```

On Windows, create the environment with `py -3.13 -m venv .venv` and activate it
with `.venv\Scripts\Activate.ps1` in PowerShell. All commands also work as
`python -m graphseal`.

| Check | Expected result |
|---|---|
| Original | Full graph verified |
| Shuffled nodes and edges | Full graph verified, identical graph root |
| Edited length | Signature valid, graph content mismatch |
| Expected 450 m edge and proof | Record inclusion verified |
| Expected 451 m edge and original proof | Record mismatch |
| Unrelated public key | Signer verification failed |

The signature authenticates the manifest. The edited file leaves that statement
intact but produces a different root. The demo checks all six outcomes and saves
a readable summary in `runs/demo/summary.txt`, the three graphs, public key, manifest,
proof and expected record. It discards its ephemeral private key.

```mermaid
flowchart LR
  A[Native JSON or adapter] --> B[Validate typed labels and attributes]
  B --> C[Sort and encode records]
  C --> D[Merkle tree]
  D --> E[Descriptor and graph root]
  E --> F[Signed manifest]
  D --> G[One record and sibling path]
  F --> H[Verifier]
  G --> H
  I[Trusted key and expected record] --> H
```

## Inspect and verify

Use the bundled key only for this local demonstration. In research exchanges,
check the [public fingerprint](docs/trust-model.md) separately.

```bash
graphseal inspect runs/demo/original.json
graphseal fingerprint runs/demo/public.pem
graphseal verify-manifest runs/demo/seal.json --public-key runs/demo/public.pem
graphseal verify runs/demo/reordered.json --seal runs/demo/seal.json --public-key runs/demo/public.pem
graphseal prove runs/demo/original.json --seal runs/demo/seal.json --public-key runs/demo/public.pem --record runs/demo/edge.json --out runs/demo/fresh-proof.json
graphseal verify-proof runs/demo/fresh-proof.json --seal runs/demo/seal.json --public-key runs/demo/public.pem --expected runs/demo/edge.json
graphseal diff runs/demo/original.json runs/demo/edited.json
```

The following check intentionally exits with code 1.

```bash
graphseal verify runs/demo/edited.json --seal runs/demo/seal.json --public-key runs/demo/public.pem --json
```

A membership proof authenticates one expected typed record. It cannot establish
that every neighbor was supplied. A valid signature cannot establish data quality,
freshness or ownership of the key. The [worked example](docs/worked-example.md)
shows all eight leaves and the path to the root.

## Python

```python
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from graphseal import Edge, prove, seal, verify_graph, verify_proof
from graphseal.river import river

key = Ed25519PrivateKey.generate()
public = key.public_key()
graph = river()
manifest = seal(graph, key, "basin-demo")
expected = Edge("C", "D", attrs=(("length_m", 450),))
proof = prove(graph, manifest, public, expected)
assert verify_graph(graph, manifest, public).ok
assert verify_proof(proof, manifest, public, expected).ok
assert verify_graph(river(451), manifest, public).code == "graph_mismatch"
```

Read the [API and adapter guide](docs/api.md) for NetworkX, typed CSV tables,
trusted GraphML and sparse CSR/COO. GraphSeal preserves labels, keyed parallel
edges, isolates, self-loops and scalar metadata. See the [v1 byte format](docs/format-v1.md).

## Sign and revise a local dataset

Use a protected interactive terminal. Keep the encrypted private key local.
Signing creates a new file each time. The optional `--base` graph allows the
update to reuse positions after verifying the parent.

```bash
graphseal keygen --private local-keys/signing.pem --public local-keys/verify.pem
graphseal seal runs/demo/original.json --dataset basin-demo --private-key local-keys/signing.pem --out runs/local-v1.json
graphseal update runs/demo/edited.json --parent runs/local-v1.json --public-key local-keys/verify.pem --private-key local-keys/signing.pem --base runs/demo/original.json --out runs/local-v2.json
graphseal verify-chain runs/local-v1.json runs/local-v2.json --public-key local-keys/verify.pem
graphseal verify runs/demo/edited.json --seal runs/local-v2.json --public-key local-keys/verify.pem --expected-dataset basin-demo --min-revision 2
```

## Benchmarks and local dashboard

```bash
python -m pip install ".[research,dashboard]"
graphseal benchmark --profile quick --out runs/quick
graphseal report runs/quick
graphseal dashboard --runs runs
```

Open `http://127.0.0.1:8501` on the same computer. Select the demo key explicitly
to view the checked proof. The dashboard reads local snapshots and saved trial
CSVs. It has no private-key controls or file uploads.

For a longer Linux run, first check the [resource budgets](docs/reproducibility.md).
Start the first command once, then use the second after an interruption with
the same environment and configuration.

```bash
graphseal benchmark --profile full --out runs/full
graphseal benchmark --profile full --out runs/full --resume
graphseal report runs/full
```

See [methodology](docs/methodology.md), [the analysis notebook](notebooks/graphseal_analysis.ipynb)
and [RiverNets](docs/rivernets.md). The quick and full designs default to synthetic
inputs. Real GraphML requires explicit local selection.

## Troubleshooting

| Symptom | Action |
|---|---|
| Signer verification failed | Compare the fingerprint over an independently trusted channel. |
| Graph content mismatch | Use `diff` with both graphs and inspect typed labels, keys and attributes. |
| Record mismatch | Check direction, key, scalar type and attributes against your own expectation. |
| Output already exists | Choose a new path. Keep older manifests and keys intact. |
| Missing plotting or sparse module | Install `.[research]`, `.[dashboard]` or `.[sparse]` in the active environment. |
| Skipped trial | Read `completion.json` and check available memory, timeout and graph size. |

Add `--json` for machine-readable results on stdout. Diagnostics go to stderr.
Exit codes are 0 for success including completed diffs, 1 for a mismatch, 2 for
invalid input or usage and 3 for execution or I/O failure. Verification steps
report `verified`, `failed`, `not_checked` or `error`.

[Contributing and testing](CONTRIBUTING.md) · [Trust assumptions](docs/trust-model.md) ·
[Reproduction instructions](docs/reproducibility.md)
