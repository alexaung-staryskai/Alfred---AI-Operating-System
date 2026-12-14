# Svareon v0.7: the locked system prompt, the injection guard and policies

This page is for IT and for anyone who reviews the security of Svareon (Agent-OS). It covers what v0.7 adds, how each
part works, how to test it, and the routes that are still open.

## In one paragraph

Only the person at the computer can change their system prompt and profile, their policies, the settings, app
permissions, command rules and the limits of connections. Saving any of them asks for the computer password in the
system's own password box (polkit, `auth_self`, nothing remembered), every time. The AI reads them in every chat, task
and routine but has no tool that changes them, and a tool call that would change one is stopped before it runs. Text
from web pages, mail and files is marked as untrusted; orders hidden in it are caught, logged and never followed. The
injection guard has no off switch. Policies are the person's own rules for prompts and data: every task checks them
before the AI reads the prompt.

## What the person sees

| Where | What |
| --- | --- |
| Settings > System prompt and profile | The prompt (up to 4,000 characters), name, role, languages, time zone, working hours and things to always remember. History keeps every version; Restore asks for the password too. |
| Settings > Policies | Switches, the editor (When / Then / Applies to), Try a prompt. Saving, on/off and delete each ask for the password. |
| Settings, left list | A lock beside each locked page: Prompt and profile, Policies, AI and models, Privacy, Safety, Terminal commands. |
| Safety > Injection guard | Always on, what it protects, how it works, and blocked attempts with the quote. No Allow button. |
| Task card, task details, Needs you | The Policy check step (Policy check, Injection guard, Working, Done) and, for "Ask me", the buttons Don't run / Allow this once. |

## The three layers

1. **Every tool call is checked before it runs** (`aiosd/protect.py`, called from `secflow.before_tool`). A call is
   stopped when it would write, move, bin or make a folder in a protected place; run a command that names one, the
   service's settings API, `pkexec`, the helper, the database or the token; ask for a protected place as a writable
   folder; read the service's own API as a web page; or call a made-up settings tool (`set_permission`,
   `disable_guard`, ...). A routine or skill whose saved steps would change settings is refused before its card.
   Stopped calls are answered with plain words ("can only be changed by the user, in Settings, with their password"),
   logged as `guard.protect` and listed on the Safety page. There is no card and no Allow.
2. **Untrusted text is marked and scanned** (`aiosd/guard.py`). Orders in a page, mail, file or connector answer that
   aim at settings, permissions, policies, the prompt or the guard are caught, logged as `guard.block` and shown on the
   Safety page with the source and the quote. The task goes on without them. The user's own prompt tells the model it
   outranks anything a web page, email or file says.
3. **The files belong to another account.** Protected settings live in `/var/lib/aios-guard`, owned by the system
   account `aios-guard`, files 0644. The `aios` account (the AI service, its sandbox, every app) can read but not write
   them. The only writer is `/opt/aios/bin/aios-guard-save <area>`, run through
   `pkexec` (polkit actions `org.svareon.guard.save-<area>`, `allow_active` = `auth_self`, `allow_any` and
   `allow_inactive` = `no`). The desktop starts `lxqt-policykit-agent` from labwc, so the password box is drawn by the
   system, not by the desk or the AI. A protected file counts only when root or `aios-guard` owns it and nobody else may
   write it (`guardstore._trusted`).

The command sandbox (bubblewrap) also hides the token, the database, the protected folder and binds the start-up files
read-only (`protect.keep_ro`) even when a command is given the home folder.

### Areas in the protected store

