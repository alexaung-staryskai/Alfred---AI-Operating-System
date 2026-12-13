# Agent-OS v0.5 for IT: records, checks and rollout

This page is for whoever looks after Agent-OS for a team. v0.5 is a test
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

## Not in v0.5

Fleet policy (settings pushed to many computers), central log collection,
single sign-on and phone access from outside the Wi-Fi are not in v0.5. Each computer is set up on its own.
