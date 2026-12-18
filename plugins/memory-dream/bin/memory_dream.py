#!/usr/bin/env python3
"""memory-dream: propose clean-ups of a Claude Code memory folder, apply only ticked items.

Subcommands:
  locate     print the memory folder for a project directory
  scan       read-only inventory of a memory folder (JSON on stdout)
  render     turn a payload JSON into a Markdown proposal with checkboxes
  apply      apply the ticked items of a proposal (snapshot first, never rm)
  rollback   restore the memory folder from a snapshot
  list       list proposals and snapshots for a memory folder

Standard library only. No network access of any kind.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import secretscan  # noqa: E402

INDEX = "MEMORY.md"
BUILTIN_LOCK = ".consolidate-lock"
DEFAULT_LOCK_MAX_AGE_S = 3600
OWN_LOCK_STALE_S = 3600
OPS = ("merge", "rewrite", "archive")
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]*\.md$")
TICK = re.compile(r"^- \[([ xX])\] apply (D[0-9]+)\s*$")
HEADING = re.compile(r"^### (D[0-9]+) · ")
PREVIEW = re.compile(r"^<details><summary>New content of ")
TILDE_FENCE = re.compile(r"^(~{4,})")
RELATIVE_DATE = re.compile(
    r"(?i)\b(yesterday|today|tomorrow|tonight|last week|this week|next week|last month|"
    r"recently|currently|right now|at the moment|still running|for now|these days)\b"
)
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INVALID = 2
EXIT_LOCKED = 3
EXIT_PARTIAL = 4


class DreamError(Exception):
    def __init__(self, message, code=EXIT_ERROR):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- paths


def utcnow():
    return dt.datetime.now(dt.timezone.utc)


def stamp(t=None):
    return (t or utcnow()).strftime("%Y%m%dT%H%M%SZ")


def claude_home():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def dream_home():
    env = os.environ.get("MEMORY_DREAM_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(claude_home(), "memory-dream")


def folder_key(memdir):
    """A stable, readable state-folder name for one memory folder."""
    real = os.path.realpath(memdir)
    base = os.path.basename(real)
    parent = os.path.basename(os.path.dirname(real))
    name = parent if base == "memory" and parent else base
    name = re.sub(r"[^A-Za-z0-9._\-]", "-", name)[-80:] or "memory"
    return name + "-" + hashlib.sha256(real.encode()).hexdigest()[:8]


def state_dir(memdir):
    return os.path.join(dream_home(), folder_key(memdir))


def proposals_dir(memdir):
    return os.path.join(state_dir(memdir), "proposals")


def project_root(start):
    """The main repository root (shared by all worktrees), else the directory itself."""
    start = os.path.abspath(start)
    try:
        out = subprocess.run(
            ["git", "-C", start, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0:
            common = out.stdout.strip()
            if os.path.basename(common) == ".git":
                return os.path.dirname(common)
        out = subprocess.run(
            ["git", "-C", start, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return start


def configured_memory_dir():
    """autoMemoryDirectory from the user settings, when set."""
    path = os.path.join(claude_home(), "settings.json")
    try:
        with open(path, encoding="utf-8") as fh:
            value = json.load(fh).get("autoMemoryDirectory")
    except (OSError, ValueError, AttributeError):
        return None
    if isinstance(value, str) and value.strip():
        return os.path.abspath(os.path.expanduser(value.strip()))
    return None


def locate(project_dir):
    configured = configured_memory_dir()
    if configured:
        return configured, "autoMemoryDirectory"
    root = project_root(project_dir)
    slug = re.sub(r"[^A-Za-z0-9]", "-", root)
    return os.path.join(claude_home(), "projects", slug, "memory"), "project:" + root


def resolve_memdir(args):
    if getattr(args, "memory_dir", None):
        memdir = os.path.abspath(os.path.expanduser(args.memory_dir))
    else:
        memdir, _ = locate(getattr(args, "project", None) or os.getcwd())
    if not os.path.isdir(memdir):
        raise DreamError("memory folder not found: " + memdir, EXIT_INVALID)
    return memdir


def safe_path(memdir, name):
    """Join a bare file name onto the memory folder, refusing anything else."""
    if not isinstance(name, str) or not SAFE_NAME.match(name):
        raise DreamError("not a bare .md file name: %r" % (name,), EXIT_INVALID)
    path = os.path.join(memdir, name)
    if os.path.dirname(os.path.abspath(path)) != os.path.abspath(memdir):
        raise DreamError("path leaves the memory folder: %r" % (name,), EXIT_INVALID)
    if os.path.islink(path):
        raise DreamError("refusing a symlink: %r" % (name,), EXIT_INVALID)
    return path


# --------------------------------------------------------------------------- locks


def builtin_lock_state(memdir):
    """State of Claude Code's own consolidation lock in the memory folder."""
    try:
        max_age = int(os.environ.get("MEMORY_DREAM_LOCK_MAX_AGE", DEFAULT_LOCK_MAX_AGE_S))
    except ValueError:
        max_age = DEFAULT_LOCK_MAX_AGE_S
    newest = None
    for name in os.listdir(memdir):
        if name == BUILTIN_LOCK or name.startswith(BUILTIN_LOCK + ".tmp"):
            try:
                mtime = os.stat(os.path.join(memdir, name)).st_mtime
            except OSError:
                continue
            newest = mtime if newest is None else max(newest, mtime)
    if newest is None:
        return {"present": False, "fresh": False, "max_age_s": max_age}
    age = max(0, int(time.time() - newest))
    return {"present": True, "fresh": age < max_age, "age_s": age, "max_age_s": max_age}


