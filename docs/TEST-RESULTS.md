# v0.8.2 test results (17 to 21 Dec 2026)

ISOs: `svareon-0.8.2-ubuntu-amd64.iso` (1.26 GB) and `svareon-0.8.2-ubuntu-arm64.iso` (1.23 GB), each with a
`.sha256` file. v0.8.2 is signed with a new key; its packs are in `packs/v0.8.2` and only the v0.8.2 key checks
them. No key is in the ISO or the repo.

v0.8.2 has two aims: a smarter AI, and the bugs found on v0.8.1 fixed. What changed is in the README under
"What's new in v0.8.2". This page covers the tests.

## Test suites

All run on the build machine against stand-ins for the model and the outside services, on the merged code.
New or changed suites:

| Suite | v0.8.1 | v0.8.2 |
|---|---|---|
| Smarter AI: tools per kind of ask, a needed tool coming back, follow-ups sorted again, the budget that counts everything, too-long prompts, calculator, repeat stop (`run-ai082-test.sh`) | new | **100 of 100** |
| Engine: 16,384 word-pieces in compressed memory, side calls on their own slot, prompt reuse, no draft model under 12 GB, first-start speed check (`run-engine082-test.sh`) | new | **131 of 131** |
| Routing: calendar, reminder and maths kinds, card lines, the three routing sets, aios-scorecard, Check answer step, guard suite path, idle memory, boot screen check (`run-route082-test.sh`) | new | **90 of 90** |
| System: memory warning and app order, engine tied to the service, boot loader step, whole file writes, calendar export, log caps (`run-sys082-test.sh`) | new | **83 of 83** |
| Safety hardening (`run-sec082-test.sh`) | new | **131 of 131** |
| Desk text and command box: no outside pictures, shared escape, card filter, sandbox network (`run-ui082-test.sh`) | new | **55 of 55** (1 skipped, see below) |
| Home and Deck in one screen, model button, Stop, changes-only state, start screen, Alt+F4, contrast, idle (`run-desk082-test.sh`) | new | **69 of 69** |
| Look: three themes, window frames, moving windows, contrast in every theme, ARM64 start-up entry (`run-look082-test.sh`) | new | **75 of 75** |
| Look v0.7 suite, one theme fewer (`run-look-test.sh`) | 82 | **81 of 81** |
| Injection guard (`run-guard-test.sh`) | 73 | **73 of 73** |
| Search and news, plan B routes, answered check (`run-route08-test.sh`) | 84 | **85 of 85** |
| Security in v0.8 (`run-sec08-test.sh`) | 131 | **132 of 132** |

38 suites, **3,662 checks, 3,661 passing**. The one failure is the old authenticator QR check in
`run-v05-integration-test.sh` (121 of 122), which fails the same way on v0.8.1 in this build container and passes
on a real system. One check is skipped: the command sandbox with its network on, run as a normal user, needs a
real system (Mac checks).

**Routing with the word rules alone (no model):** main set 35 of 35 (34 on v0.8.1), reworded set 35 of 35 (27),
everyday set 46 of 46 (26). These sets were written while the new rules were made, so the fair test is the
real-model scorecard on the Mac.

**Prompt size before the first answer** (what the model reads first): news 6,985 to 1,780 word-pieces, mail
6,984 to 2,243, general 6,986 to 2,555, because each kind of ask now gets only its own tools.

**Desk at idle:** 0.4 to 0.8% of one CPU in the build container (2.1% on v0.8.1, same container). Real figures
are a Mac check.

## Display cards

Each ISO was booted in QEMU (the engine inside UTM) once per display card, and each ISO was installed to a disk
in a VM and the installed disk started on every card, as for v0.8.1. Two VMs ran at a time on an emulated CPU, so
the times are much slower than a Mac. Every final screenshot was checked by eye; the installed-disk runs were also
checked shot by shot for the Welcome window showing before the password window (FS-2).

