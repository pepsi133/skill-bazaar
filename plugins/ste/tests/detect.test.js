'use strict';
// Is caveman installed and enabled for this user? The answer comes from two
// records that Claude Code keeps for the user, and every doubt gives "no".

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {
  CAVEMAN_ID, cleanupSandboxes, installCaveman, sandbox, writeJson, writeRaw
} = require('./helpers');

test.after(cleanupSandboxes);

const hookSet = (command, event = 'SessionStart', extra = {}) => (
  { hooks: { [event]: [{ hooks: [{ type: 'command', command, ...extra }] }] } }
);

// The two hook files of a standalone caveman, on disk under the sandbox.
function standaloneFiles(root) {
  const dir = path.join(root, 'standalone', 'hooks');
  const files = {
    dir,
    activate: path.join(dir, 'caveman-activate.js'),
    tracker: path.join(dir, 'caveman-mode-tracker.js')
  };
  writeRaw(files.activate, '// a hook file\n');
  writeRaw(files.tracker, '// a hook file\n');
  return files;
}

// Run fn with the working directory and some environment variables changed,
// and put both back afterwards. A value of undefined removes the variable.
function inPlace(cwd, env, fn) {
  const before = { cwd: process.cwd(), env: {} };
  for (const name of Object.keys(env)) {
    before.env[name] = process.env[name];
    if (env[name] === undefined) delete process.env[name]; else process.env[name] = env[name];
  }
  if (cwd) process.chdir(cwd);
  try {
    return fn();
  } finally {
    process.chdir(before.cwd);
    for (const name of Object.keys(before.env)) {
      if (before.env[name] === undefined) delete process.env[name]; else process.env[name] = before.env[name];
    }
  }
}

// --- the plugin route -------------------------------------------------------

test('a machine with no records has no caveman', () => {
  const { config } = sandbox();
  assert.equal(config.isCavemanEnabled(), false);
});

test('a user-scope install record and enabledPlugins true mean enabled', () => {
  const { config, claudeDir } = sandbox();
  installCaveman(claudeDir);
  assert.equal(config.isCavemanEnabled(), true);
});

test('caveman from another marketplace counts', () => {
  const { config, claudeDir } = sandbox();
  installCaveman(claudeDir, { id: 'caveman@another-marketplace' });
  assert.equal(config.isCavemanEnabled(), true);
});

test('the id must be exactly caveman@<marketplace>', () => {
  const { config, claudeDir } = sandbox();
  const others = [
    'caveman-tools@caveman', 'my-caveman@caveman', 'cavemanx@caveman', 'not-caveman@x',
    'Caveman@x', 'caveman', '@caveman', 'caveman@', 'caveman@a@b', ' caveman@x', 'caveman @x',
    // White space is no marketplace, and no part of one.
    'caveman@ ', 'caveman@   ', 'caveman@\t', 'caveman@mkt ', 'caveman@ mkt', 'caveman@m kt', 'caveman@mkt\n'
  ];
  for (const id of others) {
    installCaveman(claudeDir, { id });
    assert.equal(config.isCavemanEnabled(), false, `id: ${JSON.stringify(id)}`);
  }
});

test('installed but disabled is not enabled', () => {
  const { config, claudeDir } = sandbox();
  installCaveman(claudeDir, { enabled: false });
  assert.equal(config.isCavemanEnabled(), false);
});

test('installed with no enabledPlugins entry is not enabled', () => {
  const { config, claudeDir, userSettingsPath } = sandbox();
  installCaveman(claudeDir, { enabled: null });
  assert.equal(config.isCavemanEnabled(), false);
  writeJson(userSettingsPath, { enabledPlugins: { 'other@caveman': true } });
  assert.equal(config.isCavemanEnabled(), false);
});

test('only the value true enables', () => {
  const { config, claudeDir, userSettingsPath } = sandbox();
  installCaveman(claudeDir);
  for (const value of ['true', 1, null, {}, ['1.0.0']]) {
    writeJson(userSettingsPath, { enabledPlugins: { [CAVEMAN_ID]: value } });
    assert.equal(config.isCavemanEnabled(), false, `value: ${JSON.stringify(value)}`);
  }
});

test('an enabledPlugins entry with no usable install record is not enabled', () => {
  const { config, userSettingsPath, installedPath, root } = sandbox();
  writeJson(userSettingsPath, { enabledPlugins: { [CAVEMAN_ID]: true } });
  assert.equal(config.isCavemanEnabled(), false);
  const dir = path.join(root, 'install-dir');
  fs.mkdirSync(dir);
  const good = { scope: 'user', installPath: dir };
  writeJson(installedPath, { version: 2, plugins: { [CAVEMAN_ID]: [good] } });
  assert.equal(config.isCavemanEnabled(), true, 'the control: this record counts');
  for (const installs of [[], [{}], [{ scope: 'user' }], [{ scope: 'user', installPath: '' }], [{ scope: 'user', installPath: 7 }], [null, 'x'], 'yes', good]) {
    writeJson(installedPath, { version: 2, plugins: { [CAVEMAN_ID]: installs } });
    assert.equal(config.isCavemanEnabled(), false, `installs: ${JSON.stringify(installs)}`);
  }
});

