# Experimental design

## Identity and cost questions

1. Which storage changes preserve labeled graph identity? Test record permutations,
   attribute permutations, encoding round trips, flags, keys and station moves.
   Reject lossy inputs before comparison.
2. At fixed node and edge counts and label widths, how do topology and input
   representation change cost? Match label permutations, weights and trial seeds.
3. How many bytes and how much time does one verified record require compared
   with reading and verifying a complete graph?
4. Which updates reuse sorted positions? Measure in-memory maintenance and a
   complete rebuild on the same edited graph, then independently check each root.

The [v1 specification](format-v1.md) and independent fixtures precede the experiments.
Run the correctness suite before collecting results. A worker checks full graph
verification and representation fidelity before retaining timings. A failed
correctness check discards the whole configuration and appears in the completion
log. The report shows exclusions separately.

## Separate experiments

| Experiment | Controls and measures |
|---|---|
| Topology | A path, a star and a seeded Prüfer tree have n−1 edges. The same shuffled, fixed-width labels, three-digit integer weights and attribute schema apply to all three. |
| Density | A simple undirected G(n,m) graph has 2n, 5n or 10n edges where feasible. Record actual counts, density, weak components and degrees. |
| Representation | Load one weighted tree from NetworkX, typed table rows, CSR and COO. Verify equal roots before timing. Exclude creation of the input containers. |
| Verification | Independently sign the flat digest and the Merkle design. Compare full verification and sealing on identical records. |
| Proof | Sample first, middle, last and a seeded random index in both partitions. Time verified index construction, indexed lookup and proof creation, proof verification and whole-graph verification separately. |
| Update | Reset the tree for batches of 1, 10 and 100 weight edits, distinct insertions and deletions. Record infeasible batches. Compare indexed and forced rebuild strategies with fresh ephemeral child signing. |

The [flat control](../src/graphseal/research/flat.py) hashes
`b"GraphSeal/flat-records/v1\0"` followed by length-framed canonical records.
Sign `b"GraphSeal/flat-manifest/v1\0"` followed by J of the graphseal-flat-v1
statement containing digest, graph flags, counts, graph attributes, algorithm
and key fingerprint. This control lacks revision history and membership proofs.
Both methods use the same in-memory canonical ordering. The flat control streams
the length frames over an already materialized tuple.

## Timing boundaries

Use `perf_counter_ns()` for wall time. Each configuration runs in a spawned
process. Setup, input generation, preflight checks and disk publication are
outside timing. The first trial pass is labeled cold after setup. It does not
flush operating-system caches. Separate warm-up and measured repetitions.
Randomize operation order within each pipeline pass, representation order,
flat/Merkle order, proof positions and update batch/method order using the seed.
The random-tree topology uses a seeded Prüfer sequence.

Parsing consumes native UTF-8 bytes and checks JSON bounds. Validation constructs
the immutable model. Canonicalization orients edges and computes sort keys.
Sorting uses precomputed keys and a shuffled list. Encoding takes sorted
records. Tree construction takes encoded bytes. Signing starts from a computed
descriptor. Manifest verification includes schema and descriptor checks. Full
verification starts from a validated graph. End-to-end measures a separate
native parse, validation, seal and full verification. These stage medians need
not add up to the end-to-end median. Data already reside in memory.

Proof generation includes manifest verification, lookup, path extraction and a
self-check. The standalone verification timer consumes an expected typed record,
a proof, the trusted key and the statement. `path_bytes` counts the proof object
without the record, including index and snapshot metadata. `proof_bytes` includes
the embedded record. `bundle_bytes` adds the manifest and separate expected record.
These are canonical UTF-8 payload sizes excluding transport, key and whitespace.
`bytes` counts the unframed canonical record stream of the base input.

The update timer starts with an edited, validated graph and an existing verified
index. It covers strategy selection, tree work, in-memory cache maintenance,
child signing and snapshot ID derivation. `maintenance_ns` covers candidate
construction. The timed rebuild also counts changed positions. Every accepted
trial compares the candidate root with a fresh independent rebuild **after**
stopping the timer. The public update API independently validates before signing.
File cache loading and publication are outside this experiment.

## Complexity and interpretation

For L = n + m leaves and B encoded record bytes, sorting costs
O(n log n + m log m) comparisons with bounded label lengths. Attribute sorting
also depends on the per-record field count. Encoding visits O(B) bytes. A
nonempty tree computes L leaf hashes and L−1 internal hashes. It stores O(L)
hashes and the index retains records and position keys. Indexed proofs use
O(log L) siblings. For k attribute changes with fixed positions, hash work is
bounded by O(k log L) with shared ancestors computed once. The implementation
still scans identities and copies level arrays, so total work includes O(L)
and label/attribute comparisons. Any identity shift rebuilds the index.
`changed_leaves` counts differing positions including unmatched tails. Without
a base, all new records count as rebuilt. `hashes_recomputed` counts tree hashes
only. Flags or graph metadata can change the graph root without a changed leaf.

Trace peak Python allocations in a separate pass using tracemalloc. Native
buffers may escape this measure. The worker's RSS budget is a separate
operational safeguard sampled by the parent. Performance summaries use only
successful warm observations. Reduce repetitions within seed to median, Q1,
Q3 and IQR. Aggregate seed medians with equal weight and show their range.
Match method ratios within case, trial and edit before taking seed summaries.
No independence or confidence interval is inferred from repeated timings.
Small timing differences, including ordering among topologies, need more
seeds and machines before generalization.
