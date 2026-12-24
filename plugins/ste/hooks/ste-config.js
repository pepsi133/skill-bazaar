#!/usr/bin/env node
// ste — shared state resolver for the SimpleEnglish/caveman bridge.
//
// Two files matter to this plugin:
//
//   1. Its own state:  $XDG_CONFIG_HOME/ste/state.json  else  ~/.config/ste/state.json
//      Shape: {"ste": <boolean>, "caveman": "<caveman mode>",
//              "cavemanLastMode": "<caveman mode, never off>",
//              "cavemanTracking": "auto" | "on" | "off"}
//      Missing file, unreadable file, or a bad value for a field => that field
//      falls back to its default. Defaults:
//      {"ste": true, "caveman": "off", "cavemanLastMode": "full",
//       "cavemanTracking": "auto"}.
//      "cavemanLastMode" remembers the last mode the user asked for explicitly,
//      so the hint shown while caveman's default is "off" can name it.
//      "cavemanTracking" is the user's switch for the caveman half: "auto"
//      lets isCavemanEnabled decide, "on" and "off" overrule it. The file
//      holds the key only when the value is not "auto".
//
//   2. caveman's own config: $XDG_CONFIG_HOME/caveman/config.json else
//      ~/.config/caveman/config.json, field "defaultMode".
//      caveman's SessionStart hook (caveman-activate.js) rewrites the active
//      mode from that file on every session start, so writing "defaultMode"
//      there is what makes a caveman toggle survive into the next session.
//      This module only ever merges the one key; every other key is preserved.
//
// The read/write hardening mirrors caveman's own hooks/caveman-config.js:
// refuse a symlink at the target path, cap the read, whitelist the values,
// and write atomically through a temp file + rename with 0600 permissions.
// Without that, a local attacker who can write into the config directory could
// point state.json at a secret and have every reader inject those bytes into
// model context.
//
//   3. A status flag for status lines: ${CLAUDE_CONFIG_DIR:-~/.claude}/.ste-active
//      Content "on" while Simple Technical English is active. The file is absent,
//      not empty, while it is off. This is the same shape caveman uses for
//      .caveman-active, so a status line reads both the same way. The flag is
//      derived from state.json and is never read back as a source of truth.
//
//   4. Two of Claude Code's own records, read and never written, to learn
//      whether caveman is installed and enabled for this user:
//      installed_plugins.json under the plugins root, and "enabledPlugins"
//      and "hooks" in the user settings file. No settings file of a project
//      is read. See isCavemanEnabled.
//
// Environment variables choose the directories of all four, and a value that
// is not an absolute path is ignored. See "Where the files are".
//
// Node standard library only. No network. No child processes.

const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');

// Must stay identical to VALID_MODES in caveman's hooks/caveman-config.js.
// Checked against caveman @ ef6050c5e184.
const VALID_CAVEMAN_MODES = [
  'off', 'lite', 'full', 'ultra',
  'wenyan-lite', 'wenyan', 'wenyan-full', 'wenyan-ultra',
  'commit', 'review', 'compress'
];

// Caveman modes that are one-shot behaviours with their own slash commands.
// caveman's tracker never treats them as a persistent style, and neither do we.
const INDEPENDENT_CAVEMAN_MODES = new Set(['commit', 'review', 'compress']);

// The status flag file and its one value. A status line reads the flag, never
// state.json. See the header comment.
const STATUS_FLAG_NAME = '.ste-active';
const STATUS_FLAG_ON = 'on';

// The values of the "cavemanTracking" switch. See isCavemanTracked.
const CAVEMAN_TRACKING_VALUES = ['auto', 'on', 'off'];

const DEFAULT_STATE = Object.freeze({
  ste: true,
  caveman: 'off',
  cavemanLastMode: 'full',
  cavemanTracking: 'auto'
});

// state.json holds four scalars. 4 KiB is far more than that needs and small
// enough that a symlink to a large secret is refused before it is read.
const MAX_STATE_BYTES = 4096;
// caveman's config.json is a small user config; cap it too rather than trust it.
const MAX_CAVEMAN_CONFIG_BYTES = 65536;
// Claude Code's records: installed_plugins.json and the user settings file. A
// read stops one byte after the cap, and a file over the cap counts as
// unreadable.
const MAX_CLAUDE_RECORD_BYTES = 1048576;

