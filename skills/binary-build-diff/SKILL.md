---
name: binary-build-diff
description: >-
  Use to narrow two builds of one software or firmware image to the binaries that changed:
  "diff these two firmware images", "which binary carries this change", "reconstruct the
  changelog". Census to a file, diff, cross-architecture string and symbol intersection,
  stripped-function matching. Not image extraction, single-binary analysis or source diffs.
license: MIT
---

# binary-build-diff

You hold two extracted trees of the same image, and the question is what changed. This
skill turns that into a short ranked list of binaries, and then matches functions across the
two builds.

## The obvious method fails

Ranking changed files by size delta, the way a source diff ranks by lines changed, gives
noise. A rebuild of the whole tree changes the size and hash of every binary, whether or not
its source changed. Toolchain version, build IDs, embedded timestamps, path prefixes in
assertions, section padding and address layout all move bytes. A naive byte or hash diff of a
rebuilt image reports "everything changed". That carries no signal, and for the first hour it
looks like a successful run. **Do not rank by size delta.**

The method that works: **when the product ships for two CPU architectures, diff both and
intersect the results on extracted strings and symbols, not on bytes.** Code generation noise
is specific to an architecture. A real source change appears in both change sets. The
intersection reduces thousands of files to a ranked handful.

## Scope

The input is two extracted trees. Out of scope:

- **Identifying or unpacking the image.** Other tools cover that. Start from two trees.
- **Running anything.** The skill compares artifacts on disk. It never executes the code
  under analysis, and it does not exploit, trigger or test.
- **Judging intent.** A high rank is not a finding. Whether a change is a security fix, a
  feature or a refactor is a human decision after reading the code.
- **A specific decompiler's interface.** Command lines, project setup and memory settings
  belong to that tool's own documentation at its version. This skill keeps only the durable
  rule: how to match functions when symbols are gone.
- **Completeness.** Every output states the blind spot of the filter.
- **Source diffs.** With source, use `diff`.

## The pipeline

Five phases, cheap to expensive. Each phase writes a file and exists to shrink the input of
the next. **Never read the corpus into context to compare it. Query the files.**

| Phase | Input | Output file | Feeds |
|---|---|---|---|
| 0. Level the ground | Two extracted trees | Path map and known-noise list | Phase 1 and 2 |
| 1. Census | Each tree | One row per file | Phase 2 |
| 2. Tree diff | Two censuses | Added, removed, changed, moved | Phase 3 |
| 3. Noise filter | Changed binaries, per architecture | Cross-architecture intersection | Phase 4 |
| 4. Rank and match | Survivors | Ranked shortlist, then function matches | The human, or **differential-device-testing** |

### Phase 0: Level the ground

1. Normalize paths so that the two roots compare. For example, strip a version string from a
   directory name.
2. Write a known-noise file for this run, beside the census files. Each entry is a path or a
   string pattern. List each structural difference: build-stamp files, generated manifests,
   package databases, version strings in paths, file lists with dates. Phase 3 adds the
   string patterns it finds inside binaries.
   These categories are a starting point, not a complete list. Add every product-specific
   item you find, and do not trust the file as complete.

### Phase 1: Census each tree to a file

For each regular file, write one tab-separated row: path, size, file type, content hash. For
an executable or library, add architecture, linkage (dynamic or static), and stripped or not.
Take the type from the file's magic bytes when no type tool is present. Linkage: a file with
a dynamic section is dynamic. Stripped: a file with no full symbol table is stripped. Do not
follow symlinks, and record symlinks as their own rows with their target. A flat file greps
without any dependency. Print the row count beside the count of regular files plus symlinks
in the tree. The
denominator controls in **static-analysis-controls** apply here.

### Phase 2: Diff the trees, additions and removals first

Join the two censuses on the normalized path. Before you call a file added or removed, pair
it with a file of the other build that has the same name, the same library name in its
dynamic section, or a large overlap of extracted strings and symbols. A rebuilt binary at a
new path has a new hash, so a hash match finds only moves of files that were not rebuilt.
Then read the added and removed files first. A file that appeared or disappeared is a much
stronger signal than a file whose bytes moved, and it costs nothing. Drop every entry on the known-noise list, and count the
drops.

