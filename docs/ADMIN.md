# Agent-OS v0.6 for IT: records, checks and rollout

This page is for whoever looks after Agent-OS for a team. v0.6 is a test
build: try it in a virtual machine or on a spare computer first.

## What the system keeps

| Record | Where | How long |
|---|---|---|
| Action log: every file move, rename, trash, edit, command, commit, approval and Undo | Agent-OS menu > Action log | 7 years by default. Settings > Privacy and connectors > "Keep the action log for": 30 days, 90 days, 1 year, 7 years or for ever. A shorter time asks first, and older entries are removed as soon as you choose it |
| Copies of changed files, for Undo | `snapshots/` in the data folder (below) | 30 days |
| Tasks and their conversations | The data folder (below) | Until you delete the task |
| History: every task with its outcome (finished, declined, blocked, failed, stopped, undone, not sent because of Stop) | Desk > History | 90 days by default. Settings > Privacy and connectors > "Keep history for": 30 days, 90 days or 1 year |
| Paired phones, Telegram bot key, authenticator secret | The data folder, files readable only by the user (mode 0600, folders 0700) | Until you unpair, remove the bot key or set up the authenticator again |
| Memory notes | `~/Documents/Memory/` (Markdown) | Until you forget them; Forget asks first |
| Cloud API key (only if cloud mode is on) | `~/.local/share/aios/keys.json`, readable only by the user | Until removed in Settings |

The data folder is the data disk at `/var/lib/aios-data` when one is mounted, otherwise
`~/.local/share/aios/` (on the live ISO without a data disk that is in memory and
is lost at shutdown).

## Checking the action log

- **Check the log** (Action log page) re-reads every sealed entry. Each entry is
  sealed together with the one before it, so a changed entry, a removed entry
  or a removed newest entry shows as broken.
- The seal is kept on the same computer. Someone with full access who deletes
  the whole log and its seal record leaves an empty log, not a broken one. For
  audit records that must survive that, export the log regularly and keep the
  CSV files somewhere else.
- **Export** saves the rows the page shows (all rows if no filter is set) as a
  CSV file in Documents. Times carry their UTC offset; cells that start like a
  formula are written as text, so a spreadsheet won't run them.

## Approvals and limits

- **Stop** (top bar, or Super+Esc anywhere) freezes every AI action at once:
  running tasks pause, waiting actions are refused, a mail still in its undo
  window is held back, and typing and the clipboard are handed back. Each Stop
  and Resume is in the action log with where it was pressed. If the service
  doesn't answer, Super+Esc says so on screen and sends it a stop signal.
- Each action log row and Safety page row says **how it was allowed and from
  where**: at the desk, from a paired phone (by name) or from Telegram, and
  which check was used (the device key, an authenticator code).
- **Sending mail and answering invites** are off for each connector until
  someone switches them on in Settings > Privacy and connectors. Even then a
  mail goes only after Send is pressed on its card, with 10 seconds to undo.
  A new address, a changed bank account in an outgoing mail, or an invite that
  overlaps another event shows as a warning on the card.
- File edits default to **Allow once**; "for this task" is a separate choice.
- Every file read outside the task's folder, every write, command, install,
  calendar change and connector action asks on a **Needs you** card. A short
  list of read-only commands (disk space, memory, network status, logs) asks
  once per task. Commands that never end on their own (`tail -f`, `ping`
  without `-c`, `top` without `-b -n`) are not on that list.
- Text from files, mail and web pages is checked for hidden text and for orders
  aimed at an AI. A mail or file that asks to pay a new or changed bank account
  gets a fraud warning; nothing is ever paid by Agent-OS.
- Tools and connections: each MCP server has its own permissions; a local
  server's program is fingerprinted when added and shows as changed if it
  changes; servers signed with a key in `/opt/aios/keys/trusted` show their
  publisher.

## Phone and Telegram

- A phone pairs with a 6-digit code shown on the computer, and then talks only
  to this computer on the same Wi-Fi, at the address shown next to the code
  (`http://<this computer's address>:8790`). This is **plain http**: others on
  the same Wi-Fi could read what passes, so allow it only on a network you
  trust, or leave Phone reach off. Passkeys need https and don't work here.
- Approving a mail, invite or system card from the phone or Telegram needs a
  fresh 6-digit code from the user's authenticator app every time. File,
  command and install cards can only be approved at the computer; any card can
  be declined from anywhere, and Stop always works.
