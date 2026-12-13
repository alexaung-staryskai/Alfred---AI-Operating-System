# Alfred---AI-Operating-System

## Why an agentic OS?

Today an AI agent is an app bolted onto an operating system that was never built for it. The OS can't tell the AI apart from the person, can't ask before the AI acts, and keeps no record of what the AI did. Each agent vendor builds its own partial controls, so a company ends up with ten agents and ten different rulebooks.

Agent-OS puts the controls where they belong: in the operating system itself. The AI is a first-class user with its own permissions, its own sandbox, its own log and its own stop button. Every app, file, connector and command goes through the same broker, so one set of rules covers every agent and every task.

> **Analogy:** a building where visitors walk in with no badge versus one with a front desk. The front desk doesn't do the visitors' work. It checks who they are, which floors they may go to, logs when they came and left, and can lock the doors in one move. Agent-OS is the front desk for AI.

## Why now?

- **Agents are arriving inside the software companies already use.** Gartner predicted in August 2025 that 40% of enterprise apps would include task-specific AI agents by the end of 2026, up from less than 5% in 2025 ([Gartner, 26 Aug 2025](https://www.gartner.com/en/newsroom/press-releases/2025-08-26-gartner-predicts-40-percent-of-enterprise-apps-will-feature-task-specific-ai-agents-by-2026-up-from-less-than-5-percent-in-2025)).
- **The security community now names agent risks separately from chatbot risks.** OWASP published its first Top 10 for Agentic Applications on 9 December 2025, covering risks such as agent goal hijack, tool misuse, identity and privilege abuse, unexpected code execution, memory and context poisoning and rogue agents ([OWASP, 9 Dec 2025](https://genai.owasp.org/2025/12/09/owasp-top-10-for-agentic-applications-the-benchmark-for-agentic-security-in-the-age-of-autonomous-ai/)).
- **Small open models became good enough to run on ordinary laptops.** Open models with Apache-2.0 licences, like Qwen3.5 4B, now run on a CPU with 8 GB of RAM at usable speed, so the AI no longer has to live in someone else's cloud.
- **Regulated buyers still can't send their data to public AI.** Banks, insurers, government and healthcare in ASEAN hold back on cloud AI over data residency and audit. A local, logged agent removes that blocker.

## Why does it matter?

- **For the business:** staff get an assistant that finishes real work (mail, files, reports, schedules) instead of only answering questions, on hardware the company already owns.
- **For security:** every AI action is checked, sandboxed and logged in one place, so the company can answer "what did the AI do, and who allowed it?" in minutes, not weeks.
- **For control:** the company sets the rules once, the user approves what matters, and anyone can stop the AI instantly. The AI never has more power than the person using it.

### How Agent-OS answers the OWASP agentic risks

| OWASP risk | What Agent-OS does |
|---|---|
| ASI01 Agent goal hijack | Injection guard strips hidden text and orders aimed at an AI from files, mail and web pages; standing rules don't apply to tasks holding outside text |
| ASI02 Tool misuse | Every tool call checked against the tool's rules; approval cards for any change |
| ASI03 Identity and privilege abuse | Per-task grants that end with the task; per-app, per-connector and per-model permissions; every app starts on Asks first (coming in v0.6) |
| ASI04 Agentic supply chain | Skills and MCP tools signed with ed25519; tool descriptions scanned for hidden instructions |
| ASI05 Unexpected code execution | Commands run in a bubblewrap sandbox; command rules Allowed / Asks first / Blocked (coming in v0.6) |
| ASI06 Memory and context poisoning | Memory is plain notes the user can read, pin and forget; outside text is cleaned before it reaches the model |
| ASI09 Human-agent trust exploitation | Fraud warning on payee changes; full warnings on cards; 10-second undo on mail |
| ASI10 Rogue agents | Stop and Super+Esc freeze all AI actions; sealed action log with Undo |

ASI07 (inter-agent communication) and ASI08 (cascading failures) are covered only in part today: tasks can feed each other on the Map, but each step still goes through the same broker.

## Why Agentic OS compared to the usual options

|  | Public cloud AI chat | Cloud AI agents | Agent-OS |
|---|---|---|---|
| Where data is processed | Vendor's cloud | Vendor's cloud | The employee's laptop |
| Can act (mail, files, apps) | No | Yes | Yes, behind approval cards |
| Stop button and action log | No | Varies | Yes, sealed log with Undo |
| Works offline | No | No | Yes |
| Hardware | Any | Any | 8 GB laptop, no GPU |
| Licence | Subscription | Subscription | Apache-2.0 open source |

---


**Agent-OS** is a small Linux system built around an AI assistant. By default the
AI runs on the computer's own processor, with no GPU and no cloud, on machines with
8 GB of memory. Cloud mode with your own Claude or ChatGPT key is an option.

> **v0.5.0 is the current test build** (ISO parts in `iso/v0.5.0`). Work on v0.6 is on the
> `v0.6` branch (source only for now).

You work on the **desk**: type what you want in the box at the bottom, keep each
task going as a conversation, and approve every file read, file write, command,
mail, calendar answer and install on an amber **Needs you** card. A red **Stop**
button (or Super+Esc) freezes every AI action at once.

![Agent-OS v0.5 home](docs/screenshots/v0.5/pages/home.png)

## Download

The ISOs are in [iso/v0.5.0](iso/v0.5.0), split into parts of at most 95 MB so they
fit GitHub's 100 MB file limit.

| Your computer | ISO | Parts |
|---|---|---|
| Mac with Apple Silicon (M1 to M5), in UTM **Virtualize** | `agent-os-0.5.0-ubuntu-arm64.iso` | 13 parts, 1.23 GB |
| Windows or Linux PC, Intel Mac | `agent-os-0.5.0-ubuntu-amd64.iso` | 13 parts, 1.26 GB |

Download every part of your ISO and its `.sha256` file into one folder, then join
them. On a Mac or Linux:

```
cat agent-os-0.5.0-ubuntu-arm64.iso.part-* > agent-os-0.5.0-ubuntu-arm64.iso
shasum -a 256 -c agent-os-0.5.0-ubuntu-arm64.iso.sha256
```

Windows steps and the expected sizes are in [JOIN-THE-ISO.txt](iso/v0.5.0/JOIN-THE-ISO.txt).
To get only this branch's files, download the parts from the [iso/v0.5.0](iso/v0.5.0)
folder rather than cloning.

On a Mac with Apple Silicon, create the VM with **Virtualize > Linux** in UTM and leave
the display card as UTM sets it. The [VM guide](docs/VM-HOWTO.md) has a table of every
display card that was tested.

Voice (speech to text) and screen reading aren't in the ISO, to keep it small. Get them
in **Settings > Voice**; they download from [packs/v0.5.0](packs/v0.5.0) and are checked
against Agent-OS's signature before they install.

## Manuals

- [Try it in a virtual machine](docs/VM-HOWTO.md): UTM, VirtualBox, VMware and QEMU settings, display cards, first start, install to disk, troubleshooting
- [Admin guide](docs/ADMIN.md): Stop, the action log and Safety page, phone and Telegram security, mail and invite switches, Apps inventory, comparing models
- [Connect Google, Microsoft 365 and Zoom](docs/CONNECTORS.md)
- [Test results](docs/TEST-RESULTS.md) and [every tester finding with what was done](docs/FINDINGS-v0.5.md)

## What's new in v0.5

- **Stop and Safety**: a light in the top bar while the AI is acting, a Stop button and Super+Esc that freeze all AI actions, and a Safety page with today's actions, blocked attempts and the permissions you gave
- **History** of every task for 90 days, with real outcomes (finished, declined, blocked, stopped, undone)
- **Apps inventory**: what's installed, which account it runs as, its files, what it depends on and which kernel parts it uses, with per-app and per-AI-model permissions; Get apps from Flathub; remove an app after a card
- **Mail and calendar actions** behind cards: send mail with 10 seconds to undo, answer invites with clash warnings, per-connector switches that are off by default
- **System controls** behind cards: volume, brightness, display, Wi-Fi, Bluetooth, power
- **Reach from your phone** on the same Wi-Fi (a web app the PC serves, paired with a 6-digit code, approvals with an authenticator code), and a **Telegram bot**
- **Voice and screen reading** as downloads in Settings
- **Everyday skills**: proofread, inbox triage, tidy files, translate, fix my PC, meeting notes
- **Model loading progress**, a **time zone** step at first start, a menu with a search box, and **Settings > Folders** showing where skills, connectors and memory are kept
- **A model comparison test**: Qwen3.5 4B (the default) against Gemma 4 E4B and E2B, and LFM3 1.7B if you copy it in yourself (see the Admin guide)
- **Display fixes**: the v0.4 blank screen on UTM ARM64 is fixed, and the desk now shows on every common virtual display card without changing a setting

| Safety | Apps inventory |
|---|---|
| ![Safety](docs/screenshots/v0.5/pages/safety.png) | ![Apps inventory](docs/screenshots/v0.5/pages/apps-inventory.png) |

| Mail card | History |
|---|---|
| ![Mail card](docs/screenshots/v0.5/pages/mail-card.png) | ![History](docs/screenshots/v0.5/pages/history.png) |

The screenshots use test data. The display-card pictures are in
[docs/screenshots/v0.5](docs/screenshots/v0.5).

## Not tested yet

Real models, real cloud keys, real Google, Microsoft and Zoom sign-ins and mail
sending, Telegram's real servers, real Wi-Fi, a real microphone, and UTM, VirtualBox
and VMware themselves. All were tested against stand-ins on the build machine (model
downloads are blocked there). The full list is in [TEST-RESULTS](docs/TEST-RESULTS.md).

## Source

The source, build script and tests are in [source/](source). Agent-OS is under
Apache-2.0 ([LICENSE](LICENSE)). Built on Ubuntu
24.04 LTS packages from a bare debootstrap base, with llama.cpp for the on-device
model and a Qt 6 QML desk. Build steps are in the source README.

Earlier screenshots and test results stay in [docs/](docs).