test('an install record of project, local or another scope does not count', () => {
  const { config, claudeDir, installedPath } = sandbox();
  for (const scope of ['project', 'local', 'managed', 'User', '', null]) {
    installCaveman(claudeDir, { scope });
    assert.equal(config.isCavemanEnabled(), false, `scope: ${JSON.stringify(scope)}`);
  }
  // One record of project scope beside one of user scope: the user one counts.
  installCaveman(claudeDir);
  const record = JSON.parse(fs.readFileSync(installedPath, 'utf8'));
  record.plugins[CAVEMAN_ID].unshift({ ...record.plugins[CAVEMAN_ID][0], scope: 'project', projectPath: '/somewhere/else' });
  writeJson(installedPath, record);
  assert.equal(config.isCavemanEnabled(), true);
});

test('an install record whose install path is not a directory on disk does not count', () => {
  const { config, claudeDir, installedPath } = sandbox();
  installCaveman(claudeDir, { onDisk: false });
  assert.equal(config.isCavemanEnabled(), false, 'the path does not exist');
  const record = JSON.parse(fs.readFileSync(installedPath, 'utf8'));
  writeRaw(record.plugins[CAVEMAN_ID][0].installPath, 'a file, not a directory');
  assert.equal(config.isCavemanEnabled(), false, 'the path is a file');
});

test('a relative install path does not count, wherever the working directory is', () => {
  const { config, claudeDir, installedPath } = sandbox();
  installCaveman(claudeDir);
  const record = JSON.parse(fs.readFileSync(installedPath, 'utf8'));
  const absolute = record.plugins[CAVEMAN_ID][0].installPath;
  assert.equal(config.isCavemanEnabled(), true, 'the control: the absolute path counts');
  // From this working directory each relative path leads to a real directory.
  inPlace(path.dirname(absolute), {}, () => {
    for (const relative of [path.basename(absolute), './' + path.basename(absolute), '.', '..']) {
      assert.equal(fs.statSync(relative).isDirectory(), true, 'the control: ' + relative + ' is a directory from here');
      record.plugins[CAVEMAN_ID][0].installPath = relative;
      writeJson(installedPath, record);
      assert.equal(config.isCavemanEnabled(), false, 'installPath: ' + relative);
    }
  });
});

test('the enabled id and the installed id must be the same id', () => {
  const { config, claudeDir, userSettingsPath } = sandbox();
  installCaveman(claudeDir, { id: 'caveman@a', enabled: null });
  writeJson(userSettingsPath, { enabledPlugins: { 'caveman@a': false, 'caveman@b': true } });
  assert.equal(config.isCavemanEnabled(), false);
});

test('an unreadable install record means not installed', () => {
  const { config, claudeDir, installedPath } = sandbox();
  installCaveman(claudeDir);
  assert.equal(config.isCavemanEnabled(), true);
  for (const body of ['{not json', '', '[]', 'null', '"caveman@caveman"', '{"version": 2}', '{"plugins": []}']) {
    writeRaw(installedPath, body);
    assert.equal(config.isCavemanEnabled(), false, `body: ${body}`);
  }
  fs.rmSync(installedPath);
  fs.mkdirSync(installedPath);
  assert.equal(config.isCavemanEnabled(), false, 'a directory in place of the file');
  fs.rmdirSync(installedPath);
  fs.symlinkSync(installedPath, installedPath);
  assert.equal(config.isCavemanEnabled(), false, 'a symlink loop');
});

test('an unreadable user settings file means not enabled, on both routes', () => {
  const { config, claudeDir, userSettingsPath } = sandbox();
  installCaveman(claudeDir);
  for (const body of ['{not json', '[]', '{"enabledPlugins": []}', '{"enabledPlugins": "all"}', '{ // comment\n"enabledPlugins": {"caveman@caveman": true}}']) {
    writeRaw(userSettingsPath, body);
    assert.equal(config.isCavemanEnabled(), false, `body: ${body}`);
  }
  fs.rmSync(userSettingsPath);
  fs.mkdirSync(userSettingsPath);
  assert.equal(config.isCavemanEnabled(), false, 'a directory in place of the file');
});

test('a prototype key cannot stand in for a record', () => {
  const { config, claudeDir, installedPath, userSettingsPath } = sandbox();
  installCaveman(claudeDir);
  writeRaw(userSettingsPath, '{"enabledPlugins":{"__proto__":{"caveman@caveman":true}}}');
  assert.equal(config.isCavemanEnabled(), false);
  installCaveman(claudeDir);
  const installPath = JSON.parse(fs.readFileSync(installedPath, 'utf8')).plugins[CAVEMAN_ID][0].installPath;
  writeRaw(installedPath,
    `{"version":2,"plugins":{"__proto__":{"caveman@caveman":[{"scope":"user","installPath":${JSON.stringify(installPath)}}]}}}`);
  assert.equal(config.isCavemanEnabled(), false);
});

