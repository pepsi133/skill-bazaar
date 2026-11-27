# Board Launcher

A launch key is a link on a board that opens something on your computer at once: a terminal tab in a
folder, a tmux session, an ssh tab, a Claude Code session in a project folder, a project in an IDE.

The key is a plain link with a URL scheme, `board-launcher://<action>/<name>`. A small helper program
on your computer receives the URL. It looks up the action and the name in a configuration file that
you own, and it refuses everything else. The browser needs no extension.

The helper is for Windows with WSL and for macOS. A different system can show no confirm window, so
an entry that asks first does not open there, and `--check` names each such entry.

The board page writes these links from the `launch` field of a card. The rules for the agent are in
`../skills/decision-board/references/launch.md`. The helper, its tests and the install scripts are
in this folder. You install the helper yourself. An agent never runs the installer.

## Platform support

- Windows with WSL and Windows Terminal: supported.
- macOS with iTerm: supported, with less test coverage than Windows.
- Plain Linux: no confirm window is possible, so an entry that asks first does not open.

Each artifact has its own frame address, so the "Always allow" choice of the browser for one board
does not cover a different artifact. See "Chrome and the frame of a board".

## The link

The board page writes the link from the `launch` field of a card. You write no link by hand. See
`../skills/decision-board/references/launch.md` for the field. For the key `tmux/demo` the page
writes this link:

```html
<a href="board-launcher://tmux/demo" target="_blank" rel="noopener noreferrer">tmux/demo</a>
```

- The link needs `target="_blank"`. A board runs in a sandboxed frame, and a plain link to a URL
  scheme does nothing there.
- Do not remove `target="_blank"` from a key on a page that sits in a sandboxed frame. With it, the
  launch starts from the main frame of a new tab, where the sandbox gate of the frame does not
  apply. A link without it depends on the sandbox flags of the frame.
- The action is one of `term`, `tmux`, `ssh`, `claude`, `ide`. The name is yours and matches `[a-z0-9][a-z0-9-]{0,63}`:
  lower-case letters, digits and `-`, with a letter or a digit first.
- The URL has no other part. A query, a fragment, an encoded character or a third path part makes
  the helper refuse it.
- The page gets no result. If the name is not listed or the launch fails, the helper shows a small
  message window with the reason for 15 seconds, at most one window each 30 seconds. A malformed
  URL gets no window. Each result is in the log.
- The window for a name that is not listed has a fixed text. It does not show the name, because the
  caller chose that name. The log has the name.
- The page cannot find out if a helper is installed. A phone shows the same links, and a tap there
  does nothing. So the board has the switch "Show launch keys on this device", and the page stores
  your choice in the browser of that device. A computer with a mouse starts with the switch on, a
  phone with it off.

## Configuration

The file is `~/.config/board-launcher/config.json`. On Windows it is in the WSL distribution, not in
the Windows profile. The helper reads the file only when each of these rules holds:

- The file is a regular file and not a symbolic link. It belongs to you, and no other user can
  write it. Keep it at mode `600`.
- The file has a maximum of 256 KB. An entry takes about 100 bytes, so that size holds more than a
  thousand entries. The helper refuses a larger file before it parses it.
- The folder of the file belongs to you, and no other user can write it. Keep it at mode `700`.
- Each folder above it, up to and including your home folder, belongs to you or to root. No other
  user can write it, unless the folder is sticky. `chmod go-w <folder>` corrects a folder that the
  helper names.
- One of these folders above can be writable by its group in one case. The group is your primary
  group, and no other account is in it. The folder of the file has no such exception.
- For a file that is not below your home folder, the same rule applies to each folder up to the
  root folder.
- A configuration on a Windows mount such as `/mnt/c` is refused, and so is a WSL home folder
  there. The folders of such a mount usually show mode `777`, so as far as the helper can see,
  any account can write there.

The helper resolves the symbolic links in the folder path first, and it checks the folders of the
resolved path. It opens the file one time and takes the owner, the mode and the content from that
one open file. The same rules apply to `install.json`, the file that the Windows install script
saves beside the helper.

