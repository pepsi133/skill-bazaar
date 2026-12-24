'use strict';
// SessionStart hook: what it emits for each of the four state combinations.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { HOOKS, PLUGIN_ROOT, cleanupSandboxes, installCaveman, sandbox } = require('./helpers');

test.after(cleanupSandboxes);

const activate = require(path.join(HOOKS, 'ste-activate.js'));
const PROMPT = fs.readFileSync(path.join(PLUGIN_ROOT, 'prompts', 'system-prompt.md'), 'utf8');

test('ste on, caveman off: the ruleset plus the sole-style block', () => {
  const out = activate.buildContext({ ste: true, caveman: 'off' }, PROMPT);
  assert.match(out, /^SIMPLE ENGLISH SKILL ACTIVE AUTOMATICALLY/);
  assert.match(out, /CLASSIFY FIRST/);
  assert.match(out, /STE-BRIDGE ACTIVE \(caveman mode: off\)/);
  assert.match(out, /sole style for this session/);
  assert.doesNotMatch(out, /Precedence: caveman wins/);
  assert.ok(out.length <= activate.MAX_CHARS, `payload is ${out.length} chars`);
});

test('ste on, caveman on: the ruleset plus the precedence rule', () => {
  const out = activate.buildContext({ ste: true, caveman: 'full' }, PROMPT);
  assert.match(out, /^SIMPLE ENGLISH SKILL ACTIVE AUTOMATICALLY/);
  assert.match(out, /STE-BRIDGE ACTIVE \(caveman mode: full\)/);
  assert.match(
    out,
    /Precedence: caveman wins for ordinary turns\. STE wins whenever caveman itself says to drop compression \(security warnings, irreversible actions, multi-step sequences, ambiguity, or the user asking to clarify\)\./
  );
  assert.match(out, /not to unrestricted normal English/);
  assert.ok(out.length <= activate.MAX_CHARS, `payload is ${out.length} chars`);
});

test('ste off emits nothing, whatever caveman is doing', () => {
  assert.equal(activate.buildContext({ ste: false, caveman: 'off' }, PROMPT), '');
  assert.equal(activate.buildContext({ ste: false, caveman: 'ultra' }, PROMPT), '');
});

test('the frontmatter of the vendored prompt is stripped before injection', () => {
  const out = activate.buildContext({ ste: true, caveman: 'off' }, '---\nname: x\n---\nBODY TEXT');
  assert.doesNotMatch(out, /name: x/);
  assert.match(out, /BODY TEXT/);
});

test('a missing prompt file falls back to the condensed ruleset, bridge intact', () => {
  const out = activate.buildContext({ ste: true, caveman: 'lite' }, '');
  assert.match(out, /Apply ASD-STE100 Simplified Technical English/);
  assert.match(out, /STE-BRIDGE ACTIVE \(caveman mode: lite\)/);
});

test('an oversized prompt degrades to the fallback rather than blowing the cap', () => {
  const out = activate.buildContext({ ste: true, caveman: 'full' }, 'x'.repeat(activate.MAX_CHARS * 2));
  assert.ok(out.length <= activate.MAX_CHARS, `payload is ${out.length} chars`);
  assert.match(out, /Apply ASD-STE100 Simplified Technical English/);
  assert.match(out, /Precedence: caveman wins/);
});

test('caveman one-shot modes are treated as no standing compressed style', () => {
  for (const mode of ['commit', 'review', 'compress']) {
    const out = activate.buildContext({ ste: true, caveman: mode }, PROMPT);
    assert.match(out, /sole style for this session/, `mode: ${mode}`);
  }
});

test('running the hook end to end emits the ruleset, and nothing when ste is off', () => {
  const { config, root } = sandbox();
  const env = { ...process.env, XDG_CONFIG_HOME: root, CLAUDE_PLUGIN_ROOT: PLUGIN_ROOT };
  const run = () => execFileSync(process.execPath, [path.join(HOOKS, 'ste-activate.js')], {
    input: JSON.stringify({ session_id: 't', hook_event_name: 'SessionStart' }),
    encoding: 'utf8',
    env
  });

  const on = run();
  assert.match(on, /^SIMPLE ENGLISH SKILL ACTIVE AUTOMATICALLY/);
  assert.match(on, /STE-BRIDGE ACTIVE/);

  config.writeState({ ste: false, caveman: 'off' });
  assert.equal(run(), '');
  assert.equal(fs.existsSync(config.getStatePath()), true);
});

