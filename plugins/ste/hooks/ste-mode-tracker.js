#!/usr/bin/env node
// ste — UserPromptSubmit hook.
//
// Two jobs:
//
//   1. Own the /ste:ste command. `/ste:ste on`, `/ste:ste off`, `/ste:ste status`
//      and `/ste:ste caveman auto|on|off`
//      update this plugin's state file and confirm through additionalContext. On
//      `/ste:ste on` it
//      re-injects the full ruleset so the change takes effect on this turn
//      instead of the next session.
//
//   2. Watch for caveman mode changes and persist them. The prompt patterns
//      below are copied from caveman's own hooks/caveman-mode-tracker.js
//      (@ ef6050c5e184) so both plugins agree on what a given sentence means.
//      caveman writes a session flag file; this hook writes "defaultMode" into
//      caveman's config.json instead, which is what caveman-activate.js reads
//      at ITS SessionStart. That, and not hook ordering, is why the setting
//      survives into the next session. This hook never touches caveman's flag
//      file: caveman's own tracker owns that for the current session.
//
// Three rules bound the blast radius of that second job:
//
//   * When "ste" is false the second job does not run. The hook does not look
//     for caveman commands, and it writes neither file. "/ste off" means off.
//     The /ste commands of the first job still work: "/ste on" must, and
//     "/ste status" and "/ste caveman auto|on|off" read and write as always.
//   * When the bridge does not track caveman, the second job does not run.
//     The patterns match ordinary sentences that only mention caveman ("does
//     caveman have a mode for commits?"), and on a machine without caveman
//     such a sentence must not store a mode. So the answer never comes from
//     such a sentence. It comes from Claude Code's records for this user
//     (ste-config.js isCavemanEnabled), or from the user's own switch,
//     "/ste caveman auto|on|off", which only that exact command changes. A
//     mode that state.json already holds is then reported as "off".
//   * Writing caveman's config.json changes the default of EVERY later session,
//     so only an unambiguous instruction earns a write: "/caveman <mode>",
//     "/caveman off", or a deactivation phrase that is the whole prompt or a
//     sentence of its own. Everything caveman treats as a session-only toggle
//     ("normal mode", "stop caveman" buried inside a longer sentence) stays
//     session-only here too: this hook then writes nothing to either file.
//
// Always exits 0. Never blocks a prompt. Node standard library only, no
// network, no child processes.

const {
  CAVEMAN_TRACKING_VALUES,
  DEFAULT_STATE,
  INDEPENDENT_CAVEMAN_MODES,
  VALID_CAVEMAN_MODES,
  effectiveState,
  isCavemanEnabled,
  isCavemanTracked,
  readCavemanDefaultMode,
  readState,
  writeCavemanDefaultMode,
  writeState
} = require('./ste-config');
const { buildContext, pluginRoot, readPrompt, MAX_CHARS } = require('./ste-activate');

// /ste, /ste:ste (plugin-qualified form), with an optional argument and an
// optional tail. The tail is captured rather than left to fail the match, so
// "/ste on junk" is a recognised command with junk after it instead of a
// prompt this hook silently ignores.
const STE_COMMAND_RE = /^\/ste(?::ste)?(?:\s+(\S+)(?:\s+(.*?))?)?\s*$/;

// The one form that changes the tracking switch, matched against the whole
// prompt in lower case after spaces and tabs are removed from its two ends:
// the command, the word, and exactly one value, on one line, with spaces or
// tabs between them and nothing after the value. STE_COMMAND_RE above is too
// loose for a setting that changes what later prompts can do: its \s matches
// a line break and a no-break space, and it accepts a tail.
const CAVEMAN_SWITCH_RE = /^\/ste(?::ste)?[ \t]+caveman[ \t]+(auto|on|off)$/;

// A prompt that starts like the switch command: the command, white space of
// any kind, and the word. Such a prompt gets a reply, and only the exact form
// above changes anything. It is matched against the trimmed prompt in lower
// case, and it also takes the prompts that STE_COMMAND_RE refuses because a
// second line follows.
const CAVEMAN_SWITCH_NEAR_RE = /^\/ste(?::ste)?\s+caveman(?:\s|$)/;

// The exact command is short. A prompt that is longer than this after the
// trim is never the exact command, so CAVEMAN_SWITCH_RE never runs on a long
// run of separators, where its cost grows with the square of the length.
const MAX_SWITCH_COMMAND_CHARS = 200;

