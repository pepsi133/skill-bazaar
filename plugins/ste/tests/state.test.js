'use strict';
// State file: hardened read, validated write, caveman config merge.

const test = require('node:test');
const os = require('node:os');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { cleanupSandboxes, sandbox, writeRaw } = require('./helpers');

test.after(cleanupSandboxes);

test('a missing state file yields the defaults: ste on, caveman off', () => {
  const { config } = sandbox();
  assert.deepEqual(config.readState(), { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' });
});

test('a valid state file round-trips through write and read', () => {
  const { config, statePath } = sandbox();
  assert.equal(config.writeState({ ste: false, caveman: 'ultra' }), true);
  assert.deepEqual(config.readState(), { ste: false, caveman: 'ultra', cavemanLastMode: 'full', cavemanTracking: 'auto' });
  assert.equal(fs.statSync(statePath).mode & 0o777, 0o600);
});

test('a symlinked state file is refused and the defaults are used', () => {
  const { config, statePath, root } = sandbox();
  const secret = path.join(root, 'secret.json');
  writeRaw(secret, JSON.stringify({ ste: false, caveman: 'ultra' }));
  fs.mkdirSync(path.dirname(statePath), { recursive: true });
  fs.symlinkSync(secret, statePath);
  assert.deepEqual(config.readState(), { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' });
});

test('a state file over the size cap is refused', () => {
  const { config, statePath } = sandbox();
  const padded = JSON.stringify({ ste: false, caveman: 'ultra', pad: 'x'.repeat(config.MAX_STATE_BYTES) });
  writeRaw(statePath, padded);
  assert.ok(padded.length > config.MAX_STATE_BYTES);
  assert.deepEqual(config.readState(), { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' });
});

test('a state file just under the size cap is still read', () => {
  const { config, statePath } = sandbox();
  const pad = 'x'.repeat(config.MAX_STATE_BYTES - 200);
  writeRaw(statePath, JSON.stringify({ ste: false, caveman: 'lite', pad }));
  assert.deepEqual(config.readState(), { ste: false, caveman: 'lite', cavemanLastMode: 'full', cavemanTracking: 'auto' });
});

test('bad field values fall back per field, not wholesale', () => {
  const { config, statePath } = sandbox();
  writeRaw(statePath, JSON.stringify({ ste: 'yes', caveman: 'lite' }));
  assert.deepEqual(config.readState(), { ste: true, caveman: 'lite', cavemanLastMode: 'full', cavemanTracking: 'auto' });
  writeRaw(statePath, JSON.stringify({ ste: false, caveman: '../../etc/passwd' }));
  assert.deepEqual(config.readState(), { ste: false, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' });
});

test('malformed JSON, a non-object, and an empty file all yield the defaults', () => {
  const { config, statePath } = sandbox();
  for (const body of ['{not json', '[]', '', 'null', '"full"']) {
    writeRaw(statePath, body);
    assert.deepEqual(config.readState(), { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' }, `body: ${body}`);
  }
});

test('a directory in place of the state file yields the defaults', () => {
  const { config, statePath } = sandbox();
  fs.mkdirSync(statePath, { recursive: true });
  assert.deepEqual(config.readState(), { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' });
});

test('writeState refuses to persist a value readState would reject', () => {
  const { config } = sandbox();
  config.writeState({ ste: 'yes', caveman: 'nonsense' });
  assert.deepEqual(config.readState(), { ste: true, caveman: 'off', cavemanLastMode: 'full', cavemanTracking: 'auto' });
});

test('writeState refuses a symlinked target rather than clobbering it', () => {
  const { config, statePath, root } = sandbox();
  const victim = path.join(root, 'victim.txt');
  writeRaw(victim, 'untouched');
  fs.mkdirSync(path.dirname(statePath), { recursive: true });
  fs.symlinkSync(victim, statePath);
  assert.equal(config.writeState({ ste: false, caveman: 'full' }), false);
  assert.equal(fs.readFileSync(victim, 'utf8'), 'untouched');
});

test('writeCavemanDefaultMode merges and preserves every other key', () => {
  const { config, cavemanPath } = sandbox();
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'lite', theme: 'dark', nested: { a: 1 } }));
  assert.equal(config.writeCavemanDefaultMode('ultra'), true);
  const after = JSON.parse(fs.readFileSync(cavemanPath, 'utf8'));
  assert.deepEqual(after, { defaultMode: 'ultra', theme: 'dark', nested: { a: 1 } });
});

test('writeCavemanDefaultMode creates the directory when caveman has no config yet', () => {
  const { config, cavemanPath } = sandbox();
  assert.equal(fs.existsSync(cavemanPath), false);
  assert.equal(config.writeCavemanDefaultMode('off'), true);
  assert.deepEqual(JSON.parse(fs.readFileSync(cavemanPath, 'utf8')), { defaultMode: 'off' });
});

test('writeCavemanDefaultMode rejects a mode outside caveman VALID_MODES', () => {
  const { config, cavemanPath } = sandbox();
  assert.equal(config.writeCavemanDefaultMode('turbo'), false);
  assert.equal(fs.existsSync(cavemanPath), false);
});

test('readCavemanDefaultMode mirrors caveman: env, then config, then full', () => {
  const { config, cavemanPath } = sandbox();
  assert.equal(config.readCavemanDefaultMode(), 'full');
  writeRaw(cavemanPath, JSON.stringify({ defaultMode: 'LITE' }));
  assert.equal(config.readCavemanDefaultMode(), 'lite');
  process.env.CAVEMAN_DEFAULT_MODE = 'ultra';
  assert.equal(config.readCavemanDefaultMode(), 'ultra');
  delete process.env.CAVEMAN_DEFAULT_MODE;
});

test('a symlinked caveman config is refused on read', () => {
  const { config, cavemanPath, root } = sandbox();
  const secret = path.join(root, 'caveman-secret.json');
  writeRaw(secret, JSON.stringify({ defaultMode: 'ultra' }));
  fs.mkdirSync(path.dirname(cavemanPath), { recursive: true });
  fs.symlinkSync(secret, cavemanPath);
  assert.equal(config.readCavemanDefaultMode(), 'full');
});

test('the mode whitelist matches caveman VALID_MODES exactly', () => {
  const { config } = sandbox();
  assert.deepEqual(config.VALID_CAVEMAN_MODES, [
    'off', 'lite', 'full', 'ultra',
    'wenyan-lite', 'wenyan', 'wenyan-full', 'wenyan-ultra',
    'commit', 'review', 'compress'
  ]);
});

// --- cavemanLastMode ------------------------------------------------------

test('cavemanLastMode round-trips and defaults to full', () => {
  const { config } = sandbox();
  assert.equal(config.readState().cavemanLastMode, 'full');
  config.writeState({ ste: true, caveman: 'off', cavemanLastMode: 'ultra' });
  assert.equal(config.readState().cavemanLastMode, 'ultra');
});

test('cavemanLastMode refuses off and anything outside the whitelist', () => {
  const { config, statePath } = sandbox();
  assert.equal(config.normalizeCavemanLastMode('off'), null);
  assert.equal(config.normalizeCavemanLastMode('turbo'), null);
  assert.equal(config.normalizeCavemanLastMode('WENYAN'), 'wenyan');
  for (const bad of ['off', 'turbo', 7, null]) {
    writeRaw(statePath, JSON.stringify({ ste: true, caveman: 'off', cavemanLastMode: bad }));
    assert.equal(config.readState().cavemanLastMode, 'full', `value: ${bad}`);
  }
});

// --- directory hardening --------------------------------------------------

test('a symlinked config dir owned by this user is followed, not refused', () => {
  const { config, root } = sandbox();
  const real = path.join(root, 'real-config');
  fs.mkdirSync(real, { recursive: true });
  const link = path.join(root, 'linked');
  fs.symlinkSync(real, link);
  assert.notEqual(config.resolveWritableDir(path.join(link, 'ste')), null);
  assert.equal(config.writeFileHardened(path.join(link, 'ste', 'state.json'), '{"ste":true}'), true);
  assert.equal(fs.readFileSync(path.join(real, 'ste', 'state.json'), 'utf8'), '{"ste":true}');
});

test('a config dir whose PARENT is a symlink to another user is refused', (t) => {
  const { config, root } = sandbox();
  if (typeof process.getuid !== 'function') return t.skip('no uid on this platform');
  // A directory that exists, is writable, and is owned by someone else. The
  // shared temp directory is root-owned on Linux and macOS.
  const foreign = os.tmpdir();
  if (fs.statSync(foreign).uid === process.getuid()) return t.skip('temp dir is owned by this user');

  // link -> /tmp stands in for a ~/.config symlinked into a foreign-owned tree.
  // The config dir under it is <foreign>/ste, and nothing may be created there.
  const link = path.join(root, 'link');
  fs.symlinkSync(foreign, link);
  const victimDir = path.join(foreign, 'ste');
  if (fs.existsSync(victimDir)) return t.skip(`${victimDir} already exists`);

  assert.equal(config.resolveWritableDir(path.join(link, 'ste')), null);
  assert.equal(config.writeFileHardened(path.join(link, 'ste', 'state.json'), '{}'), false);
  assert.equal(fs.existsSync(victimDir), false, 'refusal still created a directory in a foreign-owned tree');
});

// --- the cavemanTracking switch --------------------------------------------

test('cavemanTracking defaults to auto, and the default is not written', () => {
  const { config, statePath } = sandbox();
  assert.equal(config.readState().cavemanTracking, 'auto');
  assert.equal(config.writeState({ ste: true, caveman: 'lite', cavemanLastMode: 'lite', cavemanTracking: 'auto' }), true);
  assert.deepEqual(JSON.parse(fs.readFileSync(statePath, 'utf8')), { ste: true, caveman: 'lite', cavemanLastMode: 'lite' });
  assert.equal(config.readState().cavemanTracking, 'auto');
});

test('cavemanTracking on and off round-trip through the hardened write and read', () => {
  const { config, statePath } = sandbox();
  for (const value of ['on', 'off']) {
    assert.equal(config.writeState({ ste: false, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: value }), true);
    assert.deepEqual(JSON.parse(fs.readFileSync(statePath, 'utf8')),
      { ste: false, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: value });
    assert.deepEqual(config.readState(), { ste: false, caveman: 'ultra', cavemanLastMode: 'ultra', cavemanTracking: value });
    assert.equal(fs.statSync(statePath).mode & 0o777, 0o600);
  }
  // Back to the default: the key leaves the file.
  assert.equal(config.writeState({ ...config.readState(), cavemanTracking: 'auto' }), true);
  assert.deepEqual(Object.keys(JSON.parse(fs.readFileSync(statePath, 'utf8'))), ['ste', 'caveman', 'cavemanLastMode']);
});

test('a bad cavemanTracking value falls back to auto and leaves the other fields', () => {
  const { config, statePath } = sandbox();
  for (const value of ['yes', 'true', true, 1, null, ['on'], { on: true }, 'always', '']) {
    writeRaw(statePath, JSON.stringify({ ste: false, caveman: 'lite', cavemanLastMode: 'ultra', cavemanTracking: value }));
    assert.deepEqual(config.readState(), { ste: false, caveman: 'lite', cavemanLastMode: 'ultra', cavemanTracking: 'auto' },
      `value: ${JSON.stringify(value)}`);
  }
  writeRaw(statePath, JSON.stringify({ cavemanTracking: ' ON ' }));
  assert.equal(config.readState().cavemanTracking, 'on');
  assert.equal(config.writeState({ ste: true, caveman: 'off', cavemanTracking: 'sometimes' }), true);
  assert.equal('cavemanTracking' in JSON.parse(fs.readFileSync(statePath, 'utf8')), false);
});

test('a symlinked state file does not deliver a cavemanTracking value', () => {
  const { config, statePath, root } = sandbox();
  const planted = path.join(root, 'planted.json');
  writeRaw(planted, JSON.stringify({ cavemanTracking: 'on' }));
  fs.mkdirSync(path.dirname(statePath), { recursive: true });
  fs.symlinkSync(planted, statePath);
  assert.equal(config.readState().cavemanTracking, 'auto');
});

// --- a failed write leaves nothing behind -----------------------------------

test('a write whose rename fails removes its temp file', () => {
  const { config, statePath } = sandbox();
  const dir = path.dirname(statePath);
  // A directory where the state file belongs: the temp file is written, and
  // the rename onto the directory fails.
  fs.mkdirSync(statePath, { recursive: true });
  for (let i = 0; i < 3; i += 1) {
    assert.equal(config.writeState({ ste: false, caveman: 'off', cavemanTracking: 'on' }), false);
    assert.equal(config.writeFileHardened(statePath, 'x'), false);
  }
  assert.deepEqual(fs.readdirSync(dir), ['state.json'], 'no temp file stays');
  assert.equal(fs.statSync(statePath).isDirectory(), true);
  // The same for the other file that this plugin writes.
  const { cavemanPath } = sandbox();
  fs.mkdirSync(cavemanPath, { recursive: true });
  assert.equal(config.writeCavemanDefaultMode('ultra'), false);
  assert.deepEqual(fs.readdirSync(path.dirname(cavemanPath)), ['config.json']);
  // A write that works leaves the file and nothing else.
  const fine = sandbox();
  assert.equal(fine.config.writeState({ ste: true, caveman: 'off' }), true);
  assert.deepEqual(fs.readdirSync(path.dirname(fine.statePath)), ['state.json']);
});

test('a write that fails after the open removes its temp file', () => {
  const { config, statePath } = sandbox();
  const dir = path.dirname(statePath);
  // The open works and the write throws, as on a full disk.
  const realOpen = fs.openSync;
  const realWrite = fs.writeSync;
  const temps = [];
  const tempFds = new Set();
  fs.openSync = (file, ...rest) => {
    const fd = realOpen(file, ...rest);
    if (path.basename(String(file)).startsWith('.state.json.')) { temps.push(String(file)); tempFds.add(fd); }
    return fd;
  };
  fs.writeSync = (fd, ...rest) => {
    if (tempFds.has(fd)) throw Object.assign(new Error('no space left on device'), { code: 'ENOSPC' });
    return realWrite(fd, ...rest);
  };
  try {
    assert.equal(config.writeFileHardened(statePath, 'x'), false);
    assert.equal(config.writeState({ ste: false, caveman: 'off', cavemanTracking: 'on' }), false);
  } finally {
    fs.openSync = realOpen;
    fs.writeSync = realWrite;
  }
  assert.equal(temps.length, 2, 'each call created its temp file');
  for (const temp of temps) assert.equal(path.dirname(temp), fs.realpathSync(dir));
  assert.deepEqual(fs.readdirSync(dir), [], 'no temp file stays');
});

test('a temp file that this call did not create is not removed', () => {
  const { config, statePath } = sandbox();
  const dir = path.dirname(statePath);
  fs.mkdirSync(dir, { recursive: true });
  // The temp name is taken: the open with O_EXCL fails, and the file that was
  // there is left alone.
  const realNow = Date.now;
  Date.now = () => 1234;
  const taken = path.join(dir, '.state.json.' + process.pid + '.1234');
  fs.writeFileSync(taken, 'not ours');
  try {
    assert.equal(config.writeFileHardened(statePath, 'x'), false);
  } finally {
    Date.now = realNow;
  }
  assert.equal(fs.readFileSync(taken, 'utf8'), 'not ours');
  assert.equal(fs.existsSync(statePath), false);
});
