# v0.4 test results (12 Dec 2026)

ISOs: `agent-os-0.4.0-ubuntu-amd64.iso` and `agent-os-0.4.0-ubuntu-arm64.iso`,
split into parts of at most 95 MB. SHA-256 sums are in the `.sha256` files.

## How v0.4 was tested

Nine rounds, then a final run of every suite inside both ISOs. In each round the build was reviewed as four people, then fixed:

- a **developer** (API, tools, sandbox, git, the action log, edge cases),
- an **IT project manager** (tasks, schedules, the desk views, audit and rollout),
- an **accountant** in Malaysia, Singapore and Indonesia (column totals, Excel and ODS files, bank-detail scams, record keeping),
- a **sales executive** in ASEAN (reminders, follow-ups, drafts, pipeline files, local languages).

Every fix got a check in `tests/v04_test.py`. Results on the build machine
after the last round:

| Suite | Result |
|---|---|
| v0.4 checks (`tests/v04_test.py`) | **408 of 408** |
| Agent checks (`tests/agent_test.py`) | **50 of 50** |
| v0.3 checks (`tests/v03_test.py`) | **87 of 87** |
| Base checks (`tests/api_test.py`) | **23 of 23** |
| Built-in self-test in the VM, x86 | **23 of 23** base, **50 of 50** agent, **87 of 87** v0.3, **408 of 408** v0.4 (`selftest-x86.log`) |
| Built-in self-test in the VM, ARM64 | **23 of 23** base, **50 of 50** agent, **86 of 87** v0.3; the v0.4 suite stopped after 39 checks (`selftest-arm64.log`). Both stops were waits that ran out under full software emulation, explained below |

## What each round found, and what changed

| Round | Main findings | What changed |
|---|---|---|
| 1 to 3 | API open to any local program; git could be made to run programs through a repository's settings; schedules misread ("every week", "quarter end"); column totals off with decimal commas and total rows; payee scams not warned; secrets (incl. NRIC/IC numbers) not caught; plain reminders used the model | API token; risky git settings refused; schedule reader rewritten; exact totals; fraud banner; wider secret check; reminders with no model or tools |
| 4 | Desk wording and layout (Deck columns, "Ready for you", queued tasks); log placeholders | Desk fixes |
| 5 | Hidden text on web pages; grants kept after a run; abbreviated options passing checks; "Total" vendors dropped; ODS reader; fraud guard missed most local scam mails; polite reminders ("Can you remind me...?") failed; stopped repeating task kept running; Action log panel off-screen at 1280 px; no Help | Web text cleaned; grants pruned; option checks; ODS and DOCX headers; fraud check scores signals; polite reminders; stop really stops; Help and problem report; layout fixes |
| 6 | DR/CR columns, two-row headers, hidden Excel sheets; rename could change a file's type; no view of planned reminders; "every other week" silently wrong; 12-hour times only; log kept 1 year | Money columns; rename checks; Calendar shows reminders and repeats; unsupported repeats refused with a note; 24-hour times; log kept 7 years by default |
| 7 | "New invoice", "Happy New Year" flagged as scams; problem report could keep tokens; first log entry after a full clean-up showed as broken; Malay, Vietnamese and Filipino dates; "Prep for the 3pm call" waited until 3pm | Payee check reads "new" only next to an account word; report scrubbed; seal fixed and widened to Undo steps and removed newest rows; local date words; meeting prep and deadlines run now |
| 8 | "The weekly report" read as a repeat; "by Friday 3pm" lost the day; "Monday to Friday"; normal invoices ("pay to the following account") flagged; "account closed" scams missed; `tail -f` held a task until its time limit | Describing words; deadlines; weekday spans; payee wording; never-ending commands refused as quick checks; rename keeps dotted names |
| 9 | "Remind me to send the daily report tomorrow" cut the text; a change word in another sentence ("our prices will change") flagged invoices; Jira and Microsoft 365 "account closed" mails flagged; payroll notes flagged; local deadlines waited; names ending ".ai" or ".com" refused | Reminder text kept; change words must sit in the same sentence as the bank or pay words; bank context needed; payroll calm; local deadlines run now; rename keeps such names |
| Final ISO run | The oldest base check (from v0.1) still expected a task-wide OK for a command you type; v0.4 asks for each command, so it stopped part way in both VMs. The emulated ARM64 VM was too slow for some fixed waits in the agent, v0.3 and v0.4 checks | Base check now tests that a typed command asks each time, and tests taking back an OK with a file OK; the ISOs were rebuilt with that. Later the v0.3 and v0.4 checks got waits that scale on a slow VM (in the source, not in the published ISO). No product code changed |

## Known limits

- **ARM64 self-test inside the published ISO.** The build machine has no ARM hardware, so the ARM64 ISO ran under full software emulation, many times slower than UTM Virtualize on a Mac. There, one v0.3 check gave two tasks one second to start, and the v0.4 suite stopped after 39 checks when one reply from the service took over a minute. The same code passed every check in the x86 VM and on the build machine. The source now waits for these instead of using fixed times (on a slow VM the self-test multiplies its waits by four); the published ISO still has the older waits, so its ARM64 self-test entry may show the same two stops on a slow machine.

- A Vietnamese reminder without "để" keeps its time right, but its text can start with "vào".
- The action log's seal is on the same computer, so deleting the whole log and its seal record leaves an empty log (see `ADMIN.md`).
- Untested: real models (Hugging Face is blocked from the build machine), real cloud keys, real Google, Microsoft and Zoom accounts, real Wi-Fi, UTM and VirtualBox themselves, a real power-off.
- Model-loading progress is not in v0.4.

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
