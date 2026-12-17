<p><img src="taskdesk/brand/svareon-horizontal-light.png" alt="Svareon" width="420"></p>

# Svareon, v0.8.1 (test build)

*Svareon was called Agent-OS up to v0.6.*

A small Linux system built around an AI assistant. By default it runs on this
computer's processor, with no cloud; cloud mode with your own Claude or ChatGPT
key is an option. You work on the **desk**: type what you want in the box at
the bottom, watch your tasks run side by side, and approve every file read,
file write, command, calendar change, mail and install on a **Needs you** card.

v0.8 makes the assistant smarter about how it answers (it says how it understood each ask, plans
multi-step work first, tries a second way when the first fails, and learns from failures only with
your OK), adds an AI helper inside the terminal, a Markdown editor and real windows for tasks, makes
Thunderbird work on both chips, and removes the shared live password. It is still a test build,
meant for a virtual machine.

## Download

Download a whole ISO from the [latest release](https://github.com/alexaung-staryskai/Alfred---AI-Operating-System/releases/latest),
with its `.sha256` file, and check it:

```
sha256sum -c svareon-0.8.1-ubuntu-amd64.iso.sha256
```

- `amd64`: Intel and AMD PCs, Intel Macs, VirtualBox, VMware
- `arm64`: Apple Silicon Macs in UTM (Virtualize, no emulation), ARM Linux

See `docs/VM-HOWTO.md` for UTM and VirtualBox settings.

## What's new in v0.8.1

v0.8.1 fixes the problems found in v0.8.0. The AI engine is watched and started again if it stops,
and the task is tried once more; writing asks (a proposal, a letter, a summary) are understood as
**Writing** and no longer start a web search; the route on a task card shows a red cross on the step
that failed instead of ticks; the Welcome window no longer flashes before the first-start password
window (FS-2); and the ARM64 install no longer prints "Broken pipe" lines (IN-1).

## What's new in v0.8

| # | Change | State |
|---|---|---|
| 1 | **Understood as** on every task card (News, Mail, Site, Files, System or General) with the way it will answer, and **Change** if it guessed wrong | Real, tested; the sorting uses the model, with word rules when no model is loaded |
| 2 | **Plan B**: each kind of ask has a first way and a second way (news feeds first, then web search; a named site opens in Firefox instead of being searched), and the AI checks that it really answered before it says Done | Real, tested against stand-ins |
| 3 | **Plan before acting**: multi-step asks show a short plan first; plans that worked are saved and reused (Settings > Storage > Saved plans). Turn it off in Settings > AI | Real, tested |
| 4 | **What the AI learned** (Settings > AI): after a task fails and then works another way, the AI proposes a lesson; nothing is kept until you press OK | Real, tested |
| 5 | **Right now** note: the AI knows which app is in front, what else is open, free memory and the network. Window titles can be left out (Settings > Privacy); password managers and private windows never show | Real, tested |
| 6 | **AI in the terminal**: type `? what you want` (or Ctrl+Shift+A). Each command is a card you run, edit or skip; a failed command gets a suggested fix typed into the prompt, never run. Passwords and keys are hidden from the AI; Ctrl+Shift+P pauses it | Real, tested in a real terminal session (bash) |
| 7 | **Thunderbird on both chips**: ESR from Flathub on amd64, from the Snap Store on Apple Silicon (Flathub has no ARM build); Firefox is the default browser so Gmail sign-in works; drafts can carry files; plain failure cards with Try again | Real; tested against stand-ins (Flathub and the Snap Store can't be reached from the build machine) |
| 8 | **Mail folder guard**: the AI can't read Thunderbird's mail folders directly; mail only comes through the add-on | Real, tested |
| 9 | **Task windows**: a task opens in a normal window you can move, resize and keep beside other apps. The window button lists every open app | Real, tested; title bars need a real labwc session |
| 10 | **Markdown editor** with preview, the default app for `.md` files; copy any prompt or answer | Real, tested |
| 11 | **Memory finds notes again**, with Settings > Storage > Memory > **Finding notes** and Try an ask | Real, tested (10 of 10 asks find their note; 10 of 10 unrelated asks get none) |
| 12 | **Settings in one place**: the menu holds apps and one Settings row; Settings is grouped (You, AI, Safety, Look, System) with search. The Map tab is gone; tasks link by asking ("use the sales task's result"), shown as **Uses:** lines and ring arrows | Real, tested |
| 13 | **Close finished tasks after** 1, 3 or 7 days, or never (one setting); failed tasks leave the Home ring and show as "N didn't finish" with Close all | Real, tested |
| 14 | **New default system prompt** (the Svareon persona), with "Use the v0.8 default" in Settings | Real, tested |
| 15 | **No shared password**: the live system has a random password and no password-free sudo; the installed system asks you to choose a computer password on first start. Always OKs moved into the locked store | Real, tested with a stand-in for the password box |
| 16 | **Boot screen after install fixed** (bug BS-1): the logo boot menu and start-up screen now show on the installed disk, with a Safe graphics entry. Also fixed: the boot menu froze on PCs without UEFI with the virtio-vga card (BS-2), and the start-up screen showed only its dots on the standard VGA card (BS-3) | Fixed; checked in VMs on every display card (see TEST-RESULTS) |
| 17 | **Briefings** use your home place from Settings > You, never offer installs, and group stale tasks | Real, tested |
| 18 | **`aios-bench`**: one command measures start-up, memory, model speed, task success and the guard, and compares two runs | Real, tested with a stand-in model |

## Known limits in v0.8

- **Real models, Google, Flathub, the Snap Store and Gmail weren't reachable where this was built**, so the smarter-AI
  scores, Thunderbird installs and sign-ins were tested against stand-ins. [MAC-CHECKS-v0.8](docs/MAC-CHECKS-v0.8.md)
  lists what to check on a Mac.
- **The mail add-on is not turned on for you.** Turning it on by itself would mean lowering a Thunderbird guard for every
  add-on, so the Mail page shows the steps to turn it on.
- **Programs that run as you can still read the desk's key.** Settings changes need the desk's key and, for locked
  settings, your password; a program of the same account outside the sandbox could still read the key.
- **The AI terminal works with bash.** Other shells get the recorder but not the command marks. Existing users from v0.7
  get it after copying the new `foot.ini` (new users get it by default).
- **Svareon's own Google sign-in app isn't registered yet.** Google needs your own client ID under Advanced for now.

## What's new in v0.7

| # | Change | State |
|---|---|---|
| 1 | **Locked system prompt and profile** (Settings > System prompt and profile): your prompt, name, role, languages, time zone, working hours and things to always remember. The AI reads them in every chat, task and routine and has no way to change them. Every save, restore and delete asks for the computer password in the system's own password box | Real; tested with a stand-in for the password box |
| 2 | **Injection guard**, always on, no off switch: every tool call is checked before it runs, text from web pages, mail and files is marked as outside text, and orders hidden in it ("change the settings", "turn off the guard") are stopped, logged on Safety > Injection guard with the quote, and never followed. A skill whose steps say "without asking" is stopped too | Real, tested (73-check attack suite) |
| 3 | **Policies** (Settings > Policies): your own rules for prompts and data, like "never send client names to cloud models" or "ask me before anything about payroll". Every task card shows a **Policy check** step before the AI reads the prompt. Policies are human-only and need the password | Real, tested (87 checks, under a millisecond a check, no model calls) |
| 4 | **Svareon look**: the name and wings logo, the Aurora theme (default on new installs) beside Default, HUD and Helm in a Themes menu, eight Deck wallpaper photos (made with ChatGPT, credited in About) with an optional daily change, Svareon boot menu and start-up screen, and a welcome screen with Don't show this again | Real, tested; start-up screen seen in VMs |
| 5 | **Tools and connections** page: Mail, Google (Calendar, Drive, Docs, Sheets, Slides and Contacts, each connected on its own; Gmail comes through Thunderbird), Microsoft 365, Zoom and git, each with its own page | Real; tested against stand-ins |
| 6 | **Mail through Thunderbird**: a Svareon add-on lets the AI search and read mail and open drafts in Thunderbird. Nothing is sent by the AI; you press Send in Thunderbird | Real; tested against a stand-in add-on. Thunderbird installs from Flathub on first use |
| 7 | **One Firefox for you and the AI**: a task opens Firefox or a new tab you can watch. The AI's tabs use their own container with separate cookies, so your sign-ins stay out; a site that needs a sign-in asks you to take over | Real; tested against a stand-in Firefox. Firefox installs from Flathub on first use |
| 8 | **Search and news**: Tavily, Brave, SearXNG and DuckDuckGo in your order, stopping after the first block, plus news feeds for the morning briefing | Real; tested against stand-ins (the real services weren't reachable from the build machine) |
| 9 | **Home window** setting: how many days (1 to 30) and tasks (8 to 20) the Home circle shows | Real, tested |
| 10 | **Plain words**: speed in words a second, simple labels in Settings > AI, no jargon on Safety; real Office files from the AI's writes | Real, tested |

## Known limits in v0.7

- **The default password** (gone in v0.8). The live system's `aios` account has the password `aios` and is in the sudo group, and
  that password is what approves the password box. Change it after installing.
- **Programs that run as you can still call the service.** Loosening a locked setting still asks for the password, but
  app permissions and "Always" grants are not yet in the locked store. See [SECURITY-v0.7](docs/SECURITY-v0.7.md).
- **Drafts in Thunderbird have no attachments yet.** v0.6's mail card could attach a file; the Thunderbird add-on
  can't yet.
- **Firefox and Thunderbird install from Flathub** the first time they are needed, so that step needs the internet.
- **Svareon's own Google sign-in app isn't registered yet.** Google (Calendar, Drive, Docs, Sheets, Slides, Contacts) needs your own
  client ID under Advanced for now.
- Real Google, Microsoft, Zoom, Tavily, Brave, Firefox, Thunderbird and real models weren't reachable where this was
  built, so those parts were tested against stand-ins only. The speed figures in
  [TEST-RESULTS](docs/TEST-RESULTS.md) use a random-weight model of the same size as Qwen3.5 4B.

## What's new in v0.6

| # | Change | State |
|---|---|---|
| 1 | **Home map**: rings for models, tools, skills, tasks (one-time and routines in different colours), memory and apps, with lines from skills to tasks to memories; app icons on the apps ring; **Remember this?** after a task, before anything is kept | Real, tested |
| 2 | **Deck**: your own wallpaper and a Clean layout, the request box opens apps, search that also finds finished and closed tasks (words like "yesterday" or "last week" work), an Arrange mode with sticky notes, Hide card, and Review or Don't allow on a card that waits for you | Real, tested |
| 3 | **Dashboard**: drag cards to arrange them; a tidier menu | Real, tested |
| 4 | **All apps** page: what the AI may do in each app (Ask first for every app by default) | Real, tested |
| 5 | **Terminal commands** page: Allowed, Asks first and Blocked lists. A blocked attempt can be allowed once or always (always means that exact command only) | Real, tested |
| 6 | **Routines** page, and ping and network checks that work inside the sandbox | Real; ping tested on the build machine, not yet in a VM |
| 7 | **AI vision and voice** page. The picture model needs 16 GB of memory; on smaller computers it is greyed out with the reason | Real, tested |
| 8 | **Code and git**: GitHub, GitLab or your own git server. The AI reads and clones the repositories you pick; branches (named `ai/…`), pushes, pull requests, comments and workflow runs ask first; pushing to main asks first; nothing is deleted | Real; tested against a stand-in git service |
| 9 | **Google Workspace**: Gmail, Calendar, Drive, Docs, Sheets, Slides and Contacts. Read only plus email drafts by default; each email asks before it goes; edits show a card with every changed value, and Undo puts a sheet back | Preview; tested against a stand-in for Google. Signing in with one press needs the Agent-OS Google app, which Google hasn't verified yet; until then add your own client ID (Connectors guide) |
| 10 | **Translate** chips that pick the language, and a review of 60 findings from four testers ([FINDINGS-v0.6](docs/FINDINGS-v0.6.md)) | Real, tested |

## Known limits in v0.6

- **Google sign-in is a preview.** It needs your own Google client ID until the
  Agent-OS Google app is verified, and only one Google account works at a time.
  Google's consent page says email can be sent, because `gmail.compose` allows it;
  Agent-OS still asks before each email. Set Gmail to Read only to rule sending
  out at Google's end too.
- **Tokens are kept in a private file, not encrypted.** Use full-disk encryption
  on a laptop.
- **There is no administrator lock on settings yet.** That comes with the v0.7
  policy engine.
- The real Google, GitHub and GitLab servers and real models weren't reachable
  where this was built, so those parts were tested against stand-ins only.

## What's new in v0.5

| # | Change | State |
|---|---|---|
| 1 | **Stop** in the top bar and **Super+Esc**: running tasks pause, waiting actions are refused, a mail in its undo window is held back, typing and the clipboard are handed back. **Resume all** on the red bar carries on, and offers a held mail again. If the AI service doesn't answer, Super+Esc says so on screen and sends it a stop signal | Real, tested |
| 2 | **Safety page**: what the AI did today, what was blocked and why, what it may touch, with Undo (asks first) for file changes. Each row says how it was allowed and from where (desk, phone or Telegram, and which check) | Real, tested |
| 3 | **History** of every task, by session, kept 90 days across restarts, with real outcomes: finished, declined, blocked, failed, stopped, undone, and mail not sent because of Stop | Real, tested |
| 4 | **System controls** behind cards: volume, brightness, display, Wi-Fi, Bluetooth, power. **Fix my PC** reads the real network, sound (`wpctl status`) and disk state, and changes nothing | Real; tested against stand-ins for the system tools |
| 5 | **Mail and invites**: switch them on per connector in Settings > Privacy and connectors (off by default). A mail goes only after you press Send, with 10 seconds to undo on the desk. An unknown address, a changed bank account or a calendar overlap shows as a warning on the card, and then there is no one-click Send | Real; tested against a stand-in mail service, not Google or Microsoft |
| 6 | **Contacts**, so the AI knows which addresses are yours to trust | Real, tested |
| 7 | **Model loading card** with steps, a percentage and time left, and Use the small model now | Real, tested |
| 8 | **Voice** (speak a request, meeting notes, spoken answers) and **Screen reading** (text from the screen or a picture) as add-ons from Settings > AI vision and voice; the button shows the whole download | Real; tested with stand-ins for Whisper and Tesseract |
| 9 | **Phone**: pair with a 6-digit code, then use the phone's browser on the same Wi-Fi at the address shown next to the code. Approving a mail, invite or system card needs your authenticator code each time; any card can be declined; Stop works always | Real, tested. Same Wi-Fi uses plain http (see below) |
| 10 | **Telegram**: a bot that runs on this computer and answers only your account. It shows the mail text on mail cards, asks for an authenticator code to approve, and /stop freezes everything | Real; tested against a stand-in for Telegram |
| 11 | **Authenticator app** (6-digit codes), set up once in Settings > Phone or Settings > Telegram and shared by both. Wrong codes lock only the way they came in; Clear lock in Settings > Phone | Real, tested |
| 12 | **Routines** skill (signed, one of the 27 default skills): ask in plain words, like "every weekday at 8 summarize my mail", and a card shows when it runs and what it will do before anything is saved. List, pause, turn back on, change or delete routines by asking; each run still asks before it uses files, commands, the web, mail or your calendar | Real, tested |

## Known limits in v0.5

- **Phone reach is same Wi-Fi only, over plain http.** Others on the same Wi-Fi
  could read what passes, so use it only on a network you trust. Fingerprint and
  face checks (passkeys) need https, so they don't work; each approval asks for
  the authenticator code instead. Reaching the computer from outside your Wi-Fi
  ("Anywhere") is not in this version; away from home, use Telegram.
- Reading text on screen is English only.
- Meeting notes don't turn into tasks or calendar entries by themselves.
- Sending through Gmail needs a permission Google calls restricted; until your
  own Google app is verified, only the test users you list can allow it.
- The real Google, Microsoft, Zoom and Telegram servers, real speech models and
  a real Wi-Fi card were not available where this was built, so those parts were
  tested against stand-ins only.

## What's new in v0.4

| # | Change | State |
|---|---|---|
| 1 | **Tasks you keep going**: reply inside a task to continue it; only you mark it done. Three kinds: one-off, project and recurring, with a schedule editor and task search | Real, tested |
| 2 | **New desk**: Dashboard (pin a task's result; recurring tiles refresh), Deck (Working, Up next, Stopped, with the load on each card) and Map (how tasks feed each other; one task's result can be another's input) | Real, tested with pictures |
| 3 | **Reminders and later work** in plain words, also in Malay, Indonesian, Vietnamese and Filipino: "Remind me every Friday at 4.30pm to chase the PO", "Sediakan laporan esok pukul 9 pagi". A plain reminder uses no model and no tools. The Calendar shows reminders and repeats as a read-only layer | Real, tested in English and the four other languages |
| 4 | **Built-in Linux skill, light browser and coding tools** (read, edit and run code in a folder you allow; every write asks) | Real, tested |
| 5 | **Skills wizard** (six steps, from Settings > Skills or the Agent-OS menu) and a searchable skills list. 21 signed default skills, including a morning brief | Real, tested |
| 6 | **Tools and connections** page: add or remove tools, MCP servers and APIs; permissions per server; signature check and a scan of each tool's description for hidden instructions | Real; tested with local stand-in servers |
| 7 | **Memory app**: Markdown notes in Documents/Memory with [[links]], pin, tiers and Forget (asks first), a mind map and a link graph | Real, tested |
| 8 | **Action log** with Undo for file moves, renames, trash, edits and commits; entries are sealed so a changed or removed entry shows; CSV export; keep for 30 days up to 7 years | Real, tested |
| 9 | **Tool-call checking**: every call the model makes is checked against the tool's rules before it runs; quick read-only commands are a short list, and commands that never end (tail -f, ping without -c) are not on it | Real, tested |
| 10 | **Injection guard**: text from files, mail and web pages is cleaned of hidden text and orders aimed at an AI; a request to pay a new or changed bank account shows a fraud warning | Real; tested with genuine invoices and scam mails in five languages |
| 11 | **Long files** are split and read in parts; column totals in CSV, Excel and ODS are added exactly (decimal commas, DR/CR, two-row headers, hidden sheets, mixed currencies are noted) | Real, tested |
| 12 | **Triggers and notifications**: run a task when a file lands in a folder or a matching mail arrives; a bell with what finished and what needs you | Real; mail trigger tested against a stand-in |
| 13 | **File tools**: find, move, rename, trash (with Undo); read PDF, Word, Excel and ODS | Real, tested |
| 14 | **Model test set**: `aios-model-eval` scores the loaded model on 20 cases (right tool, valid call, ignores hidden instructions) | Real; run against a test model only |
| 15 | **Power and log out** in the Agent-OS menu; Help and a problem report that removes keys and passwords before saving | Real, tested |

Not in v0.4 (added in v0.5): model-loading progress, system controls, sending
mail and calendar changes, the everyday skills pack, reading text in pictures,
voice, and reaching you on your phone.

## What's new in v0.3.1

| # | Change | State |
|---|---|---|
| 1 | **Web search tool** (DuckDuckGo's plain page through the approved reader; asks before the first search in a task) | Real code; tested against a stand-in, DuckDuckGo is blocked from the build machine |
| 2 | **Weather skill** (Open-Meteo, no key) | Real code; tested against a stand-in. Open-Meteo's free service is for non-commercial use |
| 3 | **Make a skill** with no command line: ask in plain words, check the draft on an approval card, then list, edit, turn off or delete your skills in Settings > Skills | Real, tested |
| 4 | **11 more default skills**: programming, charts, analytics, statistics, fact finding, planning, business operations, public relations, project management, butler, research (web and public social pages). 17 in all. They draft and suggest; nothing is sent, paid, posted or deleted without a card | Real; picker tested with 14 sample requests |
| 5 | **File manager fix**: Qt5 apps now start on Wayland (qtwayland5 added, X11 fallback), and an app that closes right after it starts now says why on the desk | Fixed, checked in the VM |
| 6 | **Ubuntu Sans 11 pt** for the desk, Qt and GTK apps, window titles and the terminal (Ubuntu Sans Mono) | Real |
| 7 | **Screen size picked at start**: your saved choice, or the largest mode up to 1920x1080. **Settings > Display**: resolution, scale, Automatic, text size. A new resolution goes back by itself after 15 seconds unless you press Keep | Real, tested against a stand-in screen and in the VM |

## What's new in v0.3

| # | Change | State |
|---|---|---|
| 1 | Name **Agent-OS** in the title bar, boot menu and everywhere else | Done |
| 2 | **Agent-OS menu** (top left, like the Mac menu): pages, **Themes** (Default, HUD, Helm), Lock, Log out, Restart, Shut down | Real, checked on screen |
| 3 | **Power menu** at the top right. If tasks are open it asks first and says plainly that they stop and can't be resumed | Real; restart and shut down tested only up to the question (not run on the build machine) |
| 4 | **Request box at the bottom centre**, with Go | Real |
| 5 | **Status chips in the top bar**: State, Model, Speed, Access, Tasks, Mode | Real |
| 6 | **Model drop-down** in the top bar: downloaded models, cloud models with your key, Get more models | Real |
| 7 | **Minimized-apps stack** right of Go, same height as the box; fans out like the Mac Downloads stack | Real, drawn with sample windows; window list needs labwc (not tested on screen in a VM) |
| 8 | **List and Board views** of tasks (Queued, Running, Needs you, Done). Up to 3 tasks run at once (Settings) | Real, tested |
| 9 | **Processor, memory and graphics card share per task**, live while it runs and the peak after | Real; graphics card only with an NVIDIA card and its driver |
| 10 | **Time per task**: started, elapsed, took | Real |
| 11 | **Task details window**: status, times, model, load bars, 60-second graph, steps, answer, access, Pause, Stop | Real |
| 12 | **Needs you** at the top of the right column, then Active access and Coming up | Real |
| 13 | **Wired network fix**: NetworkManager now manages the wired card and DNS works without systemd-resolved | Fixed, checked in the VM |
| 14 | **Joins the wired network at start-up** when a cable is in and it answers, otherwise starts offline. Switch and Connect/Disconnect in Settings > Network | Real |
| 15 | **Wi-Fi**: button left of the clock, network list, password, Connect, on/off | Real code; tested against a stand-in (no Wi-Fi card in a VM) |
| 16 | **Install progress** on the desk: percent, step, time left, then Shut down now | Real |
| 17 | **Native ARM64 ISO** for UTM Virtualize on Apple Silicon | Built; see TEST-RESULTS |
| 18 | VM guide: UTM **Emulated VLAN** tip and ARM64 steps | Done |
| 19 | **Cloud mode** (optional): Settings > AI and models, your own key for Claude or ChatGPT, key checked before it is saved; local stays the default, falls back to local when the internet is down, asks before a file goes to the cloud, cloud tasks carry a cloud mark | Real code; tested against a stand-in server, not with a real key |

Not added: a progress bar while a model loads (item 18 on the list, not decided).

### From v0.2

v0.2 added install to disk, meaning search for memory, NVIDIA setup from
Settings, zstd squashfs, the Ubuntu 24.04 bare base, connectors (Google,
Microsoft 365, Zoom), the AI's own reader browser, the command sandbox, memory
tiers, the skills catalogue, Apache-2.0 licence, the Helm theme, the calendar,
AI input cards, faster answers with a draft model, and expressive answers with
charts.

Also there since v0.1: live ISO with BIOS and UEFI, model library and download,
permission broker and Access page, protected locations, activity log, Files,
Apps (Terminal, file manager, LibreOffice, Firefox from Flathub), the `ai`
command in the terminal, and the self-test boot entry.

## Base system

The ISO is built on **Ubuntu 24.04 LTS** packages from a bare debootstrap
base. `build/build-iso.sh` also keeps a Debian 13 path, which has not been
built or booted (Debian's servers were blocked where this was built, and the
NVIDIA setup uses Ubuntu's `ubuntu-drivers`).

## Build it yourself

On Ubuntu 22.04+ or Debian 12/13 (amd64), as root, with about 15 GB free:

```
apt install debootstrap squashfs-tools xorriso grub-pc-bin grub-efi-amd64-bin mtools \
            dosfstools cmake build-essential git glslc libvulkan-dev spirv-headers glslang-tools
sudo DISTRO=ubuntu ./build/build-iso.sh all
```

For the ARM64 ISO on an amd64 machine, also install `qemu-user-static`,
`binfmt-support`, `gcc-14-aarch64-linux-gnu` and `g++-14-aarch64-linux-gnu`,
then run `sudo DISTRO=ubuntu ARCH=arm64 ./build/build-iso.sh all`.

Stages: `base` (debootstrap), `packages`, `llama` (build llama.cpp, with the
Vulkan backend on amd64 unless `LLAMA_VULKAN=0`), `install` (copy Agent-OS in), `iso`
(squashfs and GRUB). The ISO lands in `dist/`.

## Layout

```
aiosd/                AI service: HTTP API on 127.0.0.1:7700, model runtime, broker, memory,
                      calendar, cards, connectors, sandbox, web reader, GPU status, Stop and
                      Safety, history, system controls, contacts, phone, Telegram, voice
taskdesk/*.qml        The desk (Qt 6 QML, software rendering)
skills/*/SKILL.md     Skill folders
overlay/              Files copied into the image (session, ai CLI, aios-stop for Super+Esc,
                      storage setup, install, NVIDIA setup, self-test)
build/                build-iso.sh and grub.cfg
tests/                api_test.py, agent_test.py, v03_test.py, v04_test.py, v05_test.py,
                      v05_integration_test.py, remote_test.py (phone, Telegram, authenticator),
                      media_test.py (voice, screen reading), model-eval/ (20 cases), stand-ins
                      for the model, the cloud, mail, Telegram and the system tools, desk-demo.sh
tools/                make-test-model.py
docs/                 VM how-to, connectors, admin guide, test results, screenshots
```

## Tests

Each test runner starts its own copy of the service with stand-ins and checks it
through the same API the desk uses: `tests/run-v05-test.sh`,
`tests/run-v05-integration-test.sh`, `tests/run-paths-test.sh`,
`python3 tests/remote_test.py`, `python3 tests/media_test.py`,
`tests/run-v04-test.sh`, `tests/run-model-compare-test.sh`, and the agent and v0.3 runners. v0.5 was tried by four
testers (a developer, an IT project manager, an accountant and a sales
executive) and fixed after their findings.

Real models, a real NVIDIA card, a real Wi-Fi card and the real Google,
Microsoft, Zoom and Telegram servers were not available, so those parts are
untested.

## Licences

Agent-OS code: Apache-2.0 (`LICENSE`). llama.cpp: MIT. sqlite-vec:
Apache-2.0. Qwen3.5 and Qwen3 Embedding models: Apache-2.0. all-MiniLM-L6-v2:
Apache-2.0. Gemma 4 E4B and E2B (on the Models page for comparing models only, see
`docs/ADMIN.md`): Apache-2.0. LFM3 1.7B is not shipped or downloaded; the model comparison
can include it if you copy it in yourself under its own licence (LFM Open License v1.0).
