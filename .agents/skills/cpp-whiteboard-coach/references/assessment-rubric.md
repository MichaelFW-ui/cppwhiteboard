# Assessment rubric

Use a four-level judgment for each dimension: `稳定`, `偶发失误`, `明显短板`, `未观察`. Cite a session and concrete evidence for every non-`未观察` judgment.

| Dimension | Evidence to inspect |
| --- | --- |
| Syntax and API recall | Missing delimiters, misspelled members, headers, namespaces, signatures, standard-version mismatches |
| Representation and conversion | Character/numeric conversion, sentinels, indexing conventions, bit layouts, narrowing and signedness |
| Invariants and state updates | Initialization, paired updates/rollback, ownership, loop invariants, termination state |
| Algorithm selection | Correct paradigm, progress measure, completeness, complexity relative to constraints |
| Boundary and undefined behavior | Empty input, limits, invalid shifts, overflow, `ctz(0)`, iterator/lifetime errors |
| Control flow and contracts | All return paths, error states, input/output contract, mutation and return semantics |
| Dry-run and self-review | Whether a five-minute scan would catch compile blockers and a minimal counterexample |
| Test design and explanation | Quality of self-proposed cases, complexity explanation, ability to justify correctness |

Severity:

- `S0`: answer cannot compile or violates the required interface.
- `S1`: compiles but has wrong results, undefined behavior, crashes, or unacceptable complexity.
- `S2`: fragile edge handling, significant warning, or unclear invariant that is likely to cause future faults.
- `S3`: naming, organization, or explanation issue without a correctness impact.

Do not collapse every mistake into “careless.” A repeated typo may be API recall; an inconsistent character/number convention is representation; a missing terminal return is contract checking. Record the most actionable root cause.