// The name of the caveman plugin. A plugin id is "<name>@<marketplace>", and
// the marketplace can be any that lists caveman, so only the name is fixed.
const CAVEMAN_PLUGIN_NAME = 'caveman';

// The hook files that caveman's standalone installer (hooks/install.sh)
// registers in the user settings file, by event.
const CAVEMAN_STANDALONE_HOOKS = Object.freeze({
  SessionStart: 'caveman-activate.js',
  UserPromptSubmit: 'caveman-mode-tracker.js'
});

// --- Where the files are ----------------------------------------------------
//
// Environment variables choose every directory below. A value counts only when
// it is an absolute path. Node resolves a relative path against the working
// directory, and the working directory of a hook is the project, so a relative
// value would let a repository checkout supply the state file or the records.
// A relative or empty value is ignored, as if the variable were not set. For
// XDG_CONFIG_HOME this is also the rule of the XDG base directory
// specification. This module resolves no relative path against the working
// directory.
//
// A path function returns null when no absolute directory is known. Every
// reader then finds no file, and every writer refuses.

function absoluteOrNull(value) {
  return typeof value === 'string' && path.isAbsolute(value) ? value : null;
}

// The directory that an environment variable names, or null.
function envDir(name) {
  return absoluteOrNull(process.env[name]);
}

// The home directory, or null. os.homedir() returns HOME as it is, so a
// relative HOME is ignored and the account record of the system is asked.
function homeDir() {
  try {
    const fromEnv = absoluteOrNull(os.homedir());
    if (fromEnv !== null) return fromEnv;
  } catch (e) { /* fall through */ }
  try {
    return absoluteOrNull(os.userInfo().homedir);
  } catch (e) {
    return null;
  }
}

// path.join that gives null when the base is unknown.
function under(base, ...parts) {
  return base === null ? null : path.join(base, ...parts);
}

function configDirFor(appName, overrideDir = null) {
  if (overrideDir !== null) {
    return path.join(overrideDir, appName);
  }
  const xdg = envDir('XDG_CONFIG_HOME');
  if (xdg !== null) {
    return path.join(xdg, appName);
  }
  if (process.platform === 'win32') {
    return under(envDir('APPDATA') || under(homeDir(), 'AppData', 'Roaming'), appName);
  }
  return under(homeDir(), '.config', appName);
}

function getConfigDir() {
  return configDirFor('ste', envDir('STE_CONFIG_DIR'));
}

function getStatePath() {
  return under(getConfigDir(), 'state.json');
}

function getClaudeConfigDir() {
  return envDir('CLAUDE_CONFIG_DIR') || under(homeDir(), '.claude');
}

function getStatusFlagPath() {
  return under(getClaudeConfigDir(), STATUS_FLAG_NAME);
}

// Claude Code keeps installed_plugins.json and the plugin cache under one
// plugins root. CLAUDE_CODE_PLUGIN_CACHE_DIR moves that root.
function getPluginsRoot() {
  return envDir('CLAUDE_CODE_PLUGIN_CACHE_DIR') || under(getClaudeConfigDir(), 'plugins');
}

function getInstalledPluginsPath() {
  return under(getPluginsRoot(), 'installed_plugins.json');
}

// The user settings file. It is the only settings file that this module reads.
function getUserSettingsPath() {
  return under(getClaudeConfigDir(), 'settings.json');
}

function getCavemanConfigDir() {
  return configDirFor('caveman');
}

function getCavemanConfigPath() {
  return under(getCavemanConfigDir(), 'config.json');
}

// Symlink-safe, size-capped read. Returns the file text, or null on any
// anomaly (missing, a symlink, not a regular file, over the cap, unreadable).
function readFileHardened(filePath, maxBytes) {
  if (typeof filePath !== 'string') return null;
  try {
    let st;
    try {
      st = fs.lstatSync(filePath);
    } catch (e) {
      return null;
    }
    if (st.isSymbolicLink() || !st.isFile()) return null;
    if (st.size > maxBytes) return null;

    const O_NOFOLLOW = typeof fs.constants.O_NOFOLLOW === 'number' ? fs.constants.O_NOFOLLOW : 0;
    let fd;
    try {
      fd = fs.openSync(filePath, fs.constants.O_RDONLY | O_NOFOLLOW);
      const buf = Buffer.alloc(maxBytes);
      const n = fs.readSync(fd, buf, 0, maxBytes, 0);
      return buf.slice(0, n).toString('utf8');
    } finally {
      if (fd !== undefined) fs.closeSync(fd);
    }
  } catch (e) {
    return null;
  }
}

