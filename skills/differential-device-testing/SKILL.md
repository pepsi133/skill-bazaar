---
name: differential-device-testing
description: >-
  Use to compare two software or firmware versions on one stateful device that cannot be
  cloned: "A/B this upgrade on the device", "capture state before and after the update".
  Fixes the capture set, measures a same-version noise floor and fixes predictions before
  any change, then runs strictly in sequence. Not for fleets, CI suites or load tests.
license: MIT
---

# differential-device-testing

One device, two versions, and a question about what differs. Capture the full state, change
the version, capture again, diff, and score the diff against predictions written before. The
wrong version of this procedure looks identical to the right one until someone asks how you
know.

## Constraints that shape the procedure

- **It is strictly sequential.** There is one device, and the two versions exclude each
  other on it. The second capture cannot start before the first capture ends and the change
  lands. Do not parallelize it. Parallel work does not go faster here, it corrupts the run.
- **The change is often one-way.** Downgrade paths are blocked, configuration migrates on
  upgrade, and a factory reset loses the measured state. **Fix the capture set before the
  first change**, because the old state may be unrecoverable afterwards.
- **Captures drift for reasons unrelated to the version.** Uptime, timestamps, session
  identifiers, dynamic assignments, monotonic counters, and values reseeded on boot all
  differ between two captures of the same version.
- **Reading the diff before writing predictions turns evidence into a story.** After the
  differences are on screen, any of them gets a plausible explanation, and it feels like a
  finding.

## Scope

Out of scope:

- **Choosing what to test.** The caller brings a hypothesis and a capture set. A comparison
  of the two builds on disk often produces them: see **binary-build-diff**.