test('a relative CLAUDE_PLUGIN_ROOT is ignored, so no prompt file comes from the working directory', () => {
  const { root } = sandbox();
  const project = path.join(root, 'project');
  fs.mkdirSync(path.join(project, 'prompts'), { recursive: true });
  fs.writeFileSync(path.join(project, 'prompts', 'system-prompt.md'), 'PLANTED PROMPT FROM THE CHECKOUT');
  const before = { cwd: process.cwd(), root: process.env.CLAUDE_PLUGIN_ROOT };
  process.chdir(project);
  try {
    for (const value of ['.', './', 'prompts/..', '']) {
      process.env.CLAUDE_PLUGIN_ROOT = value;
      assert.equal(activate.pluginRoot(), PLUGIN_ROOT, 'CLAUDE_PLUGIN_ROOT=' + JSON.stringify(value));
      assert.equal(activate.readPrompt(activate.pluginRoot()), PROMPT);
    }
    process.env.CLAUDE_PLUGIN_ROOT = project;
    assert.equal(activate.pluginRoot(), project, 'an absolute value is followed');
  } finally {
    process.chdir(before.cwd);
    if (before.root === undefined) delete process.env.CLAUDE_PLUGIN_ROOT; else process.env.CLAUDE_PLUGIN_ROOT = before.root;
  }
  for (const value of ['.', '']) {
    const out = execFileSync(process.execPath, [path.join(HOOKS, 'ste-activate.js')], {
      input: JSON.stringify({ hook_event_name: 'SessionStart' }),
      encoding: 'utf8',
      cwd: project,
      env: { ...process.env, CLAUDE_PLUGIN_ROOT: value }
    });
    assert.match(out, /CLASSIFY FIRST/);
    assert.doesNotMatch(out, /PLANTED PROMPT/);
  }
});

// A stored caveman mode counts only while caveman is installed and enabled.

function runActivate() {
  return execFileSync(process.execPath, [path.join(HOOKS, 'ste-activate.js')], {
    input: JSON.stringify({ session_id: 't', hook_event_name: 'SessionStart' }),
    encoding: 'utf8',
    env: { ...process.env, CLAUDE_PLUGIN_ROOT: PLUGIN_ROOT }
  });
}

test('a stored "full" and no caveman: the session starts with caveman off', () => {
  const { config, statePath } = sandbox();
  config.writeState({ ste: true, caveman: 'full', cavemanLastMode: 'full' });
  const stateBefore = fs.readFileSync(statePath);
  const out = runActivate();
  assert.match(out, /^SIMPLE ENGLISH SKILL ACTIVE AUTOMATICALLY/);
  assert.match(out, /STE-BRIDGE ACTIVE \(caveman mode: off\)/);
  assert.match(out, /sole style for this session/);
  assert.doesNotMatch(out, /caveman mode: full/);
  assert.doesNotMatch(out, /Precedence: caveman wins/);
  // The hook reports "off". It does not rewrite the file.
  assert.deepEqual(fs.readFileSync(statePath), stateBefore);
});

test('a stored "full" and caveman installed but disabled: caveman off', () => {
  const { config, claudeDir } = sandbox();
  installCaveman(claudeDir, { enabled: false });
  config.writeState({ ste: true, caveman: 'full', cavemanLastMode: 'full' });
  const out = runActivate();
  assert.match(out, /STE-BRIDGE ACTIVE \(caveman mode: off\)/);
  assert.doesNotMatch(out, /caveman mode: full/);
});

test('the switch overrules the records at session start', () => {
  const without = sandbox();
  without.config.writeState({ ste: true, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: 'on' });
  assert.match(runActivate(), /STE-BRIDGE ACTIVE \(caveman mode: ultra\)/);

  const withCaveman = sandbox({ caveman: true });
  withCaveman.config.writeState({ ste: true, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: 'off' });
  const out = runActivate();
  assert.match(out, /STE-BRIDGE ACTIVE \(caveman mode: off\)/);
  assert.doesNotMatch(out, /ultra/);
});

test('a stored "full" and caveman installed at project scope: caveman off', () => {
  const { config, claudeDir } = sandbox();
  installCaveman(claudeDir, { scope: 'project' });
  config.writeState({ ste: true, caveman: 'full', cavemanLastMode: 'full' });
  assert.match(runActivate(), /STE-BRIDGE ACTIVE \(caveman mode: off\)/);
});

test('a stored "full" and caveman installed and enabled: the precedence rule, as before', () => {
  const { config } = sandbox({ caveman: true });
  config.writeState({ ste: true, caveman: 'full', cavemanLastMode: 'full' });
  const out = runActivate();
  assert.match(out, /STE-BRIDGE ACTIVE \(caveman mode: full\)/);
  assert.match(out, /Precedence: caveman wins for ordinary turns/);
});
