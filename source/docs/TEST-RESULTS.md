# v0.6 test results (13 Dec 2026)

ISOs: `agent-os-0.6.0-ubuntu-amd64.iso` and `agent-os-0.6.0-ubuntu-arm64.iso`,
split into parts of at most 95 MB (see `JOIN-THE-ISO.txt`). SHA-256 sums are in the `.sha256` files.
v0.6 is signed with a new key. Packs for v0.6 are in `packs/v0.6.0/` and only the v0.6 key checks them.

## How v0.6 was tested

As for v0.5: the build was reviewed by four people, then fixed, then checked again.

- a **developer**, an **IT project manager**, an **accountant** and a **salesperson** found 60 issues, 15 each.
- Every finding and what was done about it is in `FINDINGS-v0.6.md`. Three are left for Alex to decide (an admin lock, the Home ring as default, and Google sign-in as a preview).
- Then the ISOs were booted on every common virtual display card (below).

| Suite (on the build machine) | Result |
|---|---|
| v0.5 checks (`tests/run-v05-test.sh`) | **192 of 192** |
| v0.5 together with the service (`run-v05-integration-test.sh`) | **122 of 122** |
| All apps page and per-app AI permission (`run-allapps-test.sh`) | **68 of 68** |
| Home ring, Deck search and History (`run-homemap-test.sh`) | **66 of 66** |
| Routines (`run-routines-test.sh`) | **88 of 88** |
| Writer and Calc saving, with Undo (`run-writer-test.sh`) | **60 of 60** |
| Code and git: GitHub, GitLab, own server (`run-gitconn-test.sh`) | **54 of 54** |
| Command rules and Allow from Safety (`run-cmdrules-test.sh`) | **114 of 114** |
| Phone, authenticator codes, Telegram (`remote_test.py`) | **209 of 209** |
| Voice and screen reading (`media_test.py`) | **166 of 166** |
| Folder paths in Settings (`run-paths-test.sh`) | **67 of 67** |
| Apps inventory (`run-inventory-test.sh`) | **101 of 101** |
| Time zone (`run-timezone-test.sh`) | **55 of 55** |
| Model comparison (`run-model-compare-test.sh`) | **30 of 30** |
| v0.4 checks | **408 of 408** |
| Agent checks | **50 of 50** |
| v0.3 checks | **87 of 87** |
| Every page drawn at 1067x800 and 800x600, both themes | No errors |

The Google, GitHub and GitLab parts were tested against stand-in servers. The real services and
real models can't be reached from the build machine.

## Display cards

Each ISO was booted in QEMU (the engine inside UTM) once per display card, with no change to any
Agent-OS setting, and a screenshot was taken every minute. Every final screenshot was checked by eye.
ARM64 runs emulated on the build machine (no Apple chip), so its desk takes 10 to 14 minutes to
appear there; on a Mac with UTM Virtualize it starts in well under a minute.

