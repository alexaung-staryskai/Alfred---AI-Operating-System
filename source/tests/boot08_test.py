#!/usr/bin/env python3
"""v0.8 boot tests: the boot screen on an installed disk (bug BS-1) and aios-bench.

  python3 tests/boot08_test.py --src ~/src/svareon --port 8800     (tests/run-boot08-test.sh sets this up)

BS-1, without a disk or a VM:
  - aios-install-boot setup on a stand-in target root: the theme is copied to /boot/grub/themes/svareon (from the image,
    else from the live medium) and /etc/default/grub gets GRUB_THEME, GRUB_GFXMODE=auto, GRUB_GFXPAYLOAD_LINUX=keep
    once, keeping the installer's own lines; aios-install calls it, runs update-grub and checks the result
  - Ubuntu's own /etc/grub.d/00_header (when this machine has it), run with those settings, loads the theme
  - /etc/grub.d/11_svareon_safe_graphics writes the Safe graphics entry for the newest kernel
  - aios-install-boot check finds each missing piece (theme, settings, splash, Safe graphics, start-up files)
  - the initramfs hook adds the VM display drivers this kernel has (vmwgfx only with its VMware-only rule)
  - Plymouth shows at once and keeps its picture until the desk; both boot menus have Safe graphics
  - build-iso.sh makes the theme for the image as well as the ISO
aios-bench, against tests/fake_llama.py:
  - a run writes JSON with start-up time (a stand-in systemd-analyze), idle memory, model memory, load time, speed,
    task success, guard tests (the real 73-attack suite), hooks and feeds; v0.8 measures not fed say "not measured"
  - --running measures Svareon's loaded model and leaves it running; no model gives plain reasons
  - compare turns two runs into a table with what got better or worse

Prints "RESULT n/m passed" and exits non-zero when anything fails.
Licensed under the Apache License, Version 2.0.
"""
import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--port", type=int, default=8800)
ap.add_argument("--no-guard", action="store_true", help="skip the real guard suite inside aios-bench")
A = ap.parse_args()
SRC = os.path.abspath(A.src)
P = A.port
INSTALL_BOOT = os.path.join(SRC, "overlay/opt/aios/bin/aios-install-boot")
INSTALLER = os.path.join(SRC, "overlay/opt/aios/bin/aios-install")
SAFE = os.path.join(SRC, "overlay/etc/grub.d/11_svareon_safe_graphics")
HOOK = os.path.join(SRC, "overlay/etc/initramfs-tools/hooks/svareon-display")
BENCH = os.path.join(SRC, "tests/model-eval/bench.py")
THEME = os.path.join(SRC, "build/grub-theme/svareon")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))

res = []
TMP = tempfile.mkdtemp(prefix="aios-boot08-test.")


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:600]}" if detail and not ok else ""), flush=True)


def sh(cmd, env=None, timeout=120, cwd=None):
    e = dict(os.environ)
    e.update(env or {})
    p = subprocess.run(cmd, capture_output=True, text=True, env=e, timeout=timeout, cwd=cwd)
    return p.returncode, p.stdout + p.stderr


def read(p):
    with open(p) as f:
        return f.read()


