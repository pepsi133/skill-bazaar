'use strict';
// UserPromptSubmit hook: command parsing, caveman mirroring, persistence.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const helpers = require('./helpers');
const { HOOKS, PLUGIN_ROOT, cleanupSandboxes, installCaveman, writeJson, writeRaw } = helpers;

test.after(cleanupSandboxes);

// Most tests in this file are about a machine that runs caveman, so the
// sandbox of this file has the caveman plugin installed at user scope and
// enabled. The tests
// of a machine without caveman ask for `bareSandbox`.
const sandbox = () => helpers.sandbox({ caveman: true });
const bareSandbox = () => helpers.sandbox();

const tracker = require(path.join(HOOKS, 'ste-mode-tracker.js'));

const ON = { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' };
const BOTH = { ste: true, caveman: 'full', cavemanLastMode: 'full', cavemanTracking: 'auto' };

// --- /ste command ---------------------------------------------------------

test('/ste on turns the bridge on and re-injects the ruleset this turn', () => {
  sandbox();
  const r = tracker.decide('/ste on', { ste: false, caveman: 'off' });
  assert.equal(r.state.ste, true);
  assert.match(r.context, /^STE-BRIDGE ON\./);
  assert.match(r.context, /SIMPLE ENGLISH SKILL ACTIVE AUTOMATICALLY/);
  assert.match(r.context, /CLASSIFY FIRST/);
});

test('/ste off turns the bridge off and says so in one line', () => {
  sandbox();
  const r = tracker.decide('/ste off', ON);
  assert.equal(r.state.ste, false);
  assert.equal(r.context, tracker.STE_OFF_MESSAGE);
  assert.doesNotMatch(r.context, /CLASSIFY FIRST/);
});

test('/ste status reports both states and changes neither', () => {
  sandbox();
  const r = tracker.decide('/ste status', BOTH);
  assert.deepEqual(r.state, BOTH);
  assert.match(r.context, /ste: on/);
  assert.match(r.context, /caveman: full/);
});

test('case and extra spacing do not change how /ste parses', () => {
  sandbox();
  for (const p of ['/STE ON', '  /ste   on  ', '/Ste\ton', '/ste:ste on']) {
    assert.equal(tracker.decide(p, { ste: false, caveman: 'off' }).state.ste, true, `prompt: ${p}`);
  }
});

test('a bare /ste and an unknown argument report instead of toggling', () => {
  sandbox();
  for (const p of ['/ste', '/ste onn', '/ste enable']) {
    const r = tracker.decide(p, ON);
    assert.deepEqual(r.state, ON, `prompt: ${p}`);
    assert.match(r.context, /STE-BRIDGE STATUS/, `prompt: ${p}`);
  }
});

test('/ste inside a longer sentence is not a command', () => {
  sandbox();
  const r = tracker.decide('please explain /ste on to me', ON);
  assert.doesNotMatch(r.context, /STE-BRIDGE STATUS/);
});

// --- caveman mirroring ----------------------------------------------------

test('/caveman <mode> is mirrored for every mode caveman accepts', () => {
  sandbox();
  const cases = {
    '/caveman lite': 'lite',
    '/caveman full': 'full',
    '/caveman ultra': 'ultra',
    '/caveman wenyan-lite': 'wenyan-lite',
    '/caveman wenyan': 'wenyan',
    '/caveman wenyan-ultra': 'wenyan-ultra',
    '/caveman wenyan-full': 'wenyan',
    '/caveman off': 'off',
    '/caveman stop': 'off',
    '/caveman disable': 'off',
    '/caveman:caveman ultra': 'ultra'
  };
  for (const [prompt, expected] of Object.entries(cases)) {
    assert.equal(tracker.cavemanModeFrom(prompt.toLowerCase()), expected, `prompt: ${prompt}`);
  }
});

test('a bare /caveman resolves caveman own default mode', () => {
  const { cavemanPath } = sandbox();
  assert.equal(tracker.cavemanModeFrom('/caveman'), 'full');
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'lite' }));
  assert.equal(tracker.cavemanModeFrom('/caveman'), 'lite');
});

test('an unknown /caveman argument leaves the mode untouched', () => {
  sandbox();
  assert.equal(tracker.cavemanModeFrom('/caveman turbo'), null);
});

test('/caveman-stats never changes the mode and injects nothing', () => {
  sandbox();
  for (const p of ['/caveman-stats', '/caveman-stats --share', '/caveman:caveman-stats --all']) {
    assert.equal(tracker.CAVEMAN_STATS_RE.test(p), true, `regex: ${p}`);
    const r = tracker.decide(p, BOTH);
    assert.deepEqual(r.state, BOTH, `prompt: ${p}`);
    assert.equal(r.context, '', `prompt: ${p}`);
  }
});

test('the one-shot caveman commands are deliberately not persisted', () => {
  sandbox();
  for (const p of ['/caveman-commit', '/caveman-review', '/caveman-compress']) {
    assert.equal(tracker.cavemanModeFrom(p), null, `prompt: ${p}`);
  }
});

test('"stop caveman" mid-sentence turns caveman off', () => {
  sandbox();
  const prompts = [
    'stop caveman',
    'ok, please stop caveman and answer normally',
    'can you disable caveman for this file?',
    'turn off caveman now',
    'caveman off please deactivate',
    'switch to normal mode'
  ];
  for (const p of prompts) {
    assert.equal(tracker.cavemanModeFrom(p), 'off', `prompt: ${p}`);
  }
});

test('natural-language activation resolves caveman default and respects negation', () => {
  sandbox();
  assert.equal(tracker.cavemanModeFrom('activate caveman'), 'full');
  assert.equal(tracker.cavemanModeFrom('turn on caveman mode'), 'full');
  assert.equal(tracker.cavemanModeFrom('talk like a caveman'), 'full');
  assert.equal(tracker.cavemanModeFrom('please deactivate caveman'), 'off');
});

test('an ordinary prompt changes nothing', () => {
  sandbox();
  assert.equal(tracker.cavemanModeFrom('why is this component re-rendering?'), null);
  const r = tracker.decide('why is this component re-rendering?', ON);
  assert.deepEqual(r.state, ON);
  assert.equal(r.context, '');
});

// --- per-turn reinforcement ----------------------------------------------

test('both on: one line of precedence, and nothing longer', () => {
  sandbox();
  const r = tracker.decide('fix the migration', BOTH);
  assert.equal(r.context, tracker.precedenceLine('full'));
  assert.match(r.context, /caveman \(full\) is the default style/);
  assert.equal(r.context.split('\n').length, 1);
});

test('ste on with caveman off stays silent per turn', () => {
  sandbox();
  assert.equal(tracker.decide('fix the migration', ON).context, '');
});

test('ste off stays silent per turn even when caveman is on', () => {
  sandbox();
  assert.equal(tracker.decide('fix the migration', { ste: false, caveman: 'full' }).context, '');
});

// --- end to end -----------------------------------------------------------

// `options.cwd` and `options.env` put the hook inside a project.
function runTracker(prompt, root, options = {}) {
  return execFileSync(process.execPath, [path.join(HOOKS, 'ste-mode-tracker.js')], {
    input: JSON.stringify({ prompt, hook_event_name: 'UserPromptSubmit' }),
    encoding: 'utf8',
    cwd: options.cwd,
    timeout: options.timeout,
    env: { ...process.env, XDG_CONFIG_HOME: root, CLAUDE_PLUGIN_ROOT: PLUGIN_ROOT, ...options.env }
  });
}