function readJsonHardened(filePath, maxBytes) {
  const raw = readFileHardened(filePath, maxBytes);
  if (raw === null) return null;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null;
    return parsed;
  } catch (e) {
    return null;
  }
}

// Check one directory that may itself be a symlink (a legitimate pattern: a
// ~/.config symlinked onto another drive), verifying the real target is a
// directory owned by this user. Returns the real directory, or null to refuse.
// Same ownership rules as caveman's safeWriteFlag.
function resolveDirIfSafe(dir) {
  try {
    const st = fs.lstatSync(dir);
    if (!st.isSymbolicLink()) return dir;
    const real = fs.realpathSync(dir);
    const realStat = fs.statSync(real);
    if (!realStat.isDirectory()) return null;
    if (typeof process.getuid === 'function') {
      // Unix: the real target must be owned by the user running the hook.
      if (realStat.uid !== process.getuid()) return null;
      return real;
    }
    // Windows has no uid; fall back to "the target lives under this user's home".
    const knownHome = homeDir();
    if (knownHome === null) return null;
    const home = path.resolve(knownHome).toLowerCase();
    const normalized = path.resolve(real).toLowerCase();
    if (normalized !== home && !normalized.startsWith(home + path.sep)) return null;
    return real;
  } catch (e) {
    return null;
  }
}

// Resolve the directory a config file will be written into.
//
// caveman's safeWriteFlag checks only the immediate parent of the file it
// writes. This checks two levels: the config directory itself (~/.config/ste,
// ~/.config/caveman) AND its own parent (~/.config). A symlink planted one
// level up is the same attack with one more step, and the extra check is two
// lstat calls.
//
// The grandparent is validated BEFORE the leaf directory is created, so a
// refusal never leaves an empty directory behind inside an attacker-chosen or
// foreign-owned target.
//
// Returns the real directory to write into, or null to refuse.
function resolveWritableDir(dir) {
  const parent = path.dirname(dir);
  if (parent !== dir) {
    try {
      fs.mkdirSync(parent, { recursive: true });
    } catch (e) {
      return null;
    }
    if (resolveDirIfSafe(parent) === null) return null;
  }
  try {
    fs.mkdirSync(dir, { recursive: true });
  } catch (e) {
    return null;
  }
  return resolveDirIfSafe(dir);
}

// Atomic, symlink-refusing write. Returns true on success, false on refusal or
// any filesystem error — a failed write is never fatal to a hook.
function writeFileHardened(filePath, content) {
  if (typeof filePath !== 'string') return false;
  try {
    const realDir = resolveWritableDir(path.dirname(filePath));
    if (realDir === null) return false;
    const realPath = path.join(realDir, path.basename(filePath));

    // The target must never be a symlink: that is the clobber vector.
    try {
      if (fs.lstatSync(realPath).isSymbolicLink()) return false;
    } catch (e) {
      if (e.code !== 'ENOENT') return false;
    }

    const tempPath = path.join(realDir, `.${path.basename(filePath)}.${process.pid}.${Date.now()}`);
    const O_NOFOLLOW = typeof fs.constants.O_NOFOLLOW === 'number' ? fs.constants.O_NOFOLLOW : 0;
    const flags = fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | O_NOFOLLOW;
    let fd;
    let renamed = false;
    try {
      try {
        fd = fs.openSync(tempPath, flags, 0o600);
        fs.writeSync(fd, String(content));
        try { fs.fchmodSync(fd, 0o600); } catch (e) { /* best-effort on Windows */ }
      } finally {
        if (fd !== undefined) fs.closeSync(fd);
      }
      fs.renameSync(tempPath, realPath);
      renamed = true;
      return true;
    } finally {
      // A write or a rename that failed must not leave the temp file behind.
      // `fd` is set only when this call created the file (O_EXCL), so the
      // file that is removed here is never one that something else made.
      if (!renamed && fd !== undefined) {
        try { fs.unlinkSync(tempPath); } catch (e) { /* nothing to do */ }
      }
    }
  } catch (e) {
    return false;
  }
}

