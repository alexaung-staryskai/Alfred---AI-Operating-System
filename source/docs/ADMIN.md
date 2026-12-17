# Svareon v0.6 for IT: records, checks and rollout

This page is for whoever looks after Svareon for a team. v0.6 is a test
build: try it in a virtual machine or on a spare computer first.

## What the system keeps

| Record | Where | How long |
|---|---|---|
| Action log: every file move, rename, trash, edit, command, commit, approval and Undo | Svareon menu > Action log | 7 years by default. Settings > Privacy > "Keep the action log for": 30 days, 90 days, 1 year, 7 years or for ever. A shorter time asks first, and older entries are removed as soon as you choose it |
| Copies of changed files, for Undo | `snapshots/` in the data folder (below) | 30 days |
| Tasks and their conversations | The data folder (below) | Until you delete the task |
| History: every task with its outcome (finished, declined, blocked, failed, stopped, undone, not sent because of Stop) | Desk > History | 90 days by default. Settings > Privacy > "Keep history for": 30 days, 90 days or 1 year |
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
- **Mail is never sent by the AI.** Since v0.7 it reads mail only through
  Thunderbird with the Svareon add-on (Tools and connections > Mail through
  Thunderbird), and its drafts open in Thunderbird, where a person presses Send.
  **Answering invites** is off until someone switches it on in Tools and
  connections > Microsoft 365, which asks for the computer password. A new
  address, a changed bank account in a draft, or an invite that overlaps another
  event shows as a warning on the card.
- File edits default to **Allow once**; "for this task" is a separate choice.
- Every file read outside the task's folder, every write, command, install,
  calendar change and connector action asks on a **Needs you** card. A short
  list of read-only commands (disk space, memory, network status, logs) asks
  once per task. Commands that never end on their own (`tail -f`, `ping`
  without `-c`, `top` without `-b -n`) are not on that list.
- Text from files, mail and web pages is checked for hidden text and for orders
  aimed at an AI. A mail or file that asks to pay a new or changed bank account
  gets a fraud warning; nothing is ever paid by Svareon.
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

Svareon menu > Help and problem report writes a plain-text report to
Documents. API keys, tokens, passwords and sign-in links are taken out before
it is saved. Nothing is sent anywhere; the user decides where the file goes.

## Apps inventory and software list (SBOM)

The Apps page lists every app (apt, .deb files, Flatpak) and every AI model,
read offline from the system's own records: `/var/lib/dpkg/status` and
`info/*.list`, `/var/lib/apt/extended_states` and `/var/log/apt/history.log*`,
Flatpak installs and their permissions, `.desktop` files, `/etc/group` and the
owner and permissions of each file. "Came with Svareon" means the package is
in `/opt/aios/base-packages.txt`, written by `build-iso.sh` from `dpkg-query`
when the image is built; without that file, Essential and required packages
and what was installed with the system count as Svareon's, and installs
someone asked for (`Requested-By` in apt's log) count as the user's.

- Export list (SBOM) writes a CycloneDX 1.5 JSON file to
  `~/Documents/svareon-apps-<date>.cdx.json`: every installed package with
  its purl and who installed it, Flatpaks, and the AI models.
- Remove asks first on a card, then runs `/opt/aios/bin/aios-app-remove`
  through sudo (listed in `/etc/sudoers.d/aios`). The helper refuses
  packages on the base list, Essential or required packages, and any removal
  that would take one of them with it. Apps that came with Svareon can't be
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
  and Svareon has its own power menu and Storage settings).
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
settings Svareon uses (threads, context, GPU, and the draft model where Svareon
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
expect several times longer. Each test model runs next to the model Svareon has
loaded: if free memory is too small, the command says so before it starts and
tells you how to free it (give an 8 GB virtual machine more memory for the test,
or add `--force` to try anyway). A model that doesn't load (for example a
llama.cpp too old for it) is marked as such in the report and the others still run.

**Gemma 4 E4B and E2B** are on the Models page for this comparison only. They are
not recommended and not the default; they can also read pictures and hear audio,
which Svareon doesn't use yet. If their download repository has no Q4_K_M file,
the download takes its Q4_0 file, or else its Q8_0 file (bigger).

**LFM3 1.7B** (Liquid AI) can be added to the comparison as `lfm3-1.7b`, but Svareon
never downloads it and it isn't on the Models page: its licence, the LFM Open License
v1.0, is free for commercial use only for organisations under US$10 million in yearly
revenue, which doesn't fit Svareon's Apache-2.0 rule. To test it, read and accept that
licence yourself, download the file ending in `Q4_K_M.gguf` from `LiquidAI/LFM3-1.7B-GGUF`
on Hugging Face, copy it to the models folder (Settings > Folders shows where) or a USB
drive named AIOS-MODELS, then run:

    /opt/aios/bin/aios-model-compare qwen3.5-4b gemma-4-e4b gemma-4-e2b lfm3-1.7b