```json
{
  "term": {
    "home": { "cwd": "~" },
    "sample-project": { "cwd": "~", "argv": ["ls", "-l"] }
  },
  "tmux": {
    "demo": { "session": "demo", "cwd": "~" }
  },
  "ssh": {
    "lab-vm-01": { "destination": "user@lab-vm-01" }
  },
  "claude": {
    "sample-project": { "cwd": "~", "args": ["--continue"], "confirm": true }
  },
  "ide": {
    "sample-project": { "path": "~" }
  },
  "ide_command": ["pycharm"]
}
```

This is the content of `helper/config.example.json`. Each folder in the example is your home
folder, `~`, because that folder exists on every computer. Replace it with the folders of your
projects. A folder is an absolute path, or it starts with `~`.
The `claude` entry of the example has `"confirm": true`. That value is the default for a `claude`
entry, and the example writes it so that you see the key.

| Key | Meaning |
|---|---|
| `term.<name>` | Opens a tab in the folder `cwd` (default `~`). With `argv`, the tab runs those words; without it, the tab is your login shell. |
| `tmux.<name>` | Attaches to the session, or creates it. `session` defaults to the name and matches `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`. A dot is not allowed, because tmux reads it as a separator. `cwd` is the folder of a new session. |
| `ssh.<name>` | Runs `ssh -- <destination>` in a new tab. `port` is optional, for example `"port": 22`, and adds `-p <port>` before the `--`. |
| `claude.<name>` | Runs `claude` with `args` in the folder `cwd`, in a new tab. |
| `ide.<name>` | Runs `ide_command` with `path` as the last word. No terminal tab. `path` is absolute: `/…`, `~/…`, `C:\…` or `\\wsl.localhost\…`. |
| `confirm` in an entry | `true` makes the helper ask you in a window before it opens that entry. `false` opens the entry with one click. The default is in the next table. An explicit value always wins. |
| `ide_command` | The words that start your IDE. Necessary for `ide`. |
| `claude_command` | The words that start Claude Code. Default `["claude"]`. |
| `terminal` | `"windows-terminal"` (default in WSL), `"iterm"` (default on macOS), or `{"argv": [...]}` for a different terminal: the helper adds its own command after these words. |
| `wsl_distro` | The WSL distribution for the tab. Default: the one that the helper runs in. |
| `wt_path` | The full path of `wt.exe`, if it is not on `PATH`. |

The default of `confirm` is on for each entry that starts a command:

| Entry | Default of `confirm` |
|---|---|
| `term` without `argv`, a plain login shell | `false`: one click opens it |
| `term` with `argv` | `true`: the helper asks first |
| `tmux` | `false`: one click opens it |
| `ssh` | `true`: the helper asks first |
| `claude` | `true`: the helper asks first |
| `ide` | `true`: the helper asks first |

A `tmux` entry has a session name and a folder. It has no key for a command, so it only attaches
to the session or creates it. To switch the window off for one entry, put `"confirm": false` in that
entry. To get the window for a `tmux` entry or a plain `term` entry, put `"confirm": true` in it.
The helper refuses a configuration where `confirm` is not `true` or `false`.

A command in a tab starts through your login shell, so that it finds the same `PATH` as your terminal.
The helper uses `SHELL` only when it is the full path of `bash`, `zsh`, `sh`, `dash` or `ksh` in
`/bin` or `/usr/bin`. For each other value it uses the shell of your user account with the same
rule, and then `/bin/bash`.
If the command fails, the tab stays open and shows the status.

`board_launcher.py --check` prints one line for each entry, or the first error. The line shows
the words that the entry runs, its folder, and if a question comes first.
It ends with status 1 for a broken configuration or a file that is not safe, and with status 0
for each other result. For the example
configuration of a user with the home folder `/home/user`, on Windows with WSL:

