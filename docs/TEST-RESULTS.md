# v0.3 test results (12 Dec 2026)

ISOs:

- `agent-os-0.3.0-ubuntu-amd64.iso` (Intel/AMD PCs, Intel Macs, VirtualBox, VMware)
- `agent-os-0.3.0-ubuntu-arm64.iso` (Apple Silicon Macs in UTM Virtualize, ARM Linux)

SHA-256 sums are in the `.sha256` files beside them.

## Where it was tested

QEMU on a 4-core build machine with no hardware acceleration (software
emulation, TCG), so everything ran many times slower than in UTM Virtualize or
VirtualBox. The ARM64 ISO ran in QEMU's `virt` machine with a `max` CPU, also
emulated. A second virtual disk labelled `AIOS-MODELS` held two tiny test models
with random weights, because Hugging Face is blocked from the build machine.
A blank virtual disk was the install target.

## Results

| Check | Result |
|---|---|
| x86 live ISO boots (UEFI) to the Agent-OS desk | Pass (`screenshots/v0.3/17`) |
| ARM64 live ISO boots through UEFI firmware and GRUB to the desk | Pass (`18`). QEMU's virtio-gpu does not show the GRUB menu itself; the default entry starts after 5 seconds |
| Built-in self-test, x86 | **22 of 22** base, **50 of 50** v0.2, **41 of 41** v0.3 checks; owners and sudo ok; Qt window and screenshot ok |
| Built-in self-test, ARM64 | **22 of 22**, **50 of 50**, **41 of 41**; owners and sudo ok; Qt window and screenshot ok |
| Wired network joins by itself at startup, DNS works | Pass on both (`net: ... connected`, `dns: name lookup ok` in the self-test) |
| Agent-OS menu, Themes, Settings tabs in the VM | Pass |
| Settings > Network: Connect, Disconnect, join at startup, "Internet: working", Wi-Fi panel says no card | Pass (`21`) |
| Install to a blank disk with the progress card (steps, percent, GB copied, time left, CPU and RAM) | Pass, about 10 minutes under emulation (`19`) |
| Installed disk starts without the ISO (UEFI), desk shows, wired network joined, data on disk | Pass (`20`, `21`, `22`) |
| v0.3 checks on the build machine (power menu, task times and load, models list, cloud mode, network, install progress) | 41 of 41 |
| Desk and Settings pictures in all three themes | `screenshots/v0.3/01` to `16` |

## Bugs found in the VM and fixed in these ISOs

1. **System folders had the wrong owner**, so `sudo` refused every helper
   (install, network, shut down). Found when the first install failed. The build
   now sets root as owner of everything it copies, and the self-test prints a
   line that checks this.
2. **Settings > Network kept showing "Connected" after Disconnect.** The panel
   now waits for a fresh reading and refreshes every 5 seconds while open.
3. **The install card showed no ticks on finished steps**, and its subtitle
   started with a bare number. Fixed.
4. **The percent ran past the card edge** ("74.4%"). Now a whole number.
5. **"Shut down now" overlapped the title at 100%.** It now sits at the right
   of the title row.
6. **Answer checks timed out in the self-test** because the random test model
   wrote up to 1024 words. The self-test now caps answers at 64 words while it
   runs and puts your setting back afterwards.
7. **A short task could finish before its load was measured** on a slow
   emulated machine. The desk now hides the load line in that case instead of
   showing zeros.

## Not tested, and why

- **UTM itself, VirtualBox and VMware.** Only QEMU was available. UTM uses QEMU
  inside, with the same `virt` machine for ARM64, so it should behave the same.
- **Real models and their speed.** Hugging Face is blocked from the build machine.
- **Real Wi-Fi.** The VM has no Wi-Fi card; Wi-Fi scan and connect were tested
  against a stand-in for the network service.
- **Cloud mode with a real Claude or OpenAI key.** Tested against a stand-in
  only; no key was used.
- **Shut down, restart, log out and lock** were checked as far as the confirm
  step and the commands they run, not by actually powering the VM off.
- **NVIDIA driver install, real Google, Microsoft 365 and Zoom sign-ins,
  Firefox from Flathub, real hardware.** Same reasons as v0.2.
- **Model-loading progress** was not added (still your call).