The report marks it "(test only)".

### Measuring a release: aios-bench (v0.8)

`/opt/aios/bin/aios-bench` measures this computer and saves the numbers as JSON in
`~/Documents/aios-bench-<label>-<time>.json` (`--out` to choose): start-up time (`systemd-analyze`, with its
parts and the five slowest units), memory in use at idle without a model, the model's memory and load time, writing
and reading speed, task success on the fixed ask set of `aios-model-compare` (31 asks; tools played with canned
results), the injection-guard suite (73 attacks against a stand-in model; `--suites guard,policy` adds the policy
tests) and, on an installed disk, the boot screen check above. About 20 minutes with the real model.

    /opt/aios/bin/aios-bench --label v0.8
    /opt/aios/bin/aios-bench compare v07.json v08.json --out ~/Documents/bench-v07-v08.md

`compare` makes a Markdown table with a Change column (better or worse). Run it about 3 minutes after the desk
appears, as the v0.7 figures were. On 8 GB, when Svareon's own model is loaded and a second copy won't fit, it
measures the loaded model instead (`--running`; the load time is then left out, with the reason). `--quick` runs 7
asks only; `--only boot,idle,model,tasks,hooks,guard` picks parts. A v0.7 computer has no aios-bench: copy
`tests/model-eval/bench.py` to it and run `python3 bench.py --label v0.7`.

v0.8's own measures come from hooks: executables in `/opt/aios/tests/bench.d` that print JSON measures while the
test model is loaded, or JSON files from other test runs given with `--feed`. `aios-bench measures` lists them:
the 20-ask note test, the 30-ask routing set, time to first action with planning on and off, the 10 multi-step
asks, and the right-now note's cost. A measure nobody fed shows as "not measured". The JSON holds no user, host or
folder names. Test: `tests/run-boot08-test.sh`.

## New in v0.7: locked settings, the injection guard and policies

Only the person at the computer can change the system prompt and profile, policies, settings, app permissions,
command rules and the limits of connections. Each save asks for the computer password in the system's own password
box (polkit, `auth_self`), every time. The injection guard is always on and has no setting. Policies (Settings >
Policies) are checked by every task before the AI reads the prompt; three starter policies are on. The protected
copies live in `/var/lib/aios-guard` (owned by the `aios-guard` system account). In the action log look for
`settings.save`, `policy.*` and `guard.*`.

Details, the order of checks, how to test it and the routes that are still open: [SECURITY-v0.7.md](SECURITY-v0.7.md).

## New in v0.7: the Svareon look (themes, wallpapers, boot screens)

**Name.** The system is now called Svareon everywhere you see it (menu, boot menu, phone page, messages). Inside,
the names stay as they were: the `aios` account, the `aiosd` service, `/opt/aios`, `/var/lib/aios`, the ISO volume
label `AIOS_LIVE`. The ISO is `svareon-<version>-<distro>-<arch>.iso`. The logos are in `/opt/aios/taskdesk/brand/`.

**Themes.** Three: Default (light), Helm and **Aurora** (midnight blue, teal for actions, gold for Needs you
and for the light that shows the AI is acting). v0.8.2 took out HUD: a computer saved on HUD opens on Default at its
next start. Every text colour pair is at least 4.5:1 (tests/look082_test.py checks every theme's palette). Window
frames (title bar, border and buttons of task windows, the editor and other apps) follow the theme: each theme has a
labwc frame style in `/usr/share/themes/Svareon-<Theme>`, and changing the theme writes its name into
`~/.config/labwc/rc.xml` and reloads labwc, so open windows recolour at once. Windows move by their title bar or with
Super and a drag anywhere in them; new windows open where they overlap others least; Super+Home brings every window
back on screen. A **new** install starts
on Aurora; a computer that ran an older version keeps the theme it had (Default if none was picked; the service
writes that once at its first v0.7 start). People change it in the menu (Look > Themes) or Settings > Appearance.
The theme, the Deck wallpaper and "Don't show this again" on the welcome screen are plain screen preferences: they
never ask for the password, and the AI can't change them (they are settings, which the AI has no tool for).

| Setting | Where it's kept | Default |
|---|---|---|
| Theme (`theme`: `default`, `helm`, `aurora`; a saved `hud` reads as `default`) | settings in `aios.db` | Aurora on a new install |
| Welcome screen hidden (`welcome_hidden`) | settings in `aios.db` | off; Help in the menu has **Show welcome screen** |
| Deck wallpaper (`wall`) | `deck.json` in the data folder | Wave glow |
| Change the Deck picture every morning (`daily`) | `deck.json` | off |

**Deck wallpapers.** Eight photos come with Svareon in `/opt/aios/taskdesk/wallpapers/` (1920x1080 JPEG, about
220 to 350 KB each, small copies in `thumbs/`): Wave glow, Swirl, Ribbon, Constellation, Star arc, Orbit, Northern
lights and Glass panes. Calm, the v0.6 gradient, stays a choice, and so does your own picture. They show on the Deck
only; Home and Dashboard keep the plain theme background, and the cards stay solid. With "Change the Deck picture
every morning" on, the first time the Deck shows after local midnight it moves to the next photo (after the last, the
first); your own picture is never changed. Picked from the Deck's wallpaper button or Settings > Appearance.

