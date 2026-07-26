---
name: cpp-whiteboard-coach
description: Run C++ whiteboard-programming drills without IDE completion or pre-submission compilation, including simple OJ problem design, reference-solution self-checking, brute-force differential testing, deterministic simple and upper-bound extreme tests, immutable first-attempt capture, real compiler execution, minimal AI syntax repair with counterfactual scoring, answer review, and saved ability reports. Use when creating or solving a C++ whiteboard problem, validating a generated problem, evaluating a handwritten answer, estimating how it would perform without compile-blocking syntax mistakes, or reviewing progress in the cppwhiteboard project.
---

# C++ Whiteboard Coach

Train the ability to produce correct C++ under interview constraints. Keep problem verification, user solving, and answer evaluation as three separate phases. Never expose an unverified problem or repair the user's answer before its first evaluation.

## Project layout

Treat the repository containing `.agents/skills/cpp-whiteboard-coach/` as the project root. Store runtime artifacts under `.whiteboard/`:

```text
.whiteboard/
├── drafts/<problem-id>/
├── problem-checks/<check-id>.{md,json}
├── verified/<check-id>/
├── sessions/<session-id>/
├── submissions/<session-id>/attempt-N.cpp
├── repairs/<session-id>/attempt-N-*
├── reports/<session-id>/attempt-N.{md,json}
└── ability-profile.md
```

## Design a problem package

1. Read the ability profile and latest three reports. Target one primary weakness and at most one secondary weakness.
2. Design one direct OJ-style task that takes 20–40 minutes. Test one main idea; avoid ICPC-style layered stories, several hidden transformations, obscure tricks, floating output, and non-unique answers.
3. Create a draft package following [problem-package.md](references/problem-package.md):
   - `problem.json` — statement, limits, examples, and generation counts.
   - `reference.cpp` — intended efficient solution.
   - `brute.cpp` — structurally independent small-input oracle.
   - `generator.py` — deterministic `simple` and `extreme` case generator.
   - `validator.py` — constraint checker; enforce that extreme cases reach at least 95% of a declared upper bound.
   - `reference_alt.cpp` — optional independent efficient solution for high-risk problems.
4. Write the reference and brute solutions independently. Do not derive the brute implementation by merely weakening a loop bound in the reference.
5. Add `reference_alt.cpp` when the reference relies on delicate mathematics, probabilistic hashing, a custom checker, overflow-sensitive arithmetic, or logic that small cases do not exercise convincingly.

## Verify before publishing

Run:

```bash
python3 .agents/skills/cpp-whiteboard-coach/scripts/verify_problem.py \
  --draft .whiteboard/drafts/<problem-id>
```

The verifier must pass all gates:

1. Validate schema and required package files.
2. Compile reference and brute solutions with strict warnings and sanitizers.
3. Run examples through the validator, reference, and brute; compare with declared outputs.
4. Generate the configured simple cases. Confirm generator determinism, validate every input, and compare reference against brute.
5. Generate the configured extreme cases. Confirm determinism and validator evidence that each case is near an upper bound. Run the reference with sanitizers and the optimized reference under the verification timeout.
6. If `reference_alt.cpp` exists, compare it against the reference on every extreme case.
7. Save the two test groups separately with reference outputs, hashes, metrics, commands, timings, and a verification report.

Fail closed: if any gate fails, keep the failure report but do not create a verified package or a training session. Never claim that random testing proves correctness; it supplies concrete counterexample search plus runtime/UB evidence.

## Start a drill

Only create a session from a verified package:

```bash
python3 .agents/skills/cpp-whiteboard-coach/scripts/create_session.py \
  .whiteboard/verified/<check-id>
```

The creation script checks the verification status and hashes before copying the public statement and the two test groups. Show only `prompt.md`; do not show the verified package, reference code, generator, expected hidden outputs, or test files. State the time limit and rules: paper or plain editor, no IDE completion, AI help, compiler, linter, or test run.

During solving, do not volunteer hints. If the user requests one, record `clarification`, `direction`, or `near-solution` for the report.

## Lock and evaluate an answer

1. Transcribe the handwritten answer exactly into the session's `answer.cpp`, including suspected mistakes. Do not edit it before the first evaluation.
2. Run:

   ```bash
   python3 .agents/skills/cpp-whiteboard-coach/scripts/evaluate.py --session <session-id>
   ```

3. Treat simple and extreme results separately. Simple cases diagnose basic correctness; extreme cases check upper-bound behavior, complexity, overflow, and state-size assumptions.
4. If the toolchain or sanitizer runtime fails, label it an infrastructure failure. Never describe an unexecuted test as passing.
5. Read the frozen submission and generated reports. Add concrete `人工审查`, `根因归类`, `修正顺序`, and `下一题建议` sections using [assessment-rubric.md](references/assessment-rubric.md).
6. Update `.whiteboard/ability-profile.md` with dated evidence. Preserve first-attempt metrics and earlier evidence.

## Evaluate after minimal syntax repair

If and only if the frozen answer has `COMPILE_ERROR`, keep that result and create a derived repair workspace:

```bash
python3 .agents/skills/cpp-whiteboard-coach/scripts/prepare_syntax_repair.py \
  --session <session-id> --attempt <N>
```

1. Read the compiler diagnostics, original submission, and [syntax-repair-policy.md](references/syntax-repair-policy.md).
2. Edit only `attempt-N-syntax-repaired.cpp`. Never edit the original snapshot.
3. Record every change in `attempt-N-repair.json`, set its grade to `A` or `B`, and list assumptions.
4. Do not change conditions, loop bounds, constants, state updates, algorithm choice, data structures, or complexity. A repair that makes the algorithm better is a second solution attempt, not syntax repair.
5. Iterate only compiler syntax checking until the derived file compiles; do not run test inputs during repair:

   ```bash
   python3 .agents/skills/cpp-whiteboard-coach/scripts/check_syntax_repair.py \
     --session <session-id> --attempt <N>
   ```

6. Set the repair record's `status` to `ready`, then evaluate the derived source:

   ```bash
   python3 .agents/skills/cpp-whiteboard-coach/scripts/evaluate.py \
     --session <session-id> --syntax-repair-of <N>
   ```

7. Report both truths together:
   - original: authentic whiteboard compilation result and syntax/API weaknesses;
   - syntax-repaired: simple/extreme pass counts and a diagnostic score estimating the preserved algorithm.

Calculate the diagnostic score as 60 points from the simple-group pass ratio and 40 points from the extreme-group pass ratio. Use it only inside one attempt; do not rank sessions by it because questions and test sets differ. Label A-only repairs `高置信度`; label any B repair `低置信度`. Always show the unified diff and assumptions so the estimate can be audited.

## Review policy

- Separate first-compilation success, simple correctness, and extreme correctness.
- Count warnings and sanitizer findings even when output happens to match.
- Check contract, representation, invariants, algorithm, complexity, API use, and five-minute dry-run quality.
- Prefer a minimal counterexample over “logic is wrong.”
- Save each repaired submission as a new attempt; never overwrite first-attempt evidence.
- Keep syntax-repaired evaluation separate from a user-authored second attempt. Syntax repair diagnoses latent algorithmic quality; a second attempt measures learning after feedback.
- Never fabricate compiler diagnostics, generated tests, reference results, or differential-test outcomes.

After discussion, permit a repaired attempt and re-run the evaluator. Finish with what held, what broke first, and one rule to carry into the next session.
