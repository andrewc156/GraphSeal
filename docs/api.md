# Python and adapter guide

Use the installed `graphseal` package. The public API accepts small immutable
`Graph(nodes, edges, directed, multigraph, attrs)` values with explicit tuples.
A node is `Node(id, attrs=())`. An edge is
`Edge(source, target, key=None, attrs=())`. Supply attributes as tuples of
(name, scalar) pairs. Use `graph_root` for v1 equality. Python's ordinary
numeric equality can equate distinct scalar types or signed zeros.

| Call | Return value |
|---|---|
| `canonicalize(graph)` | Tuple of ordered record byte strings |
| `record_bytes(record)`, `decode_record(data, directed=…, multigraph=…)` | One oriented record's bytes and strict inverse |
| `graph_root(graph)` | Lowercase deterministic root |
| `seal(graph, private_key, dataset_id)` | New revision-one manifest dictionary |
| `snapshot_id(manifest)` | Derived ID without authenticating the manifest |
| `verify_manifest(manifest, public_key, policy=None)` | Statement verification result |
| `verify_graph(graph, manifest, public_key, policy=None)` | Complete verification result |
| `Index.build(graph, manifest, public_key)` | Verified position map, records and immutable tree levels |
| `prove(graph_or_index, manifest, public_key, requested)` | Proof located by typed identity, with all actual attributes |
| `verify_proof(proof, manifest, public_key, expected, policy=None)` | Membership result including the checked record, snapshot ID and graph root |
| `verify_chain(history, public_key, policy=None)` | Result for a sequence from the first revision |
| `diff(before, after)` | Typed edits of supplied sources |
| `prepare_update(base_index, graph)` | Unsigned candidate, strategy, hash count and time |
| `update(graph, parent, public_key, private_key, base=index)` | Child manifest and independently checked Update including the child index |

Use `Policy(dataset_id=…, snapshot_id=…, min_revision=…)` with trusted
constraints. `Result.ok`, `.code`, `.claim`, `.exit_code` and `.as_dict()`
support automation. Individual steps preserve unchecked states. Codes include
`wrong_key`, `invalid_signature`, `invalid_manifest`, `descriptor_mismatch`,
`policy_mismatch`, `graph_mismatch`, `invalid_proof`, `snapshot_mismatch`,
`partition_mismatch`, `record_mismatch`, `path_mismatch` and `chain_mismatch`.
Input constructors and lookups raise `Invalid` with a code such as
`invalid_input`, `lookup_failed` or `stale_index`. Calling `.check()` raises
`Mismatch` on a failed claim or `Invalid` on malformed input. Signing and
proof construction use that same check on prerequisites.

## Native JSON and NetworkX

```python
from pathlib import Path
from graphseal import graph_root
from graphseal.adapters.native import read_graph, write_graph
from graphseal.adapters.networkx_io import from_networkx, to_networkx

original = read_graph(Path("runs/demo/original.json"))
network = to_networkx(original)
copy = from_networkx(network)
assert graph_root(copy) == graph_root(original)
write_graph(Path("runs/network-copy.json"), copy)
```