test('a symlinked user settings file and a byte order mark are read', () => {
  const { config, claudeDir, userSettingsPath, root } = sandbox();
  installCaveman(claudeDir, { enabled: null });
  const real = path.join(root, 'dotfiles', 'settings.json');
  writeRaw(real, String.fromCharCode(0xFEFF) + JSON.stringify({ enabledPlugins: { [CAVEMAN_ID]: true } }));
  fs.mkdirSync(path.dirname(userSettingsPath), { recursive: true });
  fs.symlinkSync(real, userSettingsPath);
  assert.equal(config.isCavemanEnabled(), true);
  // The target of the symlink must be a regular file.
  fs.rmSync(userSettingsPath);
  fs.symlinkSync(path.join(root, 'dotfiles'), userSettingsPath);
  assert.equal(config.isCavemanEnabled(), false);
});

test('CLAUDE_CODE_PLUGIN_CACHE_DIR moves the install record', () => {
  const { config, claudeDir, root } = sandbox();
  const elsewhere = path.join(root, 'plugins-root');
  installCaveman(claudeDir);
  fs.mkdirSync(elsewhere, { recursive: true });
  fs.renameSync(path.join(claudeDir, 'plugins', 'installed_plugins.json'), path.join(elsewhere, 'installed_plugins.json'));
  assert.equal(config.isCavemanEnabled(), false);
  process.env.CLAUDE_CODE_PLUGIN_CACHE_DIR = elsewhere;
  try {
    assert.equal(config.getInstalledPluginsPath(), path.join(elsewhere, 'installed_plugins.json'));
    assert.equal(config.isCavemanEnabled(), true);
  } finally {
    delete process.env.CLAUDE_CODE_PLUGIN_CACHE_DIR;
  }
});

// --- the bounded read ---------------------------------------------------------

test('a record is read up to the cap, and one byte more means unreadable', () => {
  const { config, root } = sandbox();
  const file = path.join(root, 'record.json');
  const cap = 4096;
  const body = (bytes) => {
    const shell = JSON.stringify({ pad: '' });
    return JSON.stringify({ pad: 'x'.repeat(bytes - shell.length) });
  };
  writeRaw(file, body(cap));
  assert.equal(fs.statSync(file).size, cap);
  assert.equal(config.readClaudeRecord(file, cap).pad.length > 0, true, 'exactly at the cap');
  writeRaw(file, body(cap + 1));
  assert.equal(fs.statSync(file).size, cap + 1);
  assert.equal(config.readClaudeRecord(file, cap), null, 'one byte over the cap');
  writeRaw(file, body(cap * 50));
  assert.equal(config.readClaudeRecord(file, cap), null, 'far over the cap');
});

test('the default cap applies to both records', () => {
  const { config, claudeDir, installedPath, userSettingsPath } = sandbox();
  installCaveman(claudeDir);
  const record = JSON.parse(fs.readFileSync(installedPath, 'utf8'));
  writeJson(installedPath, { ...record, pad: 'x'.repeat(config.MAX_CLAUDE_RECORD_BYTES) });
  assert.equal(config.isCavemanEnabled(), false, 'install record over the cap');
  writeJson(installedPath, record);
  assert.equal(config.isCavemanEnabled(), true);
  writeJson(userSettingsPath, { enabledPlugins: { [CAVEMAN_ID]: true }, pad: 'x'.repeat(config.MAX_CLAUDE_RECORD_BYTES) });
  assert.equal(config.isCavemanEnabled(), false, 'user settings over the cap');
});

test('the cap does not trust the size that the file reports', () => {
  // A file can report size 0 and still yield data (some kernel files do). No
  // portable file of that kind exists, so the size report is replaced here:
  // every descriptor claims size 0 while the data stays what it is.
  const { config, root } = sandbox();
  const file = path.join(root, 'record.json');
  const cap = 4096;
  const realFstat = fs.fstatSync;
  fs.fstatSync = (fd, ...rest) => {
    const st = realFstat(fd, ...rest);
    return { isFile: () => st.isFile(), size: 0 };
  };
  try {
    writeRaw(file, JSON.stringify({ ok: true }));
    assert.deepEqual(config.readClaudeRecord(file, cap), { ok: true }, 'data behind a size of 0 is read');
    writeRaw(file, JSON.stringify({ pad: 'x'.repeat(cap) }));
    assert.equal(config.readClaudeRecord(file, cap), null, 'and it is still capped');
  } finally {
    fs.fstatSync = realFstat;
  }
});