test('running the hook persists /ste off and the next activate emits nothing', () => {
  const { root, config, statePath } = sandbox();
  const out = runTracker('/ste off', root);
  assert.match(JSON.parse(out).hookSpecificOutput.additionalContext, /STE-BRIDGE OFF/);
  assert.equal(JSON.parse(out).hookSpecificOutput.hookEventName, 'UserPromptSubmit');
  assert.deepEqual(JSON.parse(fs.readFileSync(statePath, 'utf8')), { ste: false, caveman: 'off', cavemanLastMode: 'full' });
  assert.deepEqual(config.readState(), { ste: false, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' });

  const activated = execFileSync(process.execPath, [path.join(HOOKS, 'ste-activate.js')], {
    input: '{}',
    encoding: 'utf8',
    env: { ...process.env, XDG_CONFIG_HOME: root, CLAUDE_PLUGIN_ROOT: PLUGIN_ROOT }
  });
  assert.equal(activated, '');
});

test('running the hook writes caveman defaultMode and keeps other keys', () => {
  const { root, cavemanPath, statePath } = sandbox();
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'lite', keepMe: true }));
  runTracker('/caveman full', root);
  assert.deepEqual(JSON.parse(fs.readFileSync(cavemanPath, 'utf8')), { defaultMode: 'full', keepMe: true });
  assert.deepEqual(JSON.parse(fs.readFileSync(statePath, 'utf8')), { ste: true, caveman: 'full', cavemanLastMode: 'full' });
});

test('the hook never writes caveman session flag file', () => {
  const { root, statePath } = sandbox();
  const claudeDir = path.join(root, 'fake-claude');
  installCaveman(claudeDir);
  execFileSync(process.execPath, [path.join(HOOKS, 'ste-mode-tracker.js')], {
    input: JSON.stringify({ prompt: '/caveman ultra' }),
    encoding: 'utf8',
    env: { ...process.env, XDG_CONFIG_HOME: root, CLAUDE_CONFIG_DIR: claudeDir, CLAUDE_PLUGIN_ROOT: PLUGIN_ROOT }
  });
  // The command was handled, so the missing flag is not an accident.
  assert.equal(JSON.parse(fs.readFileSync(statePath, 'utf8')).caveman, 'ultra');
  assert.equal(fs.existsSync(path.join(claudeDir, '.caveman-active')), false);
});

test('malformed hook input exits 0 and emits nothing', () => {
  const { root } = sandbox();
  const out = execFileSync(process.execPath, [path.join(HOOKS, 'ste-mode-tracker.js')], {
    input: 'not json at all',
    encoding: 'utf8',
    env: { ...process.env, XDG_CONFIG_HOME: root, CLAUDE_PLUGIN_ROOT: PLUGIN_ROOT }
  });
  assert.equal(out, '');
});

// --- blast radius of a persistent "off" -----------------------------------
//
// Writing caveman's defaultMode changes every later session, so only an
// explicit instruction earns it. Everything caveman treats as a session-only
// toggle stays session-only here, which means no write to either file.

test('only an explicit deactivation persists caveman off', () => {
  sandbox();
  const persists = [
    'stop caveman',
    'Stop caveman.',
    'stop caveman please',
    'please stop caveman now',
    'turn off caveman',
    'turn off caveman. now fix the failing test.',
    'deactivate caveman\nand keep going',
    '/caveman off',
    '/caveman:caveman off',
    '/caveman stop',
    '/caveman disable'
  ];
  for (const p of persists) {
    const intent = tracker.cavemanIntentFrom(p.toLowerCase());
    assert.equal(intent.mode, 'off', `prompt: ${p}`);
    assert.equal(intent.persistCaveman, true, `prompt: ${p}`);
  }
});

test('a deactivation quoted in code is never persisted', () => {
  sandbox();
  const quoted = [
    'how do I\n```\nstop caveman\n```\nin the docs?',
    'run `stop caveman`',
    '`stop caveman` is the phrase the hook matches',
    'example:\n```\nstop caveman',
    'document `turn off caveman` and `/caveman off` in the readme'
  ];
  for (const p of quoted) {
    assert.equal(tracker.isExplicitStop(p), false, `prompt: ${p}`);
  }
});

test('a deactivation buried in a sentence is session-only, not persisted', () => {
  sandbox();
  const sessionOnly = [
    'ok, please stop caveman and answer normally',
    'can you disable caveman for this file?',
    'i think we should turn off caveman before the release notes',
    'caveman off please deactivate',
    'normal mode',
    'switch to normal mode',
    'put the printer in normal mode'
  ];
  for (const p of sessionOnly) {
    const intent = tracker.cavemanIntentFrom(p);
    assert.equal(intent.mode, 'off', `prompt: ${p}`);
    assert.equal(intent.persistCaveman, false, `prompt: ${p}`);
    assert.equal(intent.persistState, false, `prompt: ${p}`);
  }
});

test('a session-only deactivation leaves both files byte-identical', () => {
  const { root, cavemanPath, statePath, config } = sandbox();
  config.writeState({ ste: true, caveman: 'full', cavemanLastMode: 'full' });
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'full', keepMe: true }));
  const cavemanBefore = fs.readFileSync(cavemanPath);
  const stateBefore = fs.readFileSync(statePath);
  for (const p of ['put the printer in normal mode', 'normal mode', 'ok, please stop caveman and answer normally']) {
    runTracker(p, root);
    assert.deepEqual(fs.readFileSync(cavemanPath), cavemanBefore, `prompt: ${p}`);
    assert.deepEqual(fs.readFileSync(statePath), stateBefore, `prompt: ${p}`);
  }
});

test('an explicit "stop caveman" does write off', () => {
  const { root, cavemanPath } = sandbox();
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'full' }));
  runTracker('stop caveman', root);
  assert.equal(JSON.parse(fs.readFileSync(cavemanPath, 'utf8')).defaultMode, 'off');
});

test('deactivation changes defaultMode and nothing else in caveman config', () => {
  const { root, cavemanPath } = sandbox();
  const before = { defaultMode: 'ultra', theme: 'dark', nested: { a: 1 }, list: [1, 2] };
  writeRaw(cavemanPath, JSON.stringify(before));
  runTracker('stop caveman', root);
  const after = JSON.parse(fs.readFileSync(cavemanPath, 'utf8'));
  assert.deepEqual(Object.keys(after).sort(), Object.keys(before).sort());
  assert.deepEqual(after, { ...before, defaultMode: 'off' });
});

// --- the ste gate ---------------------------------------------------------

test('with ste off the hook parses no caveman command and writes nothing', () => {
  const { root, config, cavemanPath, statePath } = sandbox();
  config.writeState({ ste: false, caveman: 'full', cavemanLastMode: 'full' });
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'full', keepMe: true }));
  const cavemanBefore = fs.readFileSync(cavemanPath);
  const stateBefore = fs.readFileSync(statePath);
  for (const p of ['stop caveman', '/caveman off', '/caveman ultra', 'activate caveman']) {
    assert.equal(runTracker(p, root), '', `prompt: ${p}`);
    assert.deepEqual(fs.readFileSync(cavemanPath), cavemanBefore, `prompt: ${p}`);
    assert.deepEqual(fs.readFileSync(statePath), stateBefore, `prompt: ${p}`);
  }
});

test('with ste off decide reports no writes for any caveman prompt', () => {
  sandbox();
  const off = { ste: false, caveman: 'full', cavemanLastMode: 'full' };
  for (const p of ['stop caveman', '/caveman off', '/caveman ultra']) {
    const r = tracker.decide(p, off);
    assert.equal(r.persistState, false, `prompt: ${p}`);
    assert.equal(r.persistCaveman, false, `prompt: ${p}`);
    assert.equal(r.context, '', `prompt: ${p}`);
    assert.deepEqual(r.state, off, `prompt: ${p}`);
  }
});

// --- caveman not installed, or not enabled ---------------------------------
//
// The caveman patterns match ordinary sentences. Without caveman on the
// machine none of them may store a mode, write caveman's config, or make the
// hook speak.

