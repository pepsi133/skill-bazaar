# adversarial-claim-review

A six-pass attack on a finished technical claim with evidence, run before the claim leaves.

## Why it exists

The fastest way to get a report rejected is a finding that holds only in a configuration nobody runs. The author set up every precondition and no longer sees them. The recipient sees them in the first five minutes.

## What it holds

- Assertion-to-artifact mapping and observed-or-inferred labels.
- The precondition ledger: five questions that decide whether a claim is reachable in a realistic configuration.
- Alternative explanations, reproduction from the document alone, and provenance through blind-analysis-hygiene.
- Per-assertion verdicts with the narrowing written out, a stopping rule, and a residual list.

## Install

```
claude plugin marketplace add /path/to/skill-bazaar
claude plugin install adversarial-claim-review@skill-bazaar
```

Pairs with **blind-analysis-hygiene**, which supplies the provenance label, and **herd-rigor**, which runs the review gate inside a herd.
