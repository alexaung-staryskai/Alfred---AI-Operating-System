# Alfred---AI-Operating-System

## Why an agentic OS?

*Svareon was called Agent-OS up to v0.6.*

Today an AI agent is an app bolted onto an operating system that was never built for it. The OS can't tell the AI apart from the person, can't ask before the AI acts, and keeps no record of what the AI did. Each agent vendor builds its own partial controls, so a company ends up with ten agents and ten different rulebooks.

Svareon puts the controls where they belong: in the operating system itself. The AI is a first-class user with its own permissions, its own sandbox, its own log and its own stop button. Every app, file, connector and command goes through the same broker, so one set of rules covers every agent and every task.

> **Analogy:** a building where visitors walk in with no badge versus one with a front desk. The front desk doesn't do the visitors' work. It checks who they are, which floors they may go to, logs when they came and left, and can lock the doors in one move. Svareon is the front desk for AI.

## Why now?

- **Agents are arriving inside the software companies already use.** Gartner predicted in August 2025 that 40% of enterprise apps would include task-specific AI agents by the end of 2026, up from less than 5% in 2025 ([Gartner, 26 Aug 2025](https://www.gartner.com/en/newsroom/press-releases/2025-08-26-gartner-predicts-40-percent-of-enterprise-apps-will-feature-task-specific-ai-agents-by-2026-up-from-less-than-5-percent-in-2025)).
- **The security community now names agent risks separately from chatbot risks.** OWASP published its first Top 10 for Agentic Applications on 9 December 2025, covering risks such as agent goal hijack, tool misuse, identity and privilege abuse, unexpected code execution, memory and context poisoning and rogue agents ([OWASP, 9 Dec 2025](https://genai.owasp.org/2025/12/09/owasp-top-10-for-agentic-applications-the-benchmark-for-agentic-security-in-the-age-of-autonomous-ai/)).
- **Small open models became good enough to run on ordinary laptops.** Open models with Apache-2.0 licences, like Qwen3.5 4B, now run on a CPU with 8 GB of RAM at usable speed, so the AI no longer has to live in someone else's cloud.
- **Regulated buyers still can't send their data to public AI.** Banks, insurers, government and healthcare in ASEAN hold back on cloud AI over data residency and audit. A local, logged agent removes that blocker.

## Why does it matter?

- **For the business:** staff get an assistant that finishes real work (mail, files, reports, schedules) instead of only answering questions, on hardware the company already owns.
- **For security:** every AI action is checked, sandboxed and logged in one place, so the company can answer "what did the AI do, and who allowed it?" in minutes, not weeks.
- **For control:** the company sets the rules once, the user approves what matters, and anyone can stop the AI instantly. The AI never has more power than the person using it.

### How Svareon answers the OWASP agentic risks

| OWASP risk | What Svareon does |
|---|---|
| ASI01 Agent goal hijack | Injection guard, always on with no off switch: every tool call is checked before it runs, text from web pages, mail and files is marked as outside text, and hidden orders in it are stopped and logged with the quote; standing rules don't apply to tasks holding outside text |
| ASI02 Tool misuse | Every tool call checked against the tool's rules; approval cards for any change |
| ASI03 Identity and privilege abuse | The AI can't change its own system prompt, profile, policies, settings or permissions: those are human-only and need the computer password. Per-task grants that end with the task; per-app, per-connector and per-model permissions; every app starts on Asks first |
| ASI04 Agentic supply chain | Skills and MCP tools signed with ed25519; tool descriptions scanned for hidden instructions |
| ASI05 Unexpected code execution | Commands run in a bubblewrap sandbox; command rules Allowed / Asks first / Blocked |
| ASI06 Memory and context poisoning | Memory is plain notes the user can read, pin and forget; outside text is cleaned before it reaches the model; your locked profile and system prompt can't be rewritten by a task |
| ASI09 Human-agent trust exploitation | Fraud warning on payee changes; full warnings on cards; the AI only drafts mail in Thunderbird and you press Send |
| ASI10 Rogue agents | Stop and Super+Esc freeze all AI actions; sealed action log with Undo; your own Policies are checked on every task card before the AI reads the prompt |

ASI07 (inter-agent communication) and ASI08 (cascading failures) are covered only in part today: a task can use another task's result (shown as a **Uses:** line), but each step still goes through the same broker.

## Why Agentic OS compared to the usual options

|  | Public cloud AI chat | Cloud AI agents | Svareon |
|---|---|---|---|
| Where data is processed | Vendor's cloud | Vendor's cloud | The employee's laptop |
| Can act (mail, files, apps) | No | Yes | Yes, behind approval cards |
| Can the AI change its own rules? | n/a | Often | No: prompt, profile, policies and permissions are human-only |
| Stop button and action log | No | Varies | Yes, sealed log with Undo |
| Works offline | No | No | Yes |
| Hardware | Any | Any | 8 GB laptop, no GPU |
| Licence | Subscription | Subscription | Apache-2.0 open source |

---


**Svareon** is a small Linux system built around an AI assistant. By default the
AI runs on the computer's own processor, with no GPU and no cloud, on machines with
8 GB of memory. Cloud mode with your own Claude or ChatGPT key is an option.

> **v0.8.1 is the current test build** ([download it from Releases](https://github.com/alexaung-staryskai/Alfred---AI-Operating-System/releases)).
> `main` holds the latest version; `beta` keeps the add-on packs of the last three versions.

You work on the **desk**: type what you want in the box at the bottom, keep each
task going as a conversation, and approve every file read, file write, command,
mail draft, calendar answer and install on a **Needs you** card. A red **Stop**
button (or Super+Esc) freezes every AI action at once.

![Svareon v0.8.1 desk on first start](docs/screenshots/v0.8.1/vm/x86-virtio-vga.png)

## Download

Download a whole ISO from the [latest release](https://github.com/alexaung-staryskai/Alfred---AI-Operating-System/releases/latest)
(all versions are on the [Releases page](https://github.com/alexaung-staryskai/Alfred---AI-Operating-System/releases)).
One file per computer, no joining, and no need to clone the repo.

| Your computer | File | Size |
|---|---|---|
| Mac with Apple Silicon (M1 to M5), in UTM **Virtualize** | `svareon-0.8.1-ubuntu-arm64.iso` | 1.23 GB |
| Windows or Linux PC, Intel Mac | `svareon-0.8.1-ubuntu-amd64.iso` | 1.26 GB |

Check the download with its `.sha256` file from the same release. On a Mac:

```
shasum -a 256 -c svareon-0.8.1-ubuntu-arm64.iso.sha256
```

On Linux use `sha256sum -c`, and on Windows `certutil -hashfile svareon-0.8.1-ubuntu-amd64.iso SHA256`
(the expected value is in the `.sha256` file).

The repo holds the source, docs and add-on packs only. ISOs up to v0.8.0 were also kept in the
repo as 95 MB parts; they are still in the git history, so a plain `git clone` is large. To get
the source without them, clone with `git clone --depth 1`.

On a Mac with Apple Silicon, create the VM with **Virtualize > Linux** in UTM and leave
the display card as UTM sets it. The [VM guide](docs/VM-HOWTO.md) has a table of every
display card that was tested.

v0.8.1 is signed with a new Svareon key, so v0.8.0 add-ons don't install on it. Voice (speech to text) and screen reading
aren't in the ISO, to keep it small. Get them in **Settings > AI vision and voice**;
they download from [packs/v0.8.1](packs/v0.8.1) and are checked against the new
signature before they install.

The live system has a random password for each start, and an installed system asks you to choose
a computer password on its first start.

## Manuals

- [Try it in a virtual machine](docs/VM-HOWTO.md): UTM, VirtualBox, VMware and QEMU settings, display cards, first start, install to disk, troubleshooting
- [Admin guide](docs/ADMIN.md): settings, the locked system prompt and profile, Policies, the hosts Svareon contacts, tokens, Stop, the action log, phone and Telegram, Apps inventory, comparing models
- [Security in v0.8](docs/SECURITY-v0.8.md): what is locked, how the injection guard works, and the routes that are still open
- [v0.8 checks for a Mac](docs/MAC-CHECKS-v0.8.md): what to try in UTM that the build machine couldn't
- [Connect Google, Microsoft 365, Zoom, Thunderbird and git](docs/CONNECTORS.md)
- [Test results](docs/TEST-RESULTS.md) and review findings ([v0.6](docs/FINDINGS-v0.6.md))

## What's new in v0.8.1

v0.8.1 fixes what went wrong on v0.8.0:

- **The AI engine starts again by itself.** If the local engine stops, Svareon notices, starts it again and tries your task once more, instead of failing with "Connection refused" (EN-1)
- **Writing asks are understood as Writing.** "Write a proposal for…", letters, summaries and other drafting asks now show **Understood as: Writing** and are written by the model, with no web search first (RT-1)
- **The route shows where it failed.** The task card's route has seven steps (Policy, Injection guard, Understand, Plan, Working, Check answer, Done) and a red cross on the step that failed, instead of all ticks on a failed task (RB-1, RB-2)
- **No Welcome flash on first start.** The Welcome window waits until the first-start password is chosen (FS-2)
- **No "Broken pipe" lines when installing on ARM64** (IN-1)

The display-card pictures are in [docs/screenshots/v0.8.1](docs/screenshots/v0.8.1).

## What's new in v0.8

- **Understood as** on every task card (News, Mail, Site, Files, System or General), with **Change** if the AI guessed wrong
- **Plan B**: news reads your news feeds before any web search, a site you name opens in Firefox instead of being searched, and the AI checks it really answered before it says Done
- **Plan before acting**: asks with several steps show a short plan first; plans that worked are saved and reused (turn it off in Settings > AI)
- **What the AI learned**: after a task fails and then works another way, the AI proposes a lesson, kept only when you press OK
- **Right now** note: the AI knows which app is in front, what else is open, free memory and the network; window titles can be left out (Settings > Privacy)
- **AI in the terminal**: type `? what you want` or press Ctrl+Shift+A; each command is a card you run, edit or skip, and passwords never reach the AI
- **Thunderbird on both chips** (Flathub on PCs, the Snap Store on Apple Silicon), Firefox as the default browser so Gmail sign-in works, drafts that carry files, and a mail folder guard so the AI only reads mail through the add-on
- **Task windows** you can move and resize, and a window button that lists every open app
- **Markdown editor** with preview, and copy on every prompt and answer
- **Memory finds notes again**, with Settings > Storage > Memory > Finding notes
- **Settings in one place**, grouped with search; the Map tab is gone and tasks link by asking ("use the sales task's result")
- **Close finished tasks after** 1, 3 or 7 days, or never; failed tasks leave the Home ring
- **No shared password**: random on the live system, chosen by you on an installed one; Always OKs moved into the locked store
- **Boot screen fixed**: the logo boot menu and start-up screen now show on an installed disk (BS-1), and the boot menu no longer freezes on older PCs started without UEFI (BS-2), and the start-up screen shows its logo on the standard VGA card, not only its dots (BS-3)
- **`aios-bench`**: one command measures start-up, memory, model speed, task success and the guard, and compares two runs

The display-card pictures are in [docs/screenshots/v0.8](docs/screenshots/v0.8).

## Known limits in v0.8 (fixed in v0.8.1 where marked)

- Real models, Google, Flathub, the Snap Store and Gmail couldn't be reached from the build machine, so the smarter-AI scores, Thunderbird installs and sign-ins were tested against stand-ins. [MAC-CHECKS-v0.8](docs/MAC-CHECKS-v0.8.md) lists what to check on a Mac.
- The mail add-on isn't turned on for you; the Mail page shows the steps.
- Programs that already run as you can still read the desk's key. See [SECURITY-v0.8](docs/SECURITY-v0.8.md).
- The AI terminal works with bash.
- On Apple Silicon (ARM64) the logo start-up screen didn't show in the build machine's emulated VMs; the logo boot menu and the desk did. Please check it on a Mac (section 2 of the Mac checks).
- (Fixed in v0.8.1) On a slow computer the Welcome window can show for a moment before the first-start password window (FS-2), and the ARM64 install output can show two harmless "Broken pipe" lines (IN-1).
- Svareon's own Google sign-in app isn't registered yet, so Google needs your own client ID under Advanced.

## What's new in v0.7

- **Locked system prompt and profile** (Settings > System prompt and profile): the AI reads them in every chat, task and routine and can't change them; every save asks for the computer password
- **Injection guard**, always on, no off switch: hidden orders in web pages, mail and files are stopped, logged with the quote on Safety, and never followed
- **Policies** (Settings > Policies): your own rules, like "never send client names to cloud models"; every task card shows a **Policy check** step first
- **Svareon look**: the wings logo, the Aurora theme (default on new installs) beside Default, HUD and Helm, eight Deck photos (made with ChatGPT, credited in About), a Svareon boot menu and start-up screen, and a welcome screen with Don't show this again
- **Tools and connections** page: Google Calendar, Drive, Docs, Sheets, Slides and Contacts each connected on its own, Microsoft 365, Zoom and git
- **Mail through Thunderbird**: the AI searches, reads and drafts; you press Send
- **One Firefox** for you and the AI, with the AI's tabs in their own container so your sign-ins stay out
- **Search and news**: Tavily, Brave, SearXNG and DuckDuckGo in your order, plus news feeds for the morning brief
- **Home window** setting (1 to 30 days, 8 to 20 tasks) and plainer words everywhere

| Boot menu | Start-up screen |
|---|---|
| ![Boot menu](docs/screenshots/v0.7/boot/boot-menu.png) | ![Start-up screen](docs/screenshots/v0.7/boot/start-up-screen.png) |

The display-card pictures are in [docs/screenshots/v0.7](docs/screenshots/v0.7).

## Known limits in v0.7 (fixed in v0.8 where marked)

- (Fixed in v0.8) The live system's `aios` account has the password `aios` and sudo; change it after installing.
- (Partly fixed in v0.8: "Always" grants are now in the locked store) Programs that already run as you can still call the AI service; app permissions and "Always" grants aren't in the locked store yet. See [SECURITY-v0.7](docs/SECURITY-v0.7.md).
- (Fixed in v0.8) Drafts in Thunderbird can't carry attachments yet.
- Firefox and Thunderbird install from Flathub the first time they are needed.
- Svareon's own Google sign-in app isn't registered yet, so Google needs your own client ID under Advanced.

## What's new in v0.6

- **Home map**: rings for models, tools, skills, tasks, memory and apps (with app icons), lines from skills to tasks to memories, and **Remember this?** after a task, before anything is kept
- **Deck**: wallpapers and a Clean layout, the request box opens apps, search that also finds finished tasks ("yesterday", "last week"), Arrange mode with sticky notes, and Review or Don't allow right on a card that waits for you
- **Dashboard** cards you can drag, and a tidier menu
- **All apps**: what the AI may do in each app; every app starts on Ask first
- **Terminal commands**: Allowed, Asks first and Blocked lists; a blocked attempt can be allowed once or always (that exact command only)
- **Routines** page, and network checks such as ping that work inside the sandbox
- **AI vision and voice** page; the picture model needs 16 GB and is greyed out with the reason on smaller computers
- **Code and git**: GitHub, GitLab or your own server. The AI reads the repositories you pick; branches, pushes, pull requests, comments and workflow runs ask first; nothing is deleted
- **Google Workspace (preview)**: Gmail, Calendar, Drive, Docs, Sheets, Slides and Contacts. Read only plus email drafts by default, each email asks before it goes, and edits show every changed value with Undo
- **Translate** chips that pick the language, and fixes for 60 findings from four reviewers

| Home map | Deck |
|---|---|
| ![Home map](docs/screenshots/v0.6/pages/home.png) | ![Deck](docs/screenshots/v0.6/pages/deck.png) |

| Code and git | Google Workspace |
|---|---|
| ![Code and git](docs/screenshots/v0.6/pages/git.png) | ![Google Workspace](docs/screenshots/v0.6/pages/google.png) |

The screenshots use test data. The v0.6 display-card pictures are in
[docs/screenshots/v0.6](docs/screenshots/v0.6).

## Not tested yet

Real models, real cloud keys, real Google, GitHub, GitLab, Microsoft and Zoom
sign-ins, real Firefox, Thunderbird (from Flathub and the Snap Store), Tavily and Brave, Telegram's real servers, real Wi-Fi, a real microphone, and UTM,
VirtualBox and VMware themselves. All were tested against stand-ins on the build
machine (model downloads are blocked there). Google sign-in with one press needs
Svareon's own Google sign-in app, which isn't registered yet; until then add your own client
ID under Advanced. The full list is in [TEST-RESULTS](docs/TEST-RESULTS.md), and the
checks to do on a Mac are in [MAC-CHECKS-v0.8](docs/MAC-CHECKS-v0.8.md).

## Source

The source, build script and tests are in [source/](source). Svareon is under
Apache-2.0 ([LICENSE](LICENSE)). Built on Ubuntu
24.04 LTS packages from a bare debootstrap base, with llama.cpp for the on-device
model and a Qt 6 QML desk. Build steps are in the source README.

Earlier screenshots and test results stay in [docs/](docs).
The Deck photos were made with ChatGPT and are credited in About.
