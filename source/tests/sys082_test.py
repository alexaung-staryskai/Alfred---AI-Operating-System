#!/usr/bin/env python3
"""v0.8.2 system tests: memory (MEM-1), the engine tied to the service (EN-2), the boot loader install (IS-1),
whole file writes (FS-3), calendar export (CAL-1) and log caps (LOG-1).

  U. pieces on their own (no service):
     safewrite: a write killed half way leaves the old file whole; permissions kept; exports never replace a file
     logcap:    a big log is rotated before it is opened and trimmed while a program appends to it
     syswatch:  the low-memory warning on a stand-in 8 GB /proc/meminfo, with pressure figures and hysteresis;
                apps (a stand-in "firefox") are marked to be stopped before the engine, other programs are not
     enginelife: an engine started from a short-lived thread outlives the thread, dies with its service when the
                service is killed hard, and a stale engine on our port (only ours, only that port) is stopped
     image:     compressed swap in memory, the journal cap, and the boot loader step with a failing grub-install
  S. a throw-away service (tests/fake_llama.py as the engine, a stand-in /proc/meminfo):
     the engine log is rotated at start, the desk's state shows the warning when memory runs low and clears it,
     the calendar export twice keeps the first file, killing the service hard leaves no engine, and a service
     started with an old engine still running ends with exactly one engine
  Q. the desk's warning card drawn in Default, Aurora and Helm (renders saved with --out)

Nothing reaches the internet, nothing changes this computer's boot loader, swap or journal.
  sys082_test.py --src DIR --port N [--out DIR]
Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--port", required=True, type=int)
ap.add_argument("--out", default="")
ap.add_argument("--phase", default="all")
a = ap.parse_args()
SRC = os.path.abspath(a.src)
P = a.port
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
sys.path.insert(0, os.path.join(SRC, "aiosd"))
TMP = tempfile.mkdtemp(prefix="aios-sys082-")
res = []
started = []          # every process this test starts, stopped at the end


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" -- {str(detail)[:700]}" if detail and not ok else ""), flush=True)


def wait(pred, timeout=20, step=0.1):
    t0 = time.time()
    while time.time() - t0 < timeout * SCALE:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def write(p, text, mode=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    if mode is not None:
        os.chmod(p, mode)
    return p


def read(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


def meminfo(path, total_gb, avail_mb, swap_mb=0, swap_free_mb=0):
    write(path, f"MemTotal:       {int(total_gb * 1024 * 1024)} kB\nMemFree:          100000 kB\n"
                f"MemAvailable:   {int(avail_mb * 1024)} kB\nSwapTotal:      {int(swap_mb * 1024)} kB\n"
                f"SwapFree:       {int(swap_free_mb * 1024)} kB\n")


# ================================================================ U. safewrite (FS-3, CAL-1)
def phase_unit():
    import safewrite
    d = os.path.join(TMP, "files")
    os.makedirs(d)
    old = "old line\n" * 1000
    f = write(os.path.join(d, "notes.txt"), old, 0o640)
    safewrite.replace_text(f, "new text\r\nkept as written\n")
    check("FS-3: replace writes the new text exactly (line endings kept)",
          open(f, "rb").read() == b"new text\r\nkept as written\n")
    check("FS-3: ...the file keeps its permissions", os.stat(f).st_mode & 0o777 == 0o640, oct(os.stat(f).st_mode))
    check("FS-3: ...and no temporary file is left beside it", sorted(os.listdir(d)) == ["notes.txt"], os.listdir(d))
    nf = os.path.join(d, "fresh.txt")
    old_mask = os.umask(0o022)
    try:
        safewrite.replace_text(nf, "hello")
    finally:
        os.umask(old_mask)
    check("FS-3: a new file gets the usual permissions (not 0600)", os.stat(nf).st_mode & 0o777 == 0o644, oct(os.stat(nf).st_mode))

    # killed half way: the stand-in stops inside the write (after the data, before the swap) and is killed there
    big = os.path.join(d, "report.md")
    write(big, old)
    marker = os.path.join(TMP, "mid-write")
    child = f"""
import os, sys, time
sys.path.insert(0, {os.path.join(SRC, 'aiosd')!r})
import safewrite
def slow(fd):
    open({marker!r}, "w").close()
    time.sleep(60)
os.fsync = slow
safewrite.replace_bytes({big!r}, b"N" * (30 * 1024 * 1024))
"""
    p = subprocess.Popen([sys.executable, "-c", child])
    started.append(p)
    got = wait(lambda: os.path.exists(marker), 30)
    p.send_signal(signal.SIGKILL)
    p.wait()
    check("FS-3: killed in the middle of a 30 MB write, the old file is still whole",
          got and read(big) == old, os.path.getsize(big))
    # the same kill with a plain write leaves half a file (why the fix matters)
    os.remove(marker)
    plain = f"""