function normalizeCavemanMode(value) {
  if (typeof value !== 'string') return null;
  const mode = value.trim().toLowerCase();
  if (!VALID_CAVEMAN_MODES.includes(mode)) return null;
  return mode;
}

// "cavemanLastMode" records a mode the user chose on purpose, so "off" is not a
// legal value for it: the whole point of the field is to name a mode worth
// going back to. Whitelist is VALID_CAVEMAN_MODES minus 'off'.
function normalizeCavemanLastMode(value) {
  const mode = normalizeCavemanMode(value);
  if (mode === null || mode === 'off') return null;
  return mode;
}

function normalizeCavemanTracking(value) {
  if (typeof value !== 'string') return null;
  const tracking = value.trim().toLowerCase();
  if (!CAVEMAN_TRACKING_VALUES.includes(tracking)) return null;
  return tracking;
}

// Read this plugin's state. Never throws. Every field validates independently,
// so one bad value does not discard the other.
function readState() {
  const parsed = readJsonHardened(getStatePath(), MAX_STATE_BYTES);
  if (parsed === null) return { ...DEFAULT_STATE };
  const state = { ...DEFAULT_STATE };
  if (typeof parsed.ste === 'boolean') {
    state.ste = parsed.ste;
  }
  const mode = normalizeCavemanMode(parsed.caveman);
  if (mode !== null) {
    state.caveman = mode;
  }
  const lastMode = normalizeCavemanLastMode(parsed.cavemanLastMode);
  if (lastMode !== null) {
    state.cavemanLastMode = lastMode;
  }
  const tracking = normalizeCavemanTracking(parsed.cavemanTracking);
  if (tracking !== null) {
    state.cavemanTracking = tracking;
  }
  return state;
}

// Write this plugin's state, validating first so a caller cannot persist a
// value that readState would then reject. Returns true on success.
function writeState(state) {
  const out = {
    ste: typeof state.ste === 'boolean' ? state.ste : DEFAULT_STATE.ste,
    caveman: normalizeCavemanMode(state.caveman) || DEFAULT_STATE.caveman,
    cavemanLastMode: normalizeCavemanLastMode(state.cavemanLastMode) || DEFAULT_STATE.cavemanLastMode
  };
  // The default is not written. A file from a machine that never used the
  // switch then has the three keys that it always had.
  const tracking = normalizeCavemanTracking(state.cavemanTracking);
  if (tracking !== null && tracking !== DEFAULT_STATE.cavemanTracking) {
    out.cavemanTracking = tracking;
  }
  const written = writeFileHardened(getStatePath(), JSON.stringify(out, null, 2) + '\n');
  // The flag follows the state file. After a failed write the state is what
  // it was, so the flag stays what it was too.
  if (written) syncStatusFlag(out.ste);
  return written;
}

// Make the status flag match "active": write "on" when true, remove the file
// when false. Returns true when the flag matches afterwards. Never throws: a
// flag failure must never break a hook or the state write.
//
// The write uses writeFileHardened, so it refuses a symlink at the flag path
// and writes atomically at 0600. The removal unlinks only a regular file or a
// symlink (unlink removes the link, never its target). A directory or any
// other file type at the path is left alone.
function syncStatusFlag(active) {
  try {
    const flagPath = getStatusFlagPath();
    if (flagPath === null) return false;
    if (active === true) {
      if (readFileHardened(flagPath, 64) === STATUS_FLAG_ON) return true;
      return writeFileHardened(flagPath, STATUS_FLAG_ON);
    }
    const dir = path.dirname(flagPath);
    try {
      fs.lstatSync(dir);
    } catch (e) {
      return e.code === 'ENOENT';
    }
    const realDir = resolveDirIfSafe(dir);
    if (realDir === null) return false;
    const realPath = path.join(realDir, path.basename(flagPath));
    let st;
    try {
      st = fs.lstatSync(realPath);
    } catch (e) {
      return e.code === 'ENOENT';
    }
    if (!st.isFile() && !st.isSymbolicLink()) return false;
    fs.unlinkSync(realPath);
    return true;
  } catch (e) {
    return false;
  }
}

