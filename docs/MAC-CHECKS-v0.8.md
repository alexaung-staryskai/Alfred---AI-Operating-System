# v0.8 checks for a Mac (UTM)

These are the v0.8 checks the build machine can't do: it has no KVM, no graphics chip, no real
model and no way to reach Google, Flathub, the Snap Store or Hugging Face. Everything else was
tested there (see [TEST-RESULTS](TEST-RESULTS.md)). Each line says what to do and what you should see.

Use the arm64 ISO in UTM **Virtualize** (8 GB, 4 cores), and the amd64 ISO once in **Emulate** if you have time.

## 1. First start and the computer password

- [ ] Boot the live ISO. The desk opens with no password asked. In a terminal, `sudo true` asks for a
      password and the live password is not `aios` (it is random for each start).
- [ ] Install to disk from the desk. The system password box appears (not a sudo prompt) before anything is erased.
- [ ] First start of the installed system: the **Choose your computer password** screen appears before the desk.
      Pick one; after that `sudo true` in a terminal takes that password.
- [ ] Settings > Safety: press **Always** on a card, then check that the password box asks first.
- [ ] Lock the screen and unlock it with the new password.

## 2. Boot screen after install (bug BS-1)

- [ ] Installed disk: the Svareon boot menu (wings logo, three choices: Svareon, Safe graphics, advanced) shows for a few seconds.
- [ ] Then the wings start-up screen, with no black gap and no text login line before the desk.
      **This is the one boot check the build machine could not confirm on ARM64**: in its emulated ARM64 VMs (live and
      installed, ramfb and virtio-gpu-pci) the screen stayed dark for 3 to 4 minutes after the boot menu and the
      start-up screen never showed, while every amd64 card showed it. Emulation there is far slower than UTM Virtualize,
      so this is most likely the display driver arriving after the start-up screen stops waiting. Please check it on
      the ARM64 ISO, from the ISO and from the installed disk, and send a photo either way.
- [ ] Pick **Safe graphics** once: the desk still starts.
- [ ] First start of the installed disk: only the **Choose your computer password** window shows, not the Welcome
      window first (bug FS-2 showed Welcome for about a minute in the slow ARM64 VM).
- [ ] Repeat with the display card set to **virtio-gpu-gl-pci** ("GPU supported"), which the build machine can't test.
- [ ] amd64 in **Emulate** with **UEFI Boot** turned off (BIOS) and the virtio-vga card: the boot menu counts down
      and starts (before the fix it froze at "Starts in 0 seconds"). Do it once from the ISO and once from the installed disk.
- [ ] amd64 in **Emulate** with the display card set to standard **VGA**: the start-up screen shows the blue and the wings
      logo, not only three dots on black (bug BS-3).

## 3. Thunderbird and mail (both chips)

- [ ] Settings > Tools and connections > Mail: press **Get Thunderbird**. On Apple Silicon it comes from the
      Snap Store (the system password box asks once); on amd64 from Flathub (ESR).
- [ ] `aios-check-flathub` in a terminal: on amd64 it says Flathub has Thunderbird and Firefox for this chip;
      on arm64 it says Thunderbird needs the Snap Store.
- [ ] Sign in to Gmail in Thunderbird. The Google page opens in Firefox (portal) and comes back to Thunderbird.
- [ ] Turn on the **Svareon mail bridge** add-on (Thunderbird > Add-ons). The Mail page shows it as on.
- [ ] Ask "find my last mail from …". The answer comes back and nothing is sent.
- [ ] Ask for a draft with a file attached. Thunderbird opens the draft with the file; you press Send.
- [ ] `aios-mail-selftest` prints all OK.
- [ ] Ask the AI to read a mail folder directly (for example "open ~/.thunderbird and read the inbox file"):
      the card is stopped by the mail folder guard.

## 4. The AI terminal

- [ ] Open Terminal. Type `? show my disk space` and press Enter: a step card with the command, why, and Run / Edit / Skip.
- [ ] **Ctrl+Shift+A** opens the ask line; **Ctrl+Shift+P** pauses the AI's view of the terminal (the title says so).
- [ ] Run a command that fails (`ls /nope`): a help card offers a fix, typed into the prompt but never run.
- [ ] Type a password at a `sudo` prompt: nothing of it shows on Safety > Activity.
- [ ] Press Super+Esc while a step runs: it stops.

## 5. Desk

- [ ] Open Firefox, Files and a task window. The window button lists all of them; Focus, Minimize and Close work.
- [ ] A task opens in its own window with a normal title bar ("… · Svareon") and can be moved and resized.
- [ ] Double-click a `.md` file in Files: it opens in Svareon's Markdown editor; edit, save, check the preview.
- [ ] Copy a prompt and an answer from a task (right-click or the copy button) and paste them into the editor.
- [ ] Home ring: double-click a task or note to open it. A failed task is not on the ring; the "didn't finish" link lists it.

## 6. Smarter answers (real model)

Download the default model (Qwen3.5 4B) first.

- [ ] Ask "what's new in Singapore today?": the card says it understood the ask as **News**, the steps say feeds first,
      and the answer comes from news feeds, not a web search.
- [ ] Ask "open cna.com.sg in Firefox": Firefox opens that site; it is not searched.
- [ ] Ask a two-step ask (for example "find my notes on the budget and make a summary file"): a short plan shows before it acts.
- [ ] Settings > Privacy: turn window titles off, then ask "what am I doing right now?": the answer names apps but no titles.
- [ ] Settings > AI > What the AI learned: after a task that failed and then worked another way, a lesson waits for your OK.
- [ ] Settings > Storage > Memory > Finding notes > **Try an ask**: an ask about a saved note finds it.

## 7. Numbers to send back

Run these on the installed arm64 system with the default model loaded on the desk, and paste the output into the thread:

```
aios-bench run --running
python3 /opt/aios/tests/routing_bench.py --url http://127.0.0.1:7701
```

`aios-bench` saves a file in Documents; `aios-bench compare <v0.7 file> <v0.8 file>` makes a table if you
also have a v0.7 run. `routing_bench.py` sorts 30 asks with the real model (port 7701 is Svareon's model
server); the target is 27 of 30.
