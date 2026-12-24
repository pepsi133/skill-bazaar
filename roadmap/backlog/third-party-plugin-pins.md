---
type: meta
proposed_by: pepsi133
created: 2026-12-24
---

# Third-party plugins: serve `mattpocock-skills` and `iothackbot` at an audited commit

## Problem

The maintainer uses two plugins of other authors every day. This marketplace does not hold
them. Each one is installed from a local clone, as a `directory` marketplace. That
arrangement has three weak points:

- No file records which commit is trusted. The commit in use is the one that the plugin
  cache happened to copy on the install day.
- A `git pull` in the clone, then a plugin update, moves the plugin to new upstream content
  with no review step between them.
- A second machine cannot get the same commit without a manual copy of the clone.

In December 2026, several reports described campaigns that planted malicious agent skills
in a public skill directory. A skill is text that an agent obeys, and it can ship scripts.
An unreviewed update of a skill is the same class of risk as an unreviewed dependency
update.

| Plugin | Author | Upstream | License | Content |
|---|---|---|---|---|
| `mattpocock-skills` | Matt Pocock | `mattpocock/skills` | MIT | 170 files at the first pin, 38 skills, three shell scripts in skills, release tooling (`package.json`, changesets, workflows) |
| `iothackbot` | BrownFineSecurity | `BrownFineSecurity/iothackbot` | MIT | 55 files, 13 skills, Python command-line tools that scan networks (ONVIF, WS-Discovery), word lists |

## Proposed approach

### 1. Route: vendor under `plugins/<name>/` (decided 2026-12-24)

Each plugin is vendored as `plugins/mattpocock-skills/` and `plugins/iothackbot/`, with
`UPSTREAM.md`, `UPSTREAM.json` and a hash for each file. `scripts/vendor-sync.sh` reports
drift. `plugins/ste/` is the pattern. Plugin rule 7 stays as it is: a plugin of another
author does not get an entry that points at an outside repository.

The route that was declined: a marketplace entry with a `sha` that points at the
maintainer's fork. It adds one entry in place of 170 and 55 files, but it needs a change of
rule 7, and the content never passes the house checks.

Vendoring puts upstream content under the house rules. Three points need an answer before
the first copy:

- **Network egress policy.** The `iothackbot` tools (`bin/`, `tools/`) are network clients
  by design: ONVIF and WS-Discovery scanners. Options: vendor the skills only and leave the
  tools to an install from upstream, or write a named exception into the policy for a tool
  whose target the user types.
- **Validator.** `scripts/validate-skills.py` checks names, description length and layout.
  Run it on a trial copy and list what fails. Fix by a frontmatter-only patch that
  `UPSTREAM.json` lists under `modified`, or by an exclusion, not by a change of upstream
  bodies.
- **What to leave out.** Release tooling of `mattpocock-skills` (`package.json`,
  `package-lock.json`, `.changeset/`, `.github/`, `scripts/`) is not needed to run the
  plugin. List it under `excluded` in `UPSTREAM.json`, with the reason in `UPSTREAM.md`.

### 2. First pins: the commits in use today

Pin what already runs, so the first change adds control and changes no behavior.

| Plugin | First pin | Commit date | Note |
|---|---|---|---|
| `mattpocock-skills` | `c665c5559e8be56a12271a620ae44aa1ada535ed` | 2026-10-06 | Plugin version 1.3.1. Not the `v1.3.1` tag, which is `24fe0ef` |
| `iothackbot` | `d443c408a9fdd83f97d8c354b9c639afa2251974` | 2026-06-01 | Plugin version 1.0.0 |

Each first pin gets the full audit of section 4 before the files are copied. "In use for
months" is not an audit.

### 3. Candidate pins

| Plugin | Candidate | Change from the first pin |
|---|---|---|
| `mattpocock-skills` | `49dd158d1076134a641b33efb035946536778336` (2026-10-09) | 46 commits, 50 files changed, 400 lines added, 106 removed |
| `iothackbot` | `2a26d17c94a1846fe29e24aeb182bafde3cb229d` | 1 commit: adds the `bn-headless` skill |

These were the newest commits that the local clones knew on 2026-12-24. Fetch upstream
again before the audit. A newer commit replaces the candidate.

### 4. Audit procedure for a pin (first pin and each bump)

