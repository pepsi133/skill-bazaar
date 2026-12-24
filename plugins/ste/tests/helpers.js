'use strict';
// Shared test scaffolding.
//
// Every test runs against a throwaway XDG_CONFIG_HOME under the OS temp
// directory, so no test can read or write the real ~/.config/ste or
// ~/.config/caveman. It also points CLAUDE_CONFIG_DIR into the sandbox, so no
// test can write or remove the real ~/.claude/.ste-active, and no test reads
// the real records of installed and enabled plugins. `sandbox()` asserts
// that before it hands the paths back.

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');

const PLUGIN_ROOT = path.join(__dirname, '..');
const HOOKS = path.join(PLUGIN_ROOT, 'hooks');

function freshConfig() {
  // Re-require after an env change is not needed (paths resolve per call), but
  // clearing the cache keeps each test file independent.
  delete require.cache[require.resolve(path.join(HOOKS, 'ste-config.js'))];
  return require(path.join(HOOKS, 'ste-config.js'));
}

// Every sandbox this process created, removed when the process exits so a run
// leaves no `ste-test-*` directories behind in the OS temp directory.
const SANDBOXES = [];
let cleanupRegistered = false;

function cleanupSandboxes() {
  while (SANDBOXES.length > 0) {
    const dir = SANDBOXES.pop();
    try {
      fs.rmSync(dir, { recursive: true, force: true });
    } catch (e) {
      // Best effort: a failed cleanup must never fail the run.
    }
  }
}

// The plugin id that caveman has when it comes from its own marketplace.
const CAVEMAN_ID = 'caveman@caveman';

function writeRaw(filePath, text) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, text);
}

function writeJson(filePath, value) {
  writeRaw(filePath, JSON.stringify(value, null, 2) + '\n');
}

// Write the records that Claude Code keeps for an installed caveman plugin
// into `claudeDir`: the install record with its install directory, and the
// "enabledPlugins" entry in the user settings file. `enabled` is the value of
// that entry; pass null to write the install record alone. `scope` is the
// scope of the install record, and `onDisk: false` leaves the install
// directory out.
function installCaveman(claudeDir, { enabled = true, id = CAVEMAN_ID, scope = 'user', onDisk = true } = {}) {
  const installPath = path.join(claudeDir, 'plugins', 'cache', 'caveman', 'caveman', '1.0.0');
  if (onDisk) {
    fs.mkdirSync(installPath, { recursive: true });
  }
  writeJson(path.join(claudeDir, 'plugins', 'installed_plugins.json'), {
    version: 2,
    plugins: { [id]: [{ scope, installPath, version: '1.0.0' }] }
  });
  if (enabled !== null) {
    writeJson(path.join(claudeDir, 'settings.json'), { enabledPlugins: { [id]: enabled } });
  }
}

// Point XDG_CONFIG_HOME at a new temp directory and return the resolved paths.
// The sandbox is a machine without caveman. `sandbox({ caveman: true })` is a
// machine where the caveman plugin is installed at user scope and enabled.
function sandbox(options = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ste-test-'));
  SANDBOXES.push(root);
  if (!cleanupRegistered) {
    cleanupRegistered = true;
    // 'exit' fires for a normal end and for an explicit process.exit; the extra
    // signal handlers cover an interrupted run.
    process.on('exit', cleanupSandboxes);
    for (const signal of ['SIGINT', 'SIGTERM']) {
      process.on(signal, () => { cleanupSandboxes(); process.exit(1); });
    }
  }
  process.env.XDG_CONFIG_HOME = root;
  process.env.CLAUDE_CONFIG_DIR = path.join(root, 'claude');
  delete process.env.CLAUDE_CODE_PLUGIN_CACHE_DIR;
  delete process.env.STE_CONFIG_DIR;
  delete process.env.CAVEMAN_DEFAULT_MODE;
  const config = freshConfig();
  const statePath = config.getStatePath();
  const cavemanPath = config.getCavemanConfigPath();
  const flagPath = config.getStatusFlagPath();
  const claudeDir = config.getClaudeConfigDir();
  const installedPath = config.getInstalledPluginsPath();
  const userSettingsPath = config.getUserSettingsPath();
  // Refuse to run if anything resolved outside the sandbox.
  assert.ok(statePath.startsWith(root + path.sep), `state path escaped sandbox: ${statePath}`);
  assert.ok(cavemanPath.startsWith(root + path.sep), `caveman path escaped sandbox: ${cavemanPath}`);
  assert.ok(flagPath.startsWith(root + path.sep), `status flag path escaped sandbox: ${flagPath}`);
  for (const recordPath of [installedPath, userSettingsPath]) {
    assert.ok(recordPath.startsWith(root + path.sep), `record path escaped sandbox: ${recordPath}`);
  }
  assert.ok(!statePath.startsWith(os.homedir() + path.sep), 'state path is inside the real home');
  if (options.caveman) {
    installCaveman(claudeDir);
  }
  return { root, config, statePath, cavemanPath, flagPath, claudeDir, installedPath, userSettingsPath };
}

module.exports = {
  CAVEMAN_ID,
  HOOKS,
  PLUGIN_ROOT,
  cleanupSandboxes,
  freshConfig,
  installCaveman,
  sandbox,
  writeJson,
  writeRaw
};