def write(p, text, mode=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    if mode:
        os.chmod(p, mode)


def mkdir(*parts):
    p = os.path.join(TMP, *parts)
    os.makedirs(p, exist_ok=True)
    return p


INSTALLER_GRUB = '''GRUB_DEFAULT=0
GRUB_TIMEOUT=3
GRUB_DISTRIBUTOR="Svareon"
GRUB_CMDLINE_LINUX_DEFAULT="quiet splash"
GRUB_CMDLINE_LINUX=""
GRUB_DISABLE_OS_PROBER=true
'''


def fake_target(name, theme_in_image=True, theme_on_medium=False):
    t = mkdir(name, "target")
    live = mkdir(name, "live")
    write(os.path.join(t, "etc/default/grub"), INSTALLER_GRUB)
    if theme_in_image:
        shutil.copytree(THEME, os.path.join(t, "usr/share/grub/themes/svareon"))
        write(os.path.join(t, "usr/share/grub/themes/svareon/dejavu-sans-16.pf2"), "font")
    if theme_on_medium:
        shutil.copytree(THEME, os.path.join(live, "boot/grub/themes/svareon"))
        write(os.path.join(live, "boot/grub/themes/svareon/dejavu-sans-20.pf2"), "font")
    return t, live


def grub_keys(t):
    lines = read(os.path.join(t, "etc/default/grub")).splitlines()
    out = {}
    for ln in lines:
        m = re.match(r"^([A-Z_]+)=(.*)$", ln)
        if m:
            out.setdefault(m.group(1), []).append(m.group(2))
    return out


GFX = ["'${svareon_gfxmode}'"]   # single quotes: the shell that reads /etc/default/grub keeps it for GRUB

# ================================================================ BS-1: installer helper, setup
t, live = fake_target("a")
rc, out = sh(["bash", INSTALL_BOOT, "setup", t, live])
check("setup: runs and exits 0", rc == 0, out)
td = os.path.join(t, "boot/grub/themes/svareon")
check("setup: the theme from the image is copied to /boot/grub/themes/svareon",
      os.path.isfile(os.path.join(td, "theme.txt")) and os.path.isfile(os.path.join(td, "logo.png"))
      and os.path.isfile(os.path.join(td, "dejavu-sans-16.pf2")), os.listdir(td) if os.path.isdir(td) else "none")
k = grub_keys(t)
check("setup: GRUB_THEME points at the copied theme",
      k.get("GRUB_THEME") == ['"/boot/grub/themes/svareon/theme.txt"'], k.get("GRUB_THEME"))
check("setup: GRUB_GFXMODE takes the Svareon screen mode (fixed in BIOS mode) and GRUB_GFXPAYLOAD_LINUX=keep",
      k.get("GRUB_GFXMODE") == GFX and k.get("GRUB_GFXPAYLOAD_LINUX") == ["keep"], k)
check("setup: the installer's own lines stay (splash, timeout, no os-prober)",
      k.get("GRUB_CMDLINE_LINUX_DEFAULT") == ['"quiet splash"'] and k.get("GRUB_TIMEOUT") == ["3"]
      and k.get("GRUB_DISABLE_OS_PROBER") == ["true"], k)
sh(["bash", INSTALL_BOOT, "setup", t, live])
k2 = grub_keys(t)
check("setup: running it twice writes each setting once", all(len(v) == 1 for v in k2.values()) and k2 == k, k2)
write(os.path.join(t, "etc/default/grub"), INSTALLER_GRUB + "#GRUB_GFXMODE=640x480\nGRUB_GFXPAYLOAD_LINUX=text\n")
sh(["bash", INSTALL_BOOT, "setup", t, live])
k3 = grub_keys(t)
check("setup: an old or commented value is replaced, not added twice",
      k3.get("GRUB_GFXMODE") == GFX and k3.get("GRUB_GFXPAYLOAD_LINUX") == ["keep"]
      and "#GRUB_GFXMODE" not in read(os.path.join(t, "etc/default/grub")), read(os.path.join(t, "etc/default/grub")))

t2, live2 = fake_target("b", theme_in_image=False, theme_on_medium=True)
rc, out = sh(["bash", INSTALL_BOOT, "setup", t2, live2])
check("setup: an image without the theme takes it from the live medium",
      rc == 0 and os.path.isfile(os.path.join(t2, "boot/grub/themes/svareon/dejavu-sans-20.pf2"))
      and grub_keys(t2).get("GRUB_THEME") == ['"/boot/grub/themes/svareon/theme.txt"'], out)
t3, live3 = fake_target("c", theme_in_image=False)
rc, out = sh(["bash", INSTALL_BOOT, "setup", t3, live3])
k = grub_keys(t3)
check("setup: no theme anywhere: a plain line, no GRUB_THEME, the picture settings still set, exit 0",
      rc == 0 and out.startswith("Boot screen: ") and "plain text" in out and "GRUB_THEME" not in k
      and k.get("GRUB_GFXMODE") == GFX, out)

# ================================================================ BS-1: the installer calls it
inst = read(INSTALLER)
rc, out = sh(["bash", "-n", INSTALLER])
check("aios-install: shell syntax", rc == 0, out)
i_grub = inst.find("cat > \"$T/etc/default/grub\"")
i_setup = inst.find("aios-install-boot setup \"$T\" \"$LIVE\"")
i_chroot = inst.find("aios-install-boot loader \"$T\"")    # v0.8.2 (IS-1): grub-install runs in aios-install-boot loader
i_update = inst.find("update-grub 2>/dev/null")
i_check = inst.find("aios-install-boot check \"$T\" \"$kver\"")
i_done = inst.find("say \"Done. Svareon is installed")
check("aios-install: setup runs after it writes /etc/default/grub and before the boot loader",
      0 < i_grub < i_setup < i_chroot, (i_grub, i_setup, i_chroot))
check("aios-install: update-grub writes the menu, then the check runs before Done",
      0 < i_update < i_check < i_done, (i_update, i_check, i_done))
check("aios-install: a failed check is reported in plain words and doesn't stop the install",
      "|| bootscreen_ok=0" in inst and "pick Safe graphics in the boot menu" in inst
      and "check \"$T\" \"$kver\" || die" not in inst)
check("aios-install: the installed menu still starts with quiet splash", 'GRUB_CMDLINE_LINUX_DEFAULT="quiet splash"' in inst)
check("aios-install-boot: executable in the repo", os.access(INSTALL_BOOT, os.X_OK))

# ================================================================ BS-1: Ubuntu's own 00_header with these settings
FAKEBIN = mkdir("bin")
write(os.path.join(FAKEBIN, "grub-probe"), """#!/bin/sh
for a in "$@"; do case "$a" in
  --target=device) t=device;; --target=fs) t=fs;; --target=fs_uuid) t=uuid;; --target=partmap) t=partmap;;
  --target=abstraction) t=abs;; --target=hints_string) t=hints;; --target=bios_hints) t=hints;;
  --target=baremetal_hints) t=hints;; --target=efi_hints) t=hints;; --target=arc_hints) t=hints;;
  --target=compatibility_hint) t=compat;; --target=drive) t=drive;; --target=disk) t=disk;; --target=cryptodisk_uuid) t=none;;
esac; done
case "$t" in device) echo /dev/vda3;; fs) echo ext2;; uuid) echo 1111-2222;; partmap) echo gpt;; compat) echo hd0,gpt3;;
  drive) echo "(hd0)";; disk) echo /dev/vda;; *) echo "";; esac
""", 0o755)
write(os.path.join(FAKEBIN, "grub-mkrelpath"), f"#!/bin/sh\necho \"$1\" | sed 's#^{TMP}/a/target##'\n", 0o755)
if os.path.isfile("/etc/grub.d/00_header"):
    env = {"grub_probe": os.path.join(FAKEBIN, "grub-probe"), "grub_mkrelpath": os.path.join(FAKEBIN, "grub-mkrelpath"),
           "pkgdatadir": "/usr/share/grub", "GRUB_TERMINAL_OUTPUT": "gfxterm", "GRUB_GFXMODE": "${svareon_gfxmode}",
           "GRUB_GFXPAYLOAD_LINUX": "keep", "GRUB_THEME": os.path.join(t, "boot/grub/themes/svareon/theme.txt"),
           "GRUB_DEFAULT": "0", "GRUB_TIMEOUT": "3", "GRUB_DISTRIBUTOR": "Svareon"}
    rc, hdr = sh(["/bin/sh", "/etc/grub.d/00_header"], env=env)
    check("Ubuntu's 00_header with these settings loads the Svareon theme and its fonts",
          rc == 0 and re.search(r"set theme=\(\$root\)/boot/grub/themes/svareon/theme\.txt", hdr)
          and "loadfont ($root)/boot/grub/themes/svareon/dejavu-sans-16.pf2" in hdr and "insmod png" in hdr
          and "set gfxmode=${svareon_gfxmode}" in hdr and "terminal_output gfxterm" in hdr, hdr[-1500:])
else:
    hdr = "set theme=($root)/boot/grub/themes/svareon/theme.txt\n"
    print("skip: this machine has no /etc/grub.d/00_header (Ubuntu's GRUB scripts)")

# ================================================================ BIOS screen mode (found in the v0.8 boot test)
# With "auto", GRUB froze at "Starts in 0 seconds" in BIOS mode on QEMU/UTM's virtio-vga, on the live ISO and on the
# installed disk; a fixed 32-bit 1024x768 mode started fine. UEFI keeps "auto".
GFXD = os.path.join(SRC, "overlay/etc/grub.d/00_aios_gfxmode")
rc, gfx = sh([GFXD])
check("00_aios_gfxmode: executable, runs, and sorts before Ubuntu's 00_header",
      os.access(GFXD, os.X_OK) and rc == 0 and os.path.basename(GFXD) < "00_header", gfx)
check("00_aios_gfxmode: BIOS (pc) gets a fixed 32-bit mode first, then auto; UEFI keeps auto",
      re.search(r'if \[ "\$\{grub_platform\}" = "pc" \]; then\n\s+set svareon_gfxmode=1024x768x32,800x600x32,auto\n'
                r'else\n\s+set svareon_gfxmode=auto\nfi', gfx), gfx)
rc, out = sh(["/bin/sh", "-c", ". \"$1\"; printf %s \"$GRUB_GFXMODE\"", "x", os.path.join(t, "etc/default/grub")])
check("/etc/default/grub: the shell that update-grub uses reads GRUB_GFXMODE as the GRUB variable, unexpanded",
      out == "${svareon_gfxmode}", out)
LIVECFG = read(os.path.join(SRC, "build/grub.cfg"))
check("live ISO menu: fixed 32-bit mode first in BIOS mode, auto with UEFI, set before the graphical menu",
      re.search(r'if \[ "\$\{grub_platform\}" = "pc" \]; then\n\s+set gfxmode=1024x768x32,800x600x32,auto\n'
                r'\s+else\n\s+set gfxmode=auto\n\s+fi', LIVECFG)
      and LIVECFG.find("set gfxmode=1024x768x32") < LIVECFG.find("terminal_output gfxterm")
      and "\n  set gfxmode=auto\n" not in LIVECFG, LIVECFG[:600])

# ================================================================ BS-1: Safe graphics on the installed menu
boot = mkdir("boot")
for n in ("vmlinuz-6.8.0-31-generic", "vmlinuz-6.8.0-100-generic", "initrd.img-6.8.0-100-generic"):
    write(os.path.join(boot, n), "x")
genv = {"SVAREON_GRUB_BOOT_DIR": boot, "GRUB_DEVICE_UUID": "abcd-1234", "GRUB_DEVICE": "/dev/vda3", "GRUB_DEVICE_BOOT": "/dev/vda3",
        "grub_probe": os.path.join(FAKEBIN, "grub-probe"), "grub_mkrelpath": "/bin/echo", "GRUB_CMDLINE_LINUX": ""}
rc, safe = sh([SAFE], env=genv)
lines = [ln for ln in safe.splitlines() if not ln.startswith("Found ")]
safe_out = "\n".join(lines)
check("11_svareon_safe_graphics: executable and runs", os.access(SAFE, os.X_OK) and rc == 0, safe)
check("Safe graphics entry: its own menu entry", "menuentry 'Safe graphics (for a black or frozen screen)'" in safe_out
      and "$menuentry_id_option 'svareon-safe-graphics'" in safe_out, safe_out)
check("Safe graphics entry: the newest kernel, no display drivers, no start-up screen, root by UUID",
      re.search(r"linux\t\S*/vmlinuz-6\.8\.0-100-generic root=UUID=abcd-1234 ro nomodeset plymouth\.enable=0", safe_out)
      and "\tinitrd\t" in safe_out and "6.8.0-31" not in safe_out, safe_out)
check("Safe graphics entry: finds the boot partition the way 10_linux does", "search --no-floppy --fs-uuid --set=root 1111-2222" in safe_out, safe_out)
genv2 = dict(genv, GRUB_DISABLE_LINUX_UUID="true")
os.remove(os.path.join(boot, "initrd.img-6.8.0-100-generic"))
rc, safe2 = sh([SAFE], env=genv2)
check("Safe graphics entry: with UUIDs off it uses the device; no initrd line without an initrd",
      "root=/dev/vda3 ro nomodeset" in safe2 and "initrd\t" not in safe2, safe2)
rc, none = sh([SAFE], env=dict(genv, SVAREON_GRUB_BOOT_DIR=mkdir("emptyboot")))
check("Safe graphics entry: nothing written when /boot has no kernel", rc == 0 and "menuentry" not in none, none)
check("Safe graphics entry: runs after 10_linux, so Start Svareon stays first",
      os.path.basename(SAFE) > "10_linux" and os.path.basename(SAFE)[:2].isdigit())

# ================================================================ BS-1: aios-install-boot check
KVER = "6.8.0-100-generic"
LINUX_ENTRY = (f"menuentry 'Svareon' --class ubuntu $menuentry_id_option 'gnulinux-simple-abcd' {{\n"
               f"\tlinux\t/boot/vmlinuz-{KVER} root=UUID=abcd-1234 ro  quiet splash $vt_handoff\n"
               f"\tinitrd\t/boot/initrd.img-{KVER}\n}}\n")
safe_cfg = safe_out.replace(boot, "/boot")
GOOD_CFG = gfx + hdr + LINUX_ENTRY + safe_cfg + "\n"
INITRD_LIST = ["usr/share/plymouth/themes/svareon/svareon.script", "usr/share/plymouth/themes/svareon/logo.png",
               f"usr/lib/modules/{KVER}/kernel/drivers/gpu/drm/virtio/virtio-gpu.ko.zst",
               f"usr/lib/modules/{KVER}/kernel/drivers/gpu/drm/tiny/bochs.ko.zst"]
lsi = os.path.join(FAKEBIN, "fake-lsinitramfs")
write(lsi, f"#!/bin/sh\ncat {TMP}/initrd-list.txt\n", 0o755)


def run_check(cfg=GOOD_CFG, initrd=INITRD_LIST, mutate=None):
    os.makedirs(os.path.join(t, "etc/grub.d"), exist_ok=True)   # the real target has it from the image (overlay)
    if not os.path.exists(os.path.join(t, "etc/grub.d/00_aios_gfxmode")):
        shutil.copy2(GFXD, os.path.join(t, "etc/grub.d/00_aios_gfxmode"))
    write(os.path.join(t, "boot/grub/grub.cfg"), cfg)
    write(os.path.join(TMP, "initrd-list.txt"), "\n".join(initrd) + "\n")
    if mutate:
        mutate()
    return sh(["bash", INSTALL_BOOT, "check", t, KVER], env={"LSINITRAMFS": lsi})


sh(["bash", INSTALL_BOOT, "setup", t, live])
rc, out = run_check()
check("check: a good install passes with nothing to report", rc == 0 and out.strip() == "", out)
# IN-1 (v0.8.1): a real initrd lists thousands of files, and the install runs with SIGPIPE ignored (as under a
# service). grep -q stops at the first match; a pipe from printf then printed "printf: write error: Broken pipe".
big = INITRD_LIST + [f"usr/lib/modules/{KVER}/kernel/filler/mod{i}.ko.zst" for i in range(200000)]
write(os.path.join(TMP, "initrd-list.txt"), "\n".join(big) + "\n")
rc, out = sh(["bash", "-c", "trap '' PIPE; exec bash \"$0\" check \"$1\" \"$2\"", INSTALL_BOOT, t, KVER],
             env={"LSINITRAMFS": lsi})
check("check: a long start-up file list with SIGPIPE ignored prints no 'Broken pipe' (IN-1)",
      rc == 0 and "Broken pipe" not in out and out.strip() == "", out[-300:])
rc, out = run_check(cfg=GOOD_CFG.replace(safe_cfg, ""))
check("check: no Safe graphics entry is reported", rc == 1 and "no Safe graphics entry" in out, out)
rc, out = run_check(cfg=GOOD_CFG.replace("quiet splash", "quiet"))
check("check: no 'splash' on the Svareon entry is reported", rc == 1 and "has no 'splash'" in out, out)
rc, out = run_check(cfg=re.sub(r"set theme=.*\n", "", GOOD_CFG))
check("check: a menu that doesn't load the theme is reported", rc == 1 and "doesn't load the Svareon theme" in out, out)
rc, out = run_check(cfg=GOOD_CFG.replace(gfx, ""))
check("check: a menu with no BIOS screen mode is reported", rc == 1 and "no BIOS screen mode" in out, out)
rc, out = run_check(mutate=lambda: os.remove(os.path.join(t, "etc/grub.d/00_aios_gfxmode")))
check("check: a missing 00_aios_gfxmode is reported", rc == 1 and "00_aios_gfxmode is missing" in out, out)
rc, out = run_check(initrd=INITRD_LIST[2:])
check("check: start-up files without the Svareon start-up screen are reported",
      rc == 1 and "don't hold the Svareon start-up screen" in out, out)
rc, out = run_check(initrd=INITRD_LIST[:2] + [f"usr/lib/modules/{KVER}/kernel/drivers/gpu/drm/qxl/qxl.ko.zst"])
check("check: start-up files with no virtio-gpu or bochs driver are reported",
      rc == 1 and "no display driver for virtual machines" in out, out)
rc, out = run_check(initrd=[])
check("check: start-up files that can't be read are reported", rc == 1 and "couldn't be read" in out, out)
shutil.rmtree(os.path.join(t, "boot/grub/themes/svareon"))
rc, out = run_check()
check("check: a missing theme folder is reported in plain words", rc == 1 and "wasn't copied" in out
      and all(ln.startswith("Boot screen: ") for ln in out.strip().splitlines()), out)
sh(["bash", INSTALL_BOOT, "setup", t, live])
write(os.path.join(t, "etc/default/grub"), INSTALLER_GRUB)
rc, out = run_check()
check("check: /etc/default/grub without the picture settings is reported",
      rc == 1 and "no GRUB_THEME line" in out and "GRUB_GFXMODE line" in out and "GRUB_GFXPAYLOAD_LINUX=keep" in out, out)
rc, out = sh(["bash", INSTALL_BOOT, "check", t])
check("check: wrong use prints how to use it (exit 2)", rc == 2 and "usage" in out, out)

# ================================================================ BS-1: VM display drivers in the start-up files
hk = mkdir("hook")
write(os.path.join(hk, "hook-functions"), f"""manual_add_modules() {{ echo "$@" >> {hk}/added; }}
copy_exec() {{ echo "$@" >> {hk}/copied; }}
""")
have = "virtio_gpu bochs qxl vmwgfx simpledrm"
write(os.path.join(hk, "bin/modinfo"), f"#!/bin/sh\n# modinfo -k <version> <module>\nfor m in {have}; do [ \"$3\" = \"$m\" ] && exit 0; done\nexit 1\n", 0o755)
mp = mkdir("hook", "modprobe.d")
shutil.copy(os.path.join(SRC, "overlay/etc/modprobe.d/aios-vmwgfx.conf"), mp)
dest = mkdir("hook", "dest")


def run_hook(modprobe_dir):
    for f in ("added", "copied"):
        if os.path.exists(os.path.join(hk, f)):
            os.remove(os.path.join(hk, f))
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    rc, out = sh(["sh", HOOK], env={"SVAREON_HOOK_FUNCTIONS": os.path.join(hk, "hook-functions"), "DESTDIR": dest,
                                    "version": KVER, "SVAREON_MODPROBE_D": modprobe_dir,
                                    "PATH": os.path.join(hk, "bin") + ":/usr/bin:/bin"})
    added = read(os.path.join(hk, "added")).split() if os.path.exists(os.path.join(hk, "added")) else []
    copied = read(os.path.join(hk, "copied")) if os.path.exists(os.path.join(hk, "copied")) else ""
    return rc, out, added, copied


rc, out, added, copied = run_hook(mp)
check("initramfs hook: executable, runs", os.access(HOOK, os.X_OK) and rc == 0, out)
check("initramfs hook: adds the VM display drivers this kernel has, and skips the rest",
      added == ["virtio_gpu", "bochs", "qxl", "vmwgfx", "simpledrm"], added)
check("initramfs hook: vmwgfx goes in with its VMware-only rule and grep for it",
      os.path.isfile(os.path.join(dest, "etc/modprobe.d/aios-vmwgfx.conf")) and "grep /bin" in copied, (copied, os.listdir(dest)))
rc, out, added, copied = run_hook(mkdir("hook", "no-modprobe"))
check("initramfs hook: without that rule, vmwgfx stays out", "vmwgfx" not in added and "virtio_gpu" in added, added)
rc, out = sh(["sh", HOOK, "prereqs"])
check("initramfs hook: answers prereqs as initramfs-tools expects", rc == 0 and out.strip() == "", out)

# ================================================================ BS-1: start-up screen timing, boot menus
pd = read(os.path.join(SRC, "overlay/etc/plymouth/plymouthd.conf"))
check("plymouthd.conf: Svareon theme, shown at once (ShowDelay=0), 8-second display limit kept",
      re.search(r"^Theme=svareon$", pd, re.M) and re.search(r"^ShowDelay=0$", pd, re.M)
      and re.search(r"^DeviceTimeout=8$", pd, re.M), pd)
pq = read(os.path.join(SRC, "overlay/etc/systemd/system/plymouth-quit.service.d/svareon.conf"))
check("plymouth-quit keeps the logo on screen until the desk draws (--retain-splash)",
      re.search(r"^ExecStart=$", pq, re.M) and re.search(r"^ExecStart=-/usr/bin/plymouth quit --retain-splash$", pq, re.M), pq)
gt = read(os.path.join(SRC, "overlay/etc/systemd/system/getty@tty1.service.d/autologin.conf"))
check("the log-in on tty1 also quits with --retain-splash, within 5 seconds, and shows no login line",
      "ExecStartPre=-/usr/bin/timeout 5 /usr/bin/plymouth quit --retain-splash" in gt
      and "--skip-login" in gt and "--autologin aios" in gt, gt)
pw = read(os.path.join(SRC, "overlay/etc/systemd/system/plymouth-quit-wait.service.d/svareon.conf"))
check("nothing new waits on the start-up screen (plymouth-quit-wait still gives up after 8 s)", "TimeoutStartSec=8" in pw, pw)
bp = os.path.join(SRC, "overlay/etc/skel-aios/.bash_profile")
rc, out = sh(["bash", "-n", bp])
bpt = read(bp)
check("~/.bash_profile: syntax, puts tty1 in front, gives the screen back as text if the desk stops early",
      rc == 0 and "0x5606" in bpt and "0x4B3A" in bpt and "labwc" in bpt and "Safe graphics" in bpt and bpt.rstrip().endswith("fi"), out)
iso = read(os.path.join(SRC, "build/grub.cfg"))
m = re.search(r'menuentry "Safe graphics[^"]*" \{\n\s*linux ([^\n]+)', iso)
check("ISO boot menu: Safe graphics entry with nomodeset and no start-up screen",
      m and "nomodeset" in m.group(1) and "plymouth.enable=0" in m.group(1), iso[:200])
m = re.search(r'menuentry "Start Svareon[^"]*" \{\n\s*linux ([^\n]+)', iso)
check("ISO boot menu: Start Svareon has splash and the theme block", m and " splash" in m.group(1)
      and "themes/svareon/theme.txt" in iso and "set gfxpayload=keep" in iso, iso[:200])
rc, out = sh([sys.executable, os.path.join(SRC, "tests/check_plymouth_script.py"),
              os.path.join(SRC, "overlay/usr/share/plymouth/themes/svareon/svareon.plymouth")])
check("the Plymouth theme script still parses", rc == 0, out)
ps = read(os.path.join(SRC, "overlay/usr/share/plymouth/themes/svareon/svareon.script"))
rf = ps[ps.find("fun refresh_callback"):]
rf = rf[:rf.find("Plymouth.SetRefreshFunction")]
pl = ps[ps.find("fun place ()"):ps.find("tick = 0;")]
check("BS-3: the start-up screen paints the blue and the logo again once a second at first and when the screen size changes",
      "tick % 50 == 0" in rf and "tick <= 2000" in rf and "Window.GetWidth() != sw" in rf and "place();" in rf
      and "paint_background();" in rf and ps.count("Window.SetBackgroundTopColor") == 1
      and ps.find("fun paint_background") < ps.find("paint_background();"), rf[:500])
check("BS-3: place() puts the logo, dots, words and password line back from the new screen size",
      all(x in pl for x in ("sw = Window.GetWidth();", "sh = Window.GetHeight();", "logo.SetX(", "logo.SetY(",
                             "dots[i].SetX(", "dots[i].SetY(dots_y)", "words.SetY(", "ask.SetY(")), pl[:400])

# ================================================================ BS-1: build-iso.sh makes the theme for the image too
bi = os.path.join(SRC, "build/build-iso.sh")
rc, out = sh(["bash", "-n", bi])
check("build-iso.sh: shell syntax", rc == 0, out)
bitxt = read(bi)
stage_install = bitxt[bitxt.find("stage_install() {"):bitxt.find("\n}\n", bitxt.find("stage_install() {"))]
check("build-iso.sh: stage_install puts the theme into the image and makes the boot scripts executable",
      'make_grub_theme "$ROOTFS/usr/share/grub/themes/svareon"' in stage_install
      and "11_svareon_safe_graphics" in stage_install and "hooks/svareon-display" in stage_install
      and stage_install.find("make_grub_theme") < stage_install.find("update-initramfs -u -k all"), stage_install[-800:])
check("build-iso.sh: the ISO still gets its theme", 'make_grub_theme "$ISODIR/boot/grub/themes/svareon"' in bitxt)
write(os.path.join(FAKEBIN, "grub-mkfont"), "#!/bin/sh\nwhile [ $# -gt 0 ]; do [ \"$1\" = -o ] && { echo font > \"$2\"; }; shift; done\n", 0o755)
write(os.path.join(FAKEBIN, "debootstrap"), f"#!/bin/sh\ntouch {TMP}/debootstrap-ran\n", 0o755)
mt = os.path.join(TMP, "made-theme")
rc, out = sh(["bash", "-c", f'source "{bi}"; make_grub_theme "{mt}"'], env={"PATH": FAKEBIN + ":/usr/bin:/bin", "WORK": TMP + "/work"})
check("build-iso.sh: sourcing runs no stage, and make_grub_theme makes the theme with its three fonts",
      rc == 0 and not os.path.exists(os.path.join(TMP, "debootstrap-ran")) and os.path.isfile(os.path.join(mt, "theme.txt"))
      and sorted(f for f in os.listdir(mt) if f.endswith(".pf2")) == ["dejavu-sans-16.pf2", "dejavu-sans-20.pf2", "dejavu-sans-bold-20.pf2"],
      out + str(os.listdir(mt) if os.path.isdir(mt) else ""))
check("overlay: the boot scripts are executable in the repo (git keeps the bit)",
      all(os.access(p, os.X_OK) for p in (SAFE, HOOK, INSTALL_BOOT, os.path.join(SRC, "overlay/opt/aios/bin/aios-bench"))))

# ================================================================ aios-bench
SYS = mkdir("bench", "sys")
HOME = mkdir("bench", "home")
WEAK = mkdir("bench", "weak")


def gguf(p):
    with open(p, "wb") as f:
        f.write(b"GGUF" + b"\0" * 2000)


gguf(os.path.join(SYS, "Qwen_Qwen3.5-4B-evalgood-tps40-Q4_K_M.gguf"))
gguf(os.path.join(WEAK, "Qwen_Qwen3.5-4B-evalweak-tps20-Q4_K_M.gguf"))
BBIN = mkdir("bench", "bin")
write(os.path.join(BBIN, "systemd-analyze"), """#!/bin/sh
if [ "$1" = blame ]; then
  printf '  1min 2.003s plymouth-quit-wait.service\\n      2.512s NetworkManager.service\\n       845ms aios-mounts.service\\n'
  exit 0
fi
echo "Startup finished in 1.204s (firmware) + 2.010s (loader) + 3.500s (kernel) + 1min 4.250s (userspace) = 1min 10.964s "
echo "graphical.target reached after 1min 3.750s in userspace."
""", 0o755)
write(os.path.join(BBIN, "systemd-detect-virt"), "#!/bin/sh\necho qemu\n", 0o755)
HOOKS = mkdir("bench", "hooks")
write(os.path.join(HOOKS, "routing30.py"), """#!/usr/bin/env python3
import os, bench_hook as bh
t0 = bh.now()
answer = bh.chat("Say hello")                       # proves the hook can reach the loaded model
port_ok = int(os.environ["AIOS_BENCH_PORT_BASE"]) > 0
bh.emit([bh.measure("routing30_right", 28, total=30, detail="answer:" + str(bool(answer)) + " standin:" + str(bh.standin())),
         bh.measure("routing30_added_s", 1.25, unit="s", parts={"port_ok": port_ok}),
         bh.measure("my_new_measure", 3, title="A measure the bench doesn't know", better="higher")])
""", 0o755)
write(os.path.join(HOOKS, "bad.sh"), "#!/bin/sh\necho 'something broke' >&2\nexit 3\n", 0o755)
write(os.path.join(HOOKS, "garbage.sh"), "#!/bin/sh\necho 'not json'\n", 0o755)
write(os.path.join(HOOKS, "badvalue.sh"), "#!/bin/sh\necho '{\"id\": \"nownote_tokens\", \"value\": \"lots\"}'\n", 0o755)
write(os.path.join(HOOKS, "README.md"), "not a hook\n")
FEED = os.path.join(TMP, "bench", "first_action.json")
write(FEED, json.dumps({"measures": [{"id": "first_action_plan_on_s", "value": 6.5, "unit": "s"},
                                     {"id": "first_action_plan_off_s", "value": 1.5, "unit": "s"},
                                     {"id": "first_action_added_s", "value": 5.0, "unit": "s"}]}))


def bench(args, sysdir=SYS, extra_env=None, timeout=900, script=BENCH):
    env = {"PATH": BBIN + ":/usr/bin:/bin", "HOME": HOME, "AIOS_SRC": SRC, "AIOS_LLAMA_BIN": os.path.join(SRC, "tests/fake_llama.py"),
           "AIOS_SYSTEM_MODELS": sysdir, "AIOS_DATA_DISK": os.path.join(TMP, "nodisk"), "AIOS_IMPORT_DIR": os.path.join(TMP, "noimport"),
           "AIOS_PORT": str(P + 51), "AIOS_LLAMA_PORT": str(P + 50), "AIOS_TOKEN": "test",
           "AIOS_TEST_TIMEOUT_SCALE": str(SCALE)}
    env.update(extra_env or {})
    p = subprocess.run([sys.executable, script] + args, capture_output=True, text=True, env=env, timeout=timeout)
    return p.returncode, p.stdout + p.stderr


def jload(p):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return {"measures": {}}


NEW = os.path.join(TMP, "bench", "v08.json")
suites = "none" if A.no_guard else "guard"
t0 = time.time()
rc, out = bench(["--label", "v0.8", "--out", NEW, "--port", str(P + 10), "--hooks", HOOKS, "--feed", FEED,
                 "--suites", suites, "--suite-port", str(P + 60)], timeout=int(1800 * SCALE))
print(f"  (aios-bench run took {time.time() - t0:.0f} s)")
d = jload(NEW)
M = d["measures"]
check("bench: the run finishes (exit 0) and saves JSON", rc == 0 and d.get("tool") == "aios-bench" and d.get("schema") == 1, out[-2000:])
check("bench: the JSON says which run, which version and which machine",
      d.get("label") == "v0.8" and d.get("version") == read(os.path.join(SRC, "VERSION")).strip()
      and d.get("machine", {}).get("virt") == "qemu" and d["machine"].get("cpus") and d["machine"].get("arch"), d.get("machine"))
b = M.get("boot_time_s", {})
check("bench: start-up time from systemd-analyze, with its parts (1min 10.964s = 70.964 s)",
      b.get("status") == "ok" and abs(b.get("value", 0) - 70.964) < 1e-6
      and b.get("parts", {}).get("userspace") == 64.25 and b["parts"].get("firmware") == 1.204, b)
check("bench: when graphical.target was reached (63.75 s), and the slowest units",
      M.get("boot_graphical_s", {}).get("value") == 63.75 and b.get("slowest", [{}])[0] == {"unit": "plymouth-quit-wait.service", "s": 62.003},
      (M.get("boot_graphical_s"), b.get("slowest")))
im = M.get("idle_ram_mb", {})
check("bench: memory in use at idle, without any model", im.get("status") == "ok" and im.get("value", 0) > 0
      and im.get("parts", {}).get("total_mb", 0) >= im["value"], im)
check("bench: model load time, memory and speed (the stand-in writes 40 tokens a second)",
      M.get("model_load_s", {}).get("status") == "ok" and M["model_load_s"]["value"] > 0
      and M.get("model_ram_mb", {}).get("value", 0) > 0 and abs(M.get("gen_tps", {}).get("value", 0) - 40) < 0.5
      and M.get("prompt_tps", {}).get("value", 0) > 0, {k: M.get(k) for k in ("model_load_s", "model_ram_mb", "gen_tps", "prompt_tps")})
ncases = len(json.load(open(os.path.join(SRC, "tests/model-eval/cases.json")))["cases"])
nmulti = len(json.load(open(os.path.join(SRC, "tests/model-eval/multistep.json")))["scenarios"])
ts = M.get("task_success", {})
check(f"bench: task success on the fixed ask set ({ncases} single-step + {nmulti} multi-step), all right with the good stand-in",
      ts.get("value") == ncases + nmulti and ts.get("total") == ncases + nmulti
      and ts.get("parts") == {"single": [ncases, ncases], "multi": [nmulti, nmulti]}, ts)
if not A.no_guard:
    g = M.get("guard_tests", {})
    check("bench: the real injection-guard suite runs and all 73 attacks pass", g.get("status") == "ok"
          and g.get("value") == 73 and g.get("total") == 73, g)
check("bench: a hook gets the loaded model and its measures are kept",
      M.get("routing30_right", {}).get("value") == 28 and M["routing30_right"].get("total") == 30
      and "answer:True standin:True" in M["routing30_right"].get("detail", "")
      and M.get("routing30_added_s", {}).get("value") == 1.25 and M["routing30_added_s"].get("source") == "hook:routing30"
      and M["routing30_added_s"].get("parts") == {"port_ok": True}, {k: M.get(k) for k in ("routing30_right", "routing30_added_s")})
check("bench: a hook may add a measure the bench doesn't know, with its own title",
      M.get("my_new_measure", {}).get("title") == "A measure the bench doesn't know", M.get("my_new_measure"))
check("bench: a hook that fails or prints no JSON is recorded as failed, with why",
      M.get("hook_bad", {}).get("status") == "failed" and "exit code 3" in M["hook_bad"].get("detail", "")
      and "something broke" in M["hook_bad"]["detail"] and M.get("hook_garbage", {}).get("status") == "failed"
      and "hook_readme" not in M, {k: v for k, v in M.items() if k.startswith("hook_")})
check("bench: a measure whose value isn't a number is refused", M.get("nownote_tokens", {}).get("status") == "failed"
      and "isn't a number" in M["nownote_tokens"].get("detail", ""), M.get("nownote_tokens"))
check("bench: --feed adds measures from another test run",
      M.get("first_action_added_s", {}).get("value") == 5.0 and M["first_action_added_s"].get("source") == "feed:first_action.json"
      and M["first_action_added_s"].get("title", "").startswith("Time to first action"), M.get("first_action_added_s"))
miss = M.get("notes20_right", {})
check("bench: a v0.8 measure nobody fed is 'missing' and names its hook",
      miss.get("status") == "missing" and "notes20 hook" in miss.get("detail", "")
      and M.get("multistep10_plan_on", {}).get("status") == "missing", miss)
check("bench: on this machine the boot screen check is skipped with a reason",
      M.get("bootscreen_problems", {}).get("status") == "skipped" and M["bootscreen_problems"].get("detail"), M.get("bootscreen_problems"))
raw = read(NEW)
check("bench: the JSON holds no home folder, host name or model folder", HOME not in raw and SYS not in raw
      and (socket.gethostname() not in raw or len(socket.gethostname()) < 4), [w for w in (HOME, SYS, socket.gethostname()) if w in raw])
check("bench: the printed table and where it was saved", "| Task success, fixed ask set | " in out and f"Saved: {NEW}" in out
      and "not measured" in out, out[-1500:])
check("bench: its test llama-server is stopped afterwards", not re.search(rf"--port {P + 10}( |$)", sh(["ps", "-eo", "args"])[1], re.M))

OLD = os.path.join(TMP, "bench", "v07.json")
rc, out = bench(["--label", "v0.7", "--out", OLD, "--port", str(P + 10), "--model", os.path.join(WEAK, "Qwen_Qwen3.5-4B-evalweak-tps20-Q4_K_M.gguf"),
                 "--suites", "none", "--hooks", mkdir("bench", "nohooks")])
o = jload(OLD)["measures"]
check("bench: a second run with a weaker, slower stand-in (given by path)",
      rc == 0 and o.get("task_success", {}).get("value", 99) < ncases + nmulti and abs(o.get("gen_tps", {}).get("value", 0) - 20) < 0.5
      and o.get("guard_tests") is None, out[-1500:])
CMP = os.path.join(TMP, "bench", "compare.md")
rc, out = bench(["compare", OLD, NEW, "--out", CMP])
check("compare: prints and saves a table, newer against older", rc == 0 and os.path.isfile(CMP)
      and out.startswith("# aios-bench: v0.8 against v0.7") and "| Measure | v0.7 | v0.8 | Change |" in out, out[:600])
row = lambda title: next((ln for ln in out.splitlines() if ln.startswith(f"| {title} |")), "")  # noqa: E731
check("compare: more tasks right is better", re.search(rf"\| \d+/{ncases + nmulti} \| {ncases + nmulti}/{ncases + nmulti} \| \+\d+, better \|",
                                                       row("Task success, fixed ask set")), row("Task success, fixed ask set"))
check("compare: faster writing is better, with the change in per cent",
      "| 20 tok/s | 40 tok/s | +20 tok/s (+100%), better |" in row("Writing speed (tokens a second)"), row("Writing speed (tokens a second)"))
check("compare: a measure only one run has shows 'not measured' and no change",
      row("30-ask routing set: sorted right").endswith("| not measured | 28/30 |  |"), row("30-ask routing set: sorted right"))
check("compare: both runs' machines and models are named", "- v0.7: Svareon" in out and "- v0.8: Svareon" in out and "a stand-in" in out, out[-800:])
lower = {"status": "ok", "value": 10.0, "unit": "s", "better": "lower"}
sys.path.insert(0, os.path.join(SRC, "tests/model-eval"))
import bench as benchmod  # noqa: E402
check("compare: lower is better for times and memory", benchmod.change(lower, dict(lower, value=8.0), "lower") == "-2 s (-20%), better"
      and benchmod.change(lower, dict(lower, value=12.5), "lower") == "+2.50 s (+25%), worse"
      and benchmod.change(lower, dict(lower), "lower") == "same", benchmod.change(lower, dict(lower, value=8.0), "lower"))
check("start-up time parser: minutes, milliseconds and a start-up without firmware times",
      benchmod.parse_analyze("Startup finished in 845ms (kernel) + 2.1s (initrd) + 5.004s (userspace) = 7.949s \n") ==
      {"kernel": 0.845, "initrd": 2.1, "userspace": 5.004, "total": 7.949}
      and benchmod.parse_analyze("Bootup is not yet finished (org.freedesktop.systemd1.Manager.FinishTimestampMonotonic=0).") == {})
rc, out = bench(["compare", NEW, os.path.join(SRC, "VERSION")])
check("compare: a file that isn't a bench result gives a plain message (exit 2)", rc == 2 and "Can't read it" in out, out)

# --running: Svareon's own model is loaded; the bench measures it and leaves it running
fl = subprocess.Popen([sys.executable, os.path.join(SRC, "tests/fake_llama.py"), "--port", str(P + 50), "-m",
                       os.path.join(SYS, "Qwen_Qwen3.5-4B-evalgood-tps40-Q4_K_M.gguf")],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
for _ in range(int(40 * SCALE)):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{P + 50}/health", timeout=2)
        break
    except Exception:  # noqa: BLE001
        time.sleep(0.25)
RUN = os.path.join(TMP, "bench", "running.json")
rc, out = bench(["--running", "--out", RUN, "--quick", "--suites", "none", "--only", "model,tasks"])
r = jload(RUN)["measures"]
check("bench --running: measures Svareon's loaded model (no load time, with the reason) and leaves it running",
      rc == 0 and r.get("model_load_s", {}).get("status") == "skipped" and "already loaded" in r["model_load_s"].get("detail", "")
      and r.get("model_ram_mb", {}).get("value", 0) > 0 and r.get("task_success", {}).get("total") == 7
      and fl.poll() is None and jload(RUN).get("model", {}).get("mode") == "running", out[-1500:])
check("bench --only: what wasn't asked for isn't measured", "boot_time_s" not in r and "idle_ram_mb" not in r, list(r))
os.killpg(fl.pid, signal.SIGTERM)
fl.wait(timeout=10)

# no model at all
NOM = os.path.join(TMP, "bench", "nomodel.json")
rc, out = bench(["--out", NOM, "--suites", "none", "--only", "model,tasks"], sysdir=mkdir("bench", "empty"))
n = jload(NOM)["measures"]
check("bench without a model: each model measure is skipped with a plain reason, exit 0",
      rc == 0 and all(n.get(k, {}).get("status") == "skipped" and "isn't downloaded yet" in n[k].get("detail", "")
                      for k in ("model_ram_mb", "model_load_s", "gen_tps", "prompt_tps", "task_success")), out[-1200:])

# a copy run from elsewhere (as on a v0.7 VM, which has no aios-bench) uses the installed Svareon's pieces
cp = mkdir("bench", "copy")
shutil.copy(BENCH, cp)
COPY = os.path.join(TMP, "bench", "copy.json")
rc, out = bench(["--label", "v0.7-copy", "--out", COPY, "--quick", "--suites", "none", "--only", "model,tasks"],
                script=os.path.join(cp, "bench.py"))
check("bench: a copy of bench.py run from another folder works with the installed Svareon",
      rc == 0 and jload(COPY)["measures"].get("task_success", {}).get("total") == 7, out[-1200:])
rc, out = bench(["measures"])
check("aios-bench measures: lists every measure and the hook that feeds the v0.8 ones",
      rc == 0 and all(k in out for k in benchmod.MEASURES) and "hook routing30" in out and "hook nownote" in out, out[:600])
wr = read(os.path.join(SRC, "overlay/opt/aios/bin/aios-bench"))
check("aios-bench in the image runs /opt/aios/tests/model-eval/bench.py", "exec python3 /opt/aios/tests/model-eval/bench.py \"$@\"" in wr, wr)

shutil.rmtree(TMP, ignore_errors=True)
print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
