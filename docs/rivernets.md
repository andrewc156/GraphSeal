# RiverNets case study

The demonstration and the generated networks contain synthetic records only.

| Label | Interpretation | Station | Outgoing length in meters |
|---|---|---|---|
| A | Headwater | S-01 | C · 320 |
| B | Headwater | absent | C · 280 |
| C | Confluence | S-17 | D · 450 |
| D | Outlet | absent | none |
| E | Isolated monitor | S-22 | none |

Role descriptions are explanatory. Only `station` and `length_m` are stored.
Station strings are opaque labels. Reordering rows preserves the root. Changing
a length, moving S-17 or reversing the downstream edge changes it. The
[worked example](worked-example.md) uses C → D and the corresponding proof.

## Larger synthetic inputs

`synthetic_river(n=124_000, seed=17, disconnected=False)` uses a binary heap.
Index zero is the outlet. Every later index i points toward floor((i−1)/2).
With `disconnected=True`, restart this rule at floor(3n/4) with local indices
for a second component. The resulting graph has n−1 or n−2 edges. Integer
lengths come from a seeded Python random generator in [100, 999]. Every 23rd
node starting at zero receives a synthetic station code. Labels have eight
decimal digits prefixed with R. This sparse edge list models branch structure
without simulating hydrology.

```bash
graphseal benchmark --profile full --config experiments/configs/river-smoke.json --out runs/river-smoke
graphseal report runs/river-smoke
```

This restricted configuration checks one seed, one measured repetition and a
2 GiB worker budget. It exercises the large case separately from the full suite.

## Optional local data

Supply both a **trusted local** GraphML file and its explicit
[field mapping](api.md#trusted-graphml). This example uses the public miniature
to illustrate the selection mechanism. Substitute your own approved files
only after reviewing their schema.

```bash
graphseal benchmark --profile quick --out runs/with-local --graphml examples/river.graphml --mapping examples/mapping.json
```

Without selection, the log records a skipped real-data experiment. The selected
case is labeled `local_graphml` and measured separately from synthetic families.
Inputs, field values and local paths stay outside the results. Sizes, degree
summaries, component counts, byte counts and timings can still reveal aggregate
information. Review them before sharing. Never commit a private network.

## Derived datasets

Seal an original and its compressed derivative under separate dataset IDs.
Keep an authenticated source snapshot ID, the settings and the transformation
version as provenance. A derived graph can have a different root. Store the
provenance alongside the derivative and bind its canonical text to the derivative
if the recipient needs to authenticate the settings.

```python
from dataclasses import replace
from graphseal import seal, snapshot_id, verify_manifest
from graphseal.io import jcs
from graphseal.river import provenance

def sign_derivative(source, trusted, compressed, private_key):
    verify_manifest(source, trusted).check()
    info = provenance(snapshot_id(source), {"max_length_m": 100}, "merge-reaches-v1")
    data = replace(compressed, attrs=(*compressed.attrs, ("provenance", jcs(info).decode())))
    return data, seal(data, private_key, "basin-compressed"), info
```

This function records a caller-supplied transformation. Verifying the derivative
does not check that the compression algorithm was applied correctly.

Run `python examples/derived.py` for a complete local example. It filters
out the 280 m reach, retains the nodes, signs both graphs under distinct
dataset IDs and verifies both signatures and graphs. It prints the source
link, threshold, transformation version, sizes and roots.