```text
term/home  runs: your login shell  folder: /home/user  confirm: no
term/sample-project  runs: ["ls", "-l"]  folder: /home/user  confirm: yes
tmux/demo  runs: ["tmux", "new-session", "-A", "-s", "demo"]  folder: /home/user  confirm: no
ssh/lab-vm-01  runs: ["ssh", "--", "user@lab-vm-01"]  folder: -  confirm: yes
claude/sample-project  runs: ["claude", "--continue"]  folder: /home/user  confirm: yes
ide/sample-project  runs: ["pycharm", "/home/user"]  folder: -  confirm: yes
terminal: windows-terminal
```

Read these lines after each change of the configuration. The words are in the form of JSON, so
no character in a word can hide. `confirm:` shows the value that applies to the entry, from the
entry itself or from the default.

A line `opens without a question` names each entry that starts a command, a connection or an IDE
and has `"confirm": false`. With `"confirm": false` in the `claude` entry of the example, the
output has these lines:

```text
claude/sample-project  runs: ["claude", "--continue"]  folder: /home/user  confirm: no
opens without a question: claude/sample-project
Each of these starts a command as soon as a link asks for it. Remove "confirm": false from an entry to get a question first.
```

After these lines, it prints one line for each entry that cannot open on this computer:

```text
missing folder: tmux/demo needs /srv/work
absent program: tmux/demo needs tmux, which is not on PATH
Edit these entries in ~/.config/board-launcher/config.json
```

On a system that is not Windows with WSL and not macOS, it also prints one line for each entry that
asks first, because no confirm window can show there:

```text
no confirm window: claude/sample-project asks first, and this system can show no window
These entries cannot open here. Put "confirm": false in an entry, or use Windows with WSL or macOS.
```

The check looks for the program on the `PATH` of the call, and it starts nothing. A program that
only your login shell finds can show as absent.

`board_launcher.py --report` prints one line about the installation and the last launch. Its fields
`folders=` and `programs=` hold the same entries, for example `folders=missing(tmux/demo)` and
`programs=absent(tmux/demo,ssh/lab-vm-01)`. Each field is `ok` when no entry has that problem. Both
install scripts print the `--check` lines at the end.

`board_launcher.py --test-link` prints one link for a name that the configuration has. A `term`
entry comes first, and an entry that can open on this computer comes before an entry that cannot.
It prints nothing when the configuration has no entry. It starts nothing.

If the folder of an entry is missing at launch, the tab shows the entry and the path of the
configuration file to edit.
The log is `~/.local/state/board-launcher/log`.

### Environment

The helper reads these variables:

| Variable | Use |
|---|---|
| `BOARD_LAUNCHER_CONFIG` | The path of the configuration file. It wins over each other source. |
| `XDG_CONFIG_HOME` | The configuration is `$XDG_CONFIG_HOME/board-launcher/config.json` when `BOARD_LAUNCHER_CONFIG` is not set. |
| `XDG_STATE_HOME` | The state folder is `$XDG_STATE_HOME/board-launcher`. |
| `HOME` | Your home folder: the default place of both folders, the value of `~` in an entry, and the last folder of the check of the configuration. |
| `SHELL` | The shell that runs the command of a tab. See the rule above. |
| `PATH` | Where the helper finds the terminal program, the program of an entry and the program that shows a window. |
| `BOARD_LAUNCHER_DRY_RUN` | The value `1` makes a dry run: the helper prints the command and starts nothing. |
| `WSL_DISTRO_NAME` | On Windows, the distribution for the tab when the configuration has no `wsl_distro`. |
| `WSLENV` | On Windows, the helper adds one name to it for the program that shows a window. |

The order for the configuration path is `BOARD_LAUNCHER_CONFIG`, then
`$XDG_CONFIG_HOME/board-launcher/config.json`, then `~/.config/board-launcher/config.json`. A
variable that is empty counts as not set. The order for the state folder is
`$XDG_STATE_HOME/board-launcher`, then `~/.local/state/board-launcher`.

When `HOME` is absent, the password database of the system gives the home folder. So a call with
an empty environment still reaches your real configuration and your real state folder. A test or
a second copy of the helper must set `HOME`, `XDG_STATE_HOME` and `BOARD_LAUNCHER_CONFIG` to stay
away from the real folders.

