'use strict';
// Status flag: ${CLAUDE_CONFIG_DIR}/.ste-active, "on" while ste is active,
// absent while it is off. bobby-statusline reads it for the [STE] badge.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { HOOKS, PLUGIN_ROOT, cleanupSandboxes, sandbox, writeRaw } = require('./helpers');

test.after(cleanupSandboxes);

function runHook(script, input, root) {
  return execFileSync(process.execPath, [path.join(HOOKS, script)], {
    input,
    encoding: 'utf8',
    env: { ...process.env, XDG_CONFIG_HOME: root, CLAUDE_PLUGIN_ROOT: PLUGIN_ROOT }
  });
}

const tracker = (prompt, root) => runHook('ste-mode-tracker.js', JSON.stringify({ prompt }), root);
const activate = (root) => runHook('ste-activate.js', '{}', root);

test('the flag follows /ste off, /ste on and SessionStart through the real hooks', () => {
  const { root, flagPath } = sandbox();
  assert.equal(fs.existsSync(flagPath), false);

  // No state file yet: the default is ste on, so SessionStart writes the flag.
  activate(root);
  assert.equal(fs.readFileSync(flagPath, 'utf8'), 'on');
  assert.equal(fs.statSync(flagPath).mode & 0o777, 0o600);

  tracker('/ste off', root);
  assert.equal(fs.existsSync(flagPath), false, '/ste off must remove the flag, not empty it');

  activate(root);
  assert.equal(fs.existsSync(flagPath), false, 'SessionStart with ste off must not write the flag');

  tracker('/ste on', root);
  assert.equal(fs.readFileSync(flagPath, 'utf8'), 'on');
});

test('writeState writes the flag on true and removes it on false', () => {
  const { config, flagPath } = sandbox();
  assert.equal(config.writeState({ ste: true, caveman: 'off' }), true);
  assert.equal(fs.readFileSync(flagPath, 'utf8'), 'on');
  assert.equal(config.writeState({ ste: false, caveman: 'off' }), true);
  assert.equal(fs.existsSync(flagPath), false);
  // Off twice is not an error.
  assert.equal(config.syncStatusFlag(false), true);
});

test('a failed state write leaves the flag as it was, in both directions', (t) => {
  if (typeof process.getuid !== 'function' || process.getuid() === 0) {
    t.skip('needs a directory that this user cannot write');
    return;
  }
  const lock = (statePath) => {
    fs.chmodSync(path.dirname(statePath), 0o555);
    t.after(() => { try { fs.chmodSync(path.dirname(statePath), 0o755); } catch (e) { /* removed */ } });
  };
  const reply = (out) => JSON.parse(out).hookSpecificOutput.additionalContext;

  // Off, and "/ste on" cannot save: the flag is not created.
  const off = sandbox();
  assert.equal(off.config.writeState({ ste: false, caveman: 'off' }), true);
  assert.equal(fs.existsSync(off.flagPath), false);
  lock(off.statePath);
  assert.equal(off.config.writeState({ ste: true, caveman: 'off' }), false);
  assert.equal(fs.existsSync(off.flagPath), false, 'writeState must not create the flag');
  assert.match(reply(tracker('/ste on', off.root)), /"\/ste on" did not take effect\. The bridge is still off\./);
  assert.equal(fs.existsSync(off.flagPath), false, '/ste on must not create the flag');
  assert.equal(off.config.readState().ste, false);

  // On, and "/ste off" cannot save: the flag stays.
  const on = sandbox();
  assert.equal(on.config.writeState({ ste: true, caveman: 'off' }), true);
  assert.equal(fs.readFileSync(on.flagPath, 'utf8'), 'on');
  lock(on.statePath);
  assert.equal(on.config.writeState({ ste: false, caveman: 'off' }), false);
  assert.equal(fs.readFileSync(on.flagPath, 'utf8'), 'on', 'writeState must not remove the flag');
  assert.match(reply(tracker('/ste off', on.root)), /"\/ste off" did not take effect\. The bridge is still on\./);
  assert.equal(fs.readFileSync(on.flagPath, 'utf8'), 'on', '/ste off must not remove the flag');
  assert.equal(on.config.readState().ste, true);
  // The switch command does not touch the flag either.
  assert.match(reply(tracker('/ste caveman on', on.root)), /did not take effect/);
  assert.equal(fs.readFileSync(on.flagPath, 'utf8'), 'on');
});

test('a symlink at the flag path is never written through', () => {
  const { config, flagPath, root } = sandbox();
  const victim = path.join(root, 'victim.txt');
  writeRaw(victim, 'untouched');
  fs.mkdirSync(path.dirname(flagPath), { recursive: true });
  fs.symlinkSync(victim, flagPath);
  assert.equal(config.syncStatusFlag(true), false);
  assert.equal(fs.readFileSync(victim, 'utf8'), 'untouched');
  assert.equal(fs.lstatSync(flagPath).isSymbolicLink(), true);
  // Off removes the link itself, never its target.
  assert.equal(config.syncStatusFlag(false), true);
  assert.equal(fs.existsSync(flagPath), false);
  assert.equal(fs.readFileSync(victim, 'utf8'), 'untouched');
});

test('a flag failure never raises and never fails the state write', () => {
  const { config, flagPath, statePath, root } = sandbox();
  // A regular file where the Claude config directory should be: every flag
  // operation fails, and the state write must still succeed.
  writeRaw(path.dirname(flagPath), 'not a directory');
  assert.equal(config.syncStatusFlag(true), false);
  assert.equal(config.syncStatusFlag(false), false);
  assert.equal(config.writeState({ ste: true, caveman: 'off' }), true);
  assert.equal(fs.existsSync(statePath), true);
  // The hooks still exit 0 and still emit their output.
  assert.match(activate(root), /^SIMPLE ENGLISH SKILL ACTIVE AUTOMATICALLY/);
  assert.match(JSON.parse(tracker('/ste off', root)).hookSpecificOutput.additionalContext, /STE-BRIDGE OFF/);
});

test('a directory at the flag path is left alone', () => {
  const { config, flagPath } = sandbox();
  fs.mkdirSync(flagPath, { recursive: true });
  assert.equal(config.syncStatusFlag(false), false);
  assert.equal(config.syncStatusFlag(true), false);
  assert.equal(fs.statSync(flagPath).isDirectory(), true);
});