def refuse_if_locked(memdir):
    lock = builtin_lock_state(memdir)
    if lock["fresh"]:
        raise DreamError(
            "Claude Code's own memory consolidation holds %s (%ss old, fresh under %ss). "
            "Try again after it finishes." % (BUILTIN_LOCK, lock["age_s"], lock["max_age_s"]),
            EXIT_LOCKED,
        )
    return lock


class OwnLock:
    """Exclusive lock for apply and rollback, kept in the state folder, not the memory folder."""

    def __init__(self, memdir):
        self.path = os.path.join(state_dir(memdir), ".lock")

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w") as fh:
                    fh.write(str(os.getpid()))
                return self
            except FileExistsError:
                try:
                    age = time.time() - os.stat(self.path).st_mtime
                except FileNotFoundError:
                    continue
                if age < OWN_LOCK_STALE_S:
                    raise DreamError("another memory-dream apply or rollback is running", EXIT_LOCKED)
                os.unlink(self.path)  # our own stale lock file, never a memory file
        raise DreamError("could not take the memory-dream lock", EXIT_LOCKED)

    def __exit__(self, *exc):
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass


# --------------------------------------------------------------------------- files


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read().replace("\r\n", "\n")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write(path, text):
    data = text.encode("utf-8")  # fails before any file is opened
    tmp = os.path.join(os.path.dirname(path), ".memory-dream-%d.tmp" % os.getpid())
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)  # our own temporary file, never a memory file
        raise


def parse_frontmatter(text):
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end < 0:
        return None
    fm = {}
    section = None
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        m = re.match(r"^(\s*)([A-Za-z_][A-Za-z0-9_\-]*):\s*(.*)$", line)
        if not m:
            continue
        indent, key, value = m.groups()
        value = value.strip().strip("\"'")
        if indent:
            if section:
                fm[section + "." + key] = value
        else:
            section = key if not value else None
            fm[key] = value
    return fm


def fact_files(memdir):
    names, skipped = [], []
    for name in sorted(os.listdir(memdir)):
        path = os.path.join(memdir, name)
        if name == INDEX or name.startswith("."):
            continue
        if os.path.islink(path):
            skipped.append({"name": name, "reason": "symlink"})
        elif os.path.isdir(path):
            skipped.append({"name": name, "reason": "directory"})
        elif name.endswith(".md"):
            names.append(name)
    return names, skipped


def index_links(index_text):
    out = []
    for lineno, line in enumerate(index_text.splitlines(), start=1):
        for title, target in LINK.findall(line):
            target = link_target(target)
            out.append({"line": lineno, "title": title, "target": target})
    return out


# --------------------------------------------------------------------------- scan


def cmd_locate(args):
    memdir, source = locate(args.project or os.getcwd())
    print(json.dumps({"memory_dir": memdir, "exists": os.path.isdir(memdir), "source": source,
                      "state_dir": state_dir(memdir)}, indent=2))
    return EXIT_OK


