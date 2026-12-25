# Field-Tested Caveats

Gotchas confirmed on devices (RouterOS 7.23.x, ARM64 cAP ax and ARM wAP ax, and
RouterOS 7.24.x on wired routers), by
real errors, or from docs that do not state them in one place. Grep for the
topic you need. Do not read this file end to end.

---

## Logging

- WiFi-related log topics are **`wireless`** and **`caps`** — NOT `wifi`.
  `/system/logging/add topics=wifi` fails: *"input does not match any value of
  topic"*. Use `topics=wireless` or `topics=caps` (or both) instead.
- Logging **action names must be alphanumeric only** — no hyphens. `mem-wifi-test`
  fails; `memwifitest` works. Underscores fail too: `mem_wifi_test` is
  rejected. Use letters and digits only.

## Unsetting a dynamically-echoed property

- To cleanly remove/reset a property RouterOS echoes back after you set it, use
  the **`!property`** syntax rather than guessing a default value:
  ```
  /interface/wifi/steering set steer_main !transition-threshold
  ```
  `property=""` fails for many property types with *"input does not match any
  value"*. `!property` is the general revert-to-unset mechanism — reach for it
  whenever a rollback script needs to undo a `set` without knowing the prior
  value.

## CAPsMAN v7 datapath model (CAP side)