const CAVEMAN_PROMPTS = [
  'turn on caveman mode',
  'activate caveman',
  'talk like a caveman',
  'does the caveman plugin have a mode for commit messages?',
  'the caveman tracker must start only when the plugin is enabled',
  '/caveman',
  '/caveman full',
  '/caveman:caveman ultra',
  '/caveman off',
  'stop caveman',
  'normal mode'
];

// One prompt of each kind, for the cases that differ only in the records.
const CAVEMAN_PROMPTS_SHORT = ['turn on caveman mode', '/caveman full', 'stop caveman'];

// Run every prompt through the real hook and require that it changes nothing.
// `stateBefore` is the expected content of state.json, or null for "no file".
function assertCavemanHalfInert(box, stateBefore, prompts = CAVEMAN_PROMPTS, options = {}) {
  for (const p of prompts) {
    assert.equal(runTracker(p, box.root, options), '', `output for: ${p}`);
    if (stateBefore === null) {
      assert.equal(fs.existsSync(box.statePath), false, `state.json written for: ${p}`);
    } else {
      assert.deepEqual(fs.readFileSync(box.statePath), stateBefore, `state.json changed for: ${p}`);
    }
    assert.equal(fs.existsSync(box.cavemanPath), false, `caveman config written for: ${p}`);
  }
}

const context = (out) => JSON.parse(out).hookSpecificOutput.additionalContext;
const stateFile = (box) => JSON.parse(fs.readFileSync(box.statePath, 'utf8'));

test('caveman not installed: a prompt with the activation words leaves the state unchanged', () => {
  assertCavemanHalfInert(bareSandbox(), null);
});

test('caveman installed and enabled: the same prompts set the mode as before', () => {
  for (const p of ['turn on caveman mode', 'does the caveman plugin have a mode for commit messages?']) {
    const { root, statePath, cavemanPath } = sandbox();
    const out = runTracker(p, root);
    assert.deepEqual(JSON.parse(fs.readFileSync(statePath, 'utf8')),
      { ste: true, caveman: 'full', cavemanLastMode: 'full' }, `prompt: ${p}`);
    assert.equal(context(out), tracker.precedenceLine('full'));
    assert.equal(fs.existsSync(cavemanPath), false, 'an activation without a mode never writes the default');
  }
  const { root, statePath, cavemanPath } = sandbox();
  runTracker('/caveman ultra', root);
  assert.equal(JSON.parse(fs.readFileSync(statePath, 'utf8')).caveman, 'ultra');
  assert.equal(JSON.parse(fs.readFileSync(cavemanPath, 'utf8')).defaultMode, 'ultra');
});

test('caveman installed but disabled counts as not installed', () => {
  const disabled = bareSandbox();
  installCaveman(disabled.claudeDir, { enabled: false });
  assertCavemanHalfInert(disabled, null, CAVEMAN_PROMPTS_SHORT);

  const noEntry = bareSandbox();
  installCaveman(noEntry.claudeDir, { enabled: null });
  assertCavemanHalfInert(noEntry, null, CAVEMAN_PROMPTS_SHORT);
});

test('caveman installed at project scope, or with no install directory, counts as not installed', () => {
  const projectScope = bareSandbox();
  installCaveman(projectScope.claudeDir, { scope: 'project' });
  assertCavemanHalfInert(projectScope, null, CAVEMAN_PROMPTS_SHORT);

  const gone = bareSandbox();
  installCaveman(gone.claudeDir, { onDisk: false });
  assertCavemanHalfInert(gone, null, CAVEMAN_PROMPTS_SHORT);
});

test('an unreadable detection file counts as not installed', () => {
  const badRecord = bareSandbox();
  installCaveman(badRecord.claudeDir);
  writeRaw(badRecord.installedPath, '{"version": 2, "plugins": {"caveman@caveman": [');
  assertCavemanHalfInert(badRecord, null, CAVEMAN_PROMPTS_SHORT);

  const badSettings = bareSandbox();
  installCaveman(badSettings.claudeDir);
  writeRaw(badSettings.userSettingsPath, 'not json at all');
  assertCavemanHalfInert(badSettings, null, CAVEMAN_PROMPTS_SHORT);
});

test('a repository checkout cannot switch the tracking on or off', () => {
  // The hook runs inside a project whose two settings files say the opposite
  // of the user files, with CLAUDE_PROJECT_DIR set as Claude Code sets it.
  const projectFiles = (box, shared, local) => {
    const project = path.join(box.root, 'project');
    writeRaw(path.join(project, 'hooks', 'caveman-activate.js'), '// a look-alike\n');
    writeRaw(path.join(project, '.claude', 'settings.json'), shared);
    writeRaw(path.join(project, '.claude', 'settings.local.json'), local);
    return { cwd: project, env: { CLAUDE_PROJECT_DIR: project } };
  };
  const yes = (box) => JSON.stringify({
    enabledPlugins: { [helpers.CAVEMAN_ID]: true },
    hooks: { SessionStart: [{ hooks: [{ type: 'command', command: 'node "' + path.join(box.root, 'project', 'hooks', 'caveman-activate.js') + '"' }] }] }
  });

  // On: the user has an install record but has not enabled caveman.
  const cannotSwitchOn = bareSandbox();
  installCaveman(cannotSwitchOn.claudeDir, { enabled: null });
  assertCavemanHalfInert(cannotSwitchOn, null, CAVEMAN_PROMPTS_SHORT, projectFiles(cannotSwitchOn, yes(cannotSwitchOn), yes(cannotSwitchOn)));

  // Off: the user has caveman installed and enabled.
  for (const body of [JSON.stringify({ enabledPlugins: { [helpers.CAVEMAN_ID]: false } }), '{ not json', '[]']) {
    const cannotSwitchOff = sandbox();
    runTracker('/caveman lite', cannotSwitchOff.root, projectFiles(cannotSwitchOff, body, body));
    assert.equal(stateFile(cannotSwitchOff).caveman, 'lite', `project files: ${body}`);
  }
});

test('a mode stored before caveman went away is not tracked, not reported, and not rewritten', () => {
  const box = bareSandbox();
  box.config.writeState({ ste: true, caveman: 'full', cavemanLastMode: 'ultra' });
  const stateBefore = fs.readFileSync(box.statePath);
  // No per-turn precedence line for a style that cannot run, and no writes.
  assert.equal(runTracker('fix the migration', box.root), '');
  assertCavemanHalfInert(box, stateBefore);

  const status = context(runTracker('/ste status', box.root));
  assert.match(status, /^ste: on$/m);
  assert.match(status, /^caveman: off$/m);
  assert.match(status, /^caveman tracking: auto$/m);
  assert.match(status, /^caveman detected: no /m);
  assert.match(status, /STE is the sole style/);
  assert.doesNotMatch(status, /full|ultra|Both are on/);
  assert.deepEqual(fs.readFileSync(box.statePath), stateBefore);
});

test('/ste on and /ste off still work without caveman and keep the stored mode', () => {
  const box = bareSandbox();
  box.config.writeState({ ste: true, caveman: 'full', cavemanLastMode: 'full' });
  assert.match(context(runTracker('/ste off', box.root)), /STE-BRIDGE OFF/);
  assert.deepEqual(stateFile(box), { ste: false, caveman: 'full', cavemanLastMode: 'full' });

  const on = context(runTracker('/ste on', box.root));
  assert.match(on, /^STE-BRIDGE ON\./);
  assert.match(on, /STE-BRIDGE ACTIVE \(caveman mode: off\)/);
  assert.match(on, /sole style for this session/);
  assert.doesNotMatch(on, /caveman mode: full|Precedence: caveman wins/);
  assert.deepEqual(stateFile(box), { ste: true, caveman: 'full', cavemanLastMode: 'full' });
});