- **Defining provenance.** **blind-analysis-hygiene** owns the contamination check and the
  rule that a record fixed before the result re-establishes independence ("A written record
  beats a reconstruction" there). This skill requires predictions fixed before the change and
  relies on that rule. Do not move the predictions file out of reach: fix it, do not hide it.
- **Exploitation, fuzzing, or fault induction.** This skill observes and compares state. A
  procedure that tries to make the device misbehave is a different activity.
- **Device management.** Upgrade mechanics, backup, restore and recovery belong to the
  platform's own skill or runbook. This skill requires only that you know whether you can
  go back.
- **Statistical significance.** See "The n=1 problem".
- **Fleets, cloneable VMs, CI regression suites, load or performance tests.** There, machines
  are replaceable and runs are parallel. That is a different and easier problem.

## The procedure

The captures have names: `base-1` and `base-2` at the old version, `post-1` and
`post-2` at the new version. Steps 1 to 3 happen before any change. **Do not continue past
a missing one.** If any of the three is missing, stop and report which.

**1. Fix the capture set, and over-collect.** List every command, file and readout to
capture, in order. The list is final before the first change. Over-collecting costs little,
and a missing readout after a one-way change cannot be recovered.

- Record stdout, stderr and the exit status of each command. A change in exit status is a
  difference.
- Use read-only readouts only. A readout that changes state, for example one that bumps a
  counter, shows up in the noise floor. Keep it, and note the side effect.
- Capture raw output. Where a readout also has a structured form, capture that too, and
  record for each readout which form the diff uses.

**2. Measure the noise floor.** Capture `base-1`, apply the same disruption that the change
involves, and capture `base-2`. If the upgrade reboots the device, reboot between the two.
Diff them. Every difference is noise, and you now hold a written record of it: the noise
list. Write each entry as a key or a readout, not as a line of diff output.

Two baseline captures are the minimum. If hours pass between the baselines and the change,
or a value can vary over a longer period or under load, add a third baseline after a delay.
Derive the noise list again on each run. Use a list from an earlier run only as a
cross-check, because it carries assumptions from an older version.

**3. Write the predictions, and fix them.** You can use what the baselines showed. Write
what you expect to differ and what you expect to stay the same. Both halves matter: a
predicted non-difference that differs is the more informative outcome, and nobody can claim
it after the fact. Each prediction names a readout and an expected value or direction. A
prediction that every outcome satisfies ("some setting changes") tests nothing.

Fix the file before the change, so that its fixed time provably precedes `post-1`. A
version-control commit serves. Without version control, record a hash of the file and give
the hash to another party, or store it where the analysis cannot edit it. A local timestamp
that the same agent controls is weak evidence. Say so if it is all you have.

**4. Fix the old-version capture.** `base-2` serves as the old-version capture if nothing
changed since. Record the version, the conditions and the capture method beside the output. A
capture without that record is not evidence later.

**5. Change exactly one thing: the version.** Do not also change the configuration, the
reboot policy, the console or cable, the network position, or the capture tool. Every extra
change is a confounder, and with one device nothing holds it constant.

**6. Capture `post-1`, symmetrically.** Same commands, same order, same conditions. An
asymmetry manufactures a difference. For example, a command run only in the second capture
produces output that reads as new behavior. If a command no longer exists at the new
version, or now fails, record that as a finding. Do not substitute another command in
silence.

**7. Diff, filter, then score, in that order.**

1. Diff `base-2` against `post-1`.
2. Filter against the noise list, per key, not per diff hunk. A hunk can hold a noise key
   and a real change together. Label each suppression and list it, with the noise-list entry
   that caused it. Silent filtering is indistinguishable from cherry-picking.
3. A key that appears only at the new version has no noise floor. Capture `post-2` and
   filter such keys against the `post-1`/`post-2` diff, or label them "noise floor
   unmeasured".
4. Look at each suppressed value. Noise has a shape: a counter that goes backward, or an
   uptime that resets without a reboot, is not the noise you measured. Move it back.
5. Classify each surviving difference, and each prediction:

| Class | Meaning |
|---|---|
| Predicted same, differs | The most informative outcome. Report it first |
| Predicted, observed | A tested hypothesis that held |
| Predicted, absent | A tested hypothesis that failed. Report it as a result |
| Predicted same, held | A tested non-difference that held |
| Unpredicted | Noticed, not tested. Label it so |

An unpredicted difference is a real observation, not a confirmed hypothesis. A prediction
that held in one part and failed in another is two predictions. Split it.

### The output

1. The answer to the question, in one paragraph.
2. The class table, with "Predicted same, differs" first.
3. The suppression list.
4. The n=1 statement, and which mitigations ran.
5. What the capture set did not cover. A readout outside the set is untested, not unchanged.

## What to record so the run survives review

| Record | Why |
|---|---|
| The capture set, fixed before step 4 | Shows that nobody chose readouts after seeing results |
| The noise floor, with both same-version captures | A reviewer can derive the filter again instead of trusting it |
| The fixed predictions, with proof that they precede the change | The difference between evidence and a story |
| Version, conditions and method per capture | Makes the captures comparable and repeatable |
| The itemized suppressions | Makes the filter auditable |

## The n=1 problem

One device and one run per version is n=1. State it in every output. Do not let the rigor of
the procedure imply statistical weight. Two cheap mitigations:

1. Capture `post-2` without any change, and diff it against `post-1`. Differences that
   persist are stable. Use `post-1` for the result and `post-2` only for this check.
2. If the change is reversible, run the sequence in the other direction and check that the
   differences invert.

Neither mitigation turns n=1 into a sample. Say so.

## What herd-rigor already covers

**herd-rigor** rule 3 says to record the prediction before the run and to report a refuted
prediction as a result. This skill applies that rule to one device: the noise floor, the
single change, the symmetric capture, and the scoring classes. For a "nothing changed" result
on any readout, the absence controls of **static-analysis-controls** apply. Before the
result leaves, **adversarial-claim-review** attacks it.

## Validation

- [ ] The capture set file predates the first change
- [ ] Two same-version captures and the noise list derived from them exist
- [ ] The predictions file holds expected differences and expected non-differences, each
  naming a readout, and its fixed time precedes the change
- [ ] `base-2` and `post-1` ran the same commands in the same order, or each asymmetry is a
  finding
- [ ] Only the version changed between `base-2` and `post-1`
- [ ] Every suppression is itemized with its noise-list entry
- [ ] Every difference and every prediction has one class
- [ ] The output states n=1 and which mitigations ran
