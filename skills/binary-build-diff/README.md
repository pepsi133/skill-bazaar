# binary-build-diff

A pipeline that narrows two builds of one image to a ranked shortlist of changed binaries, and matches functions between them.

## Why it exists

A full rebuild changes the size and hash of every binary, so a size-delta or hash diff reports that everything changed. A real source change shows up in both architectures of a two-architecture product, and codegen noise does not.

## What it holds

- Five phases, cheap to expensive, each writing a file so the corpus never enters context.
- The cross-architecture string-and-symbol intersection, with its three guardrails.
- Ranking signals that survive a rebuild, without size delta.
- Function matching on invariants when symbols are stripped.

## Install

```
claude plugin marketplace add /path/to/skill-bazaar
claude plugin install binary-build-diff@skill-bazaar
```

Pairs with **static-analysis-controls**, which owns the controls for a compiled corpus, and **differential-device-testing**, which tests the shortlist on a device.