// caveman's own resolution order, mirrored: CAVEMAN_DEFAULT_MODE, then
// config.json defaultMode, then 'full'. Used only where caveman itself would
// use it — resolving a bare "activate caveman" with no explicit mode.
function readCavemanDefaultMode() {
  const envMode = normalizeCavemanMode(process.env.CAVEMAN_DEFAULT_MODE);
  if (envMode !== null) return envMode;
  const config = readJsonHardened(getCavemanConfigPath(), MAX_CAVEMAN_CONFIG_BYTES);
  if (config !== null) {
    const mode = normalizeCavemanMode(config.defaultMode);
    if (mode !== null) return mode;
  }
  return 'full';
}

// Persist a caveman mode into caveman's own config.json, merging so that every
// other key the user has set survives. This is the whole persistence mechanism
// for the caveman half: caveman-activate.js reads defaultMode at ITS
// SessionStart, so the value written here is what the next session starts in.
// Returns true on success.
function writeCavemanDefaultMode(mode) {
  const normalized = normalizeCavemanMode(mode);
  if (normalized === null) return false;
  const existing = readJsonHardened(getCavemanConfigPath(), MAX_CAVEMAN_CONFIG_BYTES) || {};
  const merged = { ...existing, defaultMode: normalized };
  return writeFileHardened(getCavemanConfigPath(), JSON.stringify(merged, null, 2) + '\n');
}

// --- Is caveman installed and enabled? -------------------------------------
//
// The caveman half of the bridge acts only when caveman can style a reply. It
// never trusts a prompt for that: the prompt patterns match ordinary sentences
// that only mention caveman. In the automatic setting it reads two records
// that Claude Code keeps for this user, and the user can overrule the answer
// with the "cavemanTracking" switch (isCavemanTracked).
//
// caveman has two install routes, and each leaves a record:
//
//   * The plugin. installed_plugins.json holds one entry for each plugin id
//     ("caveman@<marketplace>"), with a list of install records. The user
//     settings file turns an id on or off in "enabledPlugins".
//   * The standalone hooks. caveman's hooks/install.sh registers
//     caveman-activate.js and caveman-mode-tracker.js under "hooks" in the
//     user settings file.
//
// The rules of this code:
//
//   * It reads only files of the user: the install record and the user
//     settings file. It opens no settings file of a project and it does not
//     read CLAUDE_PROJECT_DIR. The environment variables of "Where the files
//     are" choose the two files, and a relative value there is ignored, so
//     no path is resolved against the working directory.
//   * It only reads, it opens no connection, and it starts no process.
//   * It fails closed. A file that is missing, or that is not a readable JSON
//     object within the size cap, gives the answer "not enabled".
//
// What it cannot see is every way to load caveman that leaves no user-scope
// record: an install of project or local scope, "enabledPlugins" in a project
// file, in managed settings or in a file given with --settings or --add-dir,
// and a caveman loaded with --plugin-dir, from a skills directory, from a seed
// directory, or synced from a claude.ai account. It also cannot see that a
// project or a managed setting turns a user-scope caveman off. The switch is
// the remedy for each of those.

function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