### Phase 3: The cross-architecture intersection

This step carries the method.

1. For each changed binary, per architecture, extract the artifacts that survive
   recompilation: printable strings, the symbol names in the full and the dynamic symbol
   tables, dynamic-linkage requirements. Drop section names and short fragments that look
   like instruction bytes. They vary with word size and code generation.
2. Diff these per architecture, between the two builds. The result is one change set per
   architecture.
3. **Remove the build stamp.** Count, for each changed string, in how many binaries it
   changes. Replace digits with a placeholder before you count, so that `BUILD 7001` and
   `BUILD 7002` count as one string. A string that changes in nearly every changed binary
   of one architecture is a build stamp, a
   version string or a date compiled into the source. It passes the intersection, because it
   is a source change in both architectures. Add its pattern to the known-noise file, remove
   it from every change set, and count the removals. A change that appears in few binaries is
   signal.
4. Intersect the two sets by logical identity: the same binary's role in both builds, matched
   by path or name, never by hash. Where the ports use different paths for one role, map the
   paths in phase 0.

Write the intersection to a file. What remains is change that is neither a function of the
compiler nor a stamp. List the
changes that only one architecture shows in a separate section of the output. They are
candidates the filter cannot confirm, not noise.

Three guardrails, each a route to a wrong answer:

- **Lockstep source.** The intersection assumes both architectures built from the same source
  revision. If the ports lag each other, the intersection drops real changes in silence. Check
  the assumption first, for example by comparing version strings in both ports.
- **The blind spot.** A change in code that only one architecture has is invisible to the
  filter. The shortlist is a ranking aid, not a proof. State the blind spot in the output.
- **One architecture.** Without a second architecture, this phase does not exist. Diff strings
  and symbols within the one architecture and accept a longer shortlist. Do not fall back to
  size delta.

With three or more ports, intersect the two that are most clearly in lockstep. Use each
further port to raise the rank of a change it also shows, not to remove a change it lacks.

### Phase 4: Rank, then match functions

Rank survivors by these signals:

- Symbols added or removed
- Strings added or removed
- Changed dynamic-linkage requirements
- A change in a file that relates to an added or removed file elsewhere in the tree

Size delta is not a signal. List added binaries in their own section, above the ranked list,
with their strings and symbols. Rank a symlink alias once, under the file it points to.

For the top of the shortlist, match functions between the two builds. **If symbols are
stripped, do not match functions by name or by address. Both are unstable between builds.**
Match on invariants:

1. Referenced string constants
2. Distinctive numeric constants
3. Call-graph shape: callers, callees, their counts
4. Cross-references from a function that you identified with certainty

Fix a few high-confidence anchors first, and expand outward from them. A matching pass that
starts from addresses produces confident nonsense. Label each match with the invariant that
supports it.

The shortlist often becomes the input to a behavioral comparison of the two versions on a
device: see **differential-device-testing**.

## What herd-rigor and static-analysis-controls already cover

**static-analysis-controls** owns the controls for search and absence over a compiled corpus:
indirect references, families of calls, address shift between versions, containers that hold
another kind, and partial passes (`references/compiled-corpus.md` there). Apply them when a
phase reports that something did not change. **herd-rigor** owns the evidence labels and the
review gate for the report that results. This skill is the pipeline order, the failure of
size delta, the cross-architecture intersection, and the matching invariants.

## Validation

- [ ] Phase 0 to 3 each produced a file on disk, and the corpus never entered context
- [ ] The census row count matches a count of regular files plus symlinks, with both commands
  printed
- [ ] Added and removed files appear in the output before changed files
- [ ] Strings that change in nearly every binary went to the known-noise file before the
  intersection, with a count
- [ ] The lockstep assumption was checked, and the check is stated
- [ ] Single-architecture changes appear in their own section
- [ ] The output states the single-architecture blind spot, or the one-architecture fallback
- [ ] No ranking uses size delta
- [ ] Every function match names its invariant, and no match rests on a name or address alone
  in a stripped binary
- [ ] The output says that a ranked binary is not a finding
