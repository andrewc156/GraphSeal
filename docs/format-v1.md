# GraphSeal v1 wire format

The graph is (V, E, A_G, A_V, A_E) with explicit directed and multigraph bits.
Identity includes labels, keyed edges and every included attribute. Record order
and the orientation of an undirected edge have no meaning. Relabeling may
preserve isomorphism yet change the root. Changing whitespace may preserve a
root yet change the file bytes.

## Bytes

J is [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html) canonical JSON encoded as
UTF-8 using [rfc8785.dumps](https://pypi.org/project/rfc8785/). V1 uses only ASCII schema property names, safe integer JSON numbers,
booleans, strings, arrays, objects and null. Graph values never use JSON numbers.
No Unicode normalization or lone surrogates. No duplicate properties, unknown
fields, alternative versions or extra tuple members. Input formatting may vary.
Signatures cover J of the validated body. Proof records and signed attribute
arrays must already be in canonical order.

| Value | Encoding |
|---|---|
| Signed 64-bit integer | `["int","-7"]` with decimal digits, no plus, leading zeros or negative zero |
| Unicode scalar string | `["str","7"]` |
| Boolean | `["bool",true]` or `["bool",false]` |
| Null | `["null"]` |
| Finite binary64 | `["f64","3ff0000000000000"]` for 1.0, sixteen lowercase hex digits of [big-endian IEEE bytes](https://docs.python.org/3/library/struct.html) |

Signed zeros differ. Missing, null, int zero and float zero all differ. IDs and
multiedge keys use only int or str. Attributes are arrays of [name, value]
pairs with unique string names sorted by raw UTF-8 name bytes. Values are typed
scalars. The native object has exactly `format` (graphseal-native-v1),
`directed` and `multigraph` (booleans), `attributes`, `nodes` and `edges`.
Native record and attribute arrays may be shuffled. Nodes declare all endpoints,
including isolates, exactly once. Records have these shapes.

```json
["node",["str","C"],[["station",["str","S-17"]]]]
["edge",["str","C"],["str","D"],null,[["length_m",["int","450"]]]]
```

For simple edges the key is JSON null. For multiedges a stable typed key is
mandatory. For undirected edges place the smaller J(id) byte string first.
Store each self-loop once. Reject duplicate endpoint/key tuples. Sort nodes by
J(id), then edges by the tuple (J(source), J(target), J(key)) in unsigned
byte lexicographic order, comparing components separately. Attributes have
no effect on position. Each leaf holds J(record), without a newline or length.
For a flat stream precede each record with its unsigned 64-bit big-endian length.

## Roots

Use [RFC 9162 §2.1](https://www.rfc-editor.org/rfc/rfc9162.html#section-2.1).
H is SHA-256. The empty tree hashes the empty byte string. One record hashes
a 00 byte followed by its bytes. Otherwise split at the largest power of two
strictly below the size and hash a 01 byte followed by the two raw 32-byte
subtree roots. No padding. Digests in JSON are 64 lowercase hex digits.

The descriptor contains exactly `format` (graphseal-graph-v1), `directed`,
`multigraph`, `node_count`, `edge_count`, `attributes`, `tree` (rfc9162-sha256)
and `tree_root`. Counts are nonnegative integers whose sum is at most 2^53−1.
Graph root = H(`b"GraphSeal/graph/v1\x00"` || J(descriptor)). All context
prefixes here end with one zero byte. Machine, timestamp and signer do not
enter this root.

## Authentication

The envelope has exactly `body` and `signature_hex` (128 lowercase hex digits).
Body fields are `format` (graphseal-manifest-v1), `algorithm` (Ed25519),
`dataset_id` (nonempty string), `revision` (positive safe integer),
`created_utc` (YYYY-MM-DDTHH:MM:SSZ), `parent_snapshot_id` (null at revision
1 and a digest otherwise), `signer_key_id` (H of the 32 raw public key bytes),
`descriptor` and `graph_root`. Sign `b"GraphSeal/manifest/v1\x00"` || J(body).
The snapshot ID is H of those same bytes, outside the body.

A proof contains exactly `format` (graphseal-proof-v1), `snapshot_id`,
`record`, `leaf_index` (zero based), `tree_size` (positive sum of signed
counts), and `siblings` (up to 53 digests in leaf-to-root order). Derive sides
from the index and size. Consume the exact path. Verify the signature, policy,
snapshot binding, record partition, canonical expected bytes and root. See
[trust assumptions](trust-model.md).

The hand-ordered [vectors](../tests/fixtures/v1.json) were computed with
[an independent Node reference](../tools/fixtures.mjs) using JSON.stringify on
ASCII inputs and recursively splitting the records. Routine tests read frozen
vectors. Run the generator only to review intentional format changes.