import time
f = open({big!r}, "w"); f.write("N" * (5 * 1024 * 1024)); f.flush()
open({marker!r}, "w").close(); time.sleep(60)
"""
    p = subprocess.Popen([sys.executable, "-c", plain])
    started.append(p)
    wait(lambda: os.path.exists(marker), 30)
    p.send_signal(signal.SIGKILL)
    p.wait()
    check("FS-3: (for comparison) the same kill during a plain write leaves neither file", read(big) not in (old,), os.path.getsize(big))
    for n in os.listdir(d):
        if n.endswith(safewrite.TMP_TAG):
            os.remove(os.path.join(d, n))

    # the service uses it for the AI's write_file and edit_file
    srv = read(os.path.join(SRC, "aiosd/aiosd.py"))
    i_w = srv.find('if name == "write_file":')
    blk_w = srv[i_w:srv.find('if name == "run_command":', i_w)]
    i_e = srv.find('if name == "edit_file":')
    blk_e = srv[i_e:srv.find('return "Changed."', i_e)]
    check("FS-3: write_file saves through safewrite, never open(path, 'w')",
          "safewrite.replace_text(path, content)" in blk_w and 'open(path, "w"' not in blk_w)
    check("FS-3: edit_file saves through safewrite, never open(path, 'w')",
          "safewrite.replace_text(path, new)" in blk_e and 'open(path, "w"' not in blk_e)

    # CAL-1: exports never replace a file
    cal = os.path.join(d, "calendar.ics")
    p1 = safewrite.create_new(cal, b"FIRST")
    p2 = safewrite.create_new(cal, b"SECOND")
    p3 = safewrite.create_new(cal, b"THIRD")
    check("CAL-1: export twice: the first file is kept, the second gets a new name",
          p1 == cal and read(cal) == "FIRST" and p2 == os.path.join(d, "calendar (2).ics") and read(p2) == "SECOND"
          and p3.endswith("calendar (3).ics"), (p1, p2, p3))
    target = write(os.path.join(TMP, "elsewhere.txt"), "DON'T TOUCH")
    link = os.path.join(d, "linked.ics")
    os.symlink(target, link)
    p4 = safewrite.create_new(link, b"X")
    check("CAL-1: a link at the name is not followed or replaced", read(target) == "DON'T TOUCH" and p4 != link
          and os.path.islink(link), p4)

    # ================================================================ logcap (LOG-1)
    import logcap
    lg = os.path.join(TMP, "logs", "llama-server.log")
    write(lg, "".join(f"line {i:07d} " + "x" * 80 + "\n" for i in range(70000)))     # about 6.4 MB
    size0 = os.path.getsize(lg)
    check("LOG-1: rotate: a 6 MB log becomes .1 before the engine opens it", logcap.rotate(lg) and not os.path.exists(lg)
          and os.path.getsize(lg + ".1") == size0)
    write(lg, "small\n")
    check("LOG-1: rotate: a small log is left alone", not logcap.rotate(lg) and read(lg) == "small\n")
    write(lg, "y" * (6 * 1024 * 1024))
    logcap.rotate(lg)
    check("LOG-1: rotate: an older .1 goes, so at most two files are kept",
          os.path.getsize(lg + ".1") == 6 * 1024 * 1024 and sorted(os.listdir(os.path.dirname(lg))) == ["llama-server.log.1"])
    # trim while a program still appends (as aios-session's >> and the service's "ab" do)
    ap_log = os.path.join(TMP, "logs", "aiosd.log")
    w = open(ap_log, "ab")
    for i in range(70000):
        w.write(f"entry {i:07d} ".encode() + b"z" * 80 + b"\n")
    w.flush()
    check("LOG-1: trim: a 6 MB log that is still open is cut to nothing", logcap.trim(ap_log) and os.path.getsize(ap_log) == 0)
    one = read(ap_log + ".1")
    check("LOG-1: trim: its last 5 MB are kept in .1, starting at a whole line",
          len(one) <= logcap.MAX_BYTES and one.startswith("entry ") and one.rstrip().endswith("entry 0069999 " + "z" * 80), len(one))
    w.write(b"after the trim\n")
    w.flush()
    w.close()
    check("LOG-1: trim: the program carries on writing at the start of the emptied log (nothing lost, no gap)",
          read(ap_log) == "after the trim\n", repr(read(ap_log)[:80]))
    check("LOG-1: trim: a small log is left alone", not logcap.trim(ap_log))

    # ================================================================ syswatch (MEM-1)
    import syswatch
    GB, MB = 1024 ** 3, 1024 ** 2
    tot = int(7.7 * GB)
    mi = os.path.join(TMP, "meminfo")
    meminfo(mi, 7.7, 3000)
    m = syswatch.read_meminfo(mi)
    check("MEM-1: meminfo is read in bytes", m.get("MemTotal") == int(7.7 * 1024 * 1024) * 1024 and m.get("MemAvailable") == 3000 * MB, m)
    check("MEM-1: 8 GB computer with 3 GB available: no warning", syswatch.assess(m, {}) is None)
    meminfo(mi, 7.7, 500)
    w1 = syswatch.assess(syswatch.read_meminfo(mi), {})
    check("MEM-1: 500 MB available: a warning", w1 and w1["free"] == 500 * MB and w1["why"] == "low", w1)
    meminfo(mi, 7.7, 1000)
    check("MEM-1: 1 GB available after a warning: it stays (no blinking)", syswatch.assess(syswatch.read_meminfo(mi), {}, warned=True))
    check("MEM-1: ...but 1 GB with no warning yet doesn't start one", syswatch.assess(syswatch.read_meminfo(mi), {}) is None)
    meminfo(mi, 7.7, 2000)
    check("MEM-1: 2 GB available again: the warning clears", syswatch.assess(syswatch.read_meminfo(mi), {}, warned=True) is None)
    psi = write(os.path.join(TMP, "psi"), "some avg10=40.00 avg60=20.00 avg300=5.00 total=123\nfull avg10=15.00 avg60=9.00 avg300=2.00 total=99\n")
    pr = syswatch.read_psi(psi)
    check("MEM-1: pressure figures are read", pr == {"some": 40.0, "full": 15.0}, pr)
    wp = syswatch.assess(syswatch.read_meminfo(mi), pr)
    check("MEM-1: programs stalled waiting for memory: a warning even with room left", wp and wp["why"] == "pressure", wp)
    check("MEM-1: the low line on 8 GB is about 790 MB, and never under 400 MB",
          780 * MB < syswatch.low_line(8 * GB) < 830 * MB and syswatch.low_line(2 * GB) == 400 * MB)
    saved = {k: os.environ.pop(k, None) for k in ("AIOS_TEST_MODE", "AIOS_MEMINFO")}
    os.environ["AIOS_TEST_MODE"] = "1"
    check("MEM-1: other test suites (test mode, no stand-in meminfo) never get a memory card from a busy build machine",
          syswatch.Watcher().memory_on is False)
    os.environ.pop("AIOS_TEST_MODE")
    check("MEM-1: on a real computer the watcher is on", syswatch.Watcher().memory_on is True)
    for k, v in saved.items():
        if v is not None:
            os.environ[k] = v
    wa = syswatch.Watcher(interval=1)
    wa.meminfo, wa.psi, wa.memory_on = mi, os.path.join(TMP, "no-psi"), True
    meminfo(mi, 7.7, 450)
    wa.tick(apps=False)
    wa.apps = {"Firefox": int(1.6 * GB), "LibreOffice": 300 * MB}
    pub = wa.public()
    check("MEM-1: the card's words: plain, how much is free, what to do, the biggest app",
          pub and pub["title"] == "Memory is nearly full" and "450 MB of 7.7 GB is free" in pub["text"]
          and "Close apps or browser tabs" in pub["text"] and "Firefox is using 1.6 GB" in pub["text"], pub)
    meminfo(mi, 7.7, 4000)
    wa.tick(apps=False)
    check("MEM-1: ...and gone once there is room", wa.public() is None)

    # apps stopped first: a stand-in "firefox" (a copy of sleep with that name) and an ordinary program
    bindir = os.path.join(TMP, "bin")
    os.makedirs(bindir)
    ff = os.path.join(bindir, "firefox")
    shutil.copy(shutil.which("sleep"), ff)
    lo = os.path.join(bindir, "soffice.bin")
    shutil.copy(shutil.which("sleep"), lo)
    pf = subprocess.Popen([ff, "60"])
    pl = subprocess.Popen([lo, "60"])
    po = subprocess.Popen([shutil.which("sleep"), "60"])
    started.extend([pf, pl, po])
    with open(f"/proc/{pl.pid}/oom_score_adj", "w") as f:
        f.write("800")
    time.sleep(0.3)
    use, raised = syswatch.scan_apps()
    adj = lambda pid: int(read(f"/proc/{pid}/oom_score_adj").strip())    # noqa: E731
    check("MEM-1: an app (Firefox) is marked to be stopped before the engine (oom_score_adj 500)",
          adj(pf.pid) == syswatch.APP_ADJ and "Firefox" in use, (adj(pf.pid), use))
    check("MEM-1: an app already marked higher stays higher (only ever raised)", adj(pl.pid) == 800, adj(pl.pid))
    check("MEM-1: other programs (the engine, the service, the desk) are left as they are", adj(po.pid) == 0, adj(po.pid))
    check("MEM-1: app_name knows Flatpak and snap apps by their cgroup",
          syswatch.FLATPAK_RE.search("0::/user.slice/app-flatpak-org.gimp.GIMP-4242.scope").group(1) == "org.gimp.GIMP"
          and syswatch.SNAP_RE.search("0::/user.slice/snap.thunderbird.thunderbird-123.scope").group(1) == "thunderbird")
    for pp in (pf, pl, po):
        pp.kill()
        pp.wait()

    # ================================================================ enginelife (EN-2)
    import enginelife
    eng = os.path.join(bindir, "llama-server")
    write(eng, "#!/usr/bin/env python3\nimport time\ntime.sleep(120)\n", 0o755)
    check("EN-2: setpriv can tie a program to its parent on this computer", enginelife.setpriv() != "")
    check("EN-2: is_engine matches the engine on its own port only",
          enginelife.is_engine(["python3", eng, "-m", "x", "--port", "7701"], 7701, "/opt/aios/llama/bin/llama-server")
          and not enginelife.is_engine(["python3", eng, "--port", "7702"], 7701, "/opt/aios/llama/bin/llama-server")
          and not enginelife.is_engine(["python3", "/x/other.py", "--port", "7701"], 7701, "/opt/aios/llama/bin/llama-server"))
    # a short-lived "service": starts an engine from a thread that ends at once, then waits to be killed
    svc = f"""