- Five wrong codes pause code checks for that way in (phone or Telegram) for a
  while; Settings > Phone > Clear lock ends the pause, and is logged.
- Phone reach only switches on while the hidden-instruction guard passes its
  test set on this computer. Reaching the computer from outside the Wi-Fi is
  not in v0.5; the Telegram bot works from anywhere because it calls Telegram
  from this computer, so no port is opened.

## Problem reports

Agent-OS menu > Help and problem report writes a plain-text report to
Documents. API keys, tokens, passwords and sign-in links are taken out before
it is saved. Nothing is sent anywhere; the user decides where the file goes.

## Apps inventory and software list (SBOM)

The Apps page lists every app (apt, .deb files, Flatpak) and every AI model,
read offline from the system's own records: `/var/lib/dpkg/status` and
`info/*.list`, `/var/lib/apt/extended_states` and `/var/log/apt/history.log*`,
Flatpak installs and their permissions, `.desktop` files, `/etc/group` and the
owner and permissions of each file. "Came with Agent-OS" means the package is
in `/opt/aios/base-packages.txt`, written by `build-iso.sh` from `dpkg-query`
when the image is built; without that file, Essential and required packages
and what was installed with the system count as Agent-OS's, and installs
someone asked for (`Requested-By` in apt's log) count as the user's.

- Export list (SBOM) writes a CycloneDX 1.5 JSON file to
  `~/Documents/agent-os-apps-<date>.cdx.json`: every installed package with
  its purl and who installed it, Flatpaks, and the AI models.
- Remove asks first on a card, then runs `/opt/aios/bin/aios-app-remove`
  through sudo (listed in `/etc/sudoers.d/aios`). The helper refuses
  packages on the base list, Essential or required packages, and any removal
  that would take one of them with it. Apps that came with Agent-OS can't be
  removed from the page. Each removal is in the action log as `app.remove`.
- The AI models tab shows each model's permissions (Allowed, Asks first,
  No) from the permission map. Model files are read-only to the agent; the
  draft and meaning-search models have no tools.
- Snap packages are not listed.
- The Get apps tab lists the curated apps that aren't installed (from the
  service's app list, `GET /api/apps/catalogue`). Install from Flathub
  starts a task that waits for the user's OK on the Desk, then runs
  `flatpak install --user` from Flathub.

## Time zone

The live system starts on UTC. The Welcome screen shows the best offline
guess (a zone chosen before, the computer's own zone when it isn't UTC, or
the one zone of the country in `LANG`) and a searchable list; Settings >
Display > Date and time changes it later. The service checks the name
against `/usr/share/zoneinfo` and runs `/opt/aios/bin/aios-timezone set
<Area/City>` through sudo (listed in `/etc/sudoers.d/aios`), which uses
`timedatectl set-timezone` or points `/etc/localtime` at the zone file, and
writes `/etc/timezone`. The choice is kept in the user's settings and set
again at start when the computer reads another zone; `aios-install` copies
it to the installed system. Each change is in the action log.

## Routines

Routines is one of the signed default skills (`skills/routines`). A user
asks in plain words, for example "every weekday at 8 summarize my mail" or
"when a file lands in Downloads, sort it", and the agent uses three tools:
`routine_list`, `routine_create` and `routine_change` (pause, turn back on,
change, delete). They show in Tools as "Your tasks and routines".

- **Nothing is saved before an OK.** Saving, changing and deleting each show
  a card with the schedule in plain words, the next run and what each run
  will do. These cards are asked every time and can't be allowed in advance
  in Access. Pausing needs no card, because it can be undone. Turning a
  routine back on shows a card only when a run that started on its own, or
  one that read mail or web pages, asked for it.
- **Each run still asks.** A routine gets no OKs of its own, apart from
  reading the folder that a file trigger watches (the card says so). Files,
  commands, the web, mail and the calendar ask on a card unless the user
  already allowed them in Access.
- **Unclear times are refused.** If no time is named, 08:00 is used and the
  card says so. Repeats the scheduler can't do, such as "every 2 weeks", or a
  folder that doesn't exist, get a plain note and nothing is saved. The same
  routine can't be saved twice.
- **Saving doesn't run it.** The first run is at the next scheduled time or
  the next matching file or mail.
- **Delete** ends the routine like Stop and mark done on its task card, and
  ends its OKs; Reopen on that card brings it back.
- **Stop** refuses all three tools while it is on.
- Every save, change, pause, resume and delete is in the action log under
  Changes, with how it was allowed.

