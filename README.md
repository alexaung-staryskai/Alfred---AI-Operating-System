# Alfred---AI-Operating-System

**Agent-OS** is a small Linux system built around an AI assistant. By default the
AI runs on the computer's own processor, with no GPU and no cloud, on machines with
8 GB of memory. Cloud mode with your own Claude or ChatGPT key is an option.

You work on the **desk**: type what you want in the box at the bottom, watch your
tasks run side by side, and approve every file read, file write, command, calendar
change and install on an amber **Needs you** card.

![Agent-OS desk](docs/screenshots/v0.3/01-desk-default.png)

## Download

The current version is **v0.3.0**, a test build meant for a virtual machine.

Get it from the [v0.3.0 release](https://github.com/alexaung-staryskai/Alfred---AI-Operating-System/releases/tag/v0.3.0):

| Your computer | ISO |
|---|---|
| Mac with Apple Silicon (M1 to M5) | `agent-os-0.3.0-ubuntu-arm64.iso` |
| Windows or Linux PC, Intel Mac | `agent-os-0.3.0-ubuntu-amd64.iso` |

Each ISO comes in three parts. Download the three parts for your computer, join them
as [JOIN-THE-ISO.txt](docs/JOIN-THE-ISO.txt) shows, and check the result against its `.sha256` file.

## Manuals

- [Try it in a virtual machine](docs/VM-HOWTO.md): UTM, VirtualBox, VMware and QEMU settings, first start, install to disk, troubleshooting
- [Connect Google, Microsoft 365 and Zoom](docs/CONNECTORS.md)
- [v0.3 test results](docs/TEST-RESULTS.md): what was tested, bugs fixed, and what wasn't tested yet
- [Join the ISO parts](docs/JOIN-THE-ISO.txt)

## What's in v0.3

- New name and layout: Agent-OS menu with Themes (Default, HUD, Helm), power menu, request box at the bottom, status chips and model drop-down in the top bar
- List and Board views of tasks, with time and processor, memory and graphics share per task, and a details window
- Wired network fix, join-at-start-up switch, Wi-Fi menu left of the clock
- Install progress on the desk
- Native ARM64 ISO for Apple Silicon Macs in UTM
- Optional cloud mode with your own key; local stays the default

The full list is in [TEST-RESULTS](docs/TEST-RESULTS.md) and in the README inside the source archive.

## Base and source

Built on Ubuntu 24.04 LTS packages from a bare debootstrap base, with llama.cpp
for the on-device model and a Qt 6 QML desk. The source and build script are in
`agent-os-0.3.0-source.tar.gz` on the release page.