All [four NetworkX classes](https://networkx.org/documentation/stable/reference/classes/index.html)
are supported. Conversion copies the observed graph and preserves explicit
keys. Duplicate edges already merged, equivalent dictionary keys such as
`True` and `1`, missing isolates, or automatically assigned unstable keys
cannot be reconstructed. Validate before loading ambiguous source data into
NetworkX. Supported NumPy integer scalars must fit int64. Boolean, Unicode and
binary16/32/64 scalars convert explicitly. Extended precision, complex, datetime,
arrays and nonfinite values fail.

## CSV tables

`graphseal.adapters.tables.write_tables(directory, graph)` writes
`schema.json`, `nodes.csv` and `edges.csv`. Use `read_tables(directory)` for
the inverse or `to_tables` and `from_tables` for in-memory rows. The schema
declares flags, graph attributes, field order, typed IDs, typed attribute pairs
and omission semantics. Each UTF-8 CSV cell contains a JSON value. Headers are
`id,attributes` and `source,target,key,attributes`. A simple key cell contains
JSON null. Missing attributes omit the pair, while a present null uses
`["null"]`. Blank cells and inferred types are rejected. Keep the node table
even when every node is connected.

## Trusted GraphML

```bash
graphseal import-graphml examples/river.graphml --mapping examples/mapping.json --out runs/imported.json
graphseal verify runs/imported.json --seal runs/demo/seal.json --public-key runs/demo/public.pem
```

The [mapping](../examples/mapping.json) explicitly sets `id_type` and
`key_type` to `str` or `int`, plus a boolean `multigraph`. The `fields`
object renames declared XML key IDs. Unmapped keys use their `attr.name`.
Keep opaque station codes as strings. Use canonical decimal integers for
integer labels. Key names must be unique within each scope.

The supported XML namespace is `http://graphml.graphdrawing.org/xmlns`.
Supply one graph with only `edgedefault`, nodes with only `id`, and edges
with `source`, `target` and a required `id` for multiedges only. Simple
edges with IDs are rejected to avoid discarding identity. Keys require
`id`, `for` (graph, node or edge), `attr.name` and `attr.type`.
Supported scalar types are string, int (32-bit), long (64-bit), finite double,
and boolean (true/false/1/0). XML-decoded text, including whitespace, defines
string content. Double input uses nearest binary64 parsing. Missing data remains
absent. Defaults, unscoped keys, nested content, graph IDs, hyperedges, ports,
mixed direction and DTDs are rejected. GraphSeal validates before constructing
any library graph. See [NetworkX GraphML restrictions](https://networkx.org/documentation/stable/reference/readwrite/graphml.html)
and [reader behavior](https://networkx.org/documentation/stable/reference/readwrite/generated/networkx.readwrite.graphml.read_graphml.html).

## Sparse input

```python
from graphseal.adapters.sparse import from_sparse, to_sparse
from graphseal.river import river
from graphseal import graph_root

bundle = to_sparse(river(), weight="length_m", layout="csr")
assert graph_root(from_sparse(bundle)) == graph_root(river())
```

`SparseInput(matrix, nodes, directed, weight, mask=…)` takes CSR or COO and a
tuple of unique Node objects in row/column order. Shape must be (n,n). The
structural mask stores ones where edges exist. A mask-only position means
positive numeric zero of the matrix dtype. Keep negative zero explicitly stored.
When storage itself defines presence, use `presence="stored"` without a mask.
Every stored coordinate then means an edge, including stored zero.

Weighted matrices need one homogeneous numeric type and a named attribute.
Set `weight=None` for structural ones and put other attributes in the
`sidecar` dictionary keyed by (row, column). Use the upper triangle for
undirected sidecars. The `attrs` tuple carries graph metadata. Undirected
presence and weights must agree in both directions. The diagonal is visited
once. No dense allocation is required. Duplicate coordinates fail before
summation. A matrix already aggregated by a [sparse conversion](https://networkx.org/documentation/stable/reference/generated/networkx.convert_matrix.to_scipy_sparse_array.html)
cannot recover parallel edge identities or removed zeros. Multigraph
projections are rejected.

## Operational limits

Files are bounded at 256 MiB, CLI statements and expected records at 40 MiB,
keys at 16 KiB, JSON nesting at 32 levels, and combined node and edge count at
2,000,000. Each attribute list permits 256 unique pairs. Text is bounded at
65,536 UTF-8 bytes. CSV cells must fit Python's active CSV field-size limit.
Write each local artifact into a new path on a filesystem that supports atomic
hard links. Updates never edit the original manifest. Pass `--base` and
`--index` to validate a disposable parent cache and `--index-out` for a new
child cache. File validation reconstructs the tree and compares all entries.
An unrecognized file is preserved and rebuilt in memory. Reusing a verified
in-memory index avoids this repeated file-boundary work.
