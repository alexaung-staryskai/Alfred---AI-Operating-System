# Try Svareon v0.8.1 in a virtual machine

The ISO is a live system: it starts from the ISO each time and changes nothing on
your real computer. You can also install it to the VM's disk. Plan on about 15
minutes for the first start if you use the on-device AI, because it downloads its
model (about 3 GB, or 0.5 GB for the small one) on first use.

There are two ISOs. Pick the one that matches the computer the VM runs on:

| Your computer | ISO | VM mode |
|---|---|---|
| Mac with Apple Silicon (M1 to M5) | `svareon-0.8.1-ubuntu-arm64.iso` | UTM **Virtualize** (full speed, no emulation) |
| Windows or Linux PC, Intel Mac | `svareon-0.8.1-ubuntu-amd64.iso` | VirtualBox, VMware, UTM Virtualize or QEMU |

Download your ISO and its `.sha256` file from the GitHub Releases page:
https://github.com/alexaung-staryskai/Alfred---AI-Operating-System/releases
Each ISO is one file. Check it before you use it: `shasum -a 256 -c` on a Mac,
`sha256sum -c` on Linux, or `certutil -hashfile <iso> SHA256` on Windows and
compare with the `.sha256` file.

## What the VM needs

| Setting | Value |
|---|---|
| Memory | 8 GB (8192 MB). 6 GB works with the small 0.8B model only |
| Processors | 4 virtual CPUs or more (the on-device AI runs on the processor) |
| Disk | Recommended: one empty virtual disk of 20 GB or more, to install to |
| Boot | UEFI (ARM64 ISO: UEFI only). The x86 ISO also boots with BIOS. Secure Boot off |
| Graphics | Default adapter. No 3D acceleration needed |
| Network | NAT. On UTM, use **Emulated VLAN** (see below) |

## UTM on a Mac with Apple Silicon (ARM64 ISO, no emulation)

Use **Virtualize**, not Emulate. Emulate runs the whole computer in software and is
5 to 20 times slower; the settings page then shows "JIT Cache" and "Force Multicore",
which a Virtualize VM doesn't have.

