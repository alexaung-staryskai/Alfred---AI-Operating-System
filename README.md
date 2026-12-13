# Alfred---AI-Operating-System

**Agent-OS** is a small Linux system built around an AI assistant. By default the
AI runs on the computer's own processor, with no GPU and no cloud, on machines with
8 GB of memory. Cloud mode with your own Claude or ChatGPT key is an option.

You work on the **desk**: type what you want in the box at the bottom, keep each
task going as a conversation, and approve every file read, file write, command,
calendar change and install on an amber **Needs you** card.

![Agent-OS dashboard](docs/screenshots/v0.4/01-dashboard-default.png)

## Download

The current version is **v0.4.0**, a test build meant for a virtual machine.

The ISOs are in this repository, in [iso/v0.4.0](iso/v0.4.0), split into parts of
at most 95 MB so they fit GitHub's 100 MB file limit.

| Your computer | ISO | Parts |
|---|---|---|
| Mac with Apple Silicon (M1 to M5), in UTM Virtualize | `agent-os-0.4.0-ubuntu-arm64.iso` | 12 |
| Windows or Linux PC, Intel Mac | `agent-os-0.4.0-ubuntu-amd64.iso` | 13 |

Download every part of your ISO and its `.sha256` file into one folder, then join
them. On a Mac or Linux:

```
cat agent-os-0.4.0-ubuntu-arm64.iso.part-* > agent-os-0.4.0-ubuntu-arm64.iso
shasum -a 256 -c agent-os-0.4.0-ubuntu-arm64.iso.sha256
```

Windows steps and the expected sizes are in [JOIN-THE-ISO.txt](iso/v0.4.0/JOIN-THE-ISO.txt).
Cloning the whole repository downloads both ISOs (about 2.4 GB), so it's quicker to
download only the parts you need from the [iso/v0.4.0](iso/v0.4.0) folder.

## Manuals

- [Try it in a virtual machine](docs/VM-HOWTO.md): UTM, VirtualBox, VMware and QEMU settings, first start, install to disk, troubleshooting
- [Admin guide](docs/ADMIN.md): what the action log keeps and for how long, export, approvals, problem reports, the model test set
- [Connect Google, Microsoft 365 and Zoom](docs/CONNECTORS.md)
- [Test results](docs/TEST-RESULTS.md): what was tested in each round, what changed, and what isn't tested yet

## What's new in v0.4

- **Tasks you keep going**: reply inside a task to continue it; only you mark it done. One-off, project and recurring tasks, with a schedule editor and task search
- **New desk with three views**: Dashboard (pin a task's result; recurring tiles refresh), Deck (what's working, up next and stopped, with the load on each card) and Map (how tasks feed each other)
- **Reminders and later work in plain words**, also in Malay, Indonesian, Vietnamese and Filipino
- **Built-in Linux skill, light browser and coding tools**; every write asks first
- **Skills wizard** and a searchable skills list, with 21 signed default skills including a morning brief
- **Tools and connections** page: add or remove tools, MCP servers and APIs, with permissions per server, a signature check and a scan for hidden instructions
- **Memory app**: Markdown notes with links, a mind map and a link graph
- **Action log with Undo** for file moves, renames, trash, edits and commits, with CSV export
- **Safety checks**: every tool call is checked before it runs, text from files, mail and web pages is cleaned of hidden orders, and a request to pay a new or changed bank account shows a fraud warning
- **Long files and exact totals** in CSV, Excel and ODS; triggers on new files or mail; a notification bell; file tools; a model test set

The full list, with what was tested and how, is in the [source README](source/README.md)
and [TEST-RESULTS](docs/TEST-RESULTS.md).

| Deck | Map (Helm theme) |
|---|---|
| ![Deck](docs/screenshots/v0.4/02-deck-default.png) | ![Map](docs/screenshots/v0.4/03-map-helm.png) |

The screenshots come from the test run, so the task names are test data.

## Source

The source, build script and tests are in [source/](source). The Agent-OS code
inside it is under Apache-2.0 ([source/LICENSE](source/LICENSE)). Built on Ubuntu
24.04 LTS packages from a bare debootstrap base, with llama.cpp for the on-device
model and a Qt 6 QML desk. Build steps are in the source README.

The v0.3 screenshots and test results stay in [docs/](docs).