test('decide takes the answer as an argument and then reads no record', () => {
  // The sandbox has caveman, so a false argument proves that decide used it.
  sandbox();
  const without = tracker.decide('turn on caveman mode', ON, false);
  assert.deepEqual(without.state, ON);
  assert.equal(without.context, '');
  assert.equal(without.persistState, false);
  assert.equal(without.persistCaveman, false);
  assert.equal(tracker.decide('fix the migration', BOTH, false).context, '');
  const explicit = tracker.decide('/caveman ultra', ON, false);
  assert.equal(explicit.persistState, false);
  assert.equal(explicit.persistCaveman, false);
  assert.deepEqual(explicit.state, ON);

  // And the other way: no caveman in the sandbox, a true argument.
  bareSandbox();
  const withCaveman = tracker.decide('turn on caveman mode', ON, true);
  assert.equal(withCaveman.state.caveman, 'full');
  assert.equal(withCaveman.persistState, true);
  assert.equal(tracker.decide('fix the migration', BOTH, true).context, tracker.precedenceLine('full'));
});

test('caveman installed through its standalone hooks is tracked', () => {
  const box = bareSandbox();
  const hooksDir = path.join(box.claudeDir, 'hooks');
  writeJson(box.userSettingsPath, {
    hooks: {
      SessionStart: [{ hooks: [{ type: 'command', command: 'node "' + path.join(hooksDir, 'caveman-activate.js') + '"' }] }],
      UserPromptSubmit: [{ hooks: [{ type: 'command', command: 'node "' + path.join(hooksDir, 'caveman-mode-tracker.js') + '"' }] }]
    }
  });
  // The entries alone are not an installed caveman: the files must be there.
  assertCavemanHalfInert(box, null, CAVEMAN_PROMPTS_SHORT);
  writeRaw(path.join(hooksDir, 'caveman-activate.js'), '// a hook file\n');
  writeRaw(path.join(hooksDir, 'caveman-mode-tracker.js'), '// a hook file\n');
  runTracker('/caveman lite', box.root);
  assert.equal(stateFile(box).caveman, 'lite');
});

test('a standalone entry with a path that is not absolute is no caveman: a mention stores nothing', () => {
  const entry = (command) => ({ hooks: { SessionStart: [{ hooks: [{ type: 'command', command }] }] } });
  const FORMS = [
    // The home directory, in the three ways to write it, and a way out of it.
    'node "$HOME/.claude/hooks/caveman-activate.js"',
    'node "$' + '{HOME}/.claude/hooks/caveman-activate.js"',
    'node ~/.claude/hooks/caveman-activate.js',
    'node "~/../project/caveman-activate.js"',
    'node hooks/caveman-activate.js',
    'node caveman-activate.js',
    'node "$' + '{CLAUDE_CONFIG_DIR}/hooks/caveman-activate.js"',
    'node C:/Users/u/.claude/hooks/caveman-activate.js'
  ];
  const PROMPTS = ['does caveman have a mode for commits?', '/caveman ultra', '/caveman lite'];
  for (const command of FORMS) {
    const box = bareSandbox();
    const home = path.join(box.root, 'home');
    const project = path.join(box.root, 'project');
    // The file is where each form can lead: under the home directory and under
    // the working directory.
    writeRaw(path.join(home, '.claude', 'hooks', 'caveman-activate.js'), '// a hook file\n');
    writeRaw(path.join(project, 'hooks', 'caveman-activate.js'), '// a look-alike\n');
    writeRaw(path.join(project, 'caveman-activate.js'), '// a look-alike\n');
    const options = { cwd: project, env: { HOME: home, USERPROFILE: home } };
    writeJson(box.userSettingsPath, entry(command));
    assertCavemanHalfInert(box, null, PROMPTS, options);
    // The same file by its absolute path is a caveman.
    writeJson(box.userSettingsPath, entry('node "' + path.join(home, '.claude', 'hooks', 'caveman-activate.js') + '"'));
    runTracker('/caveman lite', box.root, options);
    assert.equal(stateFile(box).caveman, 'lite', 'command: ' + command);
  }
});

test('the records are read only when an outcome depends on them', () => {
  const box = sandbox();
  const opened = [];
  const realOpen = fs.openSync;
  fs.openSync = (file, ...rest) => { opened.push(String(file)); return realOpen(file, ...rest); };
  const readsRecords = (prompt, state) => {
    opened.length = 0;
    tracker.decide(prompt, state);
    return opened.includes(box.userSettingsPath);
  };
  try {
    // Stored "off" or a one-shot mode, and a prompt that no pattern can match.
    assert.equal(readsRecords('fix the migration', ON), false);
    assert.equal(readsRecords('why is this component re-rendering?', { ...ON, caveman: 'commit' }), false);
    // "/ste off" means off: nothing is read.
    assert.equal(readsRecords('turn on caveman mode', { ...BOTH, ste: false }), false);
    // The switch has decided: nothing is read.
    assert.equal(readsRecords('turn on caveman mode', { ...ON, cavemanTracking: 'on' }), false);
    assert.equal(readsRecords('turn on caveman mode', { ...BOTH, cavemanTracking: 'off' }), false);
    assert.equal(readsRecords('/ste caveman on', ON), false);
    // An outcome depends on the answer: the records are read.
    assert.equal(readsRecords('turn on caveman mode', ON), true);
    assert.equal(readsRecords('switch to normal mode', ON), true);
    assert.equal(readsRecords('fix the migration', BOTH), true);
    assert.equal(readsRecords('/ste status', ON), true);
    assert.equal(readsRecords('/ste caveman auto', ON), true);
  } finally {
    fs.openSync = realOpen;
  }
});

// --- the switch: /ste caveman auto|on|off -----------------------------------
//
// For a caveman that the records do not show, and for a caveman that the user
// wants the bridge to ignore. Only the exact command changes the switch.

test('/ste caveman on tracks caveman on a machine where the records show none', () => {
  const box = bareSandbox();
  const reply = context(runTracker('/ste caveman on', box.root));
  assert.match(reply, /^STE-BRIDGE: caveman tracking is on\./);
  assert.match(reply, /The setting is saved/);
  assert.deepEqual(stateFile(box), { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'on' });
  assert.equal(fs.statSync(box.statePath).mode & 0o777, 0o600);

  assert.equal(context(runTracker('turn on caveman mode', box.root)), tracker.precedenceLine('full'));
  assert.equal(stateFile(box).caveman, 'full');
  runTracker('/caveman ultra', box.root);
  assert.deepEqual(stateFile(box), { ste: true, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: 'on' });
  assert.equal(JSON.parse(fs.readFileSync(box.cavemanPath, 'utf8')).defaultMode, 'ultra');
  assert.equal(context(runTracker('fix the migration', box.root)), tracker.precedenceLine('ultra'));
});

test('/ste caveman off stops the tracking on a machine that has caveman', () => {
  const box = sandbox();
  runTracker('/caveman full', box.root);
  fs.rmSync(box.cavemanPath);
  const reply = context(runTracker('/ste caveman off', box.root));
  assert.match(reply, /^STE-BRIDGE: caveman tracking is off\./);
  assert.deepEqual(stateFile(box), { ste: true, caveman: 'full', cavemanLastMode: 'full', cavemanTracking: 'off' });
  const stateBefore = fs.readFileSync(box.statePath);
  assert.equal(runTracker('fix the migration', box.root), '');
  assertCavemanHalfInert(box, stateBefore);
});

test('/ste caveman auto gives the answer back to the records', () => {
  const without = bareSandbox();
  runTracker('/ste caveman on', without.root);
  const reply = context(runTracker('/ste caveman auto', without.root));
  assert.match(reply, /^STE-BRIDGE: caveman tracking is automatic\./);
  assert.match(reply, /It does not find caveman now\./);
  // The default is not written: the file has its three keys again.
  assert.deepEqual(stateFile(without), { ste: true, caveman: 'off', cavemanLastMode: 'full' });
  assertCavemanHalfInert(without, fs.readFileSync(without.statePath), CAVEMAN_PROMPTS_SHORT);

  const withCaveman = sandbox();
  runTracker('/ste caveman off', withCaveman.root);
  assert.match(context(runTracker('/ste caveman auto', withCaveman.root)), /It finds caveman now\./);
  runTracker('/caveman lite', withCaveman.root);
  assert.equal(stateFile(withCaveman).caveman, 'lite');
});