The state folder holds the log and the marks of the limits. The helper creates it with mode `700`.
It refuses a state folder that is a symbolic link or that belongs to a different user, and it
opens nothing then. A state folder of yours with a wider mode stays in use: the helper sets mode
`700` on it at the next launch and writes one log line about the change. Both install scripts set
mode `700` on the state folder too.

## Install on Windows 11 with WSL

Run these commands inside WSL, in the folder `launcher/`. They need no administrator rights. Start
each script with `bash`, so that the file needs no executable bit.

1. See what the script changes: `bash helper/install-windows.sh --dry-run`.
2. Install: `bash helper/install-windows.sh`.
3. Edit `~/.config/board-launcher/config.json`.
4. Check it: `python3 -I ~/.local/share/board-launcher/board_launcher.py --check`.
5. Test without a browser. The script prints the command at its end, with a link for a name that
   your configuration has. With the example configuration it is
   `(cd /mnt/c && cmd.exe /c start "" "board-launcher://term/home")`, and a Windows Terminal tab
   opens in your home folder. `board_launcher.py --test-link` prints the link again.
6. Click a launch key. Chrome asks before it opens the helper.

The script writes one registry key, `HKCU\Software\Classes\board-launcher`, with this command:

```text
"C:\Windows\System32\conhost.exe" --headless "C:\Windows\System32\wsl.exe" -d <distribution> -e /usr/bin/python3 -I <home>/.local/share/board-launcher/board_launcher.py "%1"
```

`conhost.exe --headless` starts `wsl.exe` with a console that has no window. So no console window
and no terminal tab opens when Windows starts the helper.

A security product can flag that start chain. The fallback is the plain `wsl.exe` command: the
same command without `conhost.exe --headless` in front. To register it, install with
`BOARD_LAUNCHER_PLAIN_WSL=1 bash helper/install-windows.sh`. With the plain command, a console tab
flashes on each launch. To go back, install again without the variable.

The `--headless` option is not in Microsoft's documentation. So check one launch after a Windows
update.

`-I` is the isolated mode of Python. Python then loads no module from the folder of the helper,
from `PYTHONPATH` or from your user site folder. The macOS application starts the helper the same
way, and the helper starts itself the same way inside the tab.

It copies the helper to `~/.local/share/board-launcher/` and saves the full path of `wt.exe` beside
it, because the folder of `wt.exe` is not on `PATH` when Windows starts the helper. If you have no
configuration file, it creates one from `helper/config.example.json`. Install again after the
helper changes.

The helper refuses a configuration below a folder that a different account can write. The error
names the folder, and `chmod go-w <folder>` corrects it.

`bash helper/uninstall-windows.sh` removes the registry key, the copied helper, the log and the other
state files. It keeps the configuration file.

The uninstall cannot remove the "Always allow" choice that Chrome stored. After a new install the
old choice is active again, and Chrome asks no question. To remove the choice, open "Delete
browsing data" in Chrome and delete "Cookies and other site data" for all time. That removes the
choice for every site, and it signs you out of sites.

## Install on macOS

Read `helper/install-macos.sh` before you run it. You need iTerm. tmux is necessary only for the
`tmux` action.

1. Run `bash helper/install-macos.sh` in the folder `launcher/`.
2. When the script created your configuration from the example in this run, it opens the test
   link `board-launcher://term/home`. An iTerm tab in your home folder is the expected result.
   When your configuration was there before, the script opens no link, because the link can start
   a command of that configuration. It prints the command `open "<link>"` for you to run.
   macOS can ask one time if Board Launcher can control iTerm.
3. The script asks if an iTerm tab opened. It then prints one line that starts with
   `board-launcher report:`. That line is a diagnostic for you: the system, the Python version,
   the terminal and the state of the configuration.
4. The script then prints what each entry of your configuration runs, and one line for each entry
   that cannot open yet. Without tmux, each `tmux` entry is in those lines.