| Card | ISO | Live ISO: boot menu / start-up screen / desk (time) | Installed disk: boot menu / start-up screen / password window (time) | Screen size |
|---|---|---|---|---|
| virtio-vga, UEFI | x86 | yes / yes / yes (217 s) | yes / yes / yes (174 s) | 1920x1080 |
| virtio-vga, BIOS | x86 | yes / yes / yes (192 s) | yes / yes / yes (130 s) | 1920x1080 |
| VGA, UEFI | x86 | yes / yes / yes (186 s) | yes / yes / yes (124 s) | 1680x1050 |
| VGA, BIOS | x86 | yes / yes / yes (186 s) | yes / yes / yes (124 s) | 1680x1050 |
| bochs-display | x86 | yes / yes / yes (180 s) | yes / yes / yes (136 s) | 1680x1050 |
| qxl-vga | x86 | yes / yes / yes (186 s) | yes / yes / yes (130 s) | 1920x1080 |
| cirrus-vga, BIOS | x86 | yes / yes / yes (191 s) | yes / yes / yes (130 s) | 1360x768 |
| vmware-svga | x86 | yes / yes / yes (192 s) | yes / yes / yes (142 s) | 1280x800 |
| ramfb | ARM64 | yes / **not seen** / yes (931 s) | yes / **not seen** / yes (687 s) | 800x600 |
| virtio-gpu-pci | ARM64 | yes / **not seen** / yes (967 s) | yes / **not seen** / yes (689 s) | 1920x1080 |

VGA with BIOS is now tested on the installed disk too (v0.8.1 left it out).

