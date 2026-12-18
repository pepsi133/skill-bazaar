# differential-device-testing

A sequential procedure for comparing two versions on one device that cannot be cloned.

## Why it exists

With one device and a change that is often one-way, a readout not captured before the change is gone. Two captures of the same version already differ, and a diff read before the predictions are written turns evidence into a story.

## What it holds

- Three steps before any change: capture set, noise floor, predictions fixed in writing.
- Change exactly one thing, and capture symmetrically.
- Diff, filter with itemized suppressions, and score into predicted, absent and unpredicted.
- The n=1 statement and two cheap mitigations.

## Install

```
claude plugin marketplace add /path/to/skill-bazaar
claude plugin install differential-device-testing@skill-bazaar
```

Pairs with **binary-build-diff**, which often supplies the hypothesis, **blind-analysis-hygiene**, which owns the provenance check, and **adversarial-claim-review**, which attacks the result.