Handling:

1. Reach upstream with `git fetch` and git plumbing only. Do not run upstream code. Do not
   run `npm install`, a build, or a script of the plugin.
2. Do not load the candidate as a plugin or a skill in the session that audits it. Read it
   as data.
3. Take the files from the upstream repository at the pinned commit, with `git cat-file`.
   The maintainer's fork is not the source.

Review of the change (`git diff <old pin> <candidate>`, or the full tree for a first pin):

4. List each added, changed and removed file. Read each file that is not Markdown in
   full: shell, JavaScript, Python, JSON, YAML.
5. Read the diff of each `SKILL.md`, command and agent file. Look for an instruction that
   tells the agent to download and run content, to send data to a destination that the
   user did not name, to hide output from the user, or to change its own files.
6. List what the harness loads without a request: `hooks`, `.mcp.json`, `plugin.json`
   keys, commands, agents. Each new one needs a reason.

Indicator checks on the candidate tree:

7. Binary files: `.exe`, `.dll`, `.scr`, and files with a PE or ELF header under any
   name.
8. A committed `node_modules` folder, and JavaScript inside a package that ships only
   configuration.
9. A file over 1 MB, and a file with a long tail of filler bytes.
10. Download-and-run text: `curl` or `wget` into a shell, base64 into a shell, encoded
    PowerShell, `FromBase64String`.
11. A blockchain RPC call (`eth_call` and similar) and each literal URL, host or IP
    address that the diff adds.
12. A write to a startup or persistence location of an operating system.
13. The file names and hosts from the current public reports on malicious skills. Search
    for new reports that name the upstream repository or its author.

Controls, so that an empty result is a real zero:

14. For each search, record the number of files that it read. That number must equal the
    file count from `git ls-tree -r` at the candidate.
15. Run each pattern against a planted sample first, and see the hit.

Provenance:

16. The upstream repository has the same owner as at the last pin. The authors of the new
    commits are the known maintainers, or the review says who they are.

Verdict:

17. Pass: copy the files, then update the `sha` and the hashes in `UPSTREAM.json` and
    `UPSTREAM.md`, in one commit that changes nothing else. Fail, or a question that stays
    open: the pin stays. Record why.
18. After the bump: `scripts/vendor-sync.sh plugins/<name>` reports no drift against the
    pin. On one machine, `claude plugin details <name>` shows the expected counts of
    skills, agents and hooks.

The audit record goes to `roadmap/private/`. It is not published.

For `iothackbot`, the network tools are the product. The audit accepts a network client
there when the user types the target. It does not accept a destination that the code
fixes.

### 5. Order of work

1. Answer the three points of section 1.
2. Audit the two first pins. Vendor each one with `UPSTREAM.md`, `UPSTREAM.json`, the
   upstream license under `vendor/`, and a marketplace entry.
3. On each machine: install from this marketplace, then remove the two `directory`
   marketplaces.
4. Audit the two candidates. Bump each pin that passes.
5. Add the bump procedure to `CONTRIBUTING.md`.

## Notes

- Related rules: AGENTS.md plugin rule 7, the network egress policy, and "Vendored plugins"
  in SECURITY.md.
- A local patch is listed under `modified` in `UPSTREAM.json`, as for `ste`.
- `scripts/vendor-sync.sh` cannot map paths. Keep the upstream layout inside the plugin
  folder.
- `roadmap/backlog/plugin-skill-description-cost.md`: 38 more skill descriptions cost
  context in each session. This is true today also, with the local install.
- Open: does a scheduled check tell the maintainer that upstream moved, or does the
  maintainer look when a new feature is wanted? No automatic bump in either case.

## Acceptance criteria

- [ ] The three points of section 1 have a recorded answer
- [ ] Both plugins install with `claude plugin install <name>@skill-bazaar`, and `scripts/vendor-sync.sh` reports no drift against each pin
- [ ] `python3 scripts/validate-skills.py` passes with both plugins in the tree
- [ ] Each first pin has an audit record that follows section 4, with the file counts and the controls
- [ ] No machine of the maintainer has a `directory` marketplace for these two plugins
- [ ] Each candidate pin is audited, and bumped or declined with a reason
- [ ] `CONTRIBUTING.md` holds the bump procedure