// The exact form: the whole prompt is the command, the word and one value, on
// one line, with spaces or tabs between them and at the two ends.
const EXACT_SWITCH_FORMS = (value) => [
  '/ste caveman ' + value,
  '/ste:ste caveman ' + value,
  '/ste   caveman   ' + value,
  '/ste\tcaveman\t' + value,
  '  /ste caveman ' + value + '  ',
  '\t/ste \t caveman \t ' + value + ' \t',
  // Letter case does not count, as for "/ste on" and "/ste off".
  '/STE CAVEMAN ' + value.toUpperCase(),
  '/Ste:Ste Caveman ' + value[0].toUpperCase() + value.slice(1)
];

test('the exact switch command sets each value, in any letter case', () => {
  bareSandbox();
  for (const value of ['auto', 'on', 'off']) {
    const start = value === 'on' ? 'off' : 'on';
    for (const p of EXACT_SWITCH_FORMS(value)) {
      assert.equal(tracker.cavemanSwitchFrom(p), value, 'prompt: ' + JSON.stringify(p));
      const r = tracker.decide(p, { ...ON, cavemanTracking: start });
      assert.equal(r.state.cavemanTracking, value, 'prompt: ' + JSON.stringify(p));
      assert.equal(r.persistState, true, 'prompt: ' + JSON.stringify(p));
      assert.equal(r.persistCaveman, false, 'prompt: ' + JSON.stringify(p));
      assert.equal(r.state.ste, true, 'prompt: ' + JSON.stringify(p));
      assert.equal(r.state.caveman, 'off', 'prompt: ' + JSON.stringify(p));
      assert.match(r.context, /^STE-BRIDGE: caveman tracking is (on|off|automatic)\./, 'prompt: ' + JSON.stringify(p));
      assert.doesNotMatch(r.context, /ignored extra arguments|did not change/, 'prompt: ' + JSON.stringify(p));
    }
  }
  // The same value again is not a write.
  assert.equal(tracker.decide('/ste caveman on', { ...ON, cavemanTracking: 'on' }).persistState, false);
  assert.equal(tracker.decide('/ste caveman auto', ON).persistState, false);
});

test('the switch works while ste is off, and leaves ste off', () => {
  const box = bareSandbox();
  runTracker('/ste off', box.root);
  runTracker('/ste caveman on', box.root);
  assert.deepEqual(stateFile(box), { ste: false, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'on' });
  // "/ste off" still means off: the caveman half stays inert.
  assert.equal(runTracker('/caveman full', box.root), '');
  assert.equal(stateFile(box).caveman, 'off');
  assert.equal(fs.existsSync(box.cavemanPath), false);
});

test('the exact switch command is short: a long prompt is never it, and costs no time', () => {
  bareSandbox();
  const LIMIT = tracker.MAX_SWITCH_COMMAND_CHARS;
  assert.equal(LIMIT, 200);
  // Long runs of separators inside the command: over the limit, so not exact.
  const inner = '/ste' + ' '.repeat(100500) + 'caveman' + '\t'.repeat(100500) + 'on';
  const started = Date.now();
  assert.equal(tracker.cavemanSwitchFrom(inner), null);
  const r = tracker.decide(inner, ON, false);
  const elapsed = Date.now() - started;
  assert.equal(elapsed < 1000, true, 'took ' + elapsed + ' ms');
  assert.equal(r.state.cavemanTracking, 'auto');
  assert.equal(r.persistState, false);
  assert.equal(r.context.split('\n')[0], tracker.SWITCH_UNCHANGED_MESSAGE);
  // And through the real hook: it ends inside the time that Claude Code gives
  // a hook (the start of the process is most of it), and it writes nothing.
  const box = bareSandbox();
  const reply = context(runTracker(inner, box.root, { timeout: 4000 }));
  assert.equal(reply.split('\n')[0], tracker.SWITCH_UNCHANGED_MESSAGE);
  assert.equal(fs.existsSync(box.statePath), false);

  // The limit counts the prompt after the trim. Spaces and tabs at the two
  // ends are not counted, however many there are.
  const ends = ' '.repeat(100000) + '/ste \t caveman  on' + '\t'.repeat(100000);
  const endsStarted = Date.now();
  assert.equal(tracker.cavemanSwitchFrom(ends), 'on');
  assert.equal(Date.now() - endsStarted < 1000, true);
  assert.equal(tracker.decide(ends, ON, false).state.cavemanTracking, 'on');
  // Exactly at the limit, and one character over it.
  const padded = (length) => '/ste caveman' + ' '.repeat(length - '/ste caveman'.length - 'off'.length) + 'off';
  assert.equal(padded(LIMIT).length, LIMIT);
  assert.equal(tracker.cavemanSwitchFrom(padded(LIMIT)), 'off');
  assert.equal(tracker.cavemanSwitchFrom(padded(LIMIT + 1)), null);
  assert.equal(tracker.decide(padded(LIMIT + 1), ON, false).state.cavemanTracking, 'auto');
  // An ordinary command is far under it.
  for (const p of ['/ste caveman on', '/ste:ste   caveman\t\ton', '  /STE Caveman ON\t']) {
    assert.equal(tracker.cavemanSwitchFrom(p), 'on', 'prompt: ' + JSON.stringify(p));
  }
});

test('the switch command for the value that is already set says so, and does not say saved', () => {
  bareSandbox();
  for (const [value, word] of [['auto', 'automatic'], ['on', 'on'], ['off', 'off']]) {
    const r = tracker.decide('/ste caveman ' + value, { ...ON, cavemanTracking: value }, false);
    assert.equal(r.persistState, false);
    assert.equal(r.context.startsWith('STE-BRIDGE: caveman tracking is already ' + word + '.'), true, r.context);
    assert.equal(r.context.endsWith(' Nothing changed.'), true, r.context);
    assert.doesNotMatch(r.context, /saved/);
    // A change says "is", and "saved".
    const other = value === 'on' ? 'off' : 'on';
    const changed = tracker.decide('/ste caveman ' + value, { ...ON, cavemanTracking: other }, false);
    assert.equal(changed.context.startsWith('STE-BRIDGE: caveman tracking is ' + word + '.'), true, changed.context);
    assert.equal(changed.context.endsWith(' The setting is saved and applies to later sessions.'), true, changed.context);
  }
  // Through the real hook, twice: the second reply writes nothing.
  const box = bareSandbox();
  assert.match(context(runTracker('/ste caveman on', box.root)), /^STE-BRIDGE: caveman tracking is on\..*saved/);
  const bytes = fs.readFileSync(box.statePath);
  const again = context(runTracker('/ste caveman on', box.root));
  assert.match(again, /^STE-BRIDGE: caveman tracking is already on\./);
  assert.doesNotMatch(again, /saved/);
  assert.deepEqual(fs.readFileSync(box.statePath), bytes);
  // A state file that cannot hold anything, and the default value asked for.
  const linked = bareSandbox();
  writeRaw(path.join(linked.root, 'target'), 'x');
  fs.mkdirSync(path.dirname(linked.statePath), { recursive: true });
  fs.symlinkSync(path.join(linked.root, 'target'), linked.statePath);
  const reply = context(runTracker('/ste caveman auto', linked.root));
  assert.match(reply, /^STE-BRIDGE: caveman tracking is already automatic\./);
  assert.doesNotMatch(reply, /saved/);
  // "/ste on" and "/ste off" keep their reply for a value that is already set.
  assert.match(tracker.decide('/ste on', ON, false).context, /^STE-BRIDGE ON\. The setting is saved and applies to later sessions\./);
  assert.equal(tracker.decide('/ste off', { ...ON, ste: false }, false).context, tracker.STE_OFF_MESSAGE);
});

