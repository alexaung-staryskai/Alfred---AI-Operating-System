# v0.8.2 checks for a Mac

What the build machine couldn't check: it has no real model (models can't be downloaded there), no GPU and no
UTM, and every VM there is emulated. Run these in UTM on an Apple Silicon Mac with the ARM64 ISO, in a **new** VM
(Virtualize > Linux, 8 GB memory, 4 CPUs, 64 GB disk). There is no in-place upgrade from v0.8.1: to keep your
data, copy `~/.local/share/aios`, `~/.config/aios` and `~/Documents` from the old VM.

The v0.8.1 numbers to beat (your ARM64 VM, 17 Dec 2026): model test 20 of 20, routing 32 of 35, tasks 30 of 31,
24.7 tokens a second, model memory 5,440 MB, boot screen 0 problems.

## 1. Boot and screens, on every display card

Do it once from the ISO and once from the installed disk, for each card UTM offers (virtio-gpu-pci,
virtio-gpu-gl "GPU supported", ramfb).

- [ ] The Svareon boot menu (wings logo, three choices) shows.
- [ ] **The start-up screen (wings logo and dots) shows** before the desk. v0.8.2 starts the ARM64 entry with
      `plymouth.use-simpledrm` and waits 30 s for the display (BS-4, #81). Send a photo either way.
- [ ] The new Home: Core in the middle, slim rails left and right, the model button (icon) and a quiet Stop icon
      in the top bar, the ask box (sparkle) at the bottom.
- [ ] While a task runs, the top bar shows red **AI acting · Stop** with a pulsing light; pressing it, or
      Super+Esc, stops the task at once.
- [ ] A task window can be dragged by its title bar, and with Super+drag. Super+Home brings back a window that is
      off screen.
- [ ] Settings > Appearance and themes offers Default, Helm and Aurora (no HUD), and the window frames change with the theme.
- [ ] Installed disk, first start: only the **Choose your computer password** window shows, then the desk.

## 2. Short command names (X7)

Open a terminal. These now work without `/opt/aios/bin/` in front:

```
command -v aios-scorecard aios-bench
```

`sudo` still needs the full path (`sudo /opt/aios/bin/aios-bench ...`).

## 3. The scorecard with the real model

Download Qwen3.5 4B from the Welcome window first and wait for the model button to show it loaded.

```
aios-scorecard --label v0.8.2-mac
```

It takes about as long as on v0.8.1 and saves a JSON file and a short summary in `~/Documents`. For a short run
use `aios-scorecard --label v0.8.2-mac-quick --quick`. Then the boot screen check (needs the password):

```
sudo /opt/aios/bin/aios-bench run --only bootscreen --label v0.8.2-boot
```

To put both versions side by side, copy the v0.8.1 JSON file into `~/Documents` of the new VM and run:

```
aios-bench compare ~/Documents/<v0.8.1 file>.json ~/Documents/aios-bench-v0.8.2-mac-*.json
```

## 4. The AI engine settings (A3, A4, A13, X8)

v0.8.2 gives the model a 16,384-token memory for the conversation in a smaller form (q8_0), with a second
slot for side work. Check that the engine started that way:

```
pgrep -af 'llama-server.*--port 7701'
grep -E "n_ctx|type_k|flash_attn|kv_cache.*size|context checkpoint|mtp|draft" ~/.local/share/aios/llama-server.log | tail -25
```

On an installed system the log may be at `/var/lib/aios-data/llama-server.log`. Expect `-c 18432 -np 2`,
`-ctk q8_0 -ctv q8_0` and `-fa on` on the command line.

- [ ] **First-start speed check:** Settings > AI and models shows a speed check line (which way was fastest, and the
      tokens a second). Press **Run again** once and note the result.
- [ ] Speed and memory at 16k against the smaller 8k setting:

```
aios-bench run --running --only model --label v082-16k
```

  Then set **How much it reads** to Medium in Settings > AI and models, wait for the model to load again, and run:

```
aios-bench run --running --only model --label v082-8k
aios-bench compare ~/Documents/aios-bench-v082-8k-*.json ~/Documents/aios-bench-v082-16k-*.json
```

  Set it back to Long (the default) after.

- [ ] Only on a VM with 12 GB or more: the helper draft model is used. Compare
      `aios-bench run --running --only model --label v082-draft-on` with a run after setting **Faster answers (draft model)** to Off in
      Settings > AI and models (`--label v082-draft-off`).

## 5. Things to try by hand

- [ ] "What is 18% of 2,450?" is **Understood as: Maths** and answered with no OK card and no web search.
- [ ] "Move my 3 pm meeting to Friday" is **Understood as: Calendar**; "Remind me every Monday at 9 to send the
      report" is **Reminder**.
- [ ] A follow-up in the same task ("now search the web for it") gets web search back (AI-3).
- [ ] A long task with many tool results doesn't fail with "the model can't use tools" (AI-1, AI-2).
- [ ] Open about 20 tasks and leave the desk idle for a minute: the desk's CPU use (in `top`) stays low (DK-1).
- [ ] When memory runs low, a yellow line warns you before anything is stopped, and apps are stopped before the
      AI engine (MEM-1).
- [ ] A command the AI runs with network on can reach the web, and still can't reach services on the VM itself
      (`curl http://127.0.0.1:...` fails inside the command box).