def scan(memdir, remember=None):
    names, skipped = fact_files(memdir)
    index_path = os.path.join(memdir, INDEX)
    index_text = read_text(index_path) if os.path.isfile(index_path) else ""
    links = index_links(index_text)
    linked = {l["target"] for l in links}
    files, scan_hits, relative, by_desc = [], [], [], {}
    for name in names:
        path = os.path.join(memdir, name)
        text = read_text(path)
        fm = parse_frontmatter(text) or {}
        st = os.stat(path)
        files.append({
            "name": name,
            "fm_name": fm.get("name"),
            "description": fm.get("description"),
            "type": fm.get("metadata.type") or fm.get("type"),
            "modified": fm.get("modified"),
            "frontmatter_ok": bool(fm.get("name") and fm.get("description")),
            "name_matches_file": fm.get("name") == name[:-3],
            "lines": text.count("\n") + (0 if text.endswith("\n") or not text else 1),
            "bytes": st.st_size,
            "mtime": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat(timespec="seconds"),
            "sha256": sha256_file(path),
            "wikilinks": sorted(set(WIKILINK.findall(text))),
            "in_index": name in linked,
        })
        for kind, lineno in secretscan.scan_text(text):
            scan_hits.append({"file": name, "kind": kind, "line": lineno})
        for lineno, line in enumerate(text.splitlines(), start=1):
            m = RELATIVE_DATE.search(line)
            if m:
                relative.append({"file": name, "line": lineno, "phrase": m.group(1)})
        desc = (fm.get("description") or "").strip().lower()[:60]
        if desc:
            by_desc.setdefault(desc, []).append(name)
    for kind, lineno in secretscan.scan_text(index_text):
        scan_hits.append({"file": INDEX, "kind": kind, "line": lineno})
    existing = set(names)
    result = {
        "memory_dir": memdir,
        "state_dir": state_dir(memdir),
        "builtin_lock": builtin_lock_state(memdir),
        "index": {
            "exists": os.path.isfile(index_path),
            "lines": index_text.count("\n"),
            "bytes": len(index_text.encode()),
            "over_200_lines": index_text.count("\n") > 200,
            "long_lines": [i for i, l in enumerate(index_text.splitlines(), 1) if len(l) > 150],
            "sha256": sha256_file(index_path) if os.path.isfile(index_path) else None,
        },
        "files": files,
        "skipped": skipped,
        "orphans": sorted(existing - linked),
        "broken_index_links": [l for l in links if l["target"].endswith(".md") and l["target"] not in existing],
        "duplicate_descriptions": [v for v in by_desc.values() if len(v) > 1],
        "relative_dates": relative,
        "secret_hits": scan_hits,  # kind, file and line only: the scan never returns a value
    }
    if remember:
        result["remember"] = scan_remember(remember)
    return result


def scan_remember(path):
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(path):
        return {"dir": path, "exists": False, "files": []}
    out = []
    for name in sorted(os.listdir(path)):
        full = os.path.join(path, name)
        if name.endswith(".md") and os.path.isfile(full) and not os.path.islink(full):
            text = read_text(full)
            out.append({"name": name, "bytes": os.path.getsize(full), "lines": text.count("\n"),
                        "secret_hits": [{"kind": k, "line": n} for k, n in secretscan.scan_text(text)]})
    return {"dir": path, "exists": True, "read_only": True, "files": out}


def cmd_scan(args):
    memdir = resolve_memdir(args)
    result = scan(memdir, args.remember)
    print(json.dumps(result, indent=2))
    if result["builtin_lock"]["fresh"]:
        print("memory-dream: %s is fresh; Claude Code is consolidating this folder. Stop." % BUILTIN_LOCK,
              file=sys.stderr)
        return EXIT_LOCKED
    return EXIT_OK


# --------------------------------------------------------------------------- items


def item_text_fields(item):
    fields = {"title": item.get("title"), "rationale": item.get("rationale"),
              "content": item.get("content"), "index_line": item.get("index_line"),
              "target": item.get("target")}
    for key in ("sources", "files"):
        values = item.get(key)
        if isinstance(values, list):
            for i, v in enumerate(values):
                fields["%s[%d]" % (key, i)] = v
    return fields


def scan_findings(item):
    """Secret scan hits of an item: field, kind and line. Never the matched text."""
    return secretscan.scan_fields(item_text_fields(item))


WITHHELD = "[withheld: secret scan hit]"
LIST_FIELD = re.compile(r"^(sources|files)\[(\d+)\]$")


def withhold(item, hits):
    """A copy of item with every field that holds a hit replaced by WITHHELD."""
    item = dict(item)
    for h in hits:
        m = LIST_FIELD.match(h["field"])
        if m:
            values = list(item[m.group(1)])
            values[int(m.group(2))] = WITHHELD
            item[m.group(1)] = values
        else:
            item[h["field"]] = WITHHELD
    base = item.get("base_sha256")
    if isinstance(base, dict):  # keyed by file name, and a file name can hold a hit
        item["base_sha256"] = {("%s %d" % (WITHHELD, i) if secretscan.scan_text(k) else k): v
                               for i, (k, v) in enumerate(base.items())}
    return item


