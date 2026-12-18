# UPSTREAM — design credit for `plugins/memory-dream/`

No file in this plugin is vendored. The code, the commands and this documentation were
written for this repository. The design is adapted from one MIT project, and the notice
below is kept because logic from it was ported.

## timoncool/dream-skill

- **Repository:** https://github.com/timoncool/dream-skill
- **Commit read:** `a8058255b943a7fe1fbd7167ff39c5a62472d676`
- **Files read:** `dream/SKILL.md`, `wake/SKILL.md`, `dream/references/action_types.md`, `LICENSE`
- **Ported ideas:** the split into a read-only `dream` pass that writes a proposal and a
  separate `wake` pass that applies only the items the user selected; a full snapshot of the
  memory folder before any write; rollback from that snapshot, which snapshots the current
  state first; removed files moved, never `rm`; an evidence rule for "obsolete" claims with
  an `[UNVERIFIED]` title prefix; memory content kept out of the rule text it carries.
- **Not taken:** the HTML report and its web-font fetch, the browser download of the choices
  file, the auto mode with a validator agent, the skill-staging integration, transcript reads,
  the notes and project-folder scan, and the model-driven apply. Here a script applies each
  item, and the model only writes the proposal payload.
- **Added here:** a deterministic secret scan that blocks an item; drift checksums per item;
  the refusal to run while Claude Code's `.consolidate-lock` is fresh; `.remember/` as
  read-only input; snapshots, archive and proposals kept outside the memory folder.

### License notice

```
MIT License

Copyright (c) 2026 timoncool

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