**Install to disk:** all six steps finished on both chips with "No error reported", no "Broken pipe" line and no
boot-screen or boot-loader note (x86 in 19 minutes; ARM64 in 107 minutes, emulated while another VM ran; the
first ARM64 try was cut off by the test's own time limit before its last step, so it was installed again).

**First start of an installed disk (FS-2):** on every card the desk went straight to Choose your computer
password. No screenshot showed the Welcome window first, including both ARM64 cards. The password window fits
the 800x600 ramfb screen.

**ARM64 start-up screen (BS-4):** still not seen in the emulated ARM64 VMs, live or installed, even with the new
start entry. The screen stays black, or says "Display output is not active", until the desk's own start screen.
This needs a look in UTM on the Mac.

**While the system loads** on x86 cards, the boot menu (or the whole screen) goes dark for about 20 seconds
when emulated. This is the boot loader reading the system files, which is slow when emulated.

Pictures are in `docs/screenshots/v0.8.2/vm/` (live ISO) and `docs/screenshots/v0.8.2/disk/` (installed disk):
the last screenshot of each card and a sheet of twelve shots across the run.

## Speed and memory against v0.8.1

Measured on the build machine on 21 Dec 2026, with no other VM running, v0.8.1 and v0.8.2 one after the other,
twice each. The v0.8.1 ISO was joined again from its parts in the repo (its SHA-256 matches the release). Read
these as a comparison between the two versions, not as what a Mac will do: the VMs are emulated and real models
can't be downloaded here.

**Boot and idle memory.** Each x86 ISO booted in an 8 GB, 4-CPU VM (UEFI, virtio-vga), with a screenshot every
3 seconds. Idle memory is what the system uses 3 minutes after the full desk appears, with no model loaded, from
the VM's memory report (total minus available).

| | v0.8.1 (two runs) | v0.8.2 (two runs) |
|---|---|---|
| Power on to the first desk | 114 s, 133 s | 123 s, 127 s |
| Power on to the full-size desk with the Welcome window | 121 s, 146 s | 123 s, 127 s |
| Memory in use at idle, no model | 707 MB, 723 MB | 758 MB, 762 MB |

The desk now shows at full size from its first frame (DK-2), so the first desk and the full desk are the same
moment; start-up time is about the same as v0.8.1. Idle memory is **about 45 MB higher** (760 MB against 715 MB,
about 6%). The new Home screen and the memory watcher are the likely causes; the build machine can't split it by
program. That leaves more than 7 GB for the model on an 8 GB computer.

**The model.** v0.8.2 ships the same llama.cpp (commit 6f57741) as v0.8.1. What changed is how Svareon starts
it: 16,384 word-pieces of context kept compressed (q8_0) with flash attention, two slots (the task's and side
calls'), and no helper draft model under 12 GB. A random stand-in model can't show what that does to a real
model's speed and memory, so the before-and-after numbers come from the Mac: section 4 of the Mac checks runs
`aios-bench` with the new settings and again with **How much it reads** set to Medium, and compares them.

**Guard and task success.** The injection guard stops 73 of 73 attacks. The routing sets are above. Task success
and tokens per second with the real model need the scorecard on the Mac (v0.8.1 baseline: model test set 20/20,
routing 32/35, tasks 30/31, 24.7 tokens a second, model 5,440 MB).

## Mac checks

What the build machine can't test is in [MAC-CHECKS-v0.8.2.md](MAC-CHECKS-v0.8.2.md): the real-model scorecard
(`aios-scorecard`), the engine settings and the speed check, 16k against 8k context, the ARM64 start-up screen
in UTM, the sandbox network as a normal user, 8 GB memory and idle CPU.

### Found and not fixed in v0.8.2

- **SK-1** (#110): the Skills panel's Reload button doesn't read the skill folders again (an older bug, found
  while testing). Log out and in to read new skills.
- The 20-task frame-time test for the desk (#86) isn't written yet; idle CPU was measured instead.

---

# v0.8.1 test results (16 Dec 2026)

ISOs: `svareon-0.8.1-ubuntu-amd64.iso` (1.26 GB) and `svareon-0.8.1-ubuntu-arm64.iso` (1.23 GB), each with a
`.sha256` file. v0.8.1 is signed with a new key; its packs are in `packs/v0.8.1` and only the v0.8.1 key checks
them. No key is in the ISO or the repo.

v0.8.1 fixes the bugs found on v0.8.0: the AI engine is watched and started again (EN-1), writing asks get their
own **Writing** kind with no web search (RT-1), the route bar shows all seven steps and a red cross where a task
failed (RB-1, RB-2), the Welcome window waits for the first-start password (FS-2), and the ARM64 install no longer
prints "Broken pipe" (IN-1).

## Test suites

All run on the build machine against stand-ins for the model and the outside services, on the final code.
Changed or new suites:

| Suite | v0.8.0 | v0.8.1 |
|---|---|---|
| AI engine watch and restart, Writing kind, route bar with seven steps and the fail mark (`run-engine081-test.sh`) | new | **31 of 31** |
| Boot menu and start-up screen after install, now with the IN-1 check (a 200,000-line list, no "Broken pipe") | 92 | **93 of 93** |
| Injection guard (`run-guard-test.sh`) | 73 | **73 of 73** |
| Search and news order, the routing set (now 35 asks, with writing asks), fallback chains (`run-route08-test.sh`) | 84 | **84 of 84** |
| Security in v0.8, with the FS-2 check (`run-sec08-test.sh`) | 131 | **131 of 131** |

Every other suite passes with the same count as v0.8.0 (see the v0.8 table below). 33 suites,
**3,425 checks, all passing**. The routing set scores 34 of 35 with the word rules alone (no model), against
18 of 30 on v0.8.0.

## Display cards

Each ISO was booted in QEMU (the engine inside UTM) once per display card, and each ISO was installed to a disk
in a VM and the installed disk started on every card, as for v0.8. Two VMs ran at a time, so the times below
are slower than the benchmark further down. Every final screenshot was checked by eye.

| Card | ISO | Live ISO: boot menu / start-up screen / desk | Installed disk: boot menu / start-up screen / password window | Screen size |
|---|---|---|---|---|
| virtio-vga, UEFI | x86 | yes / yes / yes | yes / yes / yes | 1920x1080 |
| virtio-vga, BIOS | x86 | yes / yes / yes | yes / yes / yes | 1920x1080 |
| VGA, UEFI | x86 | yes / yes / yes | yes / yes / yes | 1680x1050 |
| VGA, BIOS | x86 | yes / yes / yes | not tried | 1680x1050 |
| bochs-display | x86 | yes / yes / yes | yes / yes / yes | 1680x1050 |
| qxl-vga | x86 | yes / yes / yes | yes / yes / yes | 1920x1080 |
| cirrus-vga, BIOS | x86 | yes / yes / yes | yes / yes / yes | 1360x768 |
| vmware-svga | x86 | yes / yes / yes | yes / yes / yes | 1280x800 |
| ramfb | ARM64 | yes / **not seen** / yes | yes / **not seen** / yes | 800x600 |
| virtio-gpu-pci | ARM64 | yes / **not seen** / yes | yes / **not seen** / yes | 1920x1080 |

**Install to disk:** all six steps finished on both chips (x86 in 29 minutes, ARM64 in 38 minutes, emulated),
with no "Broken pipe" line (IN-1 fixed; v0.8.0 had two on ARM64) and no boot-screen problem.

**First start of an installed disk (FS-2):** on every card the desk showed with "AI service starting", then went
straight to Choose your computer password. No screenshot showed the Welcome window before the password window,
including the slow ARM64 ramfb disk where v0.8.0 showed it for about a minute (checked shot by shot).

**ARM64 start-up screen:** still not seen in the emulated ARM64 VMs, the same as v0.8.0. It stays in the Mac checks.

Pictures are in `docs/screenshots/v0.8.1/vm/` (live ISO) and `docs/screenshots/v0.8.1/disk/` (installed disk):
one sheet per card with the boot menu, the start-up screen, the first desk and the last screenshot.

## Speed and memory against v0.8.0

Measured on the build machine on 16 Dec 2026, one after the other on an idle machine, the same way for both.
Read these as a comparison between v0.8.0 and v0.8.1, not as what a Mac will do: the VMs are emulated and real
models can't be downloaded here. One run each.

**Boot and idle memory.** Each x86 ISO booted in an 8 GB, 4-CPU VM (UEFI, virtio-vga), with a screenshot every
3 seconds. Idle memory is what the system uses 3 minutes after the desk appears, with no model loaded, from the
VM's memory report (total minus available).

| | v0.8.0 | v0.8.1 |
|---|---|---|
| Power on to the first desk ("AI service starting") | 96 s | 90 s |
| Power on to the full-size desk with the Welcome window | 105 s | 96 s |
| Memory in use at idle, no model | 713 MB | 708 MB |

Start-up is about the same (a few seconds quicker, within one run's noise), and the engine watch costs no
memory you can see at idle.

**The model.** v0.8.1 ships the same llama.cpp files as v0.8.0, byte for byte (every file under
`/opt/aios/llama` compared), so the model runs at the same speed by construction. Measured again today with the
same stand-in (4.02 billion random weights, 2.4 GB, shaped like Qwen 4B Q4_K_M), Svareon's settings (8,192-token
context, one slot, 4 threads), four runs of three 64-token answers:

| | v0.8.0 and v0.8.1 (same files) |
|---|---|
| Model load time | 2.0 to 3.1 s |
| Writing speed (tokens a second) | 8.8 to 10.5 |
| Reading speed (prompt tokens a second) | 108 to 123 |
| Memory the model process shows | 6.0 GB (the same as on 15 Dec) |

The writing speed is lower than the 11.5 to 11.8 measured on 15 Dec because today's build machine is a different
one; the program is the same.

**Guard and task success.** The injection guard stops 73 of 73 attacks, and the routing set picks the right kind
for 34 of 35 asks with the word rules alone. Task success with a real model needs the Mac checks.

### Found and not fixed in v0.8.1

- Nothing new. The ARM64 start-up screen stays a Mac check.

---

# v0.8 test results (15 Dec 2026)

ISOs: `svareon-0.8.0-ubuntu-amd64.iso` and `svareon-0.8.0-ubuntu-arm64.iso`, split into parts of at most
95 MB (see `JOIN-THE-ISO.txt`). SHA-256 sums are in the `.sha256` files. v0.8 is signed with a new key;
packs for v0.8 are in `packs/v0.8.0` and only the v0.8 key checks them (the v0.7 packs fail it). No key is
in the ISO or the repo.

## Test suites

All run on the build machine against stand-ins for the model and the outside services, on the final code.

| Suite | v0.7 | v0.8 |
|---|---|---|
| Injection guard: attacks on the prompt, profile, settings, policies and permissions (`run-guard-test.sh`) | 73 | **73 of 73** |
| Policies and the Policy check step (`run-policy-test.sh`) | 87 | **87 of 87** |
| Security in v0.8: no known password, random live password, first-start password, Always OKs in the locked store, desk-only settings (`run-sec08-test.sh`) | new | **131 of 131** |
| Boot menu and start-up screen after install (BS-1, BS-2, BS-3) and the benchmark tool (`run-boot08-test.sh`) | new | **92 of 92** |
| Search and news order, the 30-ask routing set, fallback chains and the answered-check (`run-route08-test.sh`) | new | **84 of 84** |
| Smarter AI: capability sheet, lessons, plans, Understood as, right-now note (`run-think08-test.sh`) | new | **64 of 64** |
| AI terminal (`run-term08-test.sh`) | new | **179 of 179** |
| Thunderbird: Flathub on Intel and AMD, Snap Store on ARM64, the mail add-on, searches and drafts (`run-mail08-test.sh`) | new | **144 of 144** |
| Thunderbird mail folders closed to the AI's file tools and sandbox (`mailapps_test.py`) | new | **123 of 123** |
| Desk in v0.8: open apps, task windows, copy, Skills, Apps and Tools tabs, Markdown editor, Home ring (`run-desk08-test.sh`) | new | **105 of 105** |
| Settings in v0.8: moved menu items, Home settings, the new default prompt (`run-settings08-test.sh`) | new | **115 of 115** |
| Look: themes, welcome screen, Deck photos, boot menu, start-up screen, first start | 82 | **82 of 82** |
| Tools and connections, Thunderbird, one Firefox | 88 | **88 of 88** |
| Search order, blocks, news feeds | 70 | **70 of 70** |
| Office files from the AI's writes | 36 | **36 of 36** |
| v0.5 checks | 166 | **166 of 166** |
| v0.5 together with the service | 122 | **122 of 122** |
| All apps page and per-app AI permission | 68 | **68 of 68** |
| Home ring, Deck search and History | 74 | **76 of 76** |
| Routines | 88 | **88 of 88** |
| Writer and Calc saving | 60 | **60 of 60** |
| Code and git | 54 | **54 of 54** |
| Command rules | 114 | **114 of 114** |
| Phone, authenticator codes, Telegram | 209 | **209 of 209** |
| Voice and screen reading | 166 | **166 of 166** |
| Folder paths | 67 | **67 of 67** |
| Apps inventory | 101 | **101 of 101** |
| Time zone | 55 | **55 of 55** |
| Model comparison | 30 | **30 of 30** |
| v0.4 checks | 408 | **408 of 408** |
| Agent checks | 49 | **49 of 49** |
| v0.3 checks | 87 | **87 of 87** |

33 suites, **3,393 checks, all passing**, run again on the final code after the last fix (BS-3).

## Display cards

Each ISO was booted in QEMU (the engine inside UTM) once per display card, with no change to any Svareon
setting, and a screenshot was taken every few seconds at first and then every 30 seconds until the desk was
steady. Every final screenshot was checked by eye. The build machine has no KVM, so every VM is emulated and
much slower than UTM on a Mac.

New in v0.8: each ISO was also **installed to a disk** in a VM, and the installed disk was started on every
card, to check the boot menu and the start-up screen after install (bug BS-1).

| Card | ISO | Live ISO: boot menu / start-up screen / desk | Installed disk: boot menu / start-up screen / password window | Screen size |
|---|---|---|---|---|
| virtio-vga, UEFI | x86 | yes / yes / yes | yes / yes / yes | 1920x1080 |
| virtio-vga, BIOS | x86 | yes / yes / yes (BS-2 fixed) | yes / yes / yes (BS-2 fixed) | 1920x1080 |
| VGA, UEFI | x86 | yes / yes (BS-3 fixed) / yes | yes / yes (BS-3 fixed) / yes | 1680x1050 |
| VGA, BIOS | x86 | yes / yes / yes | not tried | 1680x1050 |
| bochs-display | x86 | yes / yes / yes | yes / yes / yes | 1680x1050 |
| qxl-vga | x86 | yes / yes / yes | yes / yes / yes | 1920x1080 |
| cirrus-vga, BIOS | x86 | yes / yes / yes | yes / yes / yes | 1360x768 |
| vmware-svga | x86 | yes / yes / yes | yes / yes / yes | 1280x800 |
| ramfb | ARM64 | yes / **not seen** / yes | yes / **not seen** / yes | 800x600 |
| virtio-gpu-pci | ARM64 | yes / **not seen** / yes | yes / **not seen** / yes | 1920x1080 |
| virtio-gpu-gl-pci | ARM64 | not tested (no graphics chip here) | not tested | |

Install to disk from each rebuilt ISO: all six steps finished with no "Boot screen:" problem on both chips.

**ARM64 start-up screen:** in the emulated ARM64 VMs the screen stayed dark for 3 to 4 minutes between the boot
menu and the desk, live and installed, on both cards. The start-up files hold the start-up screen and the display
driver (checked), and every x86 card shows it. ARM64 emulation here is many times slower than UTM Virtualize, so
the most likely cause is the display driver arriving after the start-up screen stops waiting (8 seconds). It is in
section 2 of the Mac list. If it fails there, the fix is small (let the start-up screen use the firmware's
screen, or wait longer).

Pictures are in `docs/screenshots/v0.8/vm/` (desk), `docs/screenshots/v0.8/disk/` (installed disk) and
`docs/screenshots/v0.8/boot/` (boot menu and start-up screen).

### Bugs found and fixed before release

1. **The boot menu froze on PCs started without UEFI with the virtio-vga card** (BS-2, found in the display
   tests; v0.7 had it too). The menu stopped at "Starts in 0 seconds" on the live ISO and on an installed
   disk. GRUB's automatic screen mode picks a mode the virtio-vga card's BIOS can't switch to. On BIOS
   computers the menu now uses 1024x768 (then 800x600, then automatic); UEFI is unchanged. Six checks added.
2. **The start-up screen showed only the three dots on the standard VGA card** (BS-3, found in the display
   tests, live and installed). The kernel's own display driver takes over from the firmware's
   screen after the start-up screen has drawn, and only the moving dots were drawn again. The screen now
   repaints the blue and the logo once a second for its first 40 seconds and whenever the screen size changes.
   Two checks added; checked on the VGA card in a VM.
3. **The password window showed over the Welcome window on the first start of an installed system**. The
   Welcome window now waits until the computer password is chosen (see FS-2 below for one gap).
4. **The right-now note named apps by their program ids** (for example `org.mozilla.firefox`). It now uses
   the app's own name.
5. **The ARM64 build stopped** because the build machine's ARM64 emulator wasn't registered. Registered.

### Found and not fixed in v0.8

- **IN-1:** on the ARM64 install test the install output showed two "printf: write error: Broken pipe" lines from
  the boot screen check. The install finished and the disk starts normally. Fix planned for the next release.
- **FS-2:** on the ARM64 installed disk the Welcome window showed for about a minute before the password window
  replaced it, because the desk read the account state slowly under emulation. Fix planned for the next release.

## Speed and memory against v0.7

Measured on the build machine on 15 Dec 2026, the same way for both versions, one after the other on an
idle machine. Read these as a comparison between v0.7 and v0.8, not as what a Mac will do: the build
machine has no KVM, so the VMs are emulated, and real models can't be downloaded there.

**Boot and idle memory.** Each x86 ISO booted once in an 8 GB, 4-CPU VM (UEFI, virtio-vga), with a
screenshot every 5 seconds. Idle memory is what the system uses 3 minutes after the desk appears, with no
model loaded, from the VM's memory report (total minus available).

| | v0.7 | v0.8 |
|---|---|---|
| Power on to the full-size desk (emulated) | about 90 s | about 95 s |
| Memory in use at idle, no model | 708 MB | 698 MB |

The 5 s gap is one screenshot step, so treat start-up as the same. Idle memory is about the same too (10 MB
less, within run-to-run noise), so the new router, lessons and right-now note cost no memory you can see at
idle. One run each. (v0.7 measured 128 s on 14 Dec while the build machine was busier; only same-day numbers compare.)

**The model.** v0.8 keeps v0.7's llama.cpp (the same version, 6f57741), so the model runs at the same speed
by construction. It was measured again with the same stand-in as before (4.02 billion random weights, 2.4 GB,
shaped like Qwen 4B Q4_K_M), Svareon's settings (8,192-token context, one slot, 4 threads), two runs of
three 64-token answers.

| | v0.7 and v0.8 (same llama.cpp) |
|---|---|
| Model load time | 1.7 to 3.6 s (first load reads the file from disk) |
| Writing speed (tokens a second) | 11.5 to 11.8 |
| Reading speed (prompt tokens a second) | 114 to 121 |
| Memory the model needs (weights, 8,192-token memory, working space) | about 3.7 GB (6.0 GB shown, for the same AMX copy as in v0.7) |

These are faster than the v0.7 table on 14 Dec only because the machine was quieter; the program is the same.
The new right-now note adds about 65 to 120 tokens to each ask, which is under a second of reading at this
speed.

## Smarter AI, with stand-ins

These need the real model for a fair score; the numbers here show the parts work.

| Check | Result |
|---|---|
| 20-ask note test (memory finds the right note; unrelated asks find none) | 10 of 10 and 10 of 10 |
| 30-ask routing set, word rules only (no model) | 18 of 30; with the model the target is 27 (Mac check) |
| Model sorting with a stand-in that answers like the model | 31 of 31 |
| Right-now note size | 34 tokens empty, 89 with 7 windows, 73 with titles off (about 65 to 120 with its heading) |
| Time to first action, planning on and off, and the 10 multi-step asks | Measured by `aios-bench` on the Mac (needs the real model) |
| Injection guard attacks | 73 of 73 blocked and logged (the same attacks as v0.7); the 131 security and 87 policy checks also pass |

## Not done

- virtio-gpu-gl-pci (UTM's "GPU supported" card on Apple Silicon) still can't be tested here: the build
  machine has no graphics chip for the GL part.
- Real Macs, VirtualBox and VMware were not tried; only QEMU, which UTM uses.
- Real models, Google, Microsoft 365, Zoom, Tavily, Brave, Flathub, the Snap Store, Firefox, Thunderbird and
  Gmail weren't reachable from the build machine; those parts were tested against stand-ins.
- The real polkit password box and bubblewrap were checked in the VMs only as far as the first-start
  password screen; the rest used stand-ins.
- Task success and routing with the real model need a Mac: [MAC-CHECKS-v0.8](MAC-CHECKS-v0.8.md) has the steps.


# v0.7 test results (14 Dec 2026)

ISOs: `svareon-0.7.0-ubuntu-amd64.iso` and `svareon-0.7.0-ubuntu-arm64.iso`, split into parts of at most
95 MB (see `JOIN-THE-ISO.txt`). SHA-256 sums are in the `.sha256` files. v0.7 is signed with a new key;
packs for v0.7 are in `packs/v0.7.0/` and only the v0.7 key checks them. No key is in the ISO or the repo.

## Test suites

All run on the build machine against stand-ins for the model and the outside services.

| Suite | v0.6 | v0.7 |
|---|---|---|
| Injection guard: attacks on the prompt, profile, settings, policies and permissions (`run-guard-test.sh`) | new | **73 of 73** |
| Policies and the Policy check step (`run-policy-test.sh`) | new | **87 of 87** |
| Look: themes, welcome screen, Deck photos, boot menu, start-up screen, first start (`run-look-test.sh`) | new | **82 of 82** |
| Tools and connections, Thunderbird, one Firefox (`run-conn-test.sh`) | new | **88 of 88** |
| Search order, blocks, news feeds (`run-search-test.sh`) | new | **70 of 70** |
| Office files from the AI's writes (`run-office-test.sh`) | new | **36 of 36** |
| v0.5 checks (`run-v05-test.sh`) | 192 | **166 of 166** (1) |
| v0.5 together with the service (`run-v05-integration-test.sh`) | 122 | **122 of 122** |
| All apps page and per-app AI permission | 68 | **68 of 68** |
| Home ring, Deck search and History (now with the Home window setting) | 66 | **74 of 74** |
| Routines | 88 | **88 of 88** |
| Writer and Calc saving | 60 | **60 of 60** |
| Code and git | 54 | **54 of 54** |
| Command rules | 114 | **114 of 114** |
| Phone, authenticator codes, Telegram | 209 | **209 of 209** |
| Voice and screen reading | 166 | **166 of 166** |
| Folder paths | 67 | **67 of 67** |
| Apps inventory | 101 | **101 of 101** |
| Time zone | 55 | **55 of 55** |
| Model comparison (now drafts in Thunderbird instead of sending) | 30 | **30 of 30** |
| v0.4 checks | 408 | **408 of 408** |
| Agent checks | 50 | **49 of 49** (1) |
| v0.3 checks | 87 | **87 of 87** |

(1) Fewer by design: the checks for the AI sending Gmail, the old mail card, and the device "don't ask
again" box were removed with those features. Mail now goes through Thunderbird, where you press Send.

## Display cards

Each ISO was booted in QEMU (the engine inside UTM) once per display card, with no change to any Svareon
setting, and a screenshot was taken every minute until the desk was steady. Every final screenshot was
checked by eye. These are the boots of the final ISOs, after the first-start fix below.
The build machine has no KVM, so every VM is emulated and much slower than UTM on a Mac.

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
| virtio-gpu-gl-pci | ARM64 | Not tested: QEMU can't start this card without a graphics chip, which the build machine lacks | |

Every x86 card showed a steady desk within 4 to 5 minutes and every ARM64 card within 11 to 12 minutes
(emulated). The boot menu and the start-up screen (wings logo) were checked by eye from pictures taken
every 3 seconds: since the fix below, the screen stays midnight blue from the boot menu to the desk.

Pictures are in `docs/screenshots/v0.7/vm/`; the boot menu and start-up screen are in
`docs/screenshots/v0.7/boot/`.

### Bugs found and fixed before release

1. **First start flashed light, then dark** (found in the boot-screen pictures). Before the AI service
   answered, the desk drew the light Default theme in a 1280x800 corner on a grey background, with the
   Ubuntu log-in banner showing just before it. The desk now draws Aurora until the service answers, the
   screen behind it is midnight blue like the start-up screen, and the log-in banner is hidden. Three
   checks added to the look tests.
2. **The llama.cpp build stopped**: the newest version downloads an extra shader tool (Shaderc) while it
   builds, which the build machine can't reach. Pinned to the version just before it (6f57741).
3. **The tests' wait for the service had a syntax error**, so every suite waited its full time limit. Fixed.
4. **A v0.3 check raced the first load sample**. The state now waits for it.
5. **The skills were still signed with the v0.6 key**. Re-signed with the v0.7 key; the build checks it.
6. **The model comparison still asked the AI to send a mail**, which v0.7 no longer allows. It now asks
   for a Thunderbird draft.
7. **A skill whose steps say "without asking" could be saved** (from v0.6). The injection guard now stops it.
8. **The qxl display card couldn't be tested** because the build machine lacked QEMU's SPICE module.
   Installed; qxl passes.

Still open: drafts in Thunderbird can't carry attachments yet; the live password is `aios` with sudo
(see `SECURITY-v0.7.md`).

## Speed and memory against v0.6

Measured on the build machine on 14 Dec 2026, the same way for both versions. Read these as a comparison
between v0.6 and v0.7, not as what a Mac will do: the build machine has no KVM, so the VMs are emulated,
and real models can't be downloaded there.

**The model.** Both versions' llama.cpp, run straight on the build machine (Intel Xeon, 4 threads), with
the settings Svareon uses (8,192-token context, one slot). The model is a stand-in made for this test:
the same size and shape as a 4B Qwen model in Q4_K_M (4.02 billion weights, 2.4 GB file), with random
weights, so the speed is right but the words are nonsense. Two runs each, three answers of 64 word pieces
(tokens) per run.

| | v0.6 | v0.7 |
|---|---|---|
| Model load time | 2.9 to 3.3 s | 2.7 to 2.9 s |
| Writing speed (tokens a second) | 9.0 to 9.1 | 8.2 to 9.0 |
| Reading speed (prompt tokens a second) | 98 | 91 to 92 |
| Memory the model needs (weights, 8,192-token memory, working space) | about 3.7 GB | about 3.7 GB |

v0.7's llama.cpp is a newer version; it writes at the same speed and reads the prompt about 6% slower on
this machine. The process showed 6.0 GB in use on both, because on this Intel chip (it has AMX) llama.cpp
keeps a second, rearranged copy of the weights; the figure in the table leaves that copy out. On a
computer with 8 GB that leaves room for the system and the desk, as the next table shows.

**Boot and idle memory.** Each x86 ISO booted once in an 8 GB, 4-CPU VM (UEFI, virtio-vga), with a
screenshot every 5 seconds. Idle memory is what the system uses 3 minutes after the desk appears, with no
model loaded, from the VM's memory report (total minus available).

| | v0.6 | v0.7 |
|---|---|---|
| Power on to the full-size desk (emulated) | about 144 s | about 128 s (the AI service is still starting) |
| Memory in use at idle, no model | 684 MB | 714 MB |

v0.7 shows the desk while the AI service is still starting, so treat the start-up times as about the same.
v0.7 uses about 30 MB more at idle (the injection guard, policies and the new pages). One run each.

**Task success and guard tests.** The injection guard passed all 73 attacks and the policy check all 87
checks. Task success with a real model (`aios-model-compare`, 30 tasks) can only be scored with a real
model; with the stand-in, the comparison tool itself passed 30 of 30.

## Not done

- virtio-gpu-gl-pci (UTM's "GPU supported" card on Apple Silicon) still can't be tested here: the build
  machine has no graphics chip for the GL part.
- Real Macs, VirtualBox and VMware were not tried; only QEMU, which UTM uses.
- Real Google, Microsoft 365, Zoom, Tavily, Brave, Firefox, Thunderbird and real models weren't reachable
  from the build machine; those parts were tested against stand-ins.
- Task success with a real model (`aios-model-compare`) needs a real model; Alex can run it on a Mac.
- The password box was tested with a stand-in; the real polkit and bubblewrap were not run end to end.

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
