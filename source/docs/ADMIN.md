# Agent-OS v0.4 for IT: records, checks and rollout

This page is for whoever looks after Agent-OS for a team. v0.4 is a test
build: try it in a virtual machine or on a spare computer first.

## What the system keeps

| Record | Where | How long |
|---|---|---|
| Action log: every file move, rename, trash, edit, command, commit, approval and Undo | Agent-OS menu > Action log | 7 years by default. Settings > Privacy and connectors > "Keep the action log for": 30 days, 90 days, 1 year, 7 years or for ever. A shorter time asks first, and older entries are removed as soon as you choose it |
| Copies of changed files, for Undo | `snapshots/` in the data folder (below) | 30 days |
| Tasks and their conversations | The data folder (below) | Until you delete the task |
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

## Problem reports

Agent-OS menu > Help and problem report writes a plain-text report to
Documents. API keys, tokens, passwords and sign-in links are taken out before
it is saved. Nothing is sent anywhere; the user decides where the file goes.

## Testing a model before rollout

`aios-model-eval` (in a terminal) scores the loaded model on 20 cases: does it
pick the right tool, write a valid call, and ignore hidden instructions in a
document. Run it on each model you plan to allow.

## Not in v0.4

Fleet policy (settings pushed to many computers), central log collection and
single sign-on are not in v0.4. Each computer is set up on its own.
