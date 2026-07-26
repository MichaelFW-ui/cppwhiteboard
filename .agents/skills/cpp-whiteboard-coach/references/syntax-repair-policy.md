# Minimal syntax-repair policy

The goal is a counterfactual: “If compile-blocking mechanical mistakes were absent, how much of this exact algorithm would pass?” Preserve the original answer and expose every derived change.

## Grade A — mechanical, high confidence

Allow only when the intended form is unique from local code or the problem interface:

- add or remove a delimiter, semicolon, comma, parenthesis, brace, or quote;
- add a required standard header or `std::` qualifier;
- correct a uniquely identifiable misspelled declared identifier;
- correct an invalid structured-binding, template, Lambda, or declaration syntax without changing its behavior;
- add a missing terminal `return` only when the function's existing paths already establish the unique returned failure/success value.

## Grade B — interface repair, low confidence

Allow only when compilation cannot proceed otherwise and the prompt determines the intended interface:

- adapt a return statement or final assignment to the required function signature;
- make the smallest unambiguous character/integer or container element conversion required by that interface;
- resolve an API overload when exactly one overload matches the already-written argument intent.

List the semantic assumption. Any B change makes the diagnostic score low confidence.

## Forbidden changes

Do not alter:

- branch conditions, loop bounds, recursion order, or termination logic;
- constants, masks, indices, formulas, candidate selection, or complexity;
- initialization values, state transitions, rollback, ownership, or mutation order;
- chosen containers, data structures, algorithms, or output meaning;
- code merely because a test fails after compilation.

If a compile error has several plausible semantic repairs, do not guess silently. Either use the smallest prompt-determined Grade B repair and record the assumption, or report that no auditable syntax-only estimate is possible.

## Repair record

Set the generated JSON to:

```json
{
  "status": "ready",
  "parent_attempt": 1,
  "changes": [
    {
      "grade": "A",
      "location": "line 17",
      "category": "missing-semicolon",
      "before": "return value",
      "after": "return value;",
      "reason": "Terminate the existing return statement."
    }
  ],
  "assumptions": []
}
```

Describe the result as an estimate, not a recovered ground truth. The original compilation failure remains part of the learning report.