**Credits.** The eight Deck photos were made with ChatGPT for Svareon (AI-generated). The list of files and this
note are in `/opt/aios/taskdesk/wallpapers/CREDITS.txt`; Settings > About shows the same line.

**Boot screens.**

- *Boot menu (GRUB):* the Svareon logo above the choices on midnight blue, 5 seconds before it starts. The theme is
  on the ISO in `/boot/grub/themes/svareon/`; `build-iso.sh` makes its fonts (`.pf2`) with `grub-mkfont` from DejaVu
  Sans, which the image ships. It works for amd64 (BIOS and UEFI) and arm64 (UEFI). If the theme, a font or the
  picture support can't load, GRUB shows its plain text menu with the same three choices: **Start Svareon**, **Safe
  graphics** (no start-up screen, `nomodeset`) and **Self-test** (results on the serial port). Source:
  `build/grub.cfg`, `build/grub-theme/svareon/`.
- *Start-up and shut-down screen (Plymouth):* the logo with three teal dots, and "Shutting down" or "Restarting"
  when it applies. It is a script theme in `/usr/share/plymouth/themes/svareon/`, set as the default before the
  initramfs is built, so it shows from the first second. Only the normal boot entry has `quiet splash`; the other two
  have `plymouth.enable=0`. Nothing waits on it: the tty1 log-in quits Plymouth before the desk starts (at most 5
  seconds), and `plymouth-quit-wait` gives up after 8 seconds. To turn it off on an installed computer, remove
  `splash` from `GRUB_CMDLINE_LINUX_DEFAULT` in `/etc/default/grub` and run `sudo update-grub`.
- The pictures for both are made by `build/boot-art/make-boot-art.py` from the logo; `tests/check_plymouth_script.py`
  checks the start-up script without a boot.
- *v0.8, on an installed disk (bug BS-1):* `aios-install` copies the boot menu theme to `/boot/grub/themes/svareon`
  and sets `GRUB_THEME`, `GRUB_GFXMODE=auto` and `GRUB_GFXPAYLOAD_LINUX=keep` in `/etc/default/grub`
  (`/opt/aios/bin/aios-install-boot`). The installed menu has its own **Safe graphics** entry
  (`/etc/grub.d/11_svareon_safe_graphics`: `nomodeset plymouth.enable=0`, newest kernel). The display drivers of
  UTM, QEMU, VirtualBox and VMware go into the start-up files (`/etc/initramfs-tools/hooks/svareon-display`; vmwgfx
  only with its VMware-only rule), Plymouth shows at once (`ShowDelay=0`) and quits with `--retain-splash`, so the
  logo stays until the desk draws. If the desk stops within a minute of starting, the screen goes back to text with
  the reason. Before it says Done, the installer checks all of this and prints a plain "Boot screen:" line for
  anything missing; the computer starts either way. To check an installed computer later:
  `sudo /opt/aios/bin/aios-install-boot check / "$(uname -r)"` (no output means all is well).

## New in v0.7: search services, news feeds, the Home window and Office files

