---
name: blind-analysis-hygiene
description: >-
  Use when a blind analysis or blind test must stay blind, when material is sealed until the
  work ends, or before any claim of independent discovery. Inventories every reachable
  input, seals by moving files rather than by promise, and gives each claim a provenance
  label that defaults to unknown. Provenance only, not correctness or access control.
license: MIT
---

# blind-analysis-hygiene

A blind analysis is worth something only if you can show afterwards that it was blind. This
skill gives you that record in three phases: inventory, classify, gate. The gate is the
phase that catches the usual failure.

## The failure this prevents

An analysis sealed the one document that held the answers, and the decision was careful and
written down. A second file sat in the same input directory: a saved third-party page that
restated part of the sealed content. Nobody sealed it, because nobody classified it. The
analysis read it, produced a real finding, and reported the finding as an independent
discovery. The finding was true. Its provenance was wrong, and provenance is the whole value
of a blind test.

Four lessons come from it:

1. **Sealing happens at the level of intent, contamination happens at the level of the
   filesystem.** A decision about one file leaves every other reachable file open.
2. **Sealing a file does not seal its content.** A restatement of sealed content is sealed
   content.
3. **The honor system fails when the reader and the analyst are one process.** An agent told
   to avoid a file is one tool call away from it, and it does not always remember the call.
4. **A claim needs a gate.** Nothing stood between "I have a finding" and "this was an
   independent discovery".

## Scope

In scope: deliberate blind work that someone will later describe as blind. For example,
comparing your conclusion with a published account, evaluating a model or a tool without the
answer key, reproducing a result without the original method, grading, and benchmarking.

Out of scope:

- **Correctness.** A contaminated claim can be true and an independent one can be wrong. To
  attack the claim itself, use **adversarial-claim-review**.
- **Confidentiality.** Sealing here keeps knowledge out of an analysis. It is not access
  control and not secrets handling. Do not present it as either.
- **Plagiarism detection.** The gate checks a claim against the inputs you enumerated, not
  against the world.
- **Automatic search.** Whether an open source contains a finding is a judgement about
  substance, not a string match.

## Phase 1: Inventory every reachable input

**Anything reachable is an input.** Reachability is the test, not intent, because incidental
reads cause contamination. The boundary: every path that the analysis lists or receives, at
any depth, plus everything fetched during the run.

Write the inventory as a file. Do it mechanically, by listing, not from memory. Cover each
class:

| Input class | Why it is missed |
|---|---|
| Files in the working directory and in every directory the analysis lists | Presence is access |
| Saved pages, exports, downloads and PDFs beside the real inputs | Nobody classified them |
| Secondary and third-party restatements of a sealed source | The file was sealed, the content was not |
| Prior conversation, session history, notes carried in from earlier work | Not a file, still an input |
| The task brief itself | Its wording can name or hint at the answer |
| Caches: tool caches, fetched pages, earlier search results | Retrieved before the seal existed |
| Your own prior knowledge, and for a model its training data | Cannot be sealed. See below |

## Phase 2: Classify each input as sealed or open

Give every inventory item exactly one of two labels. There is no "probably fine" label,
because the saved page in the failure above would have received it.

**Classify by content, not by file.** If an open source restates part of a sealed source, it
is sealed too. Classifying by content can need a read, and the read is the contamination.
So decide from the name, the origin and the title alone where you can. If you cannot decide
without reading the body, seal the item, or let a separate party classify it. Over-sealing
costs input, and under-sealing costs the claim, so seal when in doubt. Record each item
sealed on doubt alone, so the report can say what the analysis did without.

**Sealed** means that nobody reads it until the analysis ends, and the seal is mechanical.
For a file:

1. Move the item out of every path the analysis lists, to a place the analysis does not
   reach. A file left in place with a promise attached is not sealed.
2. Leave a manifest at the old location. It names each moved item, its content hash and the
   time of the move. It does not name the new location: record that outside the analysis
   paths. The seal is then auditable without being readable.
3. To read a sealed item, make a deliberate act that leaves a trace: one line with the item,
   the time and the reason.

For an input that is not a file:

| Input | Mechanical seal |
|---|---|
| Prior conversation, session history, carried-in notes | Run the analysis in a fresh context that does not receive them |
| The task brief | Let a third party rewrite it without the hint |
| Caches and earlier fetches | Clear them, or point the tool at an empty cache |