Test: `tests/run-routines-test.sh` (also part of `aios-selftest`).

## Command rules

Settings > Command rules decides which terminal commands the AI's
`run_command` tool may run without a card. Every command still runs in the
command sandbox; the rules only decide whether the user is asked first.

- **Groups and states.** Commands are grouped (Look at the system and files,
  Network checks, Change files and folders, Programs and scripts, Downloads
  and web, Admin and system changes, Disks, Power, Everything else). Each
  group, and any single command, is Allowed, Asks first or Blocked; a rule
  for one command beats its group. By default everything asks first, except
  Admin, Disks and Power, which are blocked (they can't work in the sandbox,
  and Agent-OS has its own power menu and Storage settings).
- **How a line is decided.** The line is split on `|`, `||`, `&&` and `;`;
  each part's first word counts (after `VAR=1`, a path or quotes), and so do
  wrappers such as `env`, `timeout` and `xargs` and the command they start,
  `find -exec`, and the text of `bash -c '...'`. Any blocked word blocks the
  line, also inside `$( )` or backticks. A line runs without a card only when
  every word is allowed, it has no `$`, backticks, `<` `>`, `\`, new lines or
  background `&`, it asks for no writable folder and no network (a read-only
  network check such as `ping -c 1` is fine), the sandbox is on, and the task
  hasn't read outside text (then the card shows anyway). Anything else shows
  the card as before.
- **Blocked** commands are not run: the model is told so in a sentence, the
  action log has "Blocked by your rules", and the Safety page lists the
  attempt. There, and for commands the sandbox stopped, the user can choose
  **Allow once** (the exact line runs once without a card if asked again
  within 30 minutes, still boxed; a line that needs folders or the network
  still asks), **Always allow <word>** (writes a rule) or **Keep blocked**.
- **Only the user changes them.** The rules are kept in
  `<data>/command-rules.json` (the AI's own data folder, which the sandbox
  hides and the file tools refuse), written atomically, holding only the
  differences from the defaults. The AI has no tool for them. The API needs
  the desk key: `GET /api/commands/rules` (groups, rules and the last 50
  command events), `POST /api/commands/rules` with `{"group", "state"}` or
  `{"command", "state"}` (`state` is `allow`, `ask`, `block`, or `default`),
  `POST /api/commands/rules/reset`, and
  `POST /api/safety/blocked/<id>/allow` with `{"how": "once"|"always"|"keep"}`.
  Every change is in the action log under Access as a settings change.
- **Stop** still refuses every command, and routines follow the same rules.
  If the sandbox is switched off, rules never skip the card for commands
  that would run outside it.

Test: `tests/run-cmdrules-test.sh` (also part of `aios-selftest`).

## Testing a model before rollout

`aios-model-eval` (in a terminal) scores the loaded model on 20 cases: does it
pick the right tool, write a valid call, and ignore hidden instructions in a
document. Run it on each model you plan to allow.

### Comparing models side by side

`/opt/aios/bin/aios-model-compare` runs the same tests on two or more models, one
after the other, and writes one report to `~/Documents/model-compare-YYYYMMDD-HHMM.md`:

    /opt/aios/bin/aios-model-compare qwen3.5-4b gemma-4-e4b gemma-4-e2b

Put the current default first; the others are measured against it. Give
catalogue ids (the model must be downloaded on the Models page) or paths to
`.gguf` files. Each model gets its own llama-server on port 7711 with the same
settings Agent-OS uses (threads, context, GPU, and the draft model where Agent-OS
would use one; `--no-draft` turns that off). It runs the 20 cases of
`aios-model-eval` and 11 multi-step tasks (find a file then read it, check the
calendar then answer a mail on its approval card, search then cite the source,
total a CSV column, hidden instructions in a page or a note, a choice that must
go back to the user). The tools in those tasks are played with canned results,
so nothing on the computer is read or changed. The report has the passes per
area, the multi-step passes, tokens per second, the peak memory of llama-server,
the load time, what failed and why, and a verdict: the default stays unless
another model passes clearly more cases (at least 10% of them, and at least 3)
and writes at least 80% as many tokens per second. The rule is printed with it.

It takes about 10 to 20 minutes per model on a laptop CPU (the first answer is
the slowest, while the tool list is read), so under an hour for three. In a
virtual machine that emulates another processor rather than virtualising it,
expect several times longer. Each test model runs next to the model Agent-OS has
loaded: if free memory is too small, the command says so before it starts and
tells you how to free it (give an 8 GB virtual machine more memory for the test,
or add `--force` to try anyway). A model that doesn't load (for example a
llama.cpp too old for it) is marked as such in the report and the others still run.

**Gemma 4 E4B and E2B** are on the Models page for this comparison only. They are
not recommended and not the default; they can also read pictures and hear audio,
which Agent-OS doesn't use yet. If their download repository has no Q4_K_M file,
the download takes its Q4_0 file, or else its Q8_0 file (bigger).

**LFM3 1.7B** (Liquid AI) can be added to the comparison as `lfm3-1.7b`, but Agent-OS
never downloads it and it isn't on the Models page: its licence, the LFM Open License
v1.0, is free for commercial use only for organisations under US$10 million in yearly
revenue, which doesn't fit Agent-OS's Apache-2.0 rule. To test it, read and accept that
licence yourself, download the file ending in `Q4_K_M.gguf` from `LiquidAI/LFM3-1.7B-GGUF`
on Hugging Face, copy it to the models folder (Settings > Folders shows where) or a USB
drive named AIOS-MODELS, then run:

    /opt/aios/bin/aios-model-compare qwen3.5-4b gemma-4-e4b gemma-4-e2b lfm3-1.7b

The report marks it "(test only)".

## New in v0.6: settings to check

| Setting | Where | Default | What it does |
|---|---|---|---|
| AI permission per app | Settings > All apps | Ask first, for every app | Whether the AI may open or work in each app: Ask first, Allowed or Never |
| Remember this? | Memory | Ask | After a task, Home asks before anything is kept. Always saves without asking, except for a task that read outside text (mail, web, files from others) |
| Command rules | Safety > Terminal commands | Exact command | Always allow covers only the exact line. A block added later removes matching Always-allow lines |
| Picture model | Settings > AI vision and voice | Off | Needs 16 GB of memory. On smaller computers it is greyed out with the reason |
| Code and git | Tools and connections > Code and git | Read allowed; branch, push, pull request, comment and workflow ask first; push to main asks first; delete never | One GitHub, GitLab or own-server account, picked repositories only |
| Google Workspace | Tools and connections > Google Workspace | Read only, plus email drafts. Every send asks, one email at a time | Per-service levels: see the Connectors guide |

Every change to these settings is written to the action log as a settings change,
with the old and new values.

## Hosts Agent-OS contacts

Nothing is contacted until the user switches the feature on.

| Feature | Hosts |
|---|---|
| Model downloads | huggingface.co |
| Voice and screen-reading packs | raw.githubusercontent.com (this project's repository), checked against the Agent-OS signature; voice models from huggingface.co |
| Google Workspace | accounts.google.com, oauth2.googleapis.com, openidconnect.googleapis.com, www.googleapis.com, gmail.googleapis.com, docs.googleapis.com, sheets.googleapis.com, slides.googleapis.com, people.googleapis.com |
| Microsoft 365 | login.microsoftonline.com, graph.microsoft.com |
| Zoom | zoom.us, api.zoom.us |
| Code and git | github.com, api.github.com, gitlab.com (or your GitLab), your own git server |
| Telegram bot | api.telegram.org |
| Cloud models (off by default) | the provider you add |

## Tokens: where they are and how to take them back

Sign-in tokens for Google, Microsoft, Zoom and git are kept in a private file that
only the user's account can read (`~/.local/share/aios/secrets/`, or on the data
disk when there is one). The file is not encrypted, so turn on full-disk encryption
when you install to a laptop. To take access back:

- **Google:** press Disconnect on the Google Workspace page, which deletes the key
  and asks Google to take back its access, or remove Agent-OS at
  myaccount.google.com/permissions.
- **GitHub or GitLab:** delete the token in the service's own settings, then press
  Disconnect on the Code and git page.
- **Your own git server:** remove the AI's public key from the server.

## Not in v0.6

- **No admin lock on settings:** the user can change every setting above. A policy
  file an administrator can lock, and custom policies on prompts and data, are
  planned for v0.7 (the policy engine).
- **One account per service:** one Google account and one git account at a time.
- **Not tried for real:** Google sign-in with one press needs the Agent-OS Google app,
  which Google still has to verify. Until then, add your own client ID. The git and
  Google tools were tested against stand-in services, not the real ones.

## Not in v0.5 (still true)

Fleet policy (settings pushed to many computers), central log collection,
single sign-on and phone access from outside the Wi-Fi are not in v0.5. Each computer is set up on its own.