**Search and news** (Settings > Search and news). The AI searches with the services that are on, in the order you set:
Tavily (suggested), Brave Search, your own SearXNG server, then DuckDuckGo, which is always last. Tavily and Brave
need a free API key; the person types it on that page. Keys are kept with the other connector keys in
`~/.local/share/aios/keys.json` (mode 0600, inside the data folder that the sandbox hides). The desk only ever gets
the last four characters back, and keys never go into the service log or the action log (the log says "Saved the
Tavily key", nothing more). The AI's tools can't read or change any of this.

- Each search still asks first, on one card that names the service and the ones after it.
- If a service fails (blocked, over its monthly allowance, bad key, network), the next one is tried. A blocked
  service rests for 15 minutes, one over its allowance for an hour.
- When every service fails, the task **stops searching after that first block**, finishes with what it has, and
  tells the person what to fix ("add a Tavily key in Settings, Search and news"). Older versions retried up to eight
  times.
- The same search within an hour uses the saved results (`search-cache.json`, mode 0600) and sends nothing. Changing
  a key, the order or the server clears them; so does Clear saved results.
- Switching a service on, putting one back on the list or changing the SearXNG server is a protected setting
  (`search_order`, `search_engine`) and asks for the computer password. Turning one off or moving it down saves
  without it. Adding or replacing a key doesn't ask, because a key alone doesn't send anything anywhere new.
- Your policies still apply: "Keep it on this computer" and a Block or Ask policy on "Web search" stop the search and
  the news feeds the same way.

**News feeds** (same page). The briefing reads RSS or Atom feeds instead of searching for news. Suggested feeds:
CNA (on), BBC World, BBC Asia, Al Jazeera, The Guardian World, NPR and Hacker News (off). The person can add up to 20
feeds of their own. Feeds are read by the sandboxed reader, a feed with a DOCTYPE or entities is refused, only
http(s) links are kept, and headlines go through the injection guard like any page. Reading the feeds doesn't ask on
a card (the person picked them), but it is written to the action log as `news.read`.

**Home** (Settings > Home). The circle shows finished tasks from the last 1, 2, 3 (default), 7 or 30 days, and at most
8, 14 (default) or 20 tasks at once. Running tasks, tasks that need you and repeating tasks always show. The line
under "Your agent" says the window in words, with a Change link.

**Office files.** When the AI saves a `.odt`, `.docx`, `.ods`, `.xlsx`, `.csv` or `.pdf`, it writes a real file of
that type: headings, paragraphs, lists and tables in documents; in spreadsheets numbers, amounts, percentages and dates
are stored as numbers, so they add up in LibreOffice. LibreOffice makes the `.docx`, `.xlsx` and `.pdf` when it is
installed (about 2 seconds); without it the `.docx` and `.xlsx` are written by Svareon itself and a `.pdf` is refused
with a plain sentence. Old `.doc`/`.xls` and slides (`.pptx`, `.odp`) are refused with a sentence that says what to use
instead. Each save asks first on its card and has Undo in the action log.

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

## Hosts Svareon contacts

Nothing is contacted until the user switches the feature on.

| Feature | Hosts |
|---|---|
| Model downloads | huggingface.co |
| Voice and screen-reading packs | raw.githubusercontent.com (this project's repository), checked against the Svareon signature; voice models from huggingface.co |
| Google Workspace | accounts.google.com, oauth2.googleapis.com, openidconnect.googleapis.com, www.googleapis.com, gmail.googleapis.com, docs.googleapis.com, sheets.googleapis.com, slides.googleapis.com, people.googleapis.com |
| Microsoft 365 | login.microsoftonline.com, graph.microsoft.com |
| Zoom | zoom.us, api.zoom.us |
| Code and git | github.com, api.github.com, gitlab.com (or your GitLab), your own git server |
| Telegram bot | api.telegram.org |
| Web search (asks each time) | api.tavily.com, api.search.brave.com, your SearXNG server, html.duckduckgo.com: only the services that are on |
| News feeds | the feeds that are on (default: www.channelnewsasia.com) |
| Cloud models (off by default) | the provider you add |

## Tokens: where they are and how to take them back

Sign-in tokens for Google, Microsoft, Zoom and git are kept in a private file that
only the user's account can read (`~/.local/share/aios/secrets/`, or on the data
disk when there is one). The file is not encrypted, so turn on full-disk encryption
when you install to a laptop. To take access back:

- **Google:** press Disconnect on the Google Workspace page, which deletes the key
  and asks Google to take back its access, or remove Svareon at
  myaccount.google.com/permissions.
- **GitHub or GitLab:** delete the token in the service's own settings, then press
  Disconnect on the Code and git page.
- **Your own git server:** remove the AI's public key from the server.

## Not in v0.6

- **No admin lock on settings:** the user can change every setting above. A policy
  file an administrator can lock, and custom policies on prompts and data, are
  planned for v0.7 (the policy engine).
- **One account per service:** one Google account and one git account at a time.
- **Not tried for real:** Google sign-in with one press needs the Svareon Google app,
  which Google still has to verify. Until then, add your own client ID. The git and
  Google tools were tested against stand-in services, not the real ones.

## Not in v0.5 (still true)

Fleet policy (settings pushed to many computers), central log collection,
single sign-on and phone access from outside the Wi-Fi are not in v0.5. Each computer is set up on its own.