import os, sys, threading, time, subprocess
sys.path.insert(0, {os.path.join(SRC, 'aiosd')!r})
import enginelife
box = {{}}
def go():
    box["p"] = enginelife.popen([{eng!r}, "-m", "m.gguf", "--port", "{P + 5}"], {P + 5}, {os.path.join(TMP, 'logs', 'x.log')!r},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
t = threading.Thread(target=go); t.start(); t.join()
print(box["p"].pid, flush=True)
time.sleep(120)
"""
    sp = subprocess.Popen([sys.executable, "-c", svc], stdout=subprocess.PIPE, text=True)
    started.append(sp)
    epid = int(sp.stdout.readline().strip() or 0)
    time.sleep(1.0)
    check("EN-2: an engine started from a request's thread keeps running after that thread ends", epid and alive(epid), epid)
    check("EN-2: its pid file is written beside its log", read(os.path.join(TMP, "logs", f"engine-{P + 5}.pid")).strip() == str(epid))
    sp.send_signal(signal.SIGKILL)
    sp.wait()
    check("EN-2: the service killed hard: the engine stops with it", wait(lambda: not alive(epid), 5), epid)
    # stale engines: one of ours on the port, one on another port
    s1 = subprocess.Popen([eng, "-m", "a", "--port", str(P + 6)], start_new_session=True)
    s2 = subprocess.Popen([eng, "-m", "b", "--port", str(P + 7)], start_new_session=True)
    started.extend([s1, s2])
    time.sleep(0.5)
    found = enginelife.find_stale(P + 6, eng)
    check("EN-2: a stale engine on our port is found", found == [s1.pid], found)
    stopped = enginelife.stop_stale(P + 6, eng)
    s1.wait(timeout=5)
    check("EN-2: ...and stopped", stopped == [s1.pid] and s1.poll() is not None)
    check("EN-2: an engine on another port is left alone", s2.poll() is None)
    s2.kill()
    s2.wait()
    big_log = os.path.join(TMP, "logs", "e.log")
    write(big_log, "q" * (6 * 1024 * 1024))
    enginelife.prepare(big_log, P + 6, eng)
    check("EN-2/LOG-1: prepare() caps the log too", os.path.exists(big_log + ".1") and not os.path.exists(big_log))

    # ================================================================ the image (MEM-1, LOG-1) and the installer (IS-1)
    zr = read(os.path.join(SRC, "overlay/etc/systemd/zram-generator.conf"))
    check("MEM-1: zram: half the memory, at most 4 GB, zstd",
          "[zram0]" in zr and re.search(r"^zram-size = min\(ram / 2, 4096\)$", zr, re.M)
          and re.search(r"^compression-algorithm = zstd$", zr, re.M))
    sc = read(os.path.join(SRC, "overlay/etc/sysctl.d/61-aios-zram.conf"))
    check("MEM-1: sysctl for zram (swappiness, no read-ahead)", "vm.swappiness = 150" in sc and "vm.page-cluster = 0" in sc)
    build = read(os.path.join(SRC, "build/build-iso.sh"))
    check("MEM-1: the image installs systemd-zram-generator", "systemd-zram-generator" in build)
    jd = read(os.path.join(SRC, "overlay/etc/systemd/journald.conf.d/50-svareon.conf"))
    check("LOG-1: the system journal is capped (200 MB on disk, 50 MB in memory, 1 GB kept free)",
          "[Journal]" in jd and "SystemMaxUse=200M" in jd and "RuntimeMaxUse=50M" in jd and "SystemKeepFree=1G" in jd)
    srv = read(os.path.join(SRC, "aiosd/aiosd.py"))
    check("EN-2: the chat engine and the embedder start through enginelife",
          "enginelife.popen(args + extra, LLAMA_PORT" in srv and "enginelife.prepare(self.log_path, LLAMA_PORT" in srv
          and "enginelife.popen(args, self.port" in read(os.path.join(SRC, "aiosd/vectors.py")))

    ib = os.path.join(SRC, "overlay/opt/aios/bin/aios-install-boot")
    inst = read(os.path.join(SRC, "overlay/opt/aios/bin/aios-install"))
    fake = write(os.path.join(TMP, "chroot"), """#!/bin/bash
# stand-in chroot: skips "<target> /usr/bin/env -i ... " and plays grub-install
shift; while [ "$1" != grub-install ]; do shift; done; shift
case " $* " in
  *i386-pc*) [ -n "${FAIL_BIOS:-}" ] && { echo "grub-install: error: embedding is not possible"; exit 1; } ;;
  *efi*) [ -n "${FAIL_UEFI:-}" ] && { echo "grub-install: error: cannot find EFI directory"; exit 1; } ;;
