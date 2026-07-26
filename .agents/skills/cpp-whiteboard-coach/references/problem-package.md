# Problem package contract

Create one draft directory containing these files:

```text
<problem-id>/
├── problem.json
├── reference.cpp
├── brute.cpp
├── generator.py
├── validator.py
└── reference_alt.cpp  # optional
```

## `problem.json`

```json
{
  "id": "lowercase-hyphen-slug",
  "title": "Problem title",
  "difficulty": "easy|medium|hard",
  "time_limit_minutes": 30,
  "standard": "c++20",
  "timeout_ms": 2000,
  "verification_timeout_ms": 8000,
  "output_mode": "tokens|lines|exact",
  "prompt": "Complete statement with stdin/stdout contract.",
  "constraints": ["1 <= n <= 200000"],
  "examples": [
    {"input": "...", "output": "...", "explanation": "optional"}
  ],
  "generation": {
    "seed": 20260726,
    "simple_count": 40,
    "extreme_count": 6
  }
}
```

- Use `tokens` for whitespace-insensitive output and `lines` when line boundaries matter. Avoid `exact` unless bytes themselves are the task.
- Keep outputs deterministic and unique. Avoid interactive, probabilistic, special-judge, and floating-error tasks for ordinary whiteboard drills.
- Put a numeric upper bound in the constraints and make each extreme case reach at least 95% of one primary size or structure bound.
- Keep the statement direct: one core algorithmic decision plus ordinary implementation details.

## Generator contract

Accept exactly:

```bash
python3 generator.py --mode simple|extreme --seed <integer> --index <integer>
```

Write one complete test input to stdout. Generate the same bytes for the same arguments. Make simple cases small enough for `brute.cpp`. Make extreme cases target different upper-bound shapes, such as all equal, monotone, alternating, skewed, or worst-case state growth.

## Validator contract

Accept `--mode simple|extreme`, read one case from stdin, and:

- exit nonzero with a useful stderr message when parsing, constraints, trailing tokens, or mode-specific size rules fail;
- emit one JSON object to stdout on success, containing useful metrics such as `n`, value range, or edge count;
- for `extreme`, reject a case unless a primary declared bound is at least 95% saturated, and emit `"near_limit": true`;
- for `simple`, reject a case that is too large for the brute solution, and emit `"brute_safe": true`.

## Solution independence

- Make `reference.cpp` efficient enough for declared maxima.
- Make `brute.cpp` obvious and structurally different, even if slow.
- Add `reference_alt.cpp` when small-data brute force cannot adequately challenge the reference's risky logic. Use a genuinely different algorithm or formulation.

The verifier compiles and executes these artifacts; prose claims that a solution or generator is correct do not count as verification.