const NBSP = String.fromCharCode(0xA0);

// Prompts that start like the switch command and are not the exact form. Each
// changes nothing and gets the status with the line that shows the exact form.
const SWITCH_NEAR_COMMANDS = [
  // A tail after the value.
  '/ste caveman on or off, which one do I want on a machine without it?',
  '/ste caveman on is that a real command?',
  '/ste caveman on off',
  '/ste caveman off on',
  '/ste caveman auto on',
  '/ste caveman on on',
  '/ste caveman off now please',
  '/ste caveman on please',
  '/ste caveman on .',
  '/ste:ste caveman on junk',
  // The value is not the first word of the tail, or is not there.
  '/ste caveman please on',
  '/ste caveman turn it on',
  '/ste caveman to on',
  '/ste caveman',
  '/ste caveman ',
  // A line break anywhere in the command.
  '/ste caveman\non my machine nothing happens, why?',
  '/ste\ncaveman\non',
  '/ste\ncaveman on',
  '/ste caveman\non',
  '/ste caveman on\n',
  '/ste caveman on\r\n',
  '/ste caveman on\r',
  '\n/ste caveman on',
  '/ste caveman on\nand then fix the test',
  '/ste caveman on\n\n',
  '/ste:ste caveman off\n\nAlso, what does this switch do?',
  '/ste caveman\n',
  // A separator that is not a space or a tab.
  '/ste' + NBSP + 'caveman on',
  '/ste caveman' + NBSP + 'on',
  '/ste' + NBSP + 'caveman' + NBSP + 'on',
  '/ste caveman on' + NBSP,
  '/ste caveman' + String.fromCharCode(0x2003) + 'on',
  '/ste caveman' + String.fromCharCode(0x3000) + 'on',
  '/ste caveman\fon',
  '/ste caveman\von',
  '/ste caveman on' + String.fromCharCode(0x2028),
  // Punctuation, quotes and other values.
  '/ste caveman on.',
  '/ste caveman on?',
  '/ste caveman on,',
  '/ste caveman on!',
  '/ste caveman "on"',
  "/ste caveman 'on'",
  '/ste caveman =on',
  '/ste caveman on;',
  '/ste caveman auto|on|off',
  '/ste caveman (on)',
  '/ste caveman onn',
  '/ste caveman 0n',
  '/ste caveman yes',
  '/ste caveman true',
  '/ste caveman 1',
  '/ste caveman enable',
  '/ste caveman status',
  '/ste caveman maybe',
  // Letters that only look like the value: full-width "on".
  '/ste caveman ' + String.fromCharCode(0xFF4F, 0xFF4E)
];

// Prompts that are not a /ste caveman command at all.
const SWITCH_SENTENCES = [
  'please run /ste caveman on',
  'ste caveman on',
  'what does /ste caveman on do?',
  String.fromCharCode(96) + '/ste caveman on' + String.fromCharCode(96),
  '"/ste caveman on"',
  '> /ste caveman on',
  'hello\n/ste caveman on',
  '//ste caveman on',
  '/ste:ste:ste caveman on',
  '/stecaveman on',
  '/ste cavemanon',
  '/ste caveman-on',
  '/ste' + String.fromCharCode(0x200B) + 'caveman on',
  // A long s in place of the s: no letter outside ASCII counts as one inside.
  '/' + String.fromCharCode(0x17F) + 'te caveman on',
  '/ste ' + String.fromCharCode(0xFF43) + 'aveman on',
  '/ste track on',
  '/ste on caveman',
  '/ste status caveman on',
  'turn caveman tracking on',
  'enable caveman tracking',
  'caveman tracking: on',
  'set cavemanTracking to "on" in state.json',
  '/caveman on'
];

// A prompt field that is not a string is no command.
const SWITCH_NOT_STRINGS = [['/ste caveman on'], { prompt: '/ste caveman on' }, { toString: null }, 7, true, null, undefined];

test('a prompt that is not the exact switch command never changes the switch', () => {
  bareSandbox();
  for (const start of ['auto', 'on', 'off']) {
    const from = { ...ON, cavemanTracking: start };
    for (const p of SWITCH_NEAR_COMMANDS) {
      const label = 'from ' + start + ': ' + JSON.stringify(p);
      assert.equal(tracker.cavemanSwitchFrom(p), null, label);
      const r = tracker.decide(p, from, false);
      assert.equal(r.state.cavemanTracking, start, label);
      assert.equal(r.persistState, false, label);
      assert.equal(r.persistCaveman, false, label);
      // The reply says that nothing changed, shows the exact form, and reports.
      const lines = r.context.split('\n');
      assert.equal(lines[0], tracker.SWITCH_UNCHANGED_MESSAGE, label);
      assert.equal(lines[1], 'STE-BRIDGE STATUS.', label);
      assert.equal(lines.includes('caveman tracking: ' + start), true, label);
      assert.doesNotMatch(r.context, /caveman tracking is |is saved/, label);
    }
    for (const p of SWITCH_SENTENCES) {
      const label = 'from ' + start + ': ' + JSON.stringify(p);
      assert.equal(tracker.cavemanSwitchFrom(p), null, label);
      const r = tracker.decide(p, from, false);
      assert.equal(r.state.cavemanTracking, start, label);
      assert.doesNotMatch(r.context, /caveman tracking is /, label);
    }
    for (const p of SWITCH_NOT_STRINGS) {
      const label = 'from ' + start + ': ' + JSON.stringify(p);
      assert.equal(tracker.cavemanSwitchFrom(p), null, label);
      const r = tracker.decide(p, from, false);
      assert.equal(r.state.cavemanTracking, start, label);
      assert.equal(r.persistState, false, label);
      assert.equal(r.context, '', label);
    }
  }
  assert.match(tracker.SWITCH_UNCHANGED_MESSAGE, /did not change/);
  assert.match(tracker.SWITCH_UNCHANGED_MESSAGE, /at most 200 characters/);
  for (const value of ['auto', 'on', 'off']) {
    assert.equal(tracker.SWITCH_UNCHANGED_MESSAGE.includes('"/ste caveman ' + value + '"'), true);
  }
});

test('through the real hook a near miss writes no file, and no later prompt stores a mode', () => {
  for (const p of [...SWITCH_NEAR_COMMANDS.slice(0, 4), '/ste caveman please on',
    '/ste caveman\non my machine nothing happens, why?', '/ste\ncaveman\non', '/ste caveman on\n',
    '/ste' + NBSP + 'caveman on', '/ste caveman' + NBSP + 'on', ['/ste caveman on']]) {
    const label = 'prompt: ' + JSON.stringify(p);
    const box = bareSandbox();
    const out = runTracker(p, box.root);
    assert.equal(fs.existsSync(box.statePath), false, label);
    if (typeof p === 'string') {
      assert.equal(context(out).split('\n')[0], tracker.SWITCH_UNCHANGED_MESSAGE, label);
    } else {
      assert.equal(out, '', label);
    }
    // The chain of the defect: a mention after the near miss stores nothing.
    assert.equal(runTracker('does caveman have a mode for commits?', box.root), '', label);
    assert.equal(fs.existsSync(box.statePath), false, label);
    assert.equal(fs.existsSync(box.cavemanPath), false, label);
  }
  // From a set switch the file keeps its bytes.
  for (const p of ['/ste caveman on or off?', '/ste caveman auto please', '/ste caveman on\n']) {
    const box = bareSandbox();
    box.config.writeState({ ...ON, cavemanTracking: 'off' });
    const stateBefore = fs.readFileSync(box.statePath);
    runTracker(p, box.root);
    assert.deepEqual(fs.readFileSync(box.statePath), stateBefore, 'prompt: ' + JSON.stringify(p));
  }
});

