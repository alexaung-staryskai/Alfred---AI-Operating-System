# Alfred---AI-Operating-System

**Agent-OS** is a small Linux system built around an AI assistant. By default the
AI runs on the computer's own processor, with no GPU and no cloud, on machines with
8 GB of memory. Cloud mode with your own Claude or ChatGPT key is an option.

> **This is the beta branch: v0.5.0, a test build.** The stable test build, v0.4.0,
> stays on the `main` branch.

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

The source, build script and tests are in [source/](source). The Agent-OS code
inside it is under Apache-2.0 ([source/LICENSE](source/LICENSE)). Built on Ubuntu
24.04 LTS packages from a bare debootstrap base, with llama.cpp for the on-device
model and a Qt 6 QML desk. Build steps are in the source README.

Earlier screenshots and test results stay in [docs/](docs).