Applies to the `wifi` menu (`/interface/wifi`) with
`traffic-processing=on-cap`, the default. Sources:
[WiFi CAPsMAN](https://manual.mikrotik.com/docs/wireless/wifi/capsman/)
("What runs where", "Where client traffic is forwarded"), the `vlan-id` row
of [/interface/wifi/datapath](https://manual.mikrotik.com/docs/cli-reference/interface/wifi/datapath/),
and [Wi-Fi for an office with CAPsMAN](https://manual.mikrotik.com/docs/wireless/wifi/capsman/office-network/).

On every CAP:

- Set `configuration.manager=capsman` on the CAP's own wifi interfaces, in
  `/interface/wifi`. Do not send it from CAPsMAN. Field observation: without
  it, the interface stays unmanaged and RouterOS shows no error.

The VLAN model depends on the package of the CAP:

- **`wifi-qcom`** (`wifi-mediatek` CAPs follow the same model): CAP mode
  sets the datapath `capdp` (`bridge=bridgeLocal`) on the radios and
  `slaves-datapath=capdp` in `/interface/wifi/cap`. Put `vlan-id` in the
  datapath on CAPsMAN. The CAP tags the client traffic with that VLAN and needs
  no VLAN configuration of its own. The tagged frames reach every port of the
  CAP bridge. If the CAP bridge has `vlan-filtering=yes`, add the VLANs to
  `/interface/bridge/vlan`
  ([Per-device passphrases and VLANs on one SSID](https://manual.mikrotik.com/docs/wireless/wifi/configuring-ppsk/),
  "Before you begin").
- **`wifi-qcom-ac`**: these CAPs do not accept `vlan-id` from CAPsMAN. The
  interface shows `vlan-id configured, but interface does not support
  assigning vlans`. On the CAP, remove the CAP-mode datapath (`!datapath` on
  the radios, `!slaves-datapath`) and set `slaves-static=yes` in
  `/interface/wifi/cap`. Then add each wifi interface as a bridge port with
  its own `pvid`, send the VLANs tagged on the uplink port, and set
  `vlan-filtering=yes` on the bridge last.

A `vlan-filtering=yes` bridge on the CAP is therefore supported with both
packages. For `wifi-qcom-ac` CAPs it is the documented way to put clients in
VLANs.

The `wireless` package uses a different CAPsMAN (`/caps-man`), see
[CAPsMAN for the wireless package](https://manual.mikrotik.com/docs/wireless/abgn/capsman/).
This section does not apply to it.

## 802.11r FT (fast transition)

- Enable with `ft=yes ft-over-ds=yes` on the security profile. Requires the
  **same SSID / mobility domain** across APs to actually engage.
- Verification: check `/interface/wifi/registration-table print` —
  `auth-type=ft-wpa2-psk` / `ft-wpa3-psk` means FT genuinely occurred on that
  association; plain `wpa2-psk`/`wpa3-psk` means it didn't. Don't assume FT is
  active just because it's configured — confirm from this field.
- Corroborate via logs: a genuine FT roam logs as **one line**:
  `<mac>@<interface> roamed to <mac>@<interface>`. A full reassociation
  (disconnect + fresh connect, no FT) logs as **two separate lines** (a
  disconnect, then a connect). Grep for `"roamed to"` as supporting evidence
  alongside the registration-table auth-type.

## 802.11k/v steering

- `/interface/wifi/steering` is a separate object attached to a
  `/interface/wifi/configuration` via `steering=<name>`. Properties include
  `rrm`, `wnm`, `neighbor-group`, `transition-threshold`,
  `transition-threshold-time`, `transition-request-period`,
  `transition-request-count`, `transition-time`.
- `rrm` = 802.11k (neighbor reports). `wnm` = 802.11v (BSS Transition
  Management).
- The 7.23.2-era manual page for these properties gives bare property
  names/types with **no description text**. Only `transition-threshold` is
  tested/confirmed: a dBm value below which the AP suggests the client roam via
  BTM. Treat the other `transition-*` properties as **unverified** until tested
  live — don't invent semantics for them.

## Android/Samsung MAC randomization

- Per-network MAC randomization on Android/Samsung phones is a trap for any
  MAC-keyed config. Re-adding or resetting a WiFi profile on these phones can
  generate a **fresh randomized MAC** (locally-administered bit set in the
  first octet — watch for patterns like `x2:`, `x6:`, `xA:`, `xE:` in the first
  octet) instead of reusing the device's real hardware MAC.
- This silently breaks static DHCP leases, access-lists, and any
  registration-table-based comment/label keyed on MAC.
- When a previously-known device "disappears" after a client-side WiFi profile
  change, check for a new randomized MAC before assuming a network-side fault.

## ARM64 vs ARM hardware offload

- Some CAP boards (e.g. **cAP ax**, which is ARM64) may show `hw=no` on bridge
  ports even where `hw=yes` was expected or previously configured.
  Hardware offload/fastpath can become unavailable once VLAN filtering (or
  certain other bridge features) is enabled on these models. This is a real
  architecture limitation, not a bug.
- Don't assume `hw=` state is preserved across bridge reconfigurations, or that
  it's consistent across different AP models in the same deployment — verify
  live (`/interface/bridge/port print`) rather than assuming parity.

## Rollback-net pattern for risky changes

Concrete implementation of the general "Safe Mode is interactive-only /
unavailable over scripted SSH" caveat (see SKILL.md *Safety* section) — the
actual command pattern to arm before a risky remote change-set:

```
/system/backup/save name=preChange
/system/scheduler/add name=ROLLBACK_preChange interval=10m \
    on-event="/system/backup/load name=preChange"
```

Arm it **before** applying the change-set. Disarm
(`/system/scheduler/remove ROLLBACK_preChange`) only after the change is
confirmed good from a stable/independent path (e.g. a second session, or
physical/console access) — not from the same session that might be about to
get cut off.

## SSH execution mechanics

- Multi-line change-sets using backslash line-continuations **fail** over a
  direct SSH exec channel: *"syntax error — import-file-only syntax"*. This
  continuation syntax is only valid inside a script/import context.
- Workaround: upload the change-set as a `.rsc` file (e.g. via SFTP) and run
  `/import verbose=yes` on it. This also gives a good audit trail — each line
  and its output gets echoed.
- Rule of thumb: **multi-line or continuation-using change-sets** -> upload +
  `/import`. **Ad-hoc single commands** (reads, quick verifies) -> direct exec
  is fine.
- The upload form solves a syntax problem only. It is not a way past a safety
  check or a permission rule that blocked a command. Stop and tell the user (see
  *Platform execution notes*).
- `/ip route check <address>` is interactive. Over a non-interactive SSH exec
  channel it never returns, and the session hangs. Seen on RouterOS 7.24.1.
  Read the routing decision from `/ip route print detail` instead. The
  `immediate-gw` field of the active route that matches the address gives the
  next hop and the interface.

## SSH login: password and key policy

Seen on RouterOS 7.24.1.

- `/ip ssh password-authentication` defaults to `yes-if-no-key`. With this
  value, password login stops for a user as soon as that user has an imported
  SSH key. Other users keep password login. An agent that imports a key for an
  account and then tries the password for the same account gets a refusal.
- Setting `password-authentication=no` globally locks every account that has
  no key out of SSH. Import a key for each account that needs SSH before you
  change this value.
- Import a key with `/user ssh-keys import public-key-file=<file> user=<user>`.
  The upload of the key file needs a user with the `ftp` policy.
- An account can refuse a correct password over SSH while WinBox, on a password
  change, reports "new password is the same as old one". Key login for the same
  account still works. Setting the password again in WinBox cleared the
  refusal. The probable cause is an expired-password flag that forces a change
  at the next interactive login. This cause is not verified. When SSH refuses a
  password that you know is correct, log in once through WinBox before you
  debug the SSH service.

## RouterOS 7.24 syntax changes

Lines that worked on 7.23 and earlier fail on 7.24.1 with a syntax or value
error:

- `/ip ssh set allow-none-crypto=...` fails. 7.24 removed the property.
  Remove the parameter from the script.
- `/ip cloud set ddns-enabled=no` was rejected once on 7.24.1. The error text
  and the accepted values were not recorded. Before you write a value, list the
  accepted values on the target device with `/ip cloud set ddns-enabled=?`.

## CAPsMAN access-list edits on a live network

- Editing a live CAPsMAN access-list entry disconnects only the client that the
  entry matches, for about one second, while it reconnects. Other clients stay
  associated. Seen on RouterOS 7.24.1. An access-list change on a live network
  does not need a maintenance window for the whole SSID. Tell the user of the
  matched device to expect a short drop.

## Scripting: `:pick` with `start==end` returns `nil`, not `""`

Confirmed on RouterOS 7.23.1 while hand-writing an HTML-table parser
(splitting `<td>...</td>` cells with `:find`/`:pick` — no regex-replace or
HTML/DSV parser exists for this in RouterOS scripting).

- `[:pick "abc" 0 0]` (or any zero-length range) returns a value whose
  `:typeof` is `"nil"` — **not** an empty string `""`.
- Appending that `nil` to an array via the `,` operator is a **silent
  no-op** — the array length does not increase. Appending a literal `""` (or
  any variable already holding an empty string) via `,` works fine and does
  increase the length by one.
- Net effect: a hand-rolled `str1 . delim . str2 . delim . str3`-style
  splitter that extracts empty fields via `:pick` will silently **drop**
  those fields from the resulting array — the count comes out short with no
  error, which is worse than a crash because it looks like success.
- Fix: after every `:pick` call whose result may feed an array/field, check
  `[:typeof $result] = "nil"` and coerce to `""` before using it.

## Scripting: naive delimiter-split loops drop a trailing empty field

A delimiter-split loop of the form
`:while ([:len $rest] > 0) do={ ... consume one delimiter, shrink $rest ... }`
looks correct but **exits without emitting the final segment** whenever that
last segment is empty — because `$rest` becomes `""` (length 0) at exactly
the moment the loop should still do one more "no delimiter found → emit the
tail" pass.

Fix: drive the loop with an explicit boolean (e.g. `:local searching true`,
set `false` only in the "delimiter not found" branch after appending the
tail), not with `[:len $rest] > 0`. Verified against empty-first-field,
empty-middle-field, two-consecutive-empty-fields, and all-empty synthetic
rows after the fix.

## Scripting: `mac-address` comparisons are effectively case-sensitive

RouterOS normalizes and displays stored `mac-address` values in
**uppercase** (e.g. `/ip/dhcp-server/lease` entries), but a script comparing
against a MAC pulled from external data (an HTTP-fetched page, a file, user
input) may have it in lowercase. `find where mac-address=$mac` with a
lowercase `$mac` silently fails to match an uppercase-stored value — no
error, it just returns no results, which then commonly causes an "add if
not found" pattern to add a duplicate on every run instead of updating.

Fix: normalize with `[:convert transform=uc $mac]` before any
find/compare/set against a `mac-address` property populated from external
data.

## Script execution requires the CALLING user's group to cover the script's own policy

Confirmed on RouterOS 7.23.2 with a real read/write account split (a `read`
group user, policy `...,read,...,!write,!policy`, vs a `full`-group admin
user). A `/system/script` object stores its own `policy=` at creation time
(inherited from whoever added it — a script added by a `full`-policy admin
gets a broad `policy=` regardless of what the script body actually does).

- **`/system/script/run <name>` under a user whose group policy doesn't
  cover the script's stored policy fails outright**: `"not enough
  permissions to run script <name>"` — even if the script only *reads*
  config and never writes anything. RouterOS checks the script's declared
  policy against the invoking user's group, not what the script body
  actually does.
- **`:global` variables DO persist correctly across separate SSH
  sessions/connections** — confirmed by setting one under an admin session
  and reading it back cleanly in a brand new admin session. This part
  works as expected and is not the gotcha.
- **The gotcha**: a `read`-group user cannot see a global set by another
  session at all — not because persistence fails, but because a `read`
  user can't even run a script (any script, regardless of what's inside
  it) that was created under a broader policy to read the global back.
  Testing "does script A's data reach script B" only by running both
  under the same broad-policy account will pass even if a more-restricted
  intended caller would be silently blocked later — test with the actual
  intended calling identity, not just whichever account is convenient.
- **Practical implication for multi-script handoff patterns** (script A
  populates a `:global`, script B consumes it): if any part of the chain
  (manual invocation, or a `/system/scheduler` entry) needs to run under a
  restricted account, that account's group must include whatever policy
  the scripts were assigned at creation — usually simplest to create and
  trigger every script in the chain under the same admin-level identity,
  rather than trying to hand-tune a minimal `policy=` per script.

## `/tool fetch` against a third-party device's own web UI

Confirmed working pattern for scraping a non-MikroTik device's HTML status
page (e.g. an ISP-supplied ONT/router web UI) from a RouterOS script:

```
/tool/fetch url="http://<device>/<page>.html" http-auth-scheme=basic \
    user=<user> password=<pass> as-value output=user duration=20s
```

- `as-value output=user` returns a map with `data` (body, up to 64 KB) —
  read it via `($resp->"data")`.
- Basic auth works fine sent preemptively this way (no need to handle a 401
  challenge round-trip manually).
- Plain HTTP was sufficient and avoided TLS/self-signed-cert handling
  entirely (`check-certificate=no` needed only if HTTPS is required).
- **Verify the address is reachable from the actual execution context**, not
  just from wherever you're testing curl from — a NAT/netmap/tunnel address
  that resolves fine from an external vantage point can be entirely
  unreachable (ARP fails, "Host is unreachable") from the RouterOS device
  itself if that device sits on the real LAN and the external address is a
  translated one. Ping/ARP-check from the device before assuming the URL is
  right.

---

## Platform execution notes

- **Claude Code**: the harness has an automatic safety classifier, separate from
  the user's permission rules. Either one can block a command to the device
  (SSH, API or file upload), and the classifier can do so even after the user
  approved the command. The block stands. Do not retry the command, and do not
  send the same command, or another command with the same effect, by any route.
  The upload of a `.rsc` file with `/import` is such a route. So are another
  tool, a subagent, a wrapper script, a RouterOS script or scheduler job and a
  different wording. This list is not complete. Stop. Tell the user which
  command was blocked and why it was needed.
  Say what blocked it: the classifier, a permission rule, or a declined prompt.
  Do not report a classifier block as a decision of the user. If you cannot tell,
  say so. Then let the user decide: the user can run the command or change the
  rule. Do not retry unless the user, after hearing about the block, tells you
  to. Do not change permission rules yourself. Continue only with work that does
  not depend on the blocked command.