def validate_item(item, memdir):
    """Structural check of one item against the memory folder. Returns a list of problems."""
    errs = []
    if not isinstance(item, dict):
        return ["item is not an object"]
    op = item.get("op")
    if op not in OPS:
        return ["op must be one of %s" % "/".join(OPS)]
    title = item.get("title")
    if not isinstance(title, str) or not title.strip() or "\n" in title:
        errs.append("title must be one non-empty line")
    if not isinstance(item.get("rationale"), str) or not item["rationale"].strip():
        errs.append("rationale is required")
    for field, value in item_text_fields(item).items():
        if isinstance(value, str):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                errs.append("%s is not valid UTF-8 text" % field)

    def existing(name, label):
        try:
            path = safe_path(memdir, name)
        except DreamError as e:
            errs.append("%s: %s" % (label, e))
            return None
        if not os.path.isfile(path):
            errs.append("%s: %s does not exist" % (label, name))
            return None
        return path

    def content_ok(name):
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            errs.append("content is required")
            return
        if name != INDEX:
            fm = parse_frontmatter(content.replace("\r\n", "\n"))
            if not fm or not fm.get("name") or not fm.get("description"):
                errs.append("content must start with frontmatter that has name and description")

    if op == "rewrite":
        target = item.get("target")
        existing(target, "target")
        content_ok(target)
    elif op == "archive":
        files = item.get("files")
        if not isinstance(files, list) or not files:
            errs.append("files must be a non-empty list")
        else:
            if len(set(files)) != len(files):
                errs.append("files repeat")
            for f in files:
                if f == INDEX:
                    errs.append("MEMORY.md cannot be archived")
                else:
                    existing(f, "files")
    elif op == "merge":
        sources, target = item.get("sources"), item.get("target")
        if not isinstance(sources, list) or len(sources) < 2 or len(set(sources)) != len(sources):
            errs.append("sources must list at least two different files")
            sources = []
        for s in sources:
            if s == INDEX:
                errs.append("MEMORY.md cannot be a merge source")
            else:
                existing(s, "sources")
        if target == INDEX:
            errs.append("MEMORY.md cannot be a merge target")
        else:
            try:
                tpath = safe_path(memdir, target)
                if os.path.exists(tpath) and target not in sources:
                    errs.append("target exists and is not one of the sources")
            except DreamError as e:
                errs.append("target: %s" % e)
        content_ok(target)
        line = item.get("index_line")
        if line is not None:
            if not isinstance(line, str) or "\n" in line or not line.strip():
                errs.append("index_line must be one line")
            elif "(%s)" % target not in line:
                errs.append("index_line must link (%s)" % target)
    return errs


def touched_files(item):
    """Files whose content the item depends on, for the drift check."""
    op = item.get("op")
    if op == "rewrite":
        return [item["target"]]
    if op == "archive":
        return list(item["files"])
    if op == "merge":
        return list(item["sources"])
    return []


# --------------------------------------------------------------------------- render


def fence_for(text):
    longest = max([len(m) for m in re.findall(r"~{4,}", text)] or [3])
    return "~" * max(4, longest + 1)


def quote(text):
    return "\n".join("> " + line if line else ">" for line in text.strip().splitlines())


def describe(item):
    op = item["op"]
    if op == "rewrite":
        return "Rewrites \x60%s\x60." % item["target"]
    if op == "archive":
        return "Moves %s to the archive folder and removes their index lines." % ", ".join(
            "\x60%s\x60" % f for f in item["files"])
    others = [s for s in item["sources"] if s != item["target"]]
    text = "Writes \x60%s\x60 from %s. Moves %s to the archive folder and removes their index lines." % (
        item["target"], ", ".join("\x60%s\x60" % s for s in item["sources"]),
        ", ".join("\x60%s\x60" % s for s in others) or "nothing")
    if item.get("index_line"):
        text += " Adds the index line when \x60%s\x60 has none." % item["target"]
    return text