esac
echo "Installing for $1 platform."; echo "Installation finished. No error reported."
""", 0o755)

    def loader(arch="amd64", fw="bios", **fail):
        tgt = tempfile.mkdtemp(dir=TMP)
        env = dict(os.environ, CHROOT=fake, AIOS_FIRMWARE=fw, **{k: "1" for k in fail})
        r = subprocess.run(["bash", ib, "loader", tgt, "/dev/vda", arch], env=env, capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout + r.stderr, tgt

    rc, out, tgt = loader()
    check("IS-1: both boot loaders go in: exit 0, the installer's own last line shown",
          rc == 0 and out.count("Installation finished. No error reported.") == 2 and "Boot loader:" not in out, out)
    check("IS-1: what grub-install said is kept on the disk", "exit code 0" in read(os.path.join(tgt, "var/log/svareon-bootloader.log")))
    rc, out, tgt = loader(fw="bios", FAIL_BIOS=1)
    check("IS-1: BIOS computer, BIOS grub-install fails: exit 1 with a plain line (no longer hidden)",
          rc == 1 and "Boot loader: the BIOS boot loader on /dev/vda couldn't be installed" in out
          and "exit code 1: grub-install: error: embedding is not possible" in out, out)
    check("IS-1: ...the failure is in the log on the disk", "exit code 1" in read(os.path.join(tgt, "var/log/svareon-bootloader.log")))
    rc, out, _ = loader(fw="uefi", FAIL_BIOS=1)
    check("IS-1: UEFI computer, only the BIOS one fails: exit 3 (a note, the disk starts here)",
          rc == 3 and "BIOS boot loader" in out, out)
    rc, out, _ = loader(fw="uefi", FAIL_UEFI=1)
    check("IS-1: UEFI computer, UEFI grub-install fails: exit 1", rc == 1 and "UEFI boot loader couldn't be installed" in out, out)
    rc, out, _ = loader(arch="arm64", fw="bios", FAIL_UEFI=1)
    check("IS-1: ARM64 (UEFI only): a failed install is exit 1", rc == 1 and "UEFI boot loader" in out, out)
    rc, out, _ = loader(arch="arm64")
    check("IS-1: ARM64 install: exit 0, one boot loader", rc == 0 and out.count("Installation finished") == 1, out)
    check("IS-1: aios-install keeps the code and stops in plain words on 1, notes 3",
          'aios-install-boot loader "$T" "$dev" "$arch" || loader_rc=$?' in inst
          and "die \"the boot loader could not be installed, so this disk would not start." in inst
          and '[ "$loader_rc" = 3 ] && say "Note: one of the two boot loaders' in inst
          and not re.search(r"grub-install[^\n]*\| *tail", inst))
    check("IS-1: the start-up files step stops in plain words too", "|| die \"the start-up files (initramfs) could not be written." in inst)
    r = subprocess.run(["bash", "-n", os.path.join(SRC, "overlay/opt/aios/bin/aios-install")], capture_output=True, text=True)
    check("IS-1: aios-install shell syntax", r.returncode == 0, r.stderr)


# ================================================================ S. a throw-away service
TOK = secrets.token_hex(16)
HOME = os.path.join(TMP, "home")
DATA = os.path.join(HOME, ".local/share/aios")
STATE = os.path.join(HOME, ".local/state")
MEMI = os.path.join(TMP, "svc-meminfo")
LP = P + 1
EP = P + 2


def svc_env():
    return {"PATH": "/usr/bin:/bin", "HOME": HOME, "AIOS_LLAMA_BIN": os.path.join(SRC, "tests/fake_llama.py"),
            "AIOS_SYSTEM_MODELS": os.path.join(TMP, "sys"), "AIOS_SKILLS": os.path.join(SRC, "skills"),
            "AIOS_DATA_DISK": os.path.join(TMP, "nodisk"), "AIOS_IMPORT_DIR": os.path.join(TMP, "noimport"),
            "AIOS_TRUSTED_KEYS": os.path.join(SRC, "keys/trusted"), "AIOS_PORT": str(P), "AIOS_LLAMA_PORT": str(LP),
            "AIOS_EMBED_PORT": str(EP), "AIOS_TOKEN": TOK, "AIOS_LAUNCH_WAIT": "1",
            "AIOS_WEB_TEST": "http://127.0.0.1:9", "AIOS_SEARCH_TEST": "http://127.0.0.1:9", "AIOS_TEST_MODE": "1",
            "AIOS_PROTECTED_DIR": os.path.join(TMP, "guard"), "AIOS_GUARD_HELPER": os.path.join(SRC, "tests/fake_guard_helper.py"),
            "AIOS_MEMINFO": MEMI, "AIOS_PSI_MEMORY": os.path.join(TMP, "no-psi"), "AIOS_MEMWATCH_INTERVAL": "0.5",
            "AIOS_TOKEN_FILE": os.path.join(TMP, "token")}


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{P}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-AIOS-Token": TOK})
    try:
        with urllib.request.urlopen(req, timeout=30 * SCALE) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"_code": e.code, **json.loads(e.read() or b"{}")}
    except (OSError, ValueError):
        return {}


def start_service(tag):
    log = open(os.path.join(TMP, f"aiosd-{tag}.log"), "ab")
    p = subprocess.Popen([sys.executable, os.path.join(SRC, "aiosd/aiosd.py")], env=svc_env(), stdout=log,
                         stderr=subprocess.STDOUT, start_new_session=True)
    started.append(p)
    wait(lambda: call("GET", "/api/health") != {}, 60)
    return p


def engines(port):
    out = []
    for n in os.listdir("/proc"):
        if n.isdigit():
            try:
                argv = open(f"/proc/{n}/cmdline", "rb").read().split(b"\0")
            except OSError:
                continue
            argv = [x.decode() for x in argv if x]
            if any(x.endswith("fake_llama.py") for x in argv[:2]) and "--port" in argv \
                    and argv[argv.index("--port") + 1] == str(port) and alive(int(n)):
                out.append(int(n))
    return sorted(out)


def seq(calls):
    return "SCN routine " + base64.b64encode(json.dumps(calls).encode()).decode()


def run_task(prompt, answer="once", timeout=40):
    """Start a task, answer each card with `answer`, return the task once it ends."""
    tid = call("POST", "/api/tasks", {"prompt": prompt}).get("id")

    def step():
        t = next((x for x in call("GET", "/api/state").get("tasks", []) if x["id"] == tid), {})
        r = t.get("request")
        if r:
            call("POST", f"/api/tasks/{tid}/decide", {"request": r["id"], "decision": answer})
            return None
        return t if t.get("status") in ("done", "failed", "stopped") else None
    return wait(step, timeout, 0.3) or {}


def ready():
    return call("GET", "/api/state").get("model", {}).get("status") == "ready"


def phase_service():
    for d in ("Documents", "Downloads"):
        os.makedirs(os.path.join(HOME, d), exist_ok=True)
    os.makedirs(os.path.join(TMP, "sys"), exist_ok=True)
    os.makedirs(os.path.join(TMP, "guard"), exist_ok=True)
    for n in ("Qwen_Qwen3.5-4B-test", "qwen3-embedding-0.6b-test"):
        with open(os.path.join(TMP, "sys", n + ".gguf"), "wb") as f:
            f.write(b"\0" * 1000)
    meminfo(MEMI, 7.7, 3000)
    # a 6 MB engine log from before, and a 6 MB desk log the desk still has open
    write(os.path.join(DATA, "llama-server.log"), "old engine line\n" * 400000)
    desk_log = os.path.join(STATE, "taskdesk.log")
    write(desk_log, "")
    dl = open(desk_log, "ab")
    dl.write(b"desk line\n" * 650000)
    dl.flush()

    s1 = start_service("1")
    check("service: started", wait(ready, 90), call("GET", "/api/state").get("model"))
    lg = os.path.join(DATA, "llama-server.log")
    check("LOG-1: the engine's 6 MB log from before was capped (rotated at start, or trimmed by the watcher)",
          os.path.getsize(lg + ".1") > 4 * 1024 * 1024 and os.path.getsize(lg) < 1024 * 1024,
          (os.path.getsize(lg + ".1") if os.path.exists(lg + ".1") else None, os.path.getsize(lg)))
    check("LOG-1: the desk's 6 MB log (still open) was trimmed by the service",
          wait(lambda: os.path.getsize(desk_log) == 0 and os.path.exists(desk_log + ".1"), 10), os.path.getsize(desk_log))
    dl.write(b"desk goes on\n")
    dl.close()
    check("LOG-1: ...and the desk carries on writing it", read(desk_log) == "desk goes on\n")

    # MEM-1: the warning in the desk's state
    st = call("GET", "/api/state")
    check("MEM-1: 3 GB free: no memory warning on the desk", "memory_warning" in st and st["memory_warning"] is None,
          st.get("memory_warning", "missing"))
    meminfo(MEMI, 8, 600)
    w = wait(lambda: call("GET", "/api/state").get("memory_warning"), 15)
    check("MEM-1: memory runs low (8 GB stand-in, 600 MB free): the desk gets a plain warning",
          w and w["title"] == "Memory is nearly full" and "600 MB of 8.0 GB is free" in w["text"]
          and "so the AI engine keeps running" in w["text"], w)
    render_cards()
    meminfo(MEMI, 8, 3500)
    check("MEM-1: room again: the warning goes", wait(lambda: call("GET", "/api/state").get("memory_warning") is None, 15))
    log1 = read(os.path.join(TMP, "aiosd-1.log"))
    check("MEM-1: the service's log says when memory ran low and when it had room again",
          "memory is low (600 MB free of 8.0 GB)" in log1 and "memory has room again" in log1)

    # CAL-1
    call("POST", "/api/calendar", {"title": "Dentist", "start": int(time.time()) + 86400, "minutes": 30})
    want = os.path.join(HOME, "Documents", "calendar.ics")
    e1 = call("POST", "/api/calendar/export", {"path": want})
    first = read(want) if os.path.exists(want) else ""
    write(want, first + "MY NOTE\n")
    e2 = call("POST", "/api/calendar/export", {"path": want})
    check("CAL-1: export once: saved under the name asked for", e1.get("path") == want and "BEGIN:VCALENDAR" in first
          and e1.get("renamed") is False, e1)
    check("CAL-1: export twice: the first file (with your change) is kept, the new one has its own name",
          read(want).endswith("MY NOTE\n") and e2.get("path") == os.path.join(HOME, "Documents", "calendar (2).ics")
          and e2.get("renamed") is True and "BEGIN:VCALENDAR" in read(e2["path"]), e2)
    e3 = call("POST", "/api/calendar/export", {"path": os.path.join(HOME, "Documents")})
    check("CAL-1: a folder as the place: calendar.ics inside it, still never replaced",
          e3.get("path") == os.path.join(HOME, "Documents", "calendar (3).ics"), e3)

    # FS-3: the AI's write_file and edit_file through the service (scripted tool calls, each card answered Once)
    plan = write(os.path.join(HOME, "Documents", "plan.md"), "# Plan\nold words\n", 0o640)
    t = run_task(seq([["write_file", {"path": "~/Documents/plan.md", "content": "# Plan by the AI\nfirst draft\n"}]]))
    check("FS-3: write_file through the service replaces the file whole and keeps its permissions",
          read(plan) == "# Plan by the AI\nfirst draft\n" and os.stat(plan).st_mode & 0o777 == 0o640, (t.get("status"), read(plan)))
    t = run_task(seq([["edit_file", {"path": "~/Documents/plan.md", "find": "first draft", "replace": "second draft"}]]))
    check("FS-3: edit_file through the service changes the file in one step",
          read(plan) == "# Plan by the AI\nsecond draft\n" and os.stat(plan).st_mode & 0o777 == 0o640, (t.get("status"), read(plan)))
    check("FS-3: ...and leaves no temporary file in the folder",
          not [n for n in os.listdir(os.path.dirname(plan)) if "svareon-write" in n], os.listdir(os.path.dirname(plan)))

    # EN-2: kill the service hard
    eng1 = wait(lambda: engines(LP), 20) or []
    emb1 = wait(lambda: engines(EP), 20) or []
    check("EN-2: one chat engine runs", len(eng1) == 1, eng1)
    check("EN-2: its pid file names it", read(os.path.join(DATA, f"engine-{LP}.pid")).strip() == str(eng1[0]) if eng1 else False)
    s1.send_signal(signal.SIGKILL)
    s1.wait()
    check("EN-2: the service killed hard (SIGKILL): no engine is left behind",
          wait(lambda: not engines(LP) and not engines(EP), 5), (engines(LP), engines(EP)))

    # EN-2: an engine left from before (as v0.8.1 would leave it) is stopped when the service starts again
    stray = subprocess.Popen([os.path.join(SRC, "tests/fake_llama.py"), "-m", os.path.join(TMP, "sys/Qwen_Qwen3.5-4B-test.gguf"),
                              "--host", "127.0.0.1", "--port", str(LP)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
    started.append(stray)
    wait(lambda: engines(LP), 10)
    s2 = start_service("2")
    check("service: started again", wait(ready, 90), call("GET", "/api/state").get("model"))
    time.sleep(1.0)
    now_eng = engines(LP)
    check("EN-2: started again with an old engine still there: exactly one engine runs, and it isn't the old one",
          len(now_eng) == 1 and stray.poll() is not None and now_eng[0] != stray.pid, (now_eng, stray.pid, stray.poll()))
    check("EN-2: the service's log says it stopped the old engine",
          f"stopped an engine left from before on port {LP} (pid {stray.pid})" in read(os.path.join(TMP, "aiosd-2.log")))
    s2.send_signal(signal.SIGTERM)
    try:
        s2.wait(timeout=20)
    except subprocess.TimeoutExpired:
        s2.kill()
        s2.wait()
    check("EN-2: the service stopped normally: no engine left either", wait(lambda: not engines(LP) and not engines(EP), 5),
          (engines(LP), engines(EP)))


# ================================================================ Q. the desk's card
def render_cards():
    qml = shutil.which("qml6") or ("/usr/lib/qt6/bin/qml" if os.path.exists("/usr/lib/qt6/bin/qml") else "")
    if not qml:
        check("QML: Qt's qml runner is here", False)
        return
    out = a.out or TMP
    os.makedirs(out, exist_ok=True)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QML_XHR_ALLOW_FILE_READ="1",
               XDG_RUNTIME_DIR=os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
    tokf = write(os.path.join(TMP, "desk-token"), TOK)
    for theme in ("default", "aurora", "helm"):
        png = os.path.join(out, f"sys082-memory-warning-{theme}.png")
        p = subprocess.run([qml, os.path.join(SRC, "taskdesk/main.qml"), "--", f"--api=http://127.0.0.1:{P}",
                            "--token-file=" + tokf, "--size=1280x800", f"--snapshot={png}:5000:desk:{theme}:"],
                           env=env, capture_output=True, text=True, timeout=120, cwd=os.path.join(SRC, "taskdesk"))
        errs = [x for x in p.stderr.splitlines() if re.search(r"(Error|TypeError|ReferenceError|is not defined|Cannot assign|"
                                                              r"Unable to assign|not a type|failed to load)", x)
                and "MemoryWarning" in x]
        check(f"QML: the memory warning card draws in {theme} with no errors",
              "snapshot saved true" in p.stderr + p.stdout and not errs and os.path.getsize(png) > 10000, errs[:4] or p.stderr[-400:])


try:
    if a.phase in ("all", "unit"):
        phase_unit()
    if a.phase in ("all", "service"):
        phase_service()
finally:
    for p in started:
        if p.poll() is None:
            try:
                p.kill()
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
    for port in (LP, EP, P + 5, P + 6, P + 7):
        for pid in engines(port):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    shutil.rmtree(TMP, ignore_errors=True)
print(f"RESULT {sum(res)}/{len(res)} passed")
sys.exit(0 if res and all(res) else 1)