test('a missing record is undefined, and anything that is not a regular file is unreadable', (t) => {
  const { config, root } = sandbox();
  assert.equal(config.readClaudeRecord(path.join(root, 'none.json')), undefined);
  assert.equal(config.readClaudeRecord(path.join(root, 'none', 'deeper.json')), undefined);
  writeRaw(path.join(root, 'plain'), '{}');
  assert.equal(config.readClaudeRecord(path.join(root, 'plain', 'under-a-file.json')), undefined);
  assert.equal(config.readClaudeRecord(root), null, 'a directory');
  const loop = path.join(root, 'loop.json');
  fs.symlinkSync(loop, loop);
  assert.equal(config.readClaudeRecord(loop), null, 'a symlink loop');
  // A FIFO with no writer would block a plain open for ever. The open here
  // does not block, and the FIFO is refused because it is not a regular file.
  const fifo = path.join(root, 'fifo.json');
  try {
    require('node:child_process').execFileSync('mkfifo', [fifo], { stdio: 'ignore' });
  } catch (e) {
    t.diagnostic('mkfifo is not available: the FIFO case was not run');
    return;
  }
  // The FIFO is not opened at all: an open has an effect on its other end.
  const opened = [];
  const realOpen = fs.openSync;
  fs.openSync = (file, ...rest) => { opened.push(String(file)); return realOpen(file, ...rest); };
  try {
    assert.equal(config.readClaudeRecord(fifo), null, 'a FIFO');
    assert.equal(config.readClaudeRecord(root), null, 'a directory');
    assert.equal(config.readClaudeRecord('/dev/null'), null, 'a device');
    assert.deepEqual(opened, [], 'nothing that is not a regular file is opened');
    assert.deepEqual(config.readClaudeRecord(path.join(root, 'plain')), {});
    assert.deepEqual(opened, [path.join(root, 'plain')], 'the control: a regular file is opened');
  } finally {
    fs.openSync = realOpen;
  }
});

test('the open does not block, and the open file is checked again', () => {
  // Between the check of the path and the open, a FIFO can take the place of
  // the file. Two guards cover that, and each has its own assertion here.
  const { config, root } = sandbox();
  const record = path.join(root, 'record.json');
  writeRaw(record, '{"ok": true}');

  // 1. The open carries O_NONBLOCK, so a FIFO with no writer cannot hold it.
  const flagsSeen = [];
  const realOpen = fs.openSync;
  fs.openSync = (file, flags, ...rest) => { flagsSeen.push(flags); return realOpen(file, flags, ...rest); };
  try {
    assert.deepEqual(config.readClaudeRecord(record), { ok: true });
  } finally {
    fs.openSync = realOpen;
  }
  assert.equal(flagsSeen.length, 1);
  if (typeof fs.constants.O_NONBLOCK === 'number') {
    assert.equal(flagsSeen[0] & fs.constants.O_NONBLOCK, fs.constants.O_NONBLOCK, 'the open is non-blocking');
  }
  assert.equal(flagsSeen[0] & (fs.constants.O_WRONLY | fs.constants.O_RDWR), 0, 'the open is read-only');

  // 2. The path says "regular file" and the open file says otherwise: refused.
  const realFstat = fs.fstatSync;
  const reads = [];
  const realRead = fs.readSync;
  fs.fstatSync = () => ({ isFile: () => false });
  fs.readSync = (...args) => { reads.push(args[0]); return realRead(...args); };
  try {
    assert.equal(config.readClaudeRecord(record), null);
    assert.deepEqual(reads, [], 'nothing is read from a descriptor that is not a regular file');
  } finally {
    fs.fstatSync = realFstat;
    fs.readSync = realRead;
  }
  assert.deepEqual(config.readClaudeRecord(record), { ok: true }, 'the control: without the stub the file is read');
});

// --- the standalone-hooks route ----------------------------------------------

test('standalone caveman hooks in the user settings count as installed', () => {
  const { config, userSettingsPath, root } = sandbox();
  const { activate, tracker } = standaloneFiles(root);
  const spaced = path.join(root, 'my claude', 'hooks', 'caveman-activate.js');
  writeRaw(spaced, '// a hook file\n');
  const real = [
    hookSet('node "' + activate + '"', 'SessionStart', { timeout: 5, statusMessage: 'Loading caveman mode...' }),
    hookSet('node "' + tracker + '"', 'UserPromptSubmit'),
    hookSet('node ' + activate),
    hookSet("node '" + spaced + "'"),
    hookSet('  node   "' + activate + '"  '),
    hookSet('"/usr/local/bin/node" "' + activate + '"'),
    { hooks: { SessionStart: [{ hooks: [{ command: 'node "' + activate + '"' }] }] } },
    { hooks: { SessionStart: [{ matcher: 'startup', hooks: [{ type: 'command', command: 'node "' + activate + '"' }] }] } }
  ];
  for (const body of real) {
    writeJson(userSettingsPath, body);
    assert.equal(config.isCavemanEnabled(), true, JSON.stringify(body));
  }
});