// Read one of Claude Code's JSON records. Returns the object, undefined when
// the file does not exist, or null when it exists but is not a readable JSON
// object within the size cap.
//
// The read is bounded by what arrives, not by the size that the file reports:
// a file can report size 0 and still yield data without end. The file is
// opened once, without blocking, and it must be a regular file. At most one
// byte more than the cap is read, and that extra byte means "over the cap".
//
// The path is checked before the open: an open has an effect on the other end
// of a FIFO or of a device, so only a path that leads to a regular file is
// opened. The check on the descriptor stays, because the file behind the path
// can change between the two calls.
//
// The open follows a symlink, unlike readFileHardened. A settings.json that is
// a symlink into a dotfiles repository is common, and nothing from these files
// goes into model context: the caller keeps one boolean.
function readClaudeRecord(filePath, maxBytes = MAX_CLAUDE_RECORD_BYTES) {
  if (typeof filePath !== 'string') return undefined;
  const O_NONBLOCK = typeof fs.constants.O_NONBLOCK === 'number' ? fs.constants.O_NONBLOCK : 0;
  let fd;
  try {
    if (!fs.statSync(filePath).isFile()) return null;
    fd = fs.openSync(filePath, fs.constants.O_RDONLY | O_NONBLOCK);
  } catch (e) {
    return e.code === 'ENOENT' || e.code === 'ENOTDIR' ? undefined : null;
  }
  try {
    if (!fs.fstatSync(fd).isFile()) return null;
    const buf = Buffer.allocUnsafe(maxBytes + 1);
    let length = 0;
    while (length < buf.length) {
      const got = fs.readSync(fd, buf, length, buf.length - length, null);
      if (got === 0) break;
      length += got;
    }
    if (length > maxBytes) return null;
    const raw = buf.toString('utf8', 0, length);
    // A byte order mark is not JSON, and an editor can leave one.
    const parsed = JSON.parse(raw.charCodeAt(0) === 0xFEFF ? raw.slice(1) : raw);
    return isPlainObject(parsed) ? parsed : null;
  } catch (e) {
    return null;
  } finally {
    try { fs.closeSync(fd); } catch (e) { /* nothing to do */ }
  }
}

// The marketplace of a caveman plugin id, or null when the id is not exactly
// "caveman@<marketplace>". The marketplace part must not be empty, and it
// holds no "@" and no white space, so a part that is only spaces is refused
// and so is a part with a space at either end.
function cavemanMarketplace(id) {
  const prefix = CAVEMAN_PLUGIN_NAME + '@';
  if (typeof id !== 'string' || !id.startsWith(prefix)) return null;
  const marketplace = id.slice(prefix.length);
  if (marketplace.trim() === '' || /[\s@]/.test(marketplace)) return null;
  return marketplace;
}

// True for an install record of user scope whose install path is an absolute
// path to a directory on disk. A relative install path is refused: it would be
// resolved against the working directory. A record of project or local scope
// does not count: whether Claude Code loads such a plugin depends on the
// project, which this module does not look at.
function isUserInstall(install) {
  if (!isPlainObject(install) || install.scope !== 'user') return false;
  if (absoluteOrNull(install.installPath) === null) return false;
  try {
    return fs.statSync(install.installPath).isDirectory();
  } catch (e) {
    return false;
  }
}

// The words of a command, for the plain case only: each word is a run of
// characters with no space and no quote, or one string in double or in single
// quotes. Returns null for anything else.
function plainWords(command) {
  const words = [];
  const word = /\s*(?:"([^"]*)"|'([^']*)'|([^\s"']+))(?=\s|$)/y;
  const text = command.trim();
  let end = 0;
  while (end < text.length) {
    word.lastIndex = end;
    const match = word.exec(text);
    if (match === null) return null;
    words.push(match[1] !== undefined ? match[1] : match[2] !== undefined ? match[2] : match[3]);
    end = word.lastIndex;
  }
  return words;
}

// The last component of a path. Both "/" and the backslash separate.
function lastComponent(filePath) {
  return filePath.split(/[\\/]/).pop();
}

// True when a hook entry is the one that caveman's installer writes for
// `fileName`: a command hook whose whole command is node and the path of that
// file. The command is compared as text. A command of any other shape (a
// comment, an echo, a pipeline, another runtime) does not count, also when it
// names the file.
//
// Only an absolute path counts, and only when a regular file is there. The
// installer writes absolute paths, and an entry that outlived its file is not
// an installed caveman. A path that is not absolute gives "no" with no file
// lookup, also when it starts with "~/", "$HOME/" or "${HOME}/": this module
// expands nothing and resolves nothing against the working directory.
function isStandaloneCavemanHook(hook, fileName) {
  if (!isPlainObject(hook) || typeof hook.command !== 'string') return false;
  if (hook.type !== undefined && hook.type !== 'command') return false;
  const words = plainWords(hook.command);
  if (words === null || words.length !== 2) return false;
  if (!/^node(?:\.exe)?$/i.test(lastComponent(words[0]))) return false;
  if (lastComponent(words[1]) !== fileName) return false;
  if (!path.isAbsolute(words[1])) return false;
  try {
    return fs.statSync(words[1]).isFile();
  } catch (e) {
    return false;
  }
}

