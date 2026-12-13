# Agent-OS, v0.4 (test build)

A small Linux system built around an AI assistant. By default it runs on this
computer's processor, with no cloud; cloud mode with your own Claude or ChatGPT
key is an option. You work on the **desk**: type what you want in the box at
the bottom, watch your tasks run side by side, and approve every file read,
file write, command, calendar change and install on an amber **Needs you** card.

v0.4 makes tasks into conversations you keep going, adds a new desk with three
views (Dashboard, Deck, Map), a Memory app, an Action log with Undo, safer
tools and connectors, and checks for money figures and bank-detail scams. It is
still a test build, meant for a virtual machine.

## Download

The ISOs are split into parts of at most 95 MB so they fit on GitHub. Download
every part of the one you need, then join them as `JOIN-THE-ISO.txt` says:

```
cat agent-os-0.4.0-ubuntu-amd64.iso.part-* > agent-os-0.4.0-ubuntu-amd64.iso
sha256sum -c agent-os-0.4.0-ubuntu-amd64.iso.sha256
```

- `amd64`: Intel and AMD PCs, Intel Macs, VirtualBox, VMware
- `arm64`: Apple Silicon Macs in UTM (Virtualize, no emulation), ARM Linux

See `docs/VM-HOWTO.md` for UTM and VirtualBox settings.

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

Not in v0.4: model-loading progress (not decided), system controls, sending
mail and calendar changes, the everyday skills pack, reading text in pictures,
voice, and reaching you on your phone. These are planned for v0.5.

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
                      calendar, cards, connectors, sandbox, web reader, GPU status
taskdesk/*.qml        The desk (Qt 6 QML, software rendering)
skills/*/SKILL.md     Skill folders
overlay/              Files copied into the image (session, ai CLI, storage setup, install,
                      NVIDIA setup, self-test)
build/                build-iso.sh and grub.cfg
tests/                api_test.py (23 checks), agent_test.py (50), v03_test.py (87), v04_test.py (408),
                      model-eval/ (20 cases), stand-ins for the model, the cloud and the network
                      helper, desk-demo.sh
tools/                make-test-model.py
docs/                 VM how-to, connectors, admin guide, test results, screenshots
```

## Tests

See `docs/TEST-RESULTS.md`. v0.4 was tested in nine rounds, each time as a
developer, an IT project manager, an accountant and a sales executive, and
fixed after each round. On the build machine: 408 of 408 v0.4 checks, 50 of 50
agent checks, 87 of 87 v0.3 checks and 23 of 23 base checks pass. The same
suites also run inside both ISOs at boot (self-test entry); see TEST-RESULTS.

Earlier: the v0.2 ISO boots under BIOS and
UEFI in QEMU, passes 22 of 22 base checks and 50 of 50 new checks inside the
VM, installs to a blank disk, and the installed disk starts on both BIOS and
UEFI. Real models, a real NVIDIA card and the real Google, Microsoft and Zoom
servers were not available, so those parts are untested.

## Licences

Agent-OS code: Apache-2.0 (`LICENSE`). llama.cpp: MIT. sqlite-vec:
Apache-2.0. Qwen3.5 and Qwen3 Embedding models: Apache-2.0. all-MiniLM-L6-v2:
Apache-2.0.