An input that you cannot seal by one of these means is open, and the gate checks claims
against it.

**The analysis ends** when the claims and their labels are written and fixed, for example in a
version-control commit. Unseal nothing before that point.

**Open** means that the analysis can read the item, and that phase 3 checks every claim
against it. Open is a commitment, not a free pass. Under-sealing therefore gains nothing,
because open material gets checked.

**The input that cannot be sealed.** Prior knowledge and training data stay in the analyst.
So you can honestly claim "not derived from the open inputs I enumerated". You cannot
honestly claim "could not have been known to me". Every label this skill produces is scoped
to the enumerated inputs, and says so.

## Phase 3: Gate every claim of independence

The gate fires when a claim asserts independence. The tripwire is the word "independent" and
its synonyms: "derived", "discovered", "found without", "blind", "on our own", "not told".
This tripwire is the weakest link of the design, so when in doubt, run the gate.

1. State the conclusion of the claim in one sentence.
2. Separate the open inputs into two kinds. **Evidence** is raw material that the analysis
   reasons from: logs, measurements, captures. **Answer-bearing** input states or suggests a
   conclusion: notes, reports, write-ups, forum posts, the brief. Evidence that holds the
   facts behind a claim does not contaminate it. That is what evidence is for.
3. Search every open input for the conclusion, not for the wording of the claim. The
   contaminating source rarely uses the same words. Search for the cause, the mechanism or
   the value that the conclusion asserts.
4. Give the claim one label from the ladder below, and write the evidence for the label.

| Label | Meaning |
|---|---|
| Independently derived | No open input states or suggests the conclusion, and a written derivation leads from the evidence to it |
| Consistent with open input | An open input points toward the conclusion without stating it. For example, a note that says "check the scheduled jobs first" |
| Matched from open input | An open input states the conclusion or restates it. A real result, not a discovery |
| Provenance unknown | The check did not run or could not run |

Two rules on the ladder:

- **A skipped check gives "provenance unknown", never the strongest label.** Silence must not
  read as independence.
- **"Matched from open input" is a legitimate result, not a failure.** Confirming a finding
  against material you held is useful work. When the label is not a verdict on the analyst,
  nobody gains by avoiding the check.

**Who runs the gate.** The process that read the inputs is the one asked whether it read the
answer. For a claim that someone else will rely on, give the claim and the open input
set, and nothing else, to a reviewer with a separate context. A self-run gate is the weaker
version. If you cannot start a separate reviewer, run the gate yourself. Always say which one
ran.

## A written record beats a reconstruction

A prediction or intermediate conclusion, written and fixed before a contaminating source
became reachable, can re-establish independence afterwards. A file with a recorded time, for
example a version-control commit, serves. Write predictions down early for that reason.
**differential-device-testing** relies on this for its sealed predictions.

## When you find contamination after the claim

Relabel, do not argue:

1. Downgrade the label.
2. State why, and name the contaminating input.
3. State when you found it.

A voluntary correction costs much less than one that someone else issues.

## What herd-rigor already covers

**herd-rigor** keeps one worker independent of another inside a multi-agent herd: the
no-read list, the rule to ban listing as well as reading, and how to tell a worker that a
seal exists (`references/independence.md` there). Use it for those. This skill covers the
other half: the inventory of what one analysis can reach, sealing by content, and the label
on the claim. herd-rigor rule 3 says to record the prediction before the run. This skill says
how that record re-establishes independence.

## Validation

- [ ] The inventory is a file, produced by listing, and it covers every class in the table
- [ ] Every item has the label sealed or open, and no item has another label
- [ ] Every restatement of sealed content carries the sealed label
- [ ] No sealed item remains in a listed path, and a manifest of the moves exists that does
  not name the new location
- [ ] Every claim that asserts independence carries one of the four labels with its evidence
- [ ] No claim carries "independently derived" without a check that ran
- [ ] Each label states its scope: the enumerated inputs, not prior knowledge
- [ ] The report says whether a separate reviewer or the analyst ran the gate

## Platform execution notes

- **Claude Code**: for a separate-context gate, spawn a subagent with only the claim and the
  open inputs in its prompt. Tell it to read no other path. Session history and the
  conversation transcript are inputs in the inventory.