1. Open UTM, click **+**, choose **Virtualize**, then **Linux**.
2. **Boot ISO Image**: browse to `svareon-0.8.1-ubuntu-arm64.iso`. Leave "Use Apple Virtualization" off (UTM's own QEMU works best).
3. **Memory** 8192 MB, **CPU cores** 4 or more. Leave hardware OpenGL off.
4. **Storage**: 20 GB or more.
5. Shared directory: skip. On the summary page tick **Open VM Settings**, then **Save**.
6. In the settings:
   - **Network**: set **Network Mode** to **Emulated VLAN**. On your Mac, Shared Network gave the VM no internet; Emulated VLAN worked.
   - **Display**: leave it as UTM sets it. v0.8 shows the desk on every display card UTM offers for ARM64 (see the table below), so there is nothing to change.
   - **Drives**: leave the ISO drive as UTM attaches it.
7. Save and press **Play**. Pick "Start Svareon 0.8.1" in the boot menu, or wait 5 seconds.

Remove the old x86 VM's settings (Emulate, Q35, Force Multicore): they are not needed with the ARM64 ISO.

## Display cards

Tested on 15 Dec 2026 in QEMU (the engine inside UTM), with no change to Svareon settings: each ISO booted on
each card, and each ISO was also installed to a disk and the installed disk started on each card. "Desk shows"
means the desk (or, on an installed disk, the Choose your computer password window) was up and steady, and the
screenshots were checked by eye. The build machine has no KVM, so every VM was emulated and much slower than UTM.

| Display card (UTM name) | ISO | Live ISO | Installed disk | Screen size it picked |
|---|---|---|---|---|
| virtio-ramfb (UTM's default for ARM64 Linux) | ARM64 | Tested as its two parts below | | |
| ramfb | ARM64 | Boot menu and desk show | Boot menu and password window show | 800x600 (the card's fixed size) |
| virtio-gpu-pci | ARM64 | Boot menu and desk show | Boot menu and password window show | 1920x1080 |
| virtio-gpu-gl-pci, virtio-ramfb-gl | ARM64 | Not tested: the build machine has no graphics chip for the GL part. Leave "hardware OpenGL" off | | |
| virtio-vga (UTM's default for x86 Linux), UEFI and BIOS | x86 | Boot menu, start-up screen and desk show | Same | 1920x1080 |
| VGA (standard), UEFI and BIOS | x86 | Boot menu, start-up screen and desk show | Same (UEFI tried) | 1680x1050 (the card has 16 MB, too little for 1920x1080) |
| bochs-display | x86 | Boot menu, start-up screen and desk show | Same | 1680x1050 |
| qxl-vga | x86 | Boot menu, start-up screen and desk show | Same | 1920x1080 |
| cirrus-vga (BIOS) | x86 | Boot menu, start-up screen and desk show | Same | 1360x768 |
| vmware-svga | x86 | Boot menu, start-up screen and desk show | Same | 1280x800. (QEMU's copy of the VMware card. Svareon loads the VMware graphics driver only inside real VMware, so here it uses the basic screen. VMware Workstation and Fusion themselves were not tested) |

On ARM64 the wings start-up screen did not show in these emulated VMs: the screen stayed dark for 3 to 4 minutes
between the boot menu and the desk. On a Mac in UTM Virtualize, where Svareon starts in seconds, it should show;
if it doesn't, pick the default boot entry anyway, the desk still starts, and please report it.

In these tests the ISO was attached as a CD drive; UTM's own choice for the ISO drive should be kept. If the screen size is
wrong, change it in **Settings > Display**; Svareon remembers it.

## UTM on an Intel Mac, VirtualBox, VMware (x86 ISO)

- **UTM (Intel Mac):** New > **Virtualize** > Linux, pick the amd64 ISO, 8192 MB, 4 cores, 20 GB disk. Network: **Emulated VLAN** if Shared Network gives no internet.
- **VirtualBox 7:** New, pick the amd64 ISO, type Linux, Ubuntu (64-bit), tick **Skip unattended installation**. 8192 MB, 4 processors, 20 GB disk. Display: VMSVGA, 64 MB video memory.
- **VMware Workstation or Fusion:** New VM, Typical, select the ISO, Linux > Ubuntu 64-bit, 20 GB disk, then Customize Hardware: 8 GB, 4 processors.

VirtualBox on Apple Silicon cannot run the x86 ISO. Use UTM with the ARM64 ISO there.

## QEMU (Linux)

```
qemu-img create -f qcow2 aios.qcow2 20G
# x86, UEFI
qemu-system-x86_64 -enable-kvm -cpu host -smp 4 -m 8G -bios /usr/share/ovmf/OVMF.fd \
  -cdrom svareon-0.8.1-ubuntu-amd64.iso -drive file=aios.qcow2,if=virtio \
  -vga virtio -nic user,model=virtio-net-pci
# ARM64 on an ARM Linux host
qemu-system-aarch64 -M virt -enable-kvm -cpu host -smp 4 -m 8G -bios /usr/share/AAVMF/AAVMF_CODE.fd \
  -cdrom svareon-0.8.1-ubuntu-arm64.iso -drive file=aios.qcow2,if=virtio \
  -device virtio-gpu-pci -device qemu-xhci -device usb-kbd -device usb-tablet -nic user,model=virtio-net-pci
```

## After it starts

1. You land on **Home**. A welcome card asks for your **time zone** (the live system starts in UTC) and offers a model. The **Svareon** menu (the wings logo) at the top left holds the pages, with a search box (type "inventory" or "permissions", for example), **Themes**, and Lock, Log out, Restart and Shut down. The power button at the top right has the same four.
2. **Network:** a wired network joins by itself at start-up when a cable is in and it answers. If not, Svareon starts offline. Settings > **Network** has Connect and Disconnect and the start-up switch. On a real PC with Wi-Fi, the Wi-Fi button left of the clock lists networks.
3. **Pick where the AI runs.** With no model yet, a welcome screen offers the default model (Qwen3.5 4B, 3 GB) and the small 0.8B one. Or open Settings > **AI and models** and choose **In the cloud, with your own key**, paste a Claude or ChatGPT API key, and press **Check and save**. Local stays the default.
4. **Install (recommended):** Settings > **Storage** > **Install here**. An amber card names the disk; press **Erase and install**. The desk shows the progress: percent, step and time left. When it says done, press **Shut down now**, remove the ISO from the VM's drive, and start again.
5. Type a request in the box at the bottom and press **Go**. Each task shows its times and its share of processor, memory and graphics card. **Details** opens a small window with the steps, the answer, and a 60-second load graph. Switch between **List** and **Board** at the top of the desk.
6. An amber **Needs you** card appears on the right before a task reads a file, runs a command or changes anything.

Keys: **Super+Enter** opens a terminal (type `ai <question>` there too), **Alt+Tab** switches windows. Minimized apps go to the stack button right of **Go**; click it to fan them out. The user is `aios`. From v0.8 there is no known password: the live USB sets a random one at every start (no sudo, and Lock is off there), and an installed system asks you to choose one at first start; that one is for sudo, Lock and the password box.

## If something goes wrong

- **No internet in the VM (UTM):** set Network Mode to **Emulated VLAN**, then in Settings > Network press **Connect**.
- **Black or grey screen after the boot menu:** restart and pick **Safe graphics (for a black or frozen screen)**. If the desk itself can't start, Svareon tries a safe drawing mode by itself, and after that opens a window that says what went wrong and where its log is (`~/.local/state/taskdesk.log`).
- **Screen too small, too big or blurry:** Settings > **Display**. Pick a resolution and press **Keep** within 15 seconds (it goes back by itself otherwise), or press **Automatic**. In UTM, a display size larger than the VM window can look blurry; set the scale to 100% there. Text size is on the same page.
- **An app doesn't open:** the desk now says why, and names the file that holds the details.
- **Answers are very slow** (under 2 words a second): give the VM more cores, use the 0.8B model on the Models page, or use cloud mode.
- **Install stopped part way:** the disk is not usable yet. Start from the ISO again and run the install again; it erases and starts over.
- **Boot test without a screen:** the boot entry **self-test** runs the built-in checks and prints `AIOS-SELFTEST` lines to the first serial port.
