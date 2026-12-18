# blind-analysis-hygiene

Inventory, seal and gate for a blind analysis, so that a claim of independent discovery survives a check of its provenance.

## Why it exists

A blind analysis sealed the one document that held the answers. A saved third-party page in the same directory restated part of it, nobody classified that page, and the analysis reported a matched finding as an independent discovery. The finding was true and its provenance was wrong.

## What it holds

- An inventory of every reachable input, by class, including caches, prior sessions and restatements of a sealed source.
- Binary classification by content, and a mechanical seal with a manifest left behind.
- A four-level provenance label that defaults to unknown when the check did not run.
- Relabel-and-disclose when contamination turns up after the claim.

## Install

```
claude plugin marketplace add /path/to/skill-bazaar
claude plugin install blind-analysis-hygiene@skill-bazaar
```

Pairs with **adversarial-claim-review**, which attacks the claim itself, and **herd-rigor**, which keeps one agent independent of another inside a herd.