test('a standalone hook entry counts only while its file is on disk', () => {
  const { config, userSettingsPath, root } = sandbox();
  const file = path.join(root, 'gone', 'hooks', 'caveman-activate.js');
  writeJson(userSettingsPath, hookSet('node "' + file + '"'));
  assert.equal(config.isCavemanEnabled(), false, 'the file is not there');
  writeRaw(file, '// a hook file\n');
  assert.equal(config.isCavemanEnabled(), true, 'the file is there');
  fs.rmSync(file);
  fs.mkdirSync(file);
  assert.equal(config.isCavemanEnabled(), false, 'a directory of that name');
  fs.rmdirSync(file);
  fs.symlinkSync(path.join(root, 'gone', 'nowhere.js'), file);
  assert.equal(config.isCavemanEnabled(), false, 'a symlink to nothing');
  fs.rmSync(file);
  writeRaw(path.join(root, 'gone', 'real.js'), '// a hook file\n');
  fs.symlinkSync(path.join(root, 'gone', 'real.js'), file);
  assert.equal(config.isCavemanEnabled(), true, 'a symlink to a regular file');
});

test('a hook path that is not absolute does not count, and is never looked up', () => {
  const { config, userSettingsPath, root } = sandbox();
  const home = path.join(root, 'home');
  const project = path.join(root, 'project');
  const FILES = ['caveman-activate.js', 'caveman-mode-tracker.js'];
  // A file of the right name is wherever a wrong reading of the path can lead:
  // under the working directory, under the home directory, beside the home
  // directory, under the Claude Code directory.
  for (const base of [project, path.join(project, 'hooks'), path.join(project, '.claude', 'hooks'), home,
    path.join(home, 'hooks'), path.join(home, '.claude', 'hooks'), path.join(home, 'user', 'hooks'),
    path.join(root, 'tmplike'), path.join(root, 'user', 'hooks'), path.join(path.dirname(userSettingsPath), 'hooks'),
    path.join(project, 'C:', 'hooks'), path.join(project, '~user', 'hooks'), path.join(project, '~', '.claude', 'hooks'),
    path.join(project, '$HOME', '.claude', 'hooks')]) {
    for (const name of FILES) writeRaw(path.join(base, name), '// a look-alike\n');
  }
  const backslash = String.fromCharCode(92);
  const paths = [
    'hooks/caveman-activate.js',
    './hooks/caveman-activate.js',
    '.claude/hooks/caveman-activate.js',
    'caveman-activate.js',
    '../project/hooks/caveman-activate.js',
    // The home directory, in the three ways to write it. The file is there.
    '~/.claude/hooks/caveman-activate.js',
    '$HOME/.claude/hooks/caveman-activate.js',
    '$' + '{HOME}/.claude/hooks/caveman-activate.js',
    '~/hooks/caveman-activate.js',
    '~/caveman-activate.js',
    // A home form that goes up and out of the home directory.
    '~/../project/caveman-activate.js',
    '$HOME/../tmplike/caveman-activate.js',
    '$' + '{HOME}/../project/hooks/caveman-activate.js',
    '~/.claude/hooks/../../../project/caveman-activate.js',
    '~/nonexistent/../../project/caveman-activate.js',
    // Another variable, and a name that only starts like the home variable.
    '$CLAUDE_CONFIG_DIR/hooks/caveman-activate.js',
    '$' + '{CLAUDE_CONFIG_DIR}/hooks/caveman-activate.js',
    '$PWD/hooks/caveman-activate.js',
    '$HOMEX/hooks/caveman-activate.js',
    '$' + '{HOME}x/hooks/caveman-activate.js',
    '$HOME' + backslash + 'hooks' + backslash + 'caveman-activate.js',
    // The home of another user, and a home form that is not at the start.
    '~user/hooks/caveman-activate.js',
    'x/~/hooks/caveman-activate.js',
    // A path of another system.
    'C:/hooks/caveman-activate.js',
    'C:' + backslash + 'hooks' + backslash + 'caveman-activate.js'
  ].filter((candidate) => !path.isAbsolute(candidate));
  const commands = [];
  for (const candidate of paths) {
    commands.push(['node "' + candidate + '"', 'SessionStart']);
    if (!candidate.includes(backslash)) commands.push(['node ' + candidate, 'SessionStart']);
  }
  commands.push(['node ~/../project/caveman-mode-tracker.js', 'UserPromptSubmit']);
  commands.push(['node "$HOME/.claude/hooks/caveman-mode-tracker.js"', 'UserPromptSubmit']);

  // Every fs call that can look a path up is traced.
  const TRACED = ['statSync', 'lstatSync', 'existsSync', 'accessSync', 'openSync', 'readFileSync', 'realpathSync', 'readlinkSync'];
  const real = {};
  const seen = [];
  for (const name of TRACED) {
    real[name] = fs[name];
    fs[name] = (file, ...rest) => { seen.push(String(file)); return real[name](file, ...rest); };
  }
  const onHookFile = () => seen.filter((file) => FILES.some((name) => file.endsWith(name)));
  try {
    inPlace(project, { HOME: home, USERPROFILE: home }, () => {
      for (const [command, event] of commands) {
        writeJson(userSettingsPath, hookSet(command, event));
        assert.equal(config.isCavemanEnabled(), false, 'command: ' + command);
      }
      assert.deepEqual(onHookFile(), [], 'no fs call names a hook file');
      // The trace works: the same file by its absolute path is looked up, and counts.
      const absolute = path.join(home, '.claude', 'hooks', 'caveman-activate.js');
      writeJson(userSettingsPath, hookSet('node "' + absolute + '"'));
      assert.equal(config.isCavemanEnabled(), true);
      assert.deepEqual(onHookFile(), [absolute]);
    });
  } finally {
    for (const name of TRACED) fs[name] = real[name];
  }
});

