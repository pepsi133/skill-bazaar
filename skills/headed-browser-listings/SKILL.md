---
name: headed-browser-listings
description: Read prices and offer details from marketplace and shop pages that block headless or automated browsers (Allegro, OLX, Ceneo, Amazon.de and similar) by driving a visible (headed) Chromium with a persistent Playwright profile, and record only data seen on opened offer pages. Use when fetch, curl, WebFetch or the Playwright MCP gets a 403, a captcha or a bot page, when current listing prices or used-item listings are needed, or when the Playwright MCP browser profile is locked by another agent.
license: MIT
---

# Headed browser listings

A visible browser window with a persistent profile passes bot checks that stop
curl, WebFetch and headless browsers. `scripts/fetch.cjs` saves each page; you
record prices only from offer pages you opened.

Scope: personal price research, a few dozen pages per session, offers the user
can see in a normal browser. Not for scraping at scale, logging in, or sites
whose terms forbid automated reading. Never solve a captcha yourself or switch
client to get around one.

## Procedure

1. **Set up once** in an untracked `<workdir>`: `npm i playwright && npx playwright install chromium`
   (a missing system library: ask the human to run `npx playwright install-deps chromium`).
   Copy `scripts/fetch.cjs` there.
2. **Display.** A visible window is required. On WSL2 with WSLg set
   `DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/mnt/wslg/runtime-dir`;
   on native Linux use the session's `DISPLAY`.
3. **Search pages first.** Jobs file: `[{"id":"allegro-kettle-search","url":"https://...","wait":6}]`
   (`id` names the output files, `wait` is seconds of human-like activity).
   Run:
   `NODE_PATH=<workdir>/node_modules PROFILE_DIR=<workdir>/profile node <workdir>/fetch.cjs <jobs.json> <outdir>`
   (`KEEP=1` leaves the window open afterwards).
4. **Pick offers.** Read each `<id>.txt` and `<id>.links.json`; choose links that
   match the product (no ads, no category pages); run them as a second jobs
   file with `wait` >= 5.
5. **Extract** the Data rule fields from each offer's `.txt`, then validate.

Pacing: keep the script's waits (>= 5 s per page) and batches of about 15
URLs. Run batches one after another: never two on one profile, and none while a
batch still holds blocked tabs. Use one profile per purpose.

## URL patterns

URL-encode the query; keep it to model name and size.

- Allegro: `https://allegro.pl/listing?string=<query>&order=p` (price ascending)
- OLX: `https://www.olx.pl/oferty/q-<query-with-dashes>/` (a category path before `q-` returns "page does not exist")
- Ceneo: `https://www.ceneo.pl/;szukaj-<query>` (summaries are skewed; open the offers)
- Other shops: the site's own search URL.

## Consent and blocks

- Consent: the script clicks the first visible of `Zgadzam się`, `Akceptuj`,
  `Zaakceptuj`, `Accept`, `Alle akzeptieren`.
- Captcha or block page: the script leaves the tab open, saves
  `<id>.blocked.png`, prints `BLOCKED <id>` and continues in a new tab. Tell
  the human which tabs wait.
- After the last job it waits for held tabs: `UNBLOCKED <id>` (re-captured,
  then closed), `CLOSED-BY-HUMAN <id>`, or `GAVE-UP <id>` when `HOLD_MS` runs
  out (default 600000 ms). Create `<outdir>/.release` to close them early when
  the pages are no longer needed.

## Output (per id, in `<outdir>`)

`<id>.txt` (final URL line 1, title line 2, then body text), `<id>.links.json`,
`<id>.png` (screenshot).

## Data rule

Search pages and comparison summaries are skewed (cheaper variant, other
size, used or for-parts items mixed in). So:

1. Open each candidate offer. Record exact title, variant or size, condition
   (new, used, for parts), seller type (business or private), price, shipping,
   currency, offer URL and the date read.
2. Mark any figure not read from an opened offer `snippet-only`; never use it as the price.
3. Flag a suspiciously low used price (often for parts or another model).
4. A German shop price with 19 % VAT: compare as `price / 1.19 * 1.23` (Polish
   VAT 23 %) and say that you converted it.

## Fallback: Chrome on an Android phone

Use this only when the visible desktop browser is blocked and an Android phone with USB
debugging is available. Many machines have none: then ask the human to solve the block.
A site that blocks the desktop browser can still serve the same offers to the phone's
Chrome on the same Wi-Fi; Allegro has done so.

1. Attach the phone (`adb devices` must list it). On WSL, attach it from Windows with
   `usbipd.exe attach --wsl --busid <busid>`.
2. `adb forward tcp:9333 localabstract:chrome_devtools_remote`
3. Open one tab: `adb shell am start -a android.intent.action.VIEW -d <url> com.android.chrome`
   (wake the screen first with `adb shell input keyevent KEYCODE_WAKEUP`).
4. `node scripts/android-cdp-read.mjs <jobs.json> <outdir>`: it drives that tab over the
   DevTools protocol and saves `<id>.txt` per job. Same pacing and data rule as above.

## Validation

- [ ] Open each `<id>.png`: a captcha, block, login wall or open consent
      overlay invalidates that job.
- [ ] Each `.txt` has price strings (`zł`, `PLN`, `€`) and its line-1 URL is the
      one requested, not a login or bot-check redirect.
- [ ] Every reported price appears in the `.txt` of an opened offer; else `snippet-only`.
- [ ] Offers opened equal offers recorded, each row with URL and date.
- [ ] The script printed `OK` for each job; `FAIL` names jobs to retry or drop.

## Workarounds

- Playwright MCP "Browser is already in use for <profile>, use --isolated":
  use this script with its own profile.
- Local HTML or SVG to PNG (your own files, not listings): run
  `<ms-playwright>/chromium_headless_shell-<ver>/chrome-headless-shell-linux64/chrome-headless-shell --no-sandbox --screenshot=<out.png> --window-size=1400,900 file://<page.html>`.

## Platform execution notes

- **Claude Code:** run the script with Bash and a timeout long enough for a
  batch (several minutes); read the PNGs with Read. A subagent may run one
  batch while no other agent uses the profile.
