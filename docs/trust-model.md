# Trust and verification scope

| Action | Meaning of success |
|---|---|
| Inspect | The supplied native structure parses and has a computed root. Authentication remains unchecked. |
| Verify manifest | The selected Ed25519 public key validates the statement, including a consistent descriptor and graph root. |
| Verify graph | The statement verifies and a fresh read of the supplied graph reproduces the complete descriptor and graph root. |
| Verify proof | A caller-specified typed record occurs at the indicated position in the authenticated tree. |
| Diff | A comparison of the two supplied sources completed. Check verification status separately on each side. |
| Verify chain | The supplied history begins at revision one and contains consecutive authenticated links for one dataset and key. |

## Choose a key before trusting a claim

1. Obtain a public verification key from the researcher or a trusted directory.
2. Run `graphseal fingerprint local-keys/verify.pem` and compare **all 64 hex digits**
   with the researcher over a separately authenticated channel. The fingerprint
   hashes the raw 32-byte public key. File names, a key beside a dataset and a
   self-asserted signer ID carry no authority by themselves.
3. Pass that key explicitly through `--public-key`. If your local registry records
   the expected dataset, snapshot ID or lowest acceptable revision, add
   `--expected-dataset`, `--expected-snapshot` and/or `--min-revision`.
   These values need an independent source too. Chain policies apply to the tip.
   Update policies apply to the parent.
4. Keep the original statement and the exact dataset for later comparisons.
   A valid older chain can still be replayed. Neither timestamps nor local links
   prove that a newer snapshot does not exist.

A signature says nothing about the accuracy of observations or the owner's
identity. A compromised key can sign false data. Key recovery, revocation,
rotation and identity verification need separate arrangements. The v1 chain
checker uses one trusted key throughout.

## What recipients learn

A manifest reveals dataset ID, revision, time, parent reference, graph flags,
counts, graph attributes and key fingerprint. A proof discloses the entire
selected record, its ordered position, tree size and sibling hashes. Digest
commitments do not encrypt records. Avoid sensitive labels or metadata unless
the recipient is entitled to see them. Supply the expected record independently
of the proof. Membership cannot establish absence, a complete neighborhood or
the quality of a measurement. A failed lookup carries no absence proof.

## Key handling and data boundaries

GraphSeal calls [cryptography's Ed25519 API](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/)
and uses encrypted PKCS#8 private PEM and SubjectPublicKeyInfo public PEM.
The CLI uses a protected terminal prompt and refuses an echoing fallback.
Secrets never belong in command arguments, source files or logs. New files use
private temporary files and atomic publication without replacing existing keys.
On POSIX private files start with owner-only permissions. Check directory ACLs
and backups on every host, particularly on Windows. Protect caches as carefully
as graph files because they contain records. The ephemeral demo and public
[RFC 8032 §7.1 vectors](https://www.rfc-editor.org/rfc/rfc8032.html#section-7.1)
are for testing only.

Use trusted local paths and directories. GraphML is available through explicit
local selection only. The dashboard accepts native snapshots and saved reports.
No adapter unpickles input. Read limits reduce accidental resource exhaustion
but cannot provide process isolation. Functional tests and standards vectors
establish specific behavior. This project has no independent security audit.