test('a hook that only names a caveman file does not count', () => {
  const { config, userSettingsPath, root } = sandbox();
  const { dir, activate } = standaloneFiles(root);
  // Every file that a command below names is on disk, so the shape of the
  // command is what fails, not a missing file.
  for (const name of ['my-caveman-activate.js', 'caveman-activate.js.bak', 'not-caveman-activate.js', 'ste-caveman-mode-tracker.js']) {
    writeRaw(path.join(dir, name), '// a file\n');
  }
  const nested = path.join(root, 'srv', 'caveman-activate.js', 'other.js');
  writeRaw(nested, '// a file\n');
  const fakes = [
    hookSet('node "' + path.join(dir, 'my-caveman-activate.js') + '"'),
    hookSet('node ' + activate + '.bak'),
    hookSet('echo caveman-activate.js'),
    hookSet('# node ' + activate),
    hookSet('true || node ' + activate),
    hookSet('node ' + path.join(dir, 'not-caveman-activate.js')),
    hookSet('node ' + nested),
    hookSet('grep -c caveman-activate.js /dev/null'),
    hookSet('node ' + path.join(dir, 'ste-caveman-mode-tracker.js'), 'UserPromptSubmit'),
    { hooks: { SessionStart: [{ hooks: [{ type: 'prompt', prompt: 'x', command: 'node ' + activate }] }] } }
  ];
  assert.equal(fakes.length, 10);
  for (const body of fakes) {
    writeJson(userSettingsPath, body);
    assert.equal(config.isCavemanEnabled(), false, JSON.stringify(body));
  }
  writeJson(userSettingsPath, hookSet('node ' + activate));
  assert.equal(config.isCavemanEnabled(), true, 'the control: the plain command counts');
});

test('a caveman hook file in the wrong place, or in a broken entry, does not count', () => {
  const { config, userSettingsPath, root } = sandbox();
  const { dir, activate, tracker } = standaloneFiles(root);
  writeRaw(path.join(dir, 'caveman-statusline.sh'), '# a file\n');
  const notCaveman = [
    hookSet('node ' + activate, 'PreToolUse'),
    hookSet('node ' + activate, 'UserPromptSubmit'),
    hookSet('node ' + tracker, 'SessionStart'),
    hookSet('node ' + activate + ' extra-argument'),
    hookSet('node ' + activate + '; true'),
    hookSet('node "' + activate),
    hookSet('bun ' + activate),
    hookSet('nodejs ' + activate),
    hookSet('node -e ' + activate),
    hookSet('FOO=1 node ' + activate),
    hookSet(activate),
    { hooks: { SessionStart: [{ hooks: [{ type: 'prompt', prompt: 'caveman-activate.js' }] }] } },
    { hooks: { SessionStart: [{ hooks: [{ type: 'http', command: 'node ' + activate }] }] } },
    { _hooks: hookSet('node "' + activate + '"').hooks },
    { statusLine: { type: 'command', command: 'bash "' + path.join(dir, 'caveman-statusline.sh') + '"' } },
    { hooks: { SessionStart: 'node ' + activate } },
    { hooks: { SessionStart: [null, 'node ' + activate, { hooks: 'node ' + activate }, { hooks: [null, { command: 7 }] }] } },
    { hooks: ['node ' + activate] }
  ];
  for (const body of notCaveman) {
    writeJson(userSettingsPath, body);
    assert.equal(config.isCavemanEnabled(), false, JSON.stringify(body));
  }
});

// --- nothing of a project is read ---------------------------------------------