def render(memdir, payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise DreamError("payload must be an object with an items list", EXIT_INVALID)
    problems, items = [], []
    for n, raw in enumerate(payload["items"], start=1):
        errs = validate_item(raw, memdir)
        hits = scan_findings(raw) if errs and isinstance(raw, dict) else []
        if hits:  # the structural messages quote file names, which can hold the hit
            errs = ["secret scan: " + ", ".join(
                "%s in %s line %d" % (h["kind"], h["field"], h["line"]) for h in hits)]
        if errs:
            problems.append("item %d: %s" % (n, "; ".join(errs)))
            continue
        item = {k: raw[k] for k in ("op", "title", "rationale", "target", "sources", "files",
                                    "content", "index_line") if k in raw and raw[k] is not None}
        item["id"] = "D%d" % n
        item["base_sha256"] = {f: sha256_file(os.path.join(memdir, f)) for f in touched_files(item)}
        items.append(item)
    if problems:
        raise DreamError("payload has invalid items:\n  " + "\n  ".join(problems), EXIT_INVALID)
    notes = payload.get("notes") or []
    if not isinstance(notes, list) or not all(isinstance(n, str) for n in notes):
        raise DreamError("notes must be a list of strings", EXIT_INVALID)
    note_hits = secretscan.scan_fields({"notes[%d]" % i: n for i, n in enumerate(notes)})
    if note_hits:
        raise DreamError("notes contain secret-like strings: %s" % note_hits, EXIT_INVALID)

    created = utcnow()
    header = {"memory_dream_proposal": 1, "memory_dir": memdir,
              "created": created.isoformat(timespec="seconds")}
    blocked = 0
    out = [
        "# memory-dream proposal",
        "",
        "- Memory folder: \x60%s\x60" % memdir,
        "- Created: %s" % header["created"],
        "- Items: %d" % len(items),
        "",
        "Nothing in the memory folder changed. To approve an item, change its line",
        "\x60- [ ] apply D1\x60 to \x60- [x] apply D1\x60. Then run \x60/memory-dream:wake <this file>\x60.",
        "An item without a tick is never applied. No item deletes a file: removed files go to",
        "the archive folder, and a full snapshot of the memory folder is taken first.",
        "",
        "\x60\x60\x60json",
        json.dumps(header, indent=2),
        "\x60\x60\x60",
        "",
    ]
    if notes:
        out += ["## Notes (report only, nothing to apply)", ""]
        out += ["> - " + n.replace("\n", " ") for n in notes]
        out.append("")
    out += ["## Items", ""]
    if not items:
        out += ["No clean-up to propose.", ""]
    for item in items:
        hits = scan_findings(item)
        if hits:
            # Withhold every field that holds a hit, so the proposal never copies a secret.
            item = withhold(item, hits)
        out += ["### %s · %s · %s" % (item["id"], item["op"], item["title"]), ""]
        if hits:
            blocked += 1
            out.append("BLOCKED %s: the secret scan found %s. Remove the secret from the memory "
                       "files by hand; wake will not apply this item." % (
                           item["id"], ", ".join("%s in %s line %d" % (h["kind"], h["field"], h["line"])
                                                 for h in hits)))
        else:
            out.append("- [ ] apply %s" % item["id"])
        out += ["", quote(item["rationale"]), "", describe(item), ""]
        if "content" in item and not hits:
            f = fence_for(item["content"])
            out += ["<details><summary>New content of %s</summary>" % item["target"], "",
                    f + "markdown", item["content"].rstrip("\n"), f, "", "</details>", ""]
        out += ["\x60\x60\x60json", json.dumps(item, indent=2, ensure_ascii=False), "\x60\x60\x60", ""]
    text = "\n".join(out)
    return text, created, len(items), blocked


def cmd_render(args):
    memdir = resolve_memdir(args)
    refuse_if_locked(memdir)
    with open(args.payload, encoding="utf-8") as fh:
        try:
            payload = json.load(fh)
        except ValueError as e:
            raise DreamError("payload is not valid JSON: %s" % e, EXIT_INVALID)
    text, created, count, blocked = render(memdir, payload)
    out = os.path.join(proposals_dir(memdir), "DREAM-%s.md" % stamp(created))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):
        base, n = out[:-3], 2
        while os.path.exists("%s-%d.md" % (base, n)):
            n += 1
        out = "%s-%d.md" % (base, n)
    atomic_write(out, text)
    print(json.dumps({"proposal": out, "items": count, "blocked": blocked}, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- parse


def parse_proposal(text, previews=None):
    """Return (header, items_by_id, ticked_ids, duplicate_ticks). Ignores text inside fences.

    A tick counts only under the heading of its own item. When previews is a dict, it is
    filled with id -> the text of that item's content preview.
    """
    header, items, ticks, dup = None, {}, [], set()
    lines = text.replace("\r\n", "\n").split("\n")
    i, tilde, section, in_preview, buf = 0, None, None, False, []
    while i < len(lines):
        line = lines[i]
        if tilde:
            if line.strip() == tilde:
                tilde = None
                if in_preview and section and previews is not None:
                    if section in previews:
                        dup.add(section)
                    previews[section] = "\n".join(buf)
                in_preview = False
            elif in_preview:
                buf.append(line)
            i += 1
            continue
        m = TILDE_FENCE.match(line)
        if m:
            tilde = m.group(1)
            in_preview = bool(section) and i >= 2 and bool(PREVIEW.match(lines[i - 2]))
            buf = []
            i += 1
            continue
        h = HEADING.match(line)
        if h:
            section = h.group(1)
            i += 1
            continue
        if line.startswith("## "):
            section = None
        if line.strip() == "\x60\x60\x60json":
            j = i + 1
            while j < len(lines) and lines[j].strip() != "\x60\x60\x60":
                j += 1
            try:
                obj = json.loads("\n".join(lines[i + 1:j]))
            except ValueError:
                obj = None
            if isinstance(obj, dict):
                if obj.get("memory_dream_proposal") and header is None:
                    header = obj
                elif isinstance(obj.get("id"), str):
                    if obj["id"] in items:
                        dup.add(obj["id"])
                    items[obj["id"]] = obj
            i = j + 1
            continue
        t = TICK.match(line)
        if t and t.group(2) == section:
            if t.group(1) in "xX":
                if t.group(2) in ticks:
                    dup.add(t.group(2))
                else:
                    ticks.append(t.group(2))
        i += 1
    return header, items, ticks, dup


# --------------------------------------------------------------------------- apply


def take_snapshot(memdir, label=""):
    ts = stamp()
    root = os.path.join(state_dir(memdir), "snapshots")
    dest = os.path.join(root, ts + label)
    n = 1
    while os.path.exists(dest):
        n += 1
        dest = os.path.join(root, "%s%s-%d" % (ts, label, n))
    shutil.copytree(memdir, dest, symlinks=True,
                    ignore=shutil.ignore_patterns(BUILTIN_LOCK, BUILTIN_LOCK + ".tmp*", ".memory-dream-*.tmp"))
    return dest


def move_to_archive(memdir, name, archive_dir):
    os.makedirs(archive_dir, exist_ok=True)
    dest = os.path.join(archive_dir, name)
    n = 1
    while os.path.exists(dest):
        n += 1
        dest = os.path.join(archive_dir, "%s.%d" % (name, n))
    shutil.move(os.path.join(memdir, name), dest)
    return dest


def link_target(target):
    target = target.split("#", 1)[0]
    return target[2:] if target.startswith("./") else target


def index_remove(memdir, names):
    """Drop index lines whose .md links all point at removed files. Lines that also link a
    file that stays are kept."""
    path = os.path.join(memdir, INDEX)
    if not os.path.isfile(path) or not names:
        return 0
    text = read_text(path)
    keep, removed = [], 0
    for line in text.split("\n"):
        targets = {link_target(t) for _, t in LINK.findall(line)}
        targets = {t for t in targets if t.endswith(".md")}
        if targets and targets <= set(names):
            removed += 1
        else:
            keep.append(line)
    if removed:
        atomic_write(path, "\n".join(keep))
    return removed


def index_add(memdir, target, line):
    path = os.path.join(memdir, INDEX)
    text = read_text(path) if os.path.isfile(path) else ""
    if any(link_target(t) == target for _, t in LINK.findall(text)):
        return False
    if text and not text.endswith("\n"):
        text += "\n"
    atomic_write(path, text + line.strip() + "\n")
    return True


def check_item(item, memdir):
    """Everything that must hold right before an item is applied. Returns (status, reason)."""
    if isinstance(item, dict):
        # Scan before the structural check: its messages quote file names from the item.
        hits = scan_findings(item)
        if hits:
            return "blocked", "secret scan: " + ", ".join(
                "%s in %s line %d" % (h["kind"], h["field"], h["line"]) for h in hits)
    errs = validate_item(item, memdir)
    if errs:
        return "failed", "; ".join(errs)
    base = item.get("base_sha256")
    if not isinstance(base, dict):
        return "failed", "no base_sha256 recorded"
    for name in touched_files(item):
        if base.get(name) != sha256_file(os.path.join(memdir, name)):
            return "failed", "%s changed since the proposal was written" % name
    return "ok", ""


def apply_item(item, memdir, archive_dir, steps):
    op = item["op"]
    if op == "rewrite":
        atomic_write(os.path.join(memdir, item["target"]), item["content"].rstrip("\n") + "\n")
        return "rewrote %s" % item["target"]
    if op == "archive":
        for f in item["files"]:
            move_to_archive(memdir, f, archive_dir)
            steps.append("archived " + f)
        n = index_remove(memdir, item["files"])
        return "archived %s; removed %d index line(s)" % (", ".join(item["files"]), n)
    target = item["target"]
    atomic_write(os.path.join(memdir, target), item["content"].rstrip("\n") + "\n")
    steps.append("wrote " + target)
    others = [s for s in item["sources"] if s != target]
    for s in others:
        move_to_archive(memdir, s, archive_dir)
        steps.append("archived " + s)
    n = index_remove(memdir, others)
    added = index_add(memdir, target, item["index_line"]) if item.get("index_line") else False
    return "merged into %s; archived %s; removed %d index line(s)%s" % (
        target, ", ".join(others) or "nothing", n, "; added index line" if added else "")


def latest_proposal(memdir):
    folder = os.path.join(state_dir(memdir), "proposals")
    if not os.path.isdir(folder):
        return None
    names = sorted(n for n in os.listdir(folder) if n.startswith("DREAM-") and n.endswith(".md"))
    return os.path.join(folder, names[-1]) if names else None


def cmd_apply(args):
    path = args.proposal
    if not path:
        memdir = resolve_memdir(args)
        path = latest_proposal(memdir)
        if not path:
            raise DreamError("no proposal found for " + memdir + "; run dream first", EXIT_INVALID)
    path = os.path.abspath(path)
    text = read_text(path)
    previews = {}
    header, items, ticks, dup = parse_proposal(text, previews)
    if not header or not isinstance(header.get("memory_dir"), str):
        raise DreamError("not a memory-dream proposal: " + path, EXIT_INVALID)
    memdir = header["memory_dir"]
    if os.path.dirname(os.path.realpath(path)) != os.path.realpath(proposals_dir(memdir)):
        raise DreamError("a proposal applies only from the proposals folder of its memory folder: %s"
                         % proposals_dir(memdir), EXIT_INVALID)
    if args.memory_dir and os.path.realpath(args.memory_dir) != os.path.realpath(memdir):
        raise DreamError("the proposal is for another memory folder: " + memdir, EXIT_INVALID)
    if not os.path.isdir(memdir):
        raise DreamError("memory folder not found: " + memdir, EXIT_INVALID)
    refuse_if_locked(memdir)

    plan = []
    for tid in ticks:
        if tid in dup:
            plan.append((tid, None, "failed", "ticked or defined more than once"))
        elif tid not in items:
            plan.append((tid, None, "failed", "no item with this id"))
        else:
            status, reason = check_item(items[tid], memdir)
            if status == "ok" and "content" in items[tid]:
                shown = previews.get(tid)
                if shown is None:
                    status, reason = "failed", "the content preview is missing"
                elif shown != items[tid]["content"].replace("\r\n", "\n").rstrip("\n"):
                    status, reason = "failed", ("the content preview and the JSON block differ; "
                                                "run dream again instead of editing the proposal")
            plan.append((tid, items[tid], status, reason))
    unticked = sorted(set(items) - set(ticks), key=lambda s: int(s[1:]))
    # Index rewrites first, so later line removals apply on top of them.
    plan.sort(key=lambda p: (0 if p[1] and p[1].get("op") == "rewrite" and p[1].get("target") == INDEX else 1,
                             int(p[0][1:]) if p[0][1:].isdigit() else 0))

    summary = {"proposal": path, "memory_dir": memdir, "dry_run": bool(args.dry_run),
               "ticked": ticks, "unticked": unticked, "applied": [], "failed": [], "blocked": []}
    if not ticks:
        summary["message"] = "no item is ticked; nothing to apply"
        print(json.dumps(summary, indent=2))
        return EXIT_OK
    if args.dry_run:
        for tid, item, status, reason in plan:
            key = {"ok": "applied", "failed": "failed", "blocked": "blocked"}[status]
            summary[key].append({"id": tid, "op": item and item.get("op"),
                                 "detail": reason or describe(item)})
        summary["message"] = "dry run: 'applied' lists what would be applied; nothing changed"
        print(json.dumps(summary, indent=2))
        return EXIT_OK

    with OwnLock(memdir):
        refuse_if_locked(memdir)
        snapshot = take_snapshot(memdir)
        archive_dir = os.path.join(state_dir(memdir), "archive", os.path.basename(snapshot))
        summary["snapshot"] = snapshot
        summary["archive"] = archive_dir
        for tid, item, status, reason in plan:
            if item is not None and status == "ok":
                status, reason = check_item(item, memdir)  # earlier items may have moved files
            if status == "ok":
                steps = []
                try:
                    detail = apply_item(item, memdir, archive_dir, steps)
                    summary["applied"].append({"id": tid, "op": item["op"], "detail": detail})
                except Exception as e:  # report every failure, keep going, always log
                    summary["failed"].append({"id": tid, "reason": "%s: %s; done before the error: %s" % (
                        type(e).__name__, e, "; ".join(steps) or "nothing")})
            else:
                summary[status].append({"id": tid, "reason": reason})
        append_wake_log(path, summary)
    print(json.dumps(summary, indent=2))
    return EXIT_PARTIAL if summary["failed"] or summary["blocked"] else EXIT_OK


def append_wake_log(path, summary):
    lines = ["", "## Wake log %s" % utcnow().isoformat(timespec="seconds"), "",
             "- Snapshot: \x60%s\x60" % summary["snapshot"],
             "- Archive: \x60%s\x60" % summary["archive"]]
    for a in summary["applied"]:
        lines.append("- Applied %s: %s" % (a["id"], a["detail"]))
    for key in ("failed", "blocked"):
        for a in summary[key]:
            lines.append("- %s %s: %s" % (key.capitalize(), a["id"], a["reason"]))
    if summary["unticked"]:
        lines.append("- Not ticked: %s" % ", ".join(summary["unticked"]))
    text = read_text(path).rstrip("\n") + "\n" + "\n".join(lines) + "\n"
    atomic_write(path, text)


# --------------------------------------------------------------------------- rollback / list


def list_snapshots(memdir):
    folder = os.path.join(state_dir(memdir), "snapshots")
    if not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if os.path.isdir(os.path.join(folder, n)))


def relative_files(root):
    out = set()
    for dirpath, dirnames, filenames in os.walk(root):
        for f in filenames:
            out.add(os.path.relpath(os.path.join(dirpath, f), root))
    return out


def cmd_rollback(args):
    memdir = resolve_memdir(args)
    refuse_if_locked(memdir)
    snaps = [s for s in list_snapshots(memdir) if not s.endswith("-pre-rollback")]
    name = args.snapshot or (snaps[-1] if snaps else None)
    if not name or name not in list_snapshots(memdir):
        raise DreamError("no such snapshot: %r" % (name,), EXIT_INVALID)
    source = os.path.join(state_dir(memdir), "snapshots", name)
    with OwnLock(memdir):
        refuse_if_locked(memdir)
        pre = take_snapshot(memdir, "-pre-rollback")
        archive_dir = os.path.join(state_dir(memdir), "archive", os.path.basename(pre))
        wanted = relative_files(source)
        moved = []
        for rel in sorted(relative_files(memdir) - wanted):
            base = os.path.basename(rel)
            if base == BUILTIN_LOCK or base.startswith(BUILTIN_LOCK + ".tmp"):
                continue
            dest_dir = os.path.join(archive_dir, os.path.dirname(rel))
            os.makedirs(dest_dir, exist_ok=True)
            shutil.move(os.path.join(memdir, rel), os.path.join(dest_dir, base))
            moved.append(rel)
        for rel in sorted(wanted):
            dest = os.path.join(memdir, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(os.path.join(source, rel), dest)
    print(json.dumps({"restored_from": source, "pre_rollback_snapshot": pre,
                      "restored_files": len(wanted), "archived_new_files": moved,
                      "archive": archive_dir if moved else None}, indent=2))
    return EXIT_OK


def cmd_list(args):
    memdir = resolve_memdir(args)
    folder = os.path.join(state_dir(memdir), "proposals")
    proposals = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    print(json.dumps({"memory_dir": memdir, "state_dir": state_dir(memdir),
                      "proposals": [os.path.join(folder, p) for p in proposals],
                      "snapshots": list_snapshots(memdir)}, indent=2))
    return EXIT_OK


# --------------------------------------------------------------------------- main


def main(argv=None):
    ap = argparse.ArgumentParser(prog="memory_dream.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--memory-dir", help="memory folder (default: located from --project or cwd)")
        p.add_argument("--project", help="project directory used to locate the memory folder")

    p = sub.add_parser("locate"); p.add_argument("--project"); p.set_defaults(fn=cmd_locate)
    p = sub.add_parser("scan"); common(p); p.add_argument("--remember", help=".remember folder, read-only")
    p.set_defaults(fn=cmd_scan)
    p = sub.add_parser("render"); common(p); p.add_argument("payload")
    p.set_defaults(fn=cmd_render)
    p = sub.add_parser("apply"); common(p); p.add_argument("proposal", nargs="?")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_apply)
    p = sub.add_parser("rollback"); common(p); p.add_argument("--snapshot"); p.set_defaults(fn=cmd_rollback)
    p = sub.add_parser("list"); common(p); p.set_defaults(fn=cmd_list)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except DreamError as e:
        print("memory-dream: %s" % e, file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