// The text without the spaces and tabs at its two ends. One pass over the
// text: a regular expression for the same job takes time that grows with the
// square of a long run of separators inside the text.
function trimSpacesAndTabs(text) {
  let start = 0;
  let end = text.length;
  while (start < end && (text[start] === ' ' || text[start] === '\t')) start += 1;
  while (end > start && (text[end - 1] === ' ' || text[end - 1] === '\t')) end -= 1;
  return text.slice(start, end);
}

// The value that a prompt sets the switch to, or null. Letter case does not
// count, as it does not for "/ste on" and "/ste off".
function cavemanSwitchFrom(prompt) {
  if (typeof prompt !== 'string') return null;
  const command = trimSpacesAndTabs(prompt);
  if (command.length > MAX_SWITCH_COMMAND_CHARS) return null;
  const match = CAVEMAN_SWITCH_RE.exec(command.toLowerCase());
  return match === null ? null : match[1];
}

// caveman's stats command. It must never change a mode — caveman's own tracker
// returns before its mode parsing for this, and so does this one.
const CAVEMAN_STATS_RE = /^\/caveman(?::caveman)?-stats(?:\s+(.*))?$/;

// Copied verbatim from caveman-mode-tracker.js.
// MIT, Copyright (c) 2026 Julius Brussee: see ../vendor/LICENSE.caveman-MIT.
// CAVEMAN_STATS_RE above is from the same file. ../UPSTREAM.md lists every part.
const CAVEMAN_ACTIVATE_RE_A = /\b(activate|enable|turn on|start|talk like)\b.*\bcaveman\b/i;
const CAVEMAN_ACTIVATE_RE_B = /\bcaveman\b.*\b(mode|activate|enable|turn on|start)\b/i;
const CAVEMAN_NEGATION_RE = /\b(stop|disable|turn off|deactivate)\b/i;
const CAVEMAN_DEACTIVATE_RE_A = /\b(stop|disable|deactivate|turn off)\b.*\bcaveman\b/i;
const CAVEMAN_DEACTIVATE_RE_B = /\bcaveman\b.*\b(stop|disable|deactivate|turn off)\b/i;
const CAVEMAN_NORMAL_MODE_RE = /\bnormal mode\b/i;

// Explicit, persistent deactivation.
//
// caveman deletes its session flag for any of the patterns above, wherever they
// appear in a sentence. Deleting a flag costs one session; writing
// "defaultMode": "off" costs every session until someone changes it back. So a
// write needs the stronger signal: the deactivation must be the ENTIRE trimmed
// prompt, or one whole sentence of it — nothing else in that sentence except
// leading politeness ("please", "ok,") and a trailing "now"/"please"/"thanks".
//
// Decided cases, all covered by tests:
//   "stop caveman"                              -> persists off (whole prompt)
//   "please stop caveman now"                   -> persists off (politeness only)
//   "turn off caveman. now fix the test."       -> persists off (own sentence)
//   "ok, please stop caveman and answer normally" -> session only (extra clause)
//   "can you disable caveman for this file?"    -> session only (extra clause)
//   "normal mode" / "put it in normal mode"     -> session only, always
const CAVEMAN_STOP_SENTENCE_RE = new RegExp(
  '^(?:please|ok|okay|hey|yo)?[,!]?\\s*' +
  '(?:please[,]?\\s+)?' +
  '(?:(?:stop|disable|deactivate|turn\\s+off)\\s+caveman|caveman[,]?\\s+(?:stop|disable|deactivate|off|turn\\s+off))' +
  '(?:\\s+mode)?' +
  '(?:[,]?\\s+(?:now|please|thanks|thank\\s+you))*' +
  '[.!]?$',
  'i'
);

// Sentence boundaries for the rule above. Newlines count: a deactivation on its
// own line is as unambiguous as one ended with a full stop.
const SENTENCE_SPLIT_RE = /[.!?;\n]+/;