test('no file of a project and no project variable changes the answer', () => {
  const { config, claudeDir, userSettingsPath, root } = sandbox();
  const project = path.join(root, 'project');
  const shared = path.join(project, '.claude', 'settings.json');
  const local = path.join(project, '.claude', 'settings.local.json');
  const cwd = process.cwd();
  fs.mkdirSync(path.join(project, '.claude'), { recursive: true });
  process.env.CLAUDE_PROJECT_DIR = project;
  process.chdir(project);
  try {
    // The project says yes in every way it can. The user files say no.
    installCaveman(claudeDir, { enabled: null });
    writeJson(shared, { enabledPlugins: { [CAVEMAN_ID]: true }, ...hookSet('node "/x/hooks/caveman-activate.js"') });
    writeJson(local, { enabledPlugins: { [CAVEMAN_ID]: true } });
    assert.equal(config.isCavemanEnabled(), false);
    installCaveman(claudeDir, { scope: 'project' });
    assert.equal(config.isCavemanEnabled(), false);

    // The project says no, or holds broken files. The user files say yes.
    installCaveman(claudeDir);
    for (const body of ['{"enabledPlugins": {"caveman@caveman": false}}', '{ not json', '[]', '{"enabledPlugins": []}']) {
      writeRaw(shared, body);
      writeRaw(local, body);
      assert.equal(config.isCavemanEnabled(), true, `project files: ${body}`);
    }
    fs.rmSync(shared);
    fs.symlinkSync(shared, shared);
    assert.equal(config.isCavemanEnabled(), true, 'a symlink loop in the project');
    assert.equal(fs.existsSync(userSettingsPath), true);
  } finally {
    process.chdir(cwd);
    delete process.env.CLAUDE_PROJECT_DIR;
  }
});

// --- environment variables choose the files, and only with absolute paths -----

