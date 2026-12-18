---
name: adversarial-claim-review
description: >-
  Use before a technical claim with evidence attached goes to someone outside: "review this
  before I send it", "poke holes in this finding", "is this reachable in a real
  configuration". Six passes ending in survives, survives narrowed or does not survive per
  assertion. Not for plans or decisions, prose editing, or disclosure policy.
license: MIT
---

# adversarial-claim-review

Try to break a finished technical claim before its recipient does. A narrowing you apply
yourself costs a sentence. The same narrowing applied by the recipient costs the claim its
credibility, and sometimes the whole report.

## Scope

The subject is a finished technical claim with artifacts attached: a bug or vulnerability
report, an incident writeup, a benchmark or performance claim, a reproduction report.

Out of scope:

- **Plans, decisions and ideas.** A grilling or interrogation skill covers those. The test:
  are artifacts attached? If not, this skill does not apply. On "stress test this" with no
  artifacts, leave the request to that skill.
- **Rewriting the claim.** The review returns verdicts and the narrowings. The author writes.
- **Re-running the evidence.** The review reads the document and its artifacts. If
  reproduction is necessary, the review says so, and that is a separate exercise.
- **Disclosure advice**: who to tell, when, under which policy or timeline. That is a
  different domain.
- **Softening.** The output is adversarial by construction. A pass that produces praise did
  not run.

## Before the passes: package the claim

Write the claim as one self-contained package: the claim text, the artifacts, and nothing
from the analysis context. The package is a requirement, because it makes pass 5 real and it
lets a fresh reviewer run the review.

**Who runs the review.** Best: a reviewer with a fresh context that receives only the
package. A context that sat inside the analysis absorbed the assumptions that need attack.
The assumptions that matter are the ones that never surfaced as decisions, so the author
cannot see them. If no fresh reviewer is available, run the passes anyway, and state in the
output that this was a self-review, the weaker version.

## The six passes, in order

**1. Split assertion from evidence.** Break the claim into single assertions. One assertion
is one thing that a recipient can check alone. If two parts of a sentence get different
verdicts or labels, they are two assertions. Map each to the artifact that supports it. Report two defects: an assertion with no artifact, and an
artifact that shows something adjacent to the assertion rather than the assertion.

**2. Separate observed from inferred.** Label each assertion measured or argued. The most
frequent defect in a technical writeup is an inferred step written in the voice of an
observed one. The author knows which is which. The reader cannot tell. Relabelling costs
nothing, and this pass yields the most per minute.

**3. The precondition ledger: the reachability pass.** This pass changes the claim most
often. List every condition that had to hold for the observation, not only the ones the
author thinks relevant. Include the setup done so long ago that it reads as environment. Ask
five questions of each:

| Question | Why it decides the weight of the claim |
|---|---|
| Is it the default, or was it configured? | A non-default precondition narrows the claim to those who set it |
| Does a realistic deployment have it? | "Possible" and "present in practice" are different claims |
| Did the actor in the claim already need capabilities that make the rest moot? | If so, the claim is about something else |
| How many non-default preconditions stack? | Each one multiplies. A stack of five is a different finding from a stack of one |
| Did the test harness itself create a precondition? | The most invisible kind, because the harness is not part of the story |

For a performance or benchmark claim, ask the same questions of the workload: is it
representative, or was it chosen?

If the package cannot answer a question, write "unknown", and treat the precondition as
non-default in the scope statement. A config marked as edited for the test answers question
5 with yes.

The output of this pass is a scope statement in the words of the claim: "This holds when
...". A claim that holds only "in our lab setup" still has value, but it must say so. Saying
it is received much better than having it found.

**4. Alternative explanations.** What else produces this evidence? Check configuration
difference, measurement artifact, an unrelated concurrent change, noise, and the observation
tooling itself. The claim survives only if evidence addresses each alternative. The author's
confidence does not count. Where no evidence addresses an alternative, name the control run
that would settle it, for example "the same request with the setting off".

**5. Reproduction from the document alone.** Can a stranger follow the package and get the
same result? The author's memory, environment and undocumented setup are not available. Each
missing step is a finding, and it is usually a precondition that pass 3 missed.

**6. Provenance.** Was the result derived, or matched against material already available?
If the claim asserts independence ("discovered", "found without", "first"), run the gate of
**blind-analysis-hygiene** and use its label. Do not redefine it here. "Independently
discovered" is a claim like the others. If the claim asserts no independence, write "no
independence claimed" and continue.

## The stopping rule

A reviewer can always find one more precondition, and an author who expects that stops
listening. **Apply a narrowing only if it changes what the recipient would do about the
claim**: accept or reject it, the severity or priority they give it, or whether they can
reproduce it. Put a weakness that fails this test in the residual list, not in a verdict.

## Output

Per assertion, one verdict:

| Verdict | Content | herd-rigor verdict |
|---|---|---|
| **Survives** | The reviewer tried to break it and failed | SURVIVES |
| **Survives narrowed** | The narrowing, written in the claim's own words, ready to paste | NARROWED |
| **Does not survive** | The reason: the evidence contradicts the assertion (refuted), or no evidence supports it (unsupported). If a narrower version survives, write it out | REFUTED or UNSUPPORTED |

The last column is for readers who also use herd-rigor. Write the output to a file beside
the package, so that the author can keep it with the claim.

Then the residual list: every weakness not fixed, so the author sends the claim knowing what
is in it. Then one line that says who ran the review: fresh reviewer or self-review.

The review does not rewrite the report. The author decides.

## What herd-rigor already covers

**herd-rigor** owns the review gate for a herd: the freeze on the document, the commit the
reviewer grades, the four verdicts, and the rule that SURVIVES goes only to a claim the
reviewer tried to break. It also owns measured-or-argued labels and the treatment of a
confession as a claim. Use it for the mechanics of a gate inside a herd. This skill is the
content of one attack on one outbound claim: the six passes, the precondition ledger, and the
stopping rule. Its verdicts map onto the herd-rigor verdicts as the table shows. For a zero or
an absence in the evidence, **static-analysis-controls** owns the controls.

## Validation

- [ ] Every assertion maps to an artifact, or appears as unsupported
- [ ] Every assertion carries measured or argued
- [ ] The precondition ledger lists each precondition with all five questions answered
- [ ] A scope statement exists in the words of the claim
- [ ] Every alternative explanation has evidence against it, or the verdict reflects it
- [ ] Pass 5 lists each step the package does not give
- [ ] Provenance carries a blind-analysis-hygiene label, or "no independence claimed"
- [ ] Every assertion has exactly one verdict, every narrowing is written out, and a residual
  list exists
- [ ] The output says whether a fresh reviewer or the author ran the review

## Platform execution notes

- **Claude Code**: to get a fresh reviewer, spawn a subagent whose prompt holds only the
  package and this skill. Do not pass the analysis transcript.
