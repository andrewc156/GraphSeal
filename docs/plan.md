# GraphSeal implementation plan

Start from the README and keep the supplied project brief separate. Work in local commits.

1. Freeze the v1 graph model, field boundaries and small independent fixtures.
2. Encode, sort, hash and check every path against a recursive reference.
3. Authenticate snapshots and selected records, then run the six river checks through the CLI.
4. Test lossless interchange and rejection cases for each adapter.
5. Link revisions, compare complete sources and check cached updates against fresh roots.
6. Measure matched trials with checkpoints, then summarize and plot the quick run.
7. Exercise a read-only explorer and execute the analysis notebook on those measurements.
8. Document installation and limits, configure CI, run quality checks and verify the wheel outside the checkout.

Each stage adds tests before the next stage. Keep keys, private datasets and generated
runs outside commits. Record platform limits and measured results at handoff.