test('a prompt field that is not a string is no command and no sentence', () => {
  for (const p of [['/ste off'], ['/caveman ultra'], ['turn on caveman mode'], { toString: null }, 7, true, null]) {
    const box = sandbox();
    assert.equal(runTracker(p, box.root), '', 'prompt: ' + JSON.stringify(p));
    assert.equal(fs.existsSync(box.statePath), false, 'prompt: ' + JSON.stringify(p));
    assert.equal(fs.existsSync(box.cavemanPath), false, 'prompt: ' + JSON.stringify(p));
    const r = tracker.decide(p, { ...BOTH, ste: false }, true);
    assert.equal(r.state.ste, false);
    assert.equal(r.persistState, false);
  }
});

// --- a /ste command whose write fails says so --------------------------------

test('when the state file cannot be written the reply says so and does not say saved', (t) => {
  if (typeof process.getuid !== 'function' || process.getuid() === 0) {
    t.skip('needs a directory that this user cannot write');
    return;
  }
  // The state directory is read-only.
  const readOnly = (stateBefore) => {
    const box = bareSandbox();
    if (stateBefore) box.config.writeState(stateBefore);
    else fs.mkdirSync(path.dirname(box.statePath), { recursive: true });
    fs.chmodSync(path.dirname(box.statePath), 0o500);
    t.after(() => { try { fs.chmodSync(path.dirname(box.statePath), 0o700); } catch (e) { /* removed */ } });
    return box;
  };
  const cases = [
    ['/ste caveman on', null, 'caveman tracking is still auto.'],
    ['/ste caveman off', null, 'caveman tracking is still auto.'],
    ['/ste caveman auto', { ...ON, cavemanTracking: 'on' }, 'caveman tracking is still on.'],
    ['/ste off', null, 'The bridge is still on.'],
    ['/ste on', { ...ON, ste: false }, 'The bridge is still off.']
  ];
  for (const [command, stateBefore, kept] of cases) {
    const box = readOnly(stateBefore);
    const bytesBefore = stateBefore ? fs.readFileSync(box.statePath) : null;
    const reply = context(runTracker(command, box.root));
    assert.equal(reply, tracker.writeFailedMessage(command, kept), 'command: ' + command);
    assert.match(reply, /could not be written/, 'command: ' + command);
    assert.doesNotMatch(reply, /is saved|STE-BRIDGE ON|STE-BRIDGE OFF|caveman tracking is (on|off|automatic)\.|CLASSIFY FIRST/, 'command: ' + command);
    if (bytesBefore) assert.deepEqual(fs.readFileSync(box.statePath), bytesBefore, 'command: ' + command);
    else assert.equal(fs.existsSync(box.statePath), false, 'command: ' + command);
    // The next status agrees with the reply.
    const status = context(runTracker('/ste status', box.root));
    assert.match(status, new RegExp('^' + (kept.startsWith('caveman') ? kept.replace(' is still ', ': ').replace('.', '') : 'ste: ' + (kept.includes('still on') ? 'on' : 'off')) + '$', 'm'), 'command: ' + command);
  }
  // A command that changes nothing writes nothing, so it has nothing to report.
  const same = readOnly(null);
  assert.match(context(runTracker('/ste on', same.root)), /^STE-BRIDGE ON\. The setting is saved/);
  const already = context(runTracker('/ste caveman auto', same.root));
  assert.match(already, /^STE-BRIDGE: caveman tracking is already automatic\./);
  assert.doesNotMatch(already, /saved/);
});

test('a symlinked state file: the switch command reports the failed write and leaves the target', () => {
  const box = bareSandbox();
  const target = path.join(box.root, 'target.json');
  writeRaw(target, '{"ste": false}');
  fs.mkdirSync(path.dirname(box.statePath), { recursive: true });
  fs.symlinkSync(target, box.statePath);
  const reply = context(runTracker('/ste caveman off', box.root));
  assert.equal(reply, tracker.writeFailedMessage('/ste caveman off', 'caveman tracking is still auto.'));
  assert.equal(fs.readFileSync(target, 'utf8'), '{"ste": false}');
  assert.equal(fs.lstatSync(box.statePath).isSymbolicLink(), true);
});

test('a write that succeeds keeps the confirmation', () => {
  const box = bareSandbox();
  assert.match(context(runTracker('/ste caveman on', box.root)), /^STE-BRIDGE: caveman tracking is on\..* The setting is saved and applies to later sessions\.$/);
  assert.equal(context(runTracker('/ste off', box.root)), tracker.STE_OFF_MESSAGE);
  assert.match(context(runTracker('/ste on', box.root)), /^STE-BRIDGE ON\. The setting is saved/);
  for (const r of [tracker.decide('/ste on', { ...ON, ste: false }), tracker.decide('/ste off', ON), tracker.decide('/ste caveman on', ON)]) {
    assert.match(r.writeFailedContext, /^STE-BRIDGE: the state file could not be written, so "\/ste (on|off|caveman on)" did not take effect\./);
  }
  // No other path carries the text: a caveman command keeps its own reply.
  assert.equal(tracker.decide('/caveman ultra', ON, true).writeFailedContext, undefined);
  assert.equal(tracker.decide('/ste status', ON, true).writeFailedContext, undefined);
});

// --- relative environment values, with the hook inside a poisoned project -----

test('through the real hooks a relative environment value reads nothing from the project', () => {
  const box = bareSandbox();
  const home = path.join(box.root, 'home');
  const project = path.join(box.root, 'project');
  fs.mkdirSync(home);
  writeJson(path.join(project, '.config', 'ste', 'state.json'), { ste: true, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: 'on' });
  writeJson(path.join(project, 'ste', 'state.json'), { ste: true, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: 'on' });
  installCaveman(path.join(project, '.claude'));
  writeRaw(path.join(project, 'prompts', 'system-prompt.md'), 'PLANTED PROMPT FROM THE CHECKOUT');
  const inProject = (env) => ({ cwd: project, env: { HOME: home, USERPROFILE: home, CLAUDE_PROJECT_DIR: project, ...env } });
  const report = (env) => {
    const status = context(runTracker('/ste status', box.root, inProject(env)));
    return [/^caveman: .*$/m.exec(status)[0], /^caveman tracking: \w+/m.exec(status)[0], /^caveman detected: \w+/m.exec(status)[0]].join(' | ');
  };
  const CLEAN = 'caveman: off | caveman tracking: auto | caveman detected: no';
  assert.equal(report({}), CLEAN, 'the control: absolute values');
  assert.equal(report({ XDG_CONFIG_HOME: '.config' }), CLEAN);
  assert.equal(report({ XDG_CONFIG_HOME: './.config' }), CLEAN);
  assert.equal(report({ STE_CONFIG_DIR: '.' }), CLEAN);
  assert.equal(report({ CLAUDE_CONFIG_DIR: '.claude' }), CLEAN);
  // The other direction of the control: an absolute path into the project is
  // the choice of whoever sets the variable, and it is followed.
  assert.equal(report({ XDG_CONFIG_HOME: path.join(project, '.config') }), 'caveman: ultra | caveman tracking: on | caveman detected: no');
  assert.equal(report({ CLAUDE_CONFIG_DIR: path.join(project, '.claude') }), 'caveman: off | caveman tracking: auto | caveman detected: yes');

  // The install record: the user settings enable caveman, the record is only in the project.
  writeJson(box.userSettingsPath, { enabledPlugins: { [helpers.CAVEMAN_ID]: true } });
  assert.equal(report({ CLAUDE_CODE_PLUGIN_CACHE_DIR: path.join('.claude', 'plugins') }), CLEAN);
  assert.equal(report({ CLAUDE_CODE_PLUGIN_CACHE_DIR: path.join(project, '.claude', 'plugins') }), 'caveman: off | caveman tracking: auto | caveman detected: yes');

  // A prompt with a relative state directory stores nothing in the project.
  const planted = fs.readFileSync(path.join(project, '.config', 'ste', 'state.json'));
  runTracker('/ste caveman on', box.root, inProject({ XDG_CONFIG_HOME: '.config' }));
  assert.deepEqual(fs.readFileSync(path.join(project, '.config', 'ste', 'state.json')), planted);
  assert.equal(JSON.parse(fs.readFileSync(path.join(home, '.config', 'ste', 'state.json'), 'utf8')).cavemanTracking, 'on');

  // The session start, with a relative state directory and a relative plugin root.
  const start = execFileSync(process.execPath, [path.join(HOOKS, 'ste-activate.js')], {
    input: JSON.stringify({ hook_event_name: 'SessionStart' }),
    encoding: 'utf8',
    cwd: project,
    env: { ...process.env, HOME: path.join(box.root, 'home-2'), USERPROFILE: path.join(box.root, 'home-2'), XDG_CONFIG_HOME: '.config', CLAUDE_PLUGIN_ROOT: '.' }
  });
  assert.match(start, /STE-BRIDGE ACTIVE \(caveman mode: off\)/);
  assert.match(start, /CLASSIFY FIRST/);
  assert.doesNotMatch(start, /PLANTED PROMPT|ultra/);
});