The script builds a small AppleScript application, `~/Applications/Board Launcher.app`, that
registers the scheme and passes each URL to the helper. With `"terminal": "iterm"` the helper asks
iTerm, through AppleScript, for a new tab that runs the command. macOS asks once if the application
can control iTerm. `bash helper/uninstall-macos.sh` removes the application, the helper and the
state files.

The helper refuses a configuration below a folder that a different account can write. The error
names the folder, and `chmod go-w <folder>` corrects it. On macOS your primary group is `staff`,
and each account is in it. So a folder that its group can write is refused there.

The uninstall keeps these items, and its last lines name them:

- The configuration file.
- The "Always allow" choice in Chrome. See the Windows section for how to remove it.
- The permission of Board Launcher to control iTerm. `tccutil reset AppleEvents local.board-launcher`
  removes it.

## Security

The list in your configuration limits what opens. It does not limit who asks.

- Any program on your computer can open a `board-launcher://` URL and so open each listed name.
- Any web page can ask Chrome to open one. Chrome asks you the first time for each origin.
- After you tick "Always allow" for a board, every page on that origin can open each listed name,
  at any time and without a question. That includes each card that an agent writes. It is expected
  to include each later version of the board. It does not include a different artifact.

So list a name only if it is safe that a stranger opens it at a bad moment. `--check` shows what
each name runs and which names open without a question.

The helper asks you in a window before it opens an entry that starts a command: a `term` entry
with `argv`, and each `ssh`, `claude` and `ide` entry. The window shows `action/name`. The helper
opens nothing unless you click OK within 30 seconds. If the window cannot show, the helper opens
nothing and writes the error to the log.

A `tmux` entry and a plain `term` entry open with one click, because they start no command of
their own. Set `"confirm": true` in a `tmux` entry when its session holds a privileged shell.
Set `"confirm": false` in an entry only if it is safe that a stranger starts its command.

The window has the buttons OK and Cancel, and Cancel is the default button. No letter key answers
it. Enter, Space, Escape, a closed window and the end of the wait all open nothing.
On Windows, the helper shows this window and each message window without a console window and
without a terminal tab.

The text of a card comes from an agent, and that text can be hostile. Against a hostile caller the
helper does this:

- It accepts one argument that matches `board-launcher://<action>/<name>` as a whole, with a
  maximum of 128 characters.
- The action and the name are keys for a lookup in your configuration. Only values from the
  configuration become part of a command. A name that is not listed is refused.
- It starts programs with a list of words, never through a shell line made from input. The tab
  starts the helper a second time with the two names, so the real command never passes through the
  command line of the terminal program.
- The Windows command starts the helper through `wsl.exe -e`, which runs the program directly with
  the URL as one argument. A launcher that passes the URL through a shell (`wslg.exe`, `wsl.exe`
  without `-e`, `bash -c`) must never replace it, because a shell can run text from the URL as a
  command.
- It starts a maximum of one program each second, and the same name a maximum of one time each
  5 seconds. Each launch of a listed name also takes the shared slot of 1 second.
- So a caller that repeats one listed name cannot hold the launch slot of a different name for more
  than that 1 second. This limit is about launch slots only. The question ceilings below are
  different limits. A caller that rotates through many listed names can delay your click. Each such
  launch opens a visible tab or asks you first.
- It shows a maximum of one message window each 30 seconds.
- A request for a name that is not listed, and a malformed request, take no launch slot.
- It asks before it starts a command, unless the entry has `"confirm": false`.
- It asks one confirmation question at a time. It refuses a request that comes while a question is
  open, with the log state `refused (a question is open)`. That request takes no launch slot.
- After a question gets Cancel or no answer, it asks no new question for that name for 30 seconds.
- After 3 such questions for one name in 5 minutes, it asks no new question for that name. The log
  state is `refused (this key was declined too often)`. A different name still gets its question.
- After 6 such questions for all names together in 5 minutes, it asks no new question for any
  name. The log state is `refused (too many questions were declined)`.
- Each ceiling is a denial that a caller can trigger. A caller that repeats one listed name stops
  that name only. A caller that rotates through the listed names and raises 6 questions that get
  no answer stops each entry that asks first for 5 minutes. An entry that opens without a question
  still opens. The design prefers this denial to a stream of windows that has no limit.