// Quoted text is not an instruction. Asking about the phrase — pasting it in a
// fenced block, or naming it in backticks while writing docs — must never write
// "defaultMode": "off". Both spans are removed before the check below, so only
// what the user is actually saying is matched:
//   "how do I\n```\nstop caveman\n```\nin the docs?"  -> no write
//   "run `stop caveman`"                             -> no write
//   "stop caveman"                                   -> writes, as before
// An unclosed fence runs to the end of the prompt: half a code block is still
// quoting, not commanding. Each span becomes a newline rather than nothing, so a
// removed span is a sentence boundary and a stop phrase can never be assembled
// out of the text on either side of it.
const FENCED_BLOCK_RE = /```[\s\S]*?(?:```|$)/g;
const INLINE_CODE_RE = /`[^`\n]*`/g;

function stripCodeSpans(prompt) {
  return prompt.replace(FENCED_BLOCK_RE, '\n').replace(INLINE_CODE_RE, '\n');
}

function isExplicitStop(prompt) {
  const whole = stripCodeSpans(prompt).trim();
  if (CAVEMAN_STOP_SENTENCE_RE.test(whole)) return true;
  return whole
    .split(SENTENCE_SPLIT_RE)
    .some((sentence) => sentence.trim() !== '' && CAVEMAN_STOP_SENTENCE_RE.test(sentence.trim()));
}

const STE_OFF_MESSAGE =
  'STE-BRIDGE OFF. Simple Technical English is no longer enforced. The setting is saved and applies to later sessions until "/ste on".';

// Bare "/caveman" or "activate caveman" while caveman's stored default is off.
// caveman's own tracker resolves the default, gets "off", and writes no flag —
// the command silently does nothing. One line explains it and names the way out.
const cavemanOffHint = (lastMode) =>
  `STE-BRIDGE: caveman default is off; run /caveman <mode> (full|lite|ultra) — ste will remember it. Last mode you chose: ${lastMode}.`;

// One line, per turn, when both styles are live. caveman's own tracker already
// reinforces caveman every turn; this only adds the half caveman cannot state.
const precedenceLine = (mode) =>
  `STE-BRIDGE: caveman (${mode}) is the default style. On the turns caveman itself says to drop compression — security warnings, irreversible actions, multi-step sequences, ambiguity, or the user asking to clarify — write Simple Technical English instead of unrestricted normal English: full grammar, articles and "that" kept, no contractions, active voice, modals can/will/must only.`;

// The reply to "/ste caveman auto|on|off". `detected` is asked only for
// "auto", the one value that leaves the answer to the records.
const TRACKING_SAVED = 'The setting is saved and applies to later sessions.';

// The first line of the reply to a prompt that starts like the switch command
// and is not the exact form. The status follows it.
const SWITCH_UNCHANGED_MESSAGE = 'STE-BRIDGE: the caveman tracking switch did not change. Only the exact command changes it: "/ste caveman auto", "/ste caveman on" or "/ste caveman off", on one line, with nothing after the value and at most 200 characters.';

// The reply when a /ste command could not write the state file. It takes the
// place of the confirmation, so the reply never says "saved" for a setting
// that the next prompt will not find.
const writeFailedMessage = (command, kept) =>
  `STE-BRIDGE: the state file could not be written, so "${command}" did not take effect. ${kept} Say that in one line, then answer normally.`;
// `changed` is false when the command asks for the value that the switch
// already has. Nothing is written then, so the reply says "already" and does
// not say "saved": the state file can be missing or impossible to write.
const TRACKING_UNCHANGED = 'Nothing changed.';
function trackingMessage(value, detected, changed = true) {
  const is = changed ? 'is' : 'is already';
  const end = changed ? TRACKING_SAVED : TRACKING_UNCHANGED;
  if (value === 'on') {
    return `STE-BRIDGE: caveman tracking ${is} on. The bridge tracks caveman commands whether or not it finds caveman on this machine. ${end}`;
  }
  if (value === 'off') {
    return `STE-BRIDGE: caveman tracking ${is} off. The bridge ignores caveman commands and reports caveman as off. ${end}`;
  }
  return `STE-BRIDGE: caveman tracking ${is} automatic. The bridge tracks caveman only while it finds caveman installed and enabled for this user. It ${detected() ? 'finds' : 'does not find'} caveman now. ${end}`;
}

// `detected` says whether the records show caveman as installed and enabled
// for this user. While the bridge does not track caveman, the report says
// "off" and does not name the mode that the state holds.
function statusMessage(state, detected = false) {
  const full = { ...DEFAULT_STATE, ...state };
  const caveman = isCavemanTracked(full, () => detected) ? full.caveman : 'off';
  return [
    'STE-BRIDGE STATUS.',
    `ste: ${full.ste ? 'on' : 'off'}`,
    `caveman: ${caveman}`,
    `caveman tracking: ${full.cavemanTracking}`,
    detected
      ? 'caveman detected: yes'
      : 'caveman detected: no (not installed or not enabled for this user; "/ste caveman on" tracks it anyway)',
    full.ste && caveman !== 'off' && !INDEPENDENT_CAVEMAN_MODES.has(caveman)
      ? 'Both are on, so caveman wins for ordinary turns and STE wins on the turns caveman drops compression.'
      : full.ste
        ? 'STE is the sole style; caveman is not styling replies.'
        : 'STE is off; this plugin adds no style instruction.'
  ].join('\n');
}

// Resolve what a prompt asks of caveman, mirroring caveman's own order:
// natural-language activation, then slash commands, then deactivation.
//
// Returns { mode, persistState, persistCaveman, hint }:
//   mode          the mode caveman will be in for this turn, or null for no
//                 change. This is what caveman's own tracker would conclude.
//   persistState  record `mode` in this plugin's state.json.
//   persistCaveman write `mode` as caveman's defaultMode, changing every later
//                 session. Explicit forms only — see CAVEMAN_STOP_SENTENCE_RE.
//   hint          the user asked for caveman without naming a mode while the
//                 stored default is "off", which caveman's own tracker turns
//                 into a no-op. Say so.
function cavemanIntentFrom(prompt) {
  let mode = null;
  let persistState = false;
  let persistCaveman = false;
  let hint = false;
  // A "/caveman <mode>" command is already explicit and already decided. The
  // deactivation pass below must not downgrade it: "/caveman stop" matches
  // caveman's own deactivation regex, and it is a command, not a sentence.
  let slashExplicit = false;

  if ((CAVEMAN_ACTIVATE_RE_A.test(prompt) || CAVEMAN_ACTIVATE_RE_B.test(prompt)) &&
      !CAVEMAN_NEGATION_RE.test(prompt)) {
    const resolved = readCavemanDefaultMode();
    if (resolved === 'off') {
      // caveman's tracker resolves the default, sees "off", and writes no flag.
      // Nothing happens, and nothing on screen says why. This is that line.
      hint = true;
    } else {
      // Activation without a named mode: record what caveman is doing this
      // session, but do not rewrite caveman's own default.
      mode = resolved;
      persistState = true;
    }
  }

  if (prompt.startsWith('/caveman')) {
    const parts = prompt.split(/\s+/);
    const cmd = parts[0];
    const arg = parts[1] || '';
    if (cmd === '/caveman' || cmd === '/caveman:caveman') {
      if (!arg) {
        const resolved = readCavemanDefaultMode();
        if (resolved === 'off') {
          hint = true;
          mode = null;
          persistState = false;
        } else {
          mode = resolved;
          persistState = true;
          persistCaveman = false;
        }
      } else {
        let explicit = null;
        if (arg === 'off' || arg === 'stop' || arg === 'disable') {
          explicit = 'off';
        } else if (arg === 'wenyan-full') {
          // caveman's canonical alias — its config stores this as 'wenyan'.
          explicit = 'wenyan';
        } else if (VALID_CAVEMAN_MODES.includes(arg) && !INDEPENDENT_CAVEMAN_MODES.has(arg)) {
          explicit = arg;
        }
        // Unknown argument: leave the mode alone rather than overwrite silently.
        if (explicit !== null) {
          mode = explicit;
          persistState = true;
          persistCaveman = true;
          hint = false;
          slashExplicit = true;
        }
      }
    }
    // /caveman-commit, /caveman-review, /caveman-compress are one-shot modes
    // with their own skills. caveman keeps them in its session flag only, never
    // in config.json, so persisting one here would wrongly make it the default
    // style of every later session. Ignored on purpose.
  }

  if (!slashExplicit &&
      (CAVEMAN_DEACTIVATE_RE_A.test(prompt) ||
       CAVEMAN_DEACTIVATE_RE_B.test(prompt) ||
       CAVEMAN_NORMAL_MODE_RE.test(prompt))) {
    mode = 'off';
    hint = false;
    // "normal mode" never names caveman, so it can never satisfy
    // CAVEMAN_STOP_SENTENCE_RE: it is always session-only, exactly as it is for
    // caveman itself, which deletes its flag and leaves its default alone.
    const explicit = isExplicitStop(prompt);
    persistState = explicit;
    persistCaveman = explicit;
  }

  return { mode, persistState, persistCaveman, hint };
}

// Backwards-compatible view: just the mode caveman would land in this turn.
function cavemanModeFrom(prompt) {
  return cavemanIntentFrom(prompt).mode;
}

// Decision function:
//   (prompt, currentState, cavemanDetected) ->
//     { state, context, persistState, persistCaveman, writeFailedContext }
//
// A prompt that is not a string is no command and no sentence: it counts as an
// empty prompt.
//
// `cavemanDetected` says whether the records show caveman as installed and
// enabled for this user. Leave it out and the function asks isCavemanEnabled,
// at most once, and only on a path where an outcome depends on the answer.
//
// `context` is the text to inject, or '' for nothing. `persistState` means
// "write state.json"; `persistCaveman` means "write caveman's defaultMode".
// Both are explicit rather than inferred from a diff, because a session-only
// toggle changes `state` for this turn while writing nothing at all.
// `writeFailedContext` is there for a /ste command that writes the state: it
// is the text to inject in place of `context` when that write fails.
//
// It performs no writes itself. It reads this plugin's own bundled prompt file
// on the `/ste:ste on` path, caveman's config through cavemanIntentFrom, and
// Claude Code's records through isCavemanEnabled. The tests drive every branch
// through this function.
function decide(prompt, state, cavemanDetected) {
  let detected = cavemanDetected;
  const cavemanIsDetected = () => {
    if (typeof detected !== 'boolean') detected = isCavemanEnabled();
    return detected;
  };
  const raw = typeof prompt === 'string' ? prompt : '';
  const text = raw.trim().toLowerCase();
  // Fill any field a caller left out (the tests pass partial states), so every
  // comparison below has something real on both sides.
  const current = { ...DEFAULT_STATE, ...state };
  const next = { ...current };

  if (CAVEMAN_SWITCH_NEAR_RE.test(text)) {
    // "/ste caveman auto|on|off": the user's switch for the caveman half.
    // Only the exact form changes it (cavemanSwitchFrom). Every other prompt
    // that starts like the command changes nothing: a tail after the value, a
    // second value, a line break, another separator. It gets the status, with
    // one line in front that shows the exact form.
    const value = cavemanSwitchFrom(raw);
    if (value !== null && CAVEMAN_TRACKING_VALUES.includes(value)) {
      next.cavemanTracking = value;
      const changed = next.cavemanTracking !== current.cavemanTracking;
      return {
        state: next,
        context: trackingMessage(value, cavemanIsDetected, changed),
        persistState: changed,
        persistCaveman: false,
        writeFailedContext: writeFailedMessage(`/ste caveman ${value}`, `caveman tracking is still ${current.cavemanTracking}.`)
      };
    }
    return {
      state,
      context: SWITCH_UNCHANGED_MESSAGE + '\n' + statusMessage(current, cavemanIsDetected()),
      persistState: false,
      persistCaveman: false
    };
  }

  const steMatch = STE_COMMAND_RE.exec(text);
  if (steMatch) {
    const arg = steMatch[1] || 'status';
    const tail = (steMatch[2] || '').trim();
    // Extra words after a good argument are ignored, but never in silence: the
    // command still runs and the reply names what was dropped.
    const tailNote = tail ? `STE-BRIDGE: ignored extra arguments after "/ste ${arg}": "${tail}".\n` : '';

    if (arg === 'on') {
      next.ste = true;
      const shown = effectiveState(next, () => isCavemanTracked(next, cavemanIsDetected));
      const injected = buildContext(shown, readPrompt(pluginRoot()));
      const confirmation = tailNote + 'STE-BRIDGE ON. The setting is saved and applies to later sessions. Acknowledge in one line, then answer normally.\n\n';
      const combined = confirmation + injected;
      return {
        state: next,
        context: combined.length <= MAX_CHARS ? combined : confirmation.trim(),
        persistState: next.ste !== current.ste,
        persistCaveman: false,
        writeFailedContext: writeFailedMessage('/ste on', 'The bridge is still off.')
      };
    }
    if (arg === 'off') {
      next.ste = false;
      return {
        state: next,
        context: tailNote + STE_OFF_MESSAGE,
        persistState: next.ste !== current.ste,
        persistCaveman: false,
        writeFailedContext: writeFailedMessage('/ste off', 'The bridge is still on.')
      };
    }
    // Anything else, including a bare /ste and an unknown argument, reports
    // rather than changes. A typo must not silently flip the style.
    return {
      state,
      context: tailNote + statusMessage(current, cavemanIsDetected()),
      persistState: false,
      persistCaveman: false
    };
  }

  // "/ste off" means off: no caveman parsing, no reads of caveman's config, no
  // writes to either file. Everything below this line is gated on it.
  if (!current.ste) {
    return { state, context: '', persistState: false, persistCaveman: false };
  }

  // No standing caveman mode is stored, and the prompt names neither caveman
  // nor "normal mode": no pattern below can match, so there is nothing to
  // track and nothing to say. Whether the bridge tracks caveman changes no
  // outcome here, so the records are not read.
  const standing = current.caveman !== 'off' && !INDEPENDENT_CAVEMAN_MODES.has(current.caveman);
  if (!standing && !text.includes('caveman') && !CAVEMAN_NORMAL_MODE_RE.test(text)) {
    return { state: next, context: '', persistState: false, persistCaveman: false };
  }

  // The bridge does not track caveman: the switch is "off", or it is "auto"
  // and caveman is not installed and enabled for this user. There is no mode
  // to track and no compressed style to yield to. Parse no caveman command,
  // write to neither file, and say nothing, whatever the prompt says and
  // whatever mode the state holds from an earlier time.
  if (!isCavemanTracked(current, cavemanIsDetected)) {
    return { state, context: '', persistState: false, persistCaveman: false };
  }

  // caveman's stats command blocks the prompt in caveman's own hook and never
  // touches a mode. Change nothing and say nothing.
  if (CAVEMAN_STATS_RE.test(text)) {
    return { state, context: '', persistState: false, persistCaveman: false };
  }

  const intent = cavemanIntentFrom(text);
  let persistState = false;

  if (intent.mode !== null) {
    // `next.caveman` always reflects this turn, so the context below is right
    // even when nothing is written.
    next.caveman = intent.mode;
    if (intent.persistState && intent.mode !== current.caveman) {
      persistState = true;
    }
    if (intent.persistCaveman && intent.mode !== 'off' &&
        intent.mode !== current.cavemanLastMode &&
        !INDEPENDENT_CAVEMAN_MODES.has(intent.mode)) {
      next.cavemanLastMode = intent.mode;
      persistState = true;
    }
  }

  if (intent.hint) {
    return {
      state: next,
      context: cavemanOffHint(next.cavemanLastMode),
      persistState,
      persistCaveman: intent.persistCaveman
    };
  }
  if (next.caveman === 'off' || INDEPENDENT_CAVEMAN_MODES.has(next.caveman)) {
    // STE alone. SessionStart already injected the full ruleset; repeating it
    // every turn would cost more than it buys.
    return { state: next, context: '', persistState, persistCaveman: intent.persistCaveman };
  }
  return {
    state: next,
    context: precedenceLine(next.caveman),
    persistState,
    persistCaveman: intent.persistCaveman
  };
}

function emit(context) {
  if (!context) return;
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: 'UserPromptSubmit',
      additionalContext: context
    }
  }));
}

function main() {
  let input = '';
  process.stdin.on('data', (chunk) => { input += chunk; });
  process.stdin.on('end', () => {
    try {
      const data = JSON.parse(input);
      const before = readState();
      const { state, context, persistState, persistCaveman, writeFailedContext } = decide(data.prompt, before);
      let reply = context;
      if (persistState && !writeState(state) && writeFailedContext) {
        // A /ste command whose write failed: say so in place of "saved".
        reply = writeFailedContext;
      }
      if (persistCaveman) {
        // Persist for caveman's next SessionStart. Merges, so any other key in
        // caveman's config.json survives. Reached only for an explicit command
        // or an explicit deactivation sentence, and never while ste is off.
        writeCavemanDefaultMode(state.caveman);
      }
      emit(reply);
    } catch (e) {
      // Silent fail: a style hook must never break a turn.
    }
  });
}

if (require.main === module) {
  main();
}

module.exports = {
  CAVEMAN_STATS_RE,
  CAVEMAN_STOP_SENTENCE_RE,
  CAVEMAN_SWITCH_NEAR_RE,
  CAVEMAN_SWITCH_RE,
  MAX_SWITCH_COMMAND_CHARS,
  STE_COMMAND_RE,
  STE_OFF_MESSAGE,
  SWITCH_UNCHANGED_MESSAGE,
  cavemanIntentFrom,
  cavemanModeFrom,
  cavemanOffHint,
  cavemanSwitchFrom,
  decide,
  isExplicitStop,
  precedenceLine,
  statusMessage,
  trackingMessage,
  writeFailedMessage
};