| Display card | ISO | Result | Screen size |
|---|---|---|---|
| virtio-vga (UTM's default for x86 Linux) | x86 | Desk shows | 1920x1080 |
| VGA (standard) | x86 | Desk shows | 1680x1050 (16 MB card) |
| bochs-display | x86 | Desk shows | 1680x1050 |
| qxl-vga | x86 | Desk shows | 1920x1080 |
| cirrus-vga | x86 | Desk shows | 1360x768 |
| vmware-svga | x86 | Desk shows | 1280x800 |
| VGA with BIOS instead of UEFI | x86 | Desk shows | 1680x1050 |
| ramfb | ARM64 | Desk shows; the welcome window scrolls inside the screen | 800x600 |
| virtio-gpu-pci | ARM64 | Desk shows | 1920x1080 |
| virtio-gpu-gl-pci | ARM64 | Not tested: the build machine has no graphics chip for the GL part | |

Pictures are in `docs/screenshots/v0.6/vm/`.

### Bugs these boots found, all fixed before release

1. **No desk at all, only the text console.** The login script wrote the desk's log to a folder a fresh live system didn't have yet. Fixed, with a check in the tests.
2. **Home's skill buttons drew squashed** (zero width) on some cards, now and then. Home now lays them out with sizes it works out itself.
3. **The welcome window ran off an 800x600 screen** (ARM64 ramfb). Its model list now scrolls and "Look around first" stays on screen.
4. **ARM64 virtio-gpu: the desk sat in a 1280x800 corner** of a 1920x1080 screen, because the emulated VM switched size after the desk had opened. The desk now waits for the new size and fills the screen again if it changes.
5. **Two builds signing the skills at once** made one fail. They now take turns.

The display check script also stopped counting a bare wallpaper as the desk, and the self-test now
writes the desk's log to the serial port, so a desk that starts but draws wrongly shows up there.

### Not done

- The self-test inside the VMs was not run to the end for v0.6; it was used only for its desk and screen logs. The same checks ran on the build machine (table above).
- Real Macs, VirtualBox and VMware were not tried; only QEMU, which UTM uses.

# v0.5 test results (13 Dec 2026)

ISOs: `agent-os-0.5.0-ubuntu-amd64.iso` and `agent-os-0.5.0-ubuntu-arm64.iso`,
split into parts of at most 95 MB (see `JOIN-THE-ISO.txt`). SHA-256 sums are in the `.sha256` files.
Voice and screen reading are not in the ISO: they download from **Settings > AI vision and voice** (packs in `packs/v0.5.0/`, signed).

## How v0.5 was tested

As for v0.4: the build was reviewed by four people, then fixed, then checked again.

- a **developer** (31 findings), an **IT project manager** (21), an **accountant** (22) and a **sales executive** (20): 94 in all, 5 of them blockers (old docs, no undo for a sent mail on the desk, no switch for sending mail, phone approvals that led nowhere, an "Anywhere" phone mode that didn't exist yet).
- Every finding and what was done about it is listed in `FINDINGS-v0.5.md`. 85 are fixed, 4 partly, and 5 are known limits below.
- Then the ISOs were booted on every common virtual display card (below), and the built-in self-test ran inside both.

| Suite (on the build machine) | Result |
|---|---|
| v0.5 checks (`tests/run-v05-test.sh`) | **174 of 174** |
| v0.5 together with the service (`run-v05-integration-test.sh`) | **122 of 122** |
| Phone, authenticator codes, Telegram (`remote_test.py`) | **209 of 209** |
| Voice and screen reading (`media_test.py`) | **167 of 167** |
| Folder paths in Settings (`run-paths-test.sh`) | **67 of 67** |
| Apps inventory (`run-inventory-test.sh`) | **101 of 101** |
| Time zone (`run-timezone-test.sh`) | **55 of 55** |
| Model comparison (`run-model-compare-test.sh`) | **30 of 30** |
| Routines (`run-routines-test.sh`) | **72 of 72** |
| Command rules and Allow from Safety (`run-cmdrules-test.sh`) | **99 of 99** |
| v0.4 checks | **408 of 408** |
| Agent checks | **50 of 50** |
| v0.3 checks | **87 of 87** |
| All 28 pages drawn at 1067x800 and 800x600, both themes | No errors |

### Built-in self-test inside the VMs

Each ISO was also booted with `aios.selftest=1`, which runs the checks inside the live system and writes
the results to the serial port (`selftest-v0.5-arm64.log`, `selftest-v0.5-x86.log`). These runs used
the build just before the final one, which differs only in the model comparison script and its test
and the VMware driver line.

| Check | ARM64 | x86 |
|---|---|---|
| Live-system checks (service, model answers, approval cards, memory, model switch, themes, apps) | 23 of 23 | 23 of 23 |
| Feature suites (agent, v0.3, v0.4, v0.5 and the extra suites) | running when this was written | running when this was written |

Under emulation the feature suites take over an hour, so they were still running at publish time.
The same suites all passed on the build machine (table above).

## Display cards

Each ISO was booted in QEMU (the engine inside UTM) on each card, with no change to any setting.
The desk counted as working only if it stayed up for over a minute with no crash in its log
**and** the screenshot showed it properly (pictures in `screenshots/v0.5/`).

| Card | ISO | Result |
|---|---|---|
| ramfb | ARM64 | Desk shows, 800x600 |
| virtio-gpu-pci | ARM64 | Desk shows, 1920x1080 |
| Boot menu start (UEFI, ramfb) | ARM64 | Desk shows |
| virtio-vga | x86 (UEFI) | Desk shows, 1920x1080 |
| VGA (standard) | x86 (UEFI) | Desk shows, 1680x1050 |
| bochs-display | x86 (UEFI) | Desk shows, 1680x1050 |
| qxl-vga | x86 (UEFI) | Desk shows, 1920x1080 |
| cirrus-vga | x86 (UEFI) | Desk shows, 1360x768 |
| Boot menu start (BIOS, VGA) | x86 | Desk shows |
| vmware-svga | x86 (UEFI) | Desk shows, 1280x800 (after fix 6) |
| virtio-gpu-gl-pci | ARM64 | Not tested (the build machine has no graphics chip for GL) |

### Display bugs found and fixed

1. **The desk crashed in a loop on small screens (the v0.4 blank screen on UTM ARM64).** Qt 6.4 crashed when the window was made full-screen while it was still being built. The desk now goes full-screen a moment after it opens. Alex confirmed the cause on his Mac with v0.4.
2. **Black patches and a desk bigger than the screen at 800x600.** Shrinking the desk by 0.75 on small screens draws wrongly on Wayland in Qt 6.4. Removed; the pages now fit 800x600 by layout.
3. **Black screen on the standard VGA card at 1920x1080.** The card has 16 MB of memory, too little for that size. Agent-OS now picks the biggest size the card's memory can hold (1680x1050 here).
4. **If the desk can't start at all**, Agent-OS tries a safe drawing mode by itself, and after that opens a window saying what went wrong and where the log is, instead of a blank screen.
5. **"Safe graphics" boot entry** now keeps the firmware's screen when the graphics driver can't start.
6. **No picture at all on QEMU's VMware card.** The VMware graphics driver took over the screen, then failed outside real VMware. It now loads only when the computer says it is VMware; elsewhere the basic screen stays and the desk shows.

## Qwen3.5 4B against Gemma 4 and LFM3

Not run on real models: model files can't be downloaded on the build machine (Hugging Face is blocked).
v0.5 has the test ready instead. Gemma 4 E4B and E2B are on the Models page (marked for testing). LFM3 1.7B
is test only (its licence doesn't fit the Apache-2.0 rule, so you copy its file in by hand). Then
`/opt/aios/bin/aios-model-compare qwen3.5-4b gemma-4-e4b gemma-4-e2b lfm3-1.7b` runs each model on the same 20
single-step and 11 multi-step agent tasks, measures speed, memory and load time, and writes a side-by-side
report to `~/Documents`. See "Comparing models side by side" in `ADMIN.md`. Qwen3.5 4B stays the default
unless that report says otherwise. The test itself passed 30 of 30 checks against a stand-in model.

## Known limits

- **Not tested with real services or hardware:** real models (and Gemma 4's real scores), real cloud keys, real Google, Microsoft and Zoom sign-ins and mail sending, Telegram's real servers, real Wi-Fi, a real microphone, UTM, VirtualBox and VMware themselves, a real power-off. All were tested against stand-ins.
- **Voice and screen-reading downloads:** the packs install and are signature-checked (a changed list is refused), but the parts they fetch with apt were not tried with a network here.
- **Phone reach** is same Wi-Fi only, over plain http, so passkeys can't work; approvals use an authenticator code. Away from home, use Telegram. No secure tunnel yet.
- **Gmail** still needs your own client ID from Google (CONNECTORS.md).
- **Screen reading** is English only. **Translate** always starts with English as the target.
- **Meeting notes** don't turn action items into reminders or drafts yet.
- **Apps inventory:** Snap apps aren't listed; removing an app wasn't tried on a real installed system; dependencies are approximate. Only Firefox has a Flathub entry in Get apps.
- **No fleet tools:** no central policy, logs or single sign-on; each computer is set up on its own.
- **vmware-svga** (QEMU's VMware card) runs at 1280x800 only, using the basic screen; virtio-gpu-gl wasn't tested.
- The action log's seal is on the same computer (see `ADMIN.md`).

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