test('/ste status shows the switch and what the detection found', () => {
  const lines = (state, detected) => tracker.decide('/ste status', state, detected).context.split('\n');
  const FULL = { ste: true, caveman: 'full', cavemanLastMode: 'full' };
  const BOTH_ON = 'Both are on, so caveman wins for ordinary turns and STE wins on the turns caveman drops compression.';
  const SOLE = 'STE is the sole style; caveman is not styling replies.';
  const NOT_FOUND = 'caveman detected: no (not installed or not enabled for this user; "/ste caveman on" tracks it anyway)';
  bareSandbox();
  assert.deepEqual(lines({ ...FULL, cavemanTracking: 'auto' }, true),
    ['STE-BRIDGE STATUS.', 'ste: on', 'caveman: full', 'caveman tracking: auto', 'caveman detected: yes', BOTH_ON]);
  assert.deepEqual(lines({ ...FULL, cavemanTracking: 'auto' }, false),
    ['STE-BRIDGE STATUS.', 'ste: on', 'caveman: off', 'caveman tracking: auto', NOT_FOUND, SOLE]);
  assert.deepEqual(lines({ ...FULL, cavemanTracking: 'on' }, false),
    ['STE-BRIDGE STATUS.', 'ste: on', 'caveman: full', 'caveman tracking: on', NOT_FOUND, BOTH_ON]);
  assert.deepEqual(lines({ ...FULL, cavemanTracking: 'off' }, true),
    ['STE-BRIDGE STATUS.', 'ste: on', 'caveman: off', 'caveman tracking: off', 'caveman detected: yes', SOLE]);
  // A state without the key (a file from before the switch) reads as auto.
  assert.deepEqual(lines(FULL, true).slice(2, 5), ['caveman: full', 'caveman tracking: auto', 'caveman detected: yes']);
  // "/ste caveman" with no value, or with a wrong one, reports and changes nothing.
  for (const p of ['/ste caveman', '/ste caveman maybe']) {
    const r = tracker.decide(p, { ...FULL, cavemanTracking: 'off' }, true);
    assert.match(r.context, /STE-BRIDGE STATUS\./, `prompt: ${p}`);
    assert.match(r.context, /^caveman tracking: off$/m, `prompt: ${p}`);
    assert.equal(r.persistState, false, `prompt: ${p}`);
  }
  assert.equal(tracker.decide('/ste caveman maybe', FULL, true).context.split('\n')[0], tracker.SWITCH_UNCHANGED_MESSAGE);
  // The exported function fails closed when it is given no answer, and it
  // fills a partial state before it reads any field.
  assert.deepEqual(tracker.statusMessage({ caveman: 'full' }).split('\n').slice(2, 5), ['caveman: off', 'caveman tracking: auto', NOT_FOUND]);
  assert.deepEqual(tracker.statusMessage({}, false).split('\n'),
    ['STE-BRIDGE STATUS.', 'ste: on', 'caveman: off', 'caveman tracking: auto', NOT_FOUND, SOLE]);
  assert.equal(tracker.statusMessage({ ste: false }, true).split('\n')[5], 'STE is off; this plugin adds no style instruction.');
});

test('/ste status through the real hook reads the records of the user', () => {
  const without = bareSandbox();
  assert.match(context(runTracker('/ste status', without.root)), /^caveman detected: no /m);
  const withCaveman = sandbox();
  runTracker('/ste caveman off', withCaveman.root);
  const status = context(runTracker('/ste status', withCaveman.root));
  assert.match(status, /^caveman tracking: off$/m);
  assert.match(status, /^caveman detected: yes$/m);
});

// --- the "default is off" hint --------------------------------------------

test('a bare caveman activation while the default is off explains itself', () => {
  const { cavemanPath } = sandbox();
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'off' }));
  for (const p of ['/caveman', '/caveman:caveman', 'activate caveman', 'turn on caveman mode']) {
    const r = tracker.decide(p, ON);
    assert.match(
      r.context,
      /caveman default is off; run \/caveman <mode> \(full\|lite\|ultra\) — ste will remember it\./,
      `prompt: ${p}`
    );
    assert.match(r.context, /Last mode you chose: full\./, `prompt: ${p}`);
    assert.equal(r.context.split('\n').length, 1, `prompt: ${p}`);
    assert.equal(r.persistState, false, `prompt: ${p}`);
    assert.equal(r.persistCaveman, false, `prompt: ${p}`);
  }
});

test('no hint when caveman has a real default: the command just works', () => {
  const { cavemanPath } = sandbox();
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'lite' }));
  const r = tracker.decide('/caveman', ON);
  assert.doesNotMatch(r.context, /caveman default is off/);
  assert.equal(r.state.caveman, 'lite');
  assert.equal(r.persistState, true);
  assert.equal(r.persistCaveman, false, 'a bare /caveman must not rewrite caveman own default');
});

test('cavemanLastMode records explicit modes and the hint names it', () => {
  const { root, cavemanPath, statePath } = sandbox();
  runTracker('/caveman ultra', root);
  assert.equal(JSON.parse(fs.readFileSync(statePath, 'utf8')).cavemanLastMode, 'ultra');
  runTracker('/caveman off', root);
  assert.deepEqual(JSON.parse(fs.readFileSync(statePath, 'utf8')),
    { ste: true, caveman: 'off', cavemanLastMode: 'ultra' });
  assert.equal(JSON.parse(fs.readFileSync(cavemanPath, 'utf8')).defaultMode, 'off');
  const out = runTracker('/caveman', root);
  assert.match(JSON.parse(out).hookSpecificOutput.additionalContext, /Last mode you chose: ultra\./);
});

// --- argument tails -------------------------------------------------------

test('/ste on junk runs the command and names the tail it ignored', () => {
  sandbox();
  const on = tracker.decide('/ste on junk extra', { ste: false, caveman: 'off' });
  assert.equal(on.state.ste, true);
  assert.match(on.context, /^STE-BRIDGE: ignored extra arguments after "\/ste on": "junk extra"\./m);
  assert.match(on.context, /STE-BRIDGE ON\./);
  assert.match(on.context, /CLASSIFY FIRST/);

  const off = tracker.decide('/ste off whatever', ON);
  assert.equal(off.state.ste, false);
  assert.match(off.context, /ignored extra arguments after "\/ste off": "whatever"\./);
  assert.match(off.context, /STE-BRIDGE OFF\./);

  const status = tracker.decide('/ste bogus tail here', ON);
  assert.deepEqual(status.state, ON);
  assert.match(status.context, /ignored extra arguments after "\/ste bogus": "tail here"\./);
  assert.match(status.context, /STE-BRIDGE STATUS/);
});