- An OK answer takes no question slot. So a caller can raise one question after the other while you
  accept each one. Each OK opens only an entry that your configuration lists.
- It writes its log and its other state files only as regular files, never through a symbolic link.
- It opens nothing when it cannot write the log. A log that is a symbolic link is the state error
  `the state file … is a link or not a regular file`.
- `--report` reads the last 4 KB of the log, and only when the log is a regular file.
- It reads the configuration through one open file, below folders that only you or root can
  change. See "Configuration" for the rules.
- A window shows a name only after the helper found it in your configuration.
- The log keeps the length of a malformed input, not its text. It keeps a name only when the name
  matches the name rule. A log line has no control character and a maximum of 300 characters.

A caller can choose which listed target opens and when. It cannot add a target, a host, a folder or
a command.

A secret in the URL adds little. Every reader of the board, and every agent that writes a card, sees
the links.

Chrome gives a second barrier: it asks before a page opens an external program, and it remembers
"Always allow" for each origin separately. A different site must get its own approval.

On Windows, the URL goes into a command line, and a caller other than Chrome can put quotes in it
to add arguments
([Microsoft's warning](https://learn.microsoft.com/en-us/previous-versions/windows/internet-explorer/ie-developer/platform-apis/aa767914(v=vs.85))).
The helper refuses every call that has more than one argument. An added argument comes after the
URL, so an option is never the first argument. `--run` takes two names and looks both up in your
configuration. `--check`, `--report` and `--test-link` start nothing.

### Known limits

- A URL scheme carries no identity of the caller. The helper cannot find out which page or program
  asked. So each program that shows links can ask the helper for a listed name.
- After you tick "Always allow" for a board, each page on the address of that board can open a
  listed name without a question from Chrome. A program on your computer can do that at any time.
- The protection is the list that you own, and the confirm window. Read `--check` after each change.
- Each question ceiling is a denial that a caller can trigger. See the list above.
- On Windows, `%NAME%` in a link is replaced by the value of that environment variable before the
  helper reads the link. So the helper can see and log text from the environment in place of the
  text of the link. The name rule still decides, and a name that is not in the configuration
  opens nothing.
- A launch opens a tab that takes the focus. Text that you type at that moment can go to that tab.
  The helper cannot prevent this. Keep `confirm` on for an entry that takes input.
- An `ssh`, `claude` or `ide` entry starts a program of your own configuration. The helper checks
  the form of each value. It cannot check what that program does.
- Each user account on a computer needs its own install and its own configuration.
- The exception for a folder that your own group can write trusts the local account list: the
  group database and the password database of the computer. The helper cannot see an account
  that those databases do not list. A directory service often does not list all accounts there.
  So a group that several accounts share can look private on such a computer.
- The check of the folders stops at your home folder. The helper does not check the folders above
  the home folder. It trusts the administrator of the computer for them.
- The helper does not check the folders above the state folder. A user who can write one of them
  can put a different folder in the place of the state folder. The helper then refuses a folder
  that is a symbolic link or that belongs to a different user.
- The helper trusts its environment. A program that sets `HOME`, `BOARD_LAUNCHER_CONFIG` or
  `XDG_CONFIG_HOME` for the helper chooses the configuration. Such a program can already start
  commands as you.

## Chrome and the frame of a board

- A board runs at `https://<artifact id>.frame.claudeusercontent.com`, in a frame inside `claude.ai`.
- `<artifact id>` is the id of the artifact itself, so each artifact has its own frame address.
- Chrome stores "Always allow" for the origin of the frame, not for `claude.ai`
  ([source](https://chromium.googlesource.com/chromium/src/+/HEAD/chrome/browser/external_protocol/external_protocol_handler.cc)).
  Chrome usually offers that choice on a board page.
- So "Always allow" that Chrome stores for one board does not cover a different artifact. Each
  board gets its own question.
- The address carries the artifact id and not the page version. So the stored choice stays when a
  new version of the page is published.
- A different account that views a shared artifact can get a different address. Chrome then asks
  that account its own question.
- After the program starts, Chrome closes the empty tab that the click opened, unless it is the
  only tab. If you cancel the question, the empty tab stays.
- The launch path of Chrome does not read the opener or the referrer, so `rel="noopener noreferrer"`
  on a key does not change a launch.
- Chrome blocks a second launch that has no new user gesture: one click, one launch. A page script
  cannot start several keys in a row.
- The Chrome policy
  [`AutoLaunchProtocolsFromOrigins`](https://chromium.googlesource.com/chromium/src/+/HEAD/components/policy/resources/templates/policy_definitions/Miscellaneous/AutoLaunchProtocolsFromOrigins.yaml)
  can remove the question for one scheme and a list of origins. A host in the list matches its
  subdomains, so `https://frame.claudeusercontent.com` matches every artifact of every author. Then
  only the list in your configuration stands between a page of a stranger and your computer. This
  setting is not recommended.

## Troubleshooting

- A click opens a blank tab and nothing else: the helper is not installed on this computer. Chrome
  shows no question when the system has no handler for the scheme.
- Chrome asks on each click and shows no "Always allow" tick box: Chrome usually offers the choice
  on a board page, and a question on each click is also normal on some setups. Chrome offers the
  tick box only for some page origins.
- Chrome asks again after you ticked "Always allow": a different board is a different artifact
  with its own address, so Chrome asks one time for each board. The address does not
  change with a new version of the same board, so no new question comes then.

## URL catalog

Use a scheme that an application registers itself when it does the job. Use `board-launcher://`
when you need a terminal tab, a working folder, or a session.

"Documented" means that the vendor documentation gives the form.

### Schemes that applications register

| Opens | URL | Windows 11 | macOS |
|---|---|---|---|
| VS Code, file | `vscode://file/<full path>[:line[:column]]` | Documented | Documented |
| VS Code, folder | `vscode://file/<full path>/` | Documented | Documented |
| VS Code, folder in WSL | `vscode://vscode-remote/wsl+<distribution>/<path>` | In the source, not in the documentation | Does not apply |
| VS Code, folder through Remote-SSH | `vscode://vscode-remote/ssh-remote+<host>/<path>` | Fits the documented form, not confirmed | Fits the documented form, not confirmed |
| Claude Code in a folder, new session | `claude-cli://open?cwd=<absolute path>[&q=<prompt>]` | Documented | Documented |
| Claude Code in VS Code, resume a session | `vscode://anthropic.claude-code/open?session=<session id>` | Documented | Documented |
| Claude Desktop, SSH session | `claude://code/new?ssh_host=<user@host>[&ssh_folder=<path>]` | Documented | Documented |
| JetBrains IDE, file in a project that the IDE knows | `jetbrains://<ide>/navigate/reference?project=<name>&path=<relative path>[:line]` | In the source. JetBrains Toolbox handles the scheme | The same |
| JetBrains IDE, file or project by path | `idea://open?file=<absolute path>` | Not known | In the source for IntelliJ IDEA. `pycharm://` not known |
| Slack | `slack://open`, `slack://channel?team=<team id>&id=<channel id>`, `slack://user?team=<team id>&id=<user id>` | Documented | Documented |
| ssh | `ssh://user@host[:port]` | No program registers it | Terminal registers it. iTerm takes it when a profile has the scheme `ssh` in its URL Schemes setting |
| iTerm, run a command | `iterm2:/command?c=<command>[&d=<folder>]` | Does not apply | Documented. iTerm shows a review window each time |
| Windows Terminal | none | No scheme. [Request open](https://github.com/microsoft/terminal/issues/4842) | Does not apply |

Notes:

- VS Code asks "An external application wants to open …" for each file or folder URL, with a
  checkbox to stop the question. A remote URL opens a folder, or a file when it ends in `:<line>`.
- `claude-cli://` has no parameter that resumes a session. Claude Code registers the scheme for the
  user. The prompt in `q` is filled in, not sent.
- The JetBrains `navigate` form finds a project by name among the open and the recent projects. It
  cannot open a project by path.
- A bare `iterm2://` URL reaches iTerm and does nothing. The form has one slash:
  `iterm2:/command?c=…`.
- `ssh://` handlers have a history of option injection through the host part. iTerm fixed its
  handler in 3.5.0. Put no `ssh://` link on a board from text that an agent wrote.

Sources:
[VS Code](https://code.visualstudio.com/docs/configure/command-line),
[Claude Code deep links](https://code.claude.com/docs/en/deep-links),
[Claude Code in VS Code](https://code.claude.com/docs/en/vs-code),
[Claude Desktop](https://code.claude.com/docs/en/desktop),
[JetBrains platform source](https://github.com/JetBrains/intellij-community/blob/master/platform/lang-impl/src/com/intellij/navigation/NavigatorWithinProject.kt),
[JetBrains Toolbox](https://www.jetbrains.com/help/toolbox-app/daemon.html),
[Slack](https://docs.slack.dev/interactivity/deep-linking),
[iTerm URL scheme](https://iterm2.com/documentation-url-scheme.html),
[iTerm profiles](https://iterm2.com/documentation-preferences-profiles-general.html).

### The scheme of the helper

Each row needs an entry in your configuration. Both systems support each row.

| Opens | URL |
|---|---|
| Terminal tab in a folder, with an optional command | `board-launcher://term/<name>` |
| tmux session in a terminal tab, attach or create | `board-launcher://tmux/<name>` |
| ssh in a terminal tab | `board-launcher://ssh/<name>` |
| Claude Code in a folder, with your arguments (`--continue`, `--resume <id>`) | `board-launcher://claude/<name>` |
| Project in an IDE, by path | `board-launcher://ide/<name>` |

## Limits

- No result on the page, and no detection of the helper.
- The helper needs Python 3.8 or later: in the WSL distribution on Windows, `/usr/bin/python3` on
  macOS. On macOS that program is a stub until the Command Line Tools are installed, so the
  install script stops without them.
- The tab opens in the Windows Terminal window that you used last.

## The other route: a browser extension

An extension with a content script in the board frame and Chrome Native Messaging to a local host
program can do the same job. This repository ships no extension.

| | URL scheme and helper | Extension and native host |
|---|---|---|
| Parts to install | Helper and one registration | Extension, host program and one registration |
| Who can call it | Any page, after the Chrome question, and any local program | Only the extension, on the boards that you allow |
| Result on the page | None | Yes: started, refused, or the error |
| Keys hidden where it cannot work | A switch for each device | Automatic |
| Chrome question | One time for each origin, so one time for each board | None |
| Permissions | None in the browser | `nativeMessaging`, and access to `claude.ai` pages to read the address of the board |
| Chrome Web Store | Not necessary | A review that looks hard at `nativeMessaging`, or an unpacked extension that Chrome warns about |
| Browsers | Each browser that passes the scheme to the system | Chrome and browsers that load its extensions |

Change to the extension if you need the result on the page, or if Chrome asks again after each new
version of the board.

## Tests

```bash
python3 -m unittest discover -s tests -p '*_test.py'
```

The tests call the helper with `BOARD_LAUNCHER_DRY_RUN=1`, so nothing starts. A dry run comes only
from that variable in the environment of the helper, writes the log line `dry-run <action>/<name>` in
place of `ok <action>/<name>`, and takes no launch slot and no question slot, so it is never refused
as too fast. A dry run also takes no slot of the message windows and shows no window. Its reply has
`"note": "dry-run"` and the text of the window. A dry run reports the same error as a launch for a
configuration error, a system that can show no window, a state folder or a state file that cannot
be used, and a missing folder of `--run`. It does not try the window and the terminal program. The tests of the slots run the helper in the test
process with the start replaced. Each test sets `HOME`, `XDG_STATE_HOME` and
`BOARD_LAUNCHER_CONFIG` to a folder of its own.
The tests cover valid URLs,
names that are not listed, malformed and hostile URLs, shell characters, long input, option-like
arguments, bad configuration files, missing folders, absent programs and the default of `confirm`.