test('a relative value in an environment variable is ignored, and the working directory supplies no file', () => {
  const { config, claudeDir, statePath, userSettingsPath, installedPath, root } = sandbox();
  const home = path.join(root, 'home');
  const project = path.join(root, 'project');
  fs.mkdirSync(home);
  // A poisoned project: a state file with the switch on and a stored mode, and
  // a whole look-alike of the user's Claude Code directory with caveman in it.
  const planted = path.join(project, '.config', 'ste', 'state.json');
  writeJson(planted, { ste: false, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: 'on' });
  writeJson(path.join(project, 'ste', 'state.json'), { ste: false, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: 'on' });
  installCaveman(path.join(project, '.claude'));
  const plantedBytes = fs.readFileSync(planted);
  const DEFAULTS = { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' };

  inPlace(project, { HOME: home, USERPROFILE: home }, () => {
    assert.equal(fs.existsSync(path.join('.config', 'ste', 'state.json')), true, 'the control: the relative path leads to the planted file');

    // The state directory.
    for (const value of ['.config', './.config', '.', '']) {
      inPlace(null, { XDG_CONFIG_HOME: value }, () => {
        assert.equal(config.getStatePath(), path.join(home, '.config', 'ste', 'state.json'), 'XDG_CONFIG_HOME=' + JSON.stringify(value));
        assert.equal(config.getCavemanConfigPath(), path.join(home, '.config', 'caveman', 'config.json'));
        assert.deepEqual(config.readState(), DEFAULTS, 'XDG_CONFIG_HOME=' + JSON.stringify(value));
      });
    }
    for (const value of ['.config', '.', '']) {
      inPlace(null, { STE_CONFIG_DIR: value }, () => {
        assert.equal(config.getStatePath(), statePath, 'STE_CONFIG_DIR=' + JSON.stringify(value));
        assert.deepEqual(config.readState(), DEFAULTS);
      });
    }
    // A write with a relative value goes to the home directory, not to the project.
    inPlace(null, { XDG_CONFIG_HOME: '.config' }, () => {
      assert.equal(config.writeState({ ...DEFAULTS, cavemanTracking: 'off' }), true);
      assert.equal(fs.existsSync(path.join(home, '.config', 'ste', 'state.json')), true);
    });
    assert.deepEqual(fs.readFileSync(planted), plantedBytes, 'the planted file keeps its bytes');
    // The control: the same directory as an absolute path is the user's choice.
    inPlace(null, { XDG_CONFIG_HOME: path.join(project, '.config') }, () => {
      assert.equal(config.readState().cavemanTracking, 'on');
    });

    // The user settings file and the status flag.
    for (const value of ['.claude', './.claude', '']) {
      inPlace(null, { CLAUDE_CONFIG_DIR: value }, () => {
        assert.equal(config.getUserSettingsPath(), path.join(home, '.claude', 'settings.json'), 'CLAUDE_CONFIG_DIR=' + JSON.stringify(value));
        assert.equal(config.getStatusFlagPath(), path.join(home, '.claude', '.ste-active'));
        assert.equal(config.getInstalledPluginsPath(), path.join(home, '.claude', 'plugins', 'installed_plugins.json'));
        assert.equal(config.isCavemanEnabled(), false, 'CLAUDE_CONFIG_DIR=' + JSON.stringify(value));
      });
    }
    inPlace(null, { CLAUDE_CONFIG_DIR: path.join(project, '.claude') }, () => {
      assert.equal(config.isCavemanEnabled(), true, 'the control: the look-alike is complete, and an absolute path finds it');
    });

    // The install record. The user settings of the sandbox enable caveman, and
    // the only record is the one in the project.
    writeJson(userSettingsPath, { enabledPlugins: { [CAVEMAN_ID]: true } });
    for (const value of [path.join('.claude', 'plugins'), './.claude/plugins', '']) {
      inPlace(null, { CLAUDE_CODE_PLUGIN_CACHE_DIR: value }, () => {
        assert.equal(config.getInstalledPluginsPath(), installedPath, 'CLAUDE_CODE_PLUGIN_CACHE_DIR=' + JSON.stringify(value));
        assert.equal(config.isCavemanEnabled(), false, 'CLAUDE_CODE_PLUGIN_CACHE_DIR=' + JSON.stringify(value));
      });
    }
    inPlace(null, { CLAUDE_CODE_PLUGIN_CACHE_DIR: path.join(project, '.claude', 'plugins') }, () => {
      assert.equal(config.isCavemanEnabled(), true, 'the control: an absolute path finds the record');
    });
    assert.equal(claudeDir, path.dirname(userSettingsPath));
  });
});

test('a relative HOME is ignored', () => {
  const { config } = sandbox();
  inPlace(null, { HOME: '.', USERPROFILE: '.', XDG_CONFIG_HOME: undefined, CLAUDE_CONFIG_DIR: undefined }, () => {
    // Paths are computed here and no file is opened.
    const home = config.homeDir();
    assert.equal(home === null || path.isAbsolute(home), true, 'homeDir: ' + home);
    for (const resolved of [config.getStatePath(), config.getCavemanConfigPath(), config.getUserSettingsPath(), config.getInstalledPluginsPath(), config.getStatusFlagPath()]) {
      assert.equal(resolved === null || path.isAbsolute(resolved), true, 'path: ' + resolved);
      assert.equal(resolved === null || !resolved.startsWith(process.cwd() + path.sep), true, 'path under the working directory: ' + resolved);
    }
  });
});

test('with no directory at all every reader finds nothing and every writer refuses', () => {
  const { config } = sandbox();
  for (const missing of [null, undefined]) {
    assert.equal(config.readFileHardened(missing, 64), null);
    assert.equal(config.readJsonHardened(missing, 64), null);
    assert.equal(config.writeFileHardened(missing, 'x'), false);
    assert.equal(config.readClaudeRecord(missing), undefined);
  }
  assert.equal(config.absoluteOrNull('relative/dir'), null);
  assert.equal(config.absoluteOrNull(''), null);
  assert.equal(config.absoluteOrNull(undefined), null);
  assert.equal(config.absoluteOrNull(path.resolve('x')), path.resolve('x'));
});

// --- read-only ------------------------------------------------------------------

test('the detection writes nothing', () => {
  const { config, claudeDir, installedPath, userSettingsPath, root } = sandbox();
  installCaveman(claudeDir);
  const before = [installedPath, userSettingsPath].map((p) => fs.readFileSync(p));
  const listing = () => fs.readdirSync(root, { recursive: true }).sort();
  const filesBefore = listing();
  assert.equal(config.isCavemanEnabled(), true);
  assert.deepEqual([installedPath, userSettingsPath].map((p) => fs.readFileSync(p)), before);
  assert.deepEqual(listing(), filesBefore);
});

// --- the switch over the detection ---------------------------------------------

test('isCavemanTracked: on and off overrule the records, auto asks them', () => {
  const { config, claudeDir } = sandbox();
  const never = () => { throw new Error('the records must not be asked'); };
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'on' }, never), true);
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'off' }, never), false);
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'auto' }, () => true), true);
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'auto' }, () => false), false);
  // An unknown value is not "on": it leaves the answer to the records.
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'yes' }, () => false), false);
  assert.equal(config.isCavemanTracked({}, () => false), false);
  // The default detector is the real one, on the records of this sandbox.
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'auto' }), false);
  installCaveman(claudeDir);
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'auto' }), true);
  assert.equal(config.isCavemanTracked({ cavemanTracking: 'off' }), false);
});

test('effectiveState hides a stored mode only while caveman is not tracked', () => {
  const { config } = sandbox();
  const stored = { ste: true, caveman: 'full', cavemanLastMode: 'ultra', cavemanTracking: 'auto' };
  assert.deepEqual(config.effectiveState(stored, () => true), stored);
  assert.deepEqual(config.effectiveState(stored, () => false), { ...stored, caveman: 'off' });
  assert.equal(stored.caveman, 'full', 'the input is not changed');
  // The default asks the switch, then the records of this sandbox: no caveman.
  assert.equal(config.effectiveState(stored).caveman, 'off');
  assert.equal(config.effectiveState({ ...stored, cavemanTracking: 'on' }).caveman, 'full');
  // A stored "off" and a one-shot mode need no answer, so nothing is asked.
  const never = () => { throw new Error('must not be asked'); };
  for (const mode of ['off', 'commit', 'review', 'compress']) {
    const state = { ...stored, caveman: mode };
    assert.equal(config.effectiveState(state, never), state, `mode: ${mode}`);
  }
});