// True when the settings register one of caveman's two hook files.
function hasStandaloneCavemanHooks(settings) {
  if (!isPlainObject(settings.hooks)) return false;
  return Object.entries(CAVEMAN_STANDALONE_HOOKS).some(([event, fileName]) => {
    const groups = settings.hooks[event];
    return Array.isArray(groups) && groups.some(
      (group) => isPlainObject(group) && Array.isArray(group.hooks) &&
        group.hooks.some((hook) => isStandaloneCavemanHook(hook, fileName))
    );
  });
}

// True when caveman is installed and enabled for this user. Never throws.
//
// The plugin counts when the user settings file sets a caveman id to true in
// "enabledPlugins" and the install record holds a user-scope install of that
// same id. The install record is read only when the settings name such an id.
function isCavemanEnabled() {
  try {
    const settings = readClaudeRecord(getUserSettingsPath());
    if (!settings) return false;
    if (hasStandaloneCavemanHooks(settings)) return true;

    const enabledPlugins = settings.enabledPlugins;
    if (!isPlainObject(enabledPlugins)) return false;
    const enabledIds = Object.keys(enabledPlugins).filter(
      (id) => cavemanMarketplace(id) !== null && enabledPlugins[id] === true
    );
    if (enabledIds.length === 0) return false;

    const record = readClaudeRecord(getInstalledPluginsPath());
    if (!record || !isPlainObject(record.plugins)) return false;
    return enabledIds.some((id) => {
      if (!Object.prototype.hasOwnProperty.call(record.plugins, id)) return false;
      const installs = record.plugins[id];
      return Array.isArray(installs) && installs.some(isUserInstall);
    });
  } catch (e) {
    return false;
  }
}

// Does the bridge track caveman? The user's switch decides first: "on" tracks
// caveman whatever the records say, and "off" never tracks it. "auto", the
// default, asks `detect`. `detect` is a function, so the records are read only
// when the switch leaves the answer to them.
function isCavemanTracked(state, detect = isCavemanEnabled) {
  if (state.cavemanTracking === 'on') return true;
  if (state.cavemanTracking === 'off') return false;
  return detect();
}

// The state that the bridge acts on and reports. state.json can hold a caveman
// mode from a time when caveman was tracked. While it is not tracked, no
// compressed style exists for the bridge, so that mode counts as "off". The
// file stays as it is.
//
// `tracked` is a function, and it is not called when the answer changes
// nothing: for a stored "off", and for a one-shot mode, which the bridge
// reports as no standing style in both cases.
function effectiveState(state, tracked = () => isCavemanTracked(state)) {
  if (state.caveman === 'off' || INDEPENDENT_CAVEMAN_MODES.has(state.caveman) || tracked()) {
    return state;
  }
  return { ...state, caveman: 'off' };
}

module.exports = {
  CAVEMAN_PLUGIN_NAME,
  CAVEMAN_STANDALONE_HOOKS,
  CAVEMAN_TRACKING_VALUES,
  DEFAULT_STATE,
  INDEPENDENT_CAVEMAN_MODES,
  MAX_CAVEMAN_CONFIG_BYTES,
  MAX_CLAUDE_RECORD_BYTES,
  MAX_STATE_BYTES,
  STATUS_FLAG_NAME,
  STATUS_FLAG_ON,
  VALID_CAVEMAN_MODES,
  absoluteOrNull,
  effectiveState,
  getCavemanConfigDir,
  getCavemanConfigPath,
  getClaudeConfigDir,
  getConfigDir,
  getInstalledPluginsPath,
  getPluginsRoot,
  getStatePath,
  getStatusFlagPath,
  getUserSettingsPath,
  homeDir,
  isCavemanEnabled,
  isCavemanTracked,
  normalizeCavemanLastMode,
  normalizeCavemanMode,
  normalizeCavemanTracking,
  readClaudeRecord,
  resolveWritableDir,
  readCavemanDefaultMode,
  readFileHardened,
  readJsonHardened,
  readState,
  syncStatusFlag,
  writeCavemanDefaultMode,
  writeFileHardened,
  writeState
};