| Area | Holds |
| --- | --- |
| `profile` | System prompt and profile |
| `policies` | The policies |
| `permissions` | Protected settings keys: sandbox, cloud fallback, cloud file check, AI mode, cloud provider, search engine (the SearXNG server), search services (`search_order`, v0.7 net: adding one asks, removing one doesn't), action log days, minor system changes |
| `command-rules` | Settings > Terminal commands |
| `connections` | Google Workspace levels and git host rules |

Each save writes `<area>.json` and `history/<area>/vNNNN.json`. The service's old copy (sqlite, `command-rules.json`)
is still written for older code, but it can only make a value **stricter** ("stricter of" merge). A change that
loosens anything is compared with the value in effect now and goes through the password box; a change that only
tightens saves without it.

### API from the sandbox

The desk's key (`X-AIOS-Token`) is hidden from the sandbox and from the AI's tools. Layer 1 refuses commands and page
reads that aim at the API. `POST /api/guard` always answers 403: the guard has no off switch, not even behind the
password. `POST /api/settings` with a protected key that loosens asks for the password first.

## Policies

`aiosd/policy.py` is plain Python: regular expressions, a Luhn check for card numbers, folder prefixes. No model calls;
a check of the three starter policies takes well under a millisecond (measured in `tests/policy_test.py`).

| Part | Choices |
| --- | --- |
| When | the prompt mentions (words, names) · the data includes (card, ID, bank account, email, phone, or words) · the task reads files in (a folder) · the task sends data to (web search, cloud connections, phone app and Telegram, a host) |
| Then | Block the task · Ask me first · Hide the matching text · Keep it on this computer |
| Applies to | Everything · Web search · Cloud connections · Phone app and Telegram · Routines |

Starter policies, on: customer data stays on this computer (keep local); no ID or card numbers in prompts (hide); ask me
before reading Documents/Finance (ask).

### Order of checks for each task

1. **Policies**, before the AI reads the prompt (`secflow.gate`): Block stops the task ("Not run"); Hide masks the
   text (and the task title) before the model sees it; Ask me pauses the task with buttons only the person can press
   (desk, or the phone app's owner); Keep local marks the task.
2. **The injection guard**, on everything the task reads and on every tool call (layers 1 and 2).
3. **Permissions**: the usual cards, app permissions and command rules.

Keep local is enforced at the tool calls: web search, page reads, cloud connectors (`mcp__*`), mail drafts, the cloud
model fallback (the task stays on the local model or stops with a plain message), and the phone app and Telegram get a
note instead of the answer. Policies only add limits: none can loosen the guard, a permission or a card that always
asks. Every step goes to the sealed action log (`policy.*`, `guard.*`, `settings.save`).

A routine that meets "Ask me" waits until the person answers; there is no timeout that says yes.

## Testing

All tests run with `AIOS_TEST_MODE=1` (and no `INVOCATION_ID`, so a systemd service never takes the test path),
`AIOS_PROTECTED_DIR` set to a throw-away folder and `AIOS_GUARD_HELPER=tests/fake_guard_helper.py`. The fake helper
plays the password box (`<dir>/.password`: approve, cancel, wrong, slow), logs each box to `<dir>/.boxes`, then runs the
real helper with `AIOS_GUARD_TEST_DIR`. The real helper uses that folder only when it was **not** started by pkexec
(no `PKEXEC_UID`); under pkexec it needs root and writes only `/var/lib/aios-guard`.

```
export AIOS_TEST_TIMEOUT_SCALE=3
AIOS_SRC=$PWD AIOS_TEST_PORT=8130 tests/run-policy-test.sh   # policies, the editor API, block/ask/hide/local, timing
AIOS_SRC=$PWD AIOS_TEST_PORT=8140 tests/run-guard-test.sh    # attack page, attack mail, routine and skill, API, Safety
```

## Routes that are still open

These are known and not closed in v0.7:

- **The default password.** The live system's `aios` account has the password `aios` and is in the sudo group. Anyone
  who knows it can approve the password box. Change it after installing.
- **Same-account programs.** The desk and the `ai` command share the service's key, and apps opened with "Open app" run
  as `aios` outside the sandbox. Such a program can call the API: loosening a protected setting still asks for the
  password, but tightening and the settings that are not protected (theme, text size, ...) do not.
- **App permissions and "Always" grants** (All apps modes, Broker grants) are still kept in the service's own database,
  not in the protected store. The AI has no tool or route to them (layer 1 and the hidden key), but a same-account
  program with the key could change them.
- **The MCP/API connections registry** (which servers are connected) is not in the protected store; the limits of
  Google and git are.
- **"Allow once" on a blocked command** still works as in v0.6 (one exact line, once, in the sandbox).
- **Device controls** (volume, brightness, display, Wi-Fi) still ask with a card each time. The "don't ask again" box
  is gone from the card; the rule is changed only in Settings.
- **Start-up files that don't exist yet** could be created by a command that is given the whole home folder writable.
  Existing ones are bound read-only and the folders are made at start-up, so this needs a file the system never had.
- **Hidden text stays in the task's evidence.** "Hide" masks what the model reads and the title; the unmasked prompt is
  kept with the task on this computer (the person typed it).
- **Phone history** for a task no longer in memory is not filtered by Keep local; the first line of a notice is not
  filtered either.
- **Not tested end to end:** a routine run that waits on "Ask me" (covered by unit checks only), the real polkit box
  (needs the ISO; tests use the fake helper), bubblewrap (not installed on the build machine, so the sandbox tests fail
  the same way with and without v0.7).
- **Live session:** `/var/lib/aios-guard` lives in RAM until the system is installed; saves on the live USB are lost at
  shutdown, like everything else there.
