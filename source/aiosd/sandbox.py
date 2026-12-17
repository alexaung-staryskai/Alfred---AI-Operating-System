"""Command sandbox for commands the AI runs (bubblewrap).

A command the user approves runs in a box that only holds what the task was granted:
  * the system (/usr, /etc, /opt) read-only, nothing else of the real disk
  * an empty home folder, so ~/.ssh, keyrings, browser profiles and the AI's own
    data are simply not there
  * the folders the task was granted, read-only or writable as granted
  * no network unless the user allowed it on the card; with network it still has a network of its own, connected
    to the outside through pasta (netbox.py), so this computer's own local services (127.0.0.1) are out of reach
  * a time limit and a memory limit
  * no way to gain privileges (no sudo inside the box)

Licensed under the Apache License, Version 2.0.
"""
import os
import shutil
import sys

BWRAP = shutil.which("bwrap") or "/usr/bin/bwrap"
NETBOX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "netbox.py")
PASTA = shutil.which("pasta") or "/usr/bin/pasta"     # package passt


def net_ready():
    """A box with network needs pasta. Without it, a command with network on doesn't run at all."""
    return os.path.isfile(PASTA) and os.access(PASTA, os.X_OK)


def available():
    return os.path.isfile(BWRAP) and os.access(BWRAP, os.X_OK)


def _hide(paths):
    """Bind options that cover protected paths again, after the granted folders are bound: a grant of a parent
    folder (say the home folder) must not open ~/.ssh or the AI's own data."""
    out = []
    for p in paths:
        if os.path.isdir(p) and not os.path.islink(p):
            out += ["--tmpfs", p]
        elif os.path.isfile(p):
            out += ["--ro-bind", "/dev/null", p]
    return out


def build(cmd, home, rw=(), ro=(), network=False, mem_mb=1024, cpu_s=300, cwd=None, hide=(), test_ports=()):
    """Return the argv that runs `cmd` inside the box. `test_ports` is for aiosd's own tests only: their stand-in
    web server on this computer's loopback stays reachable from a box with network."""
    a = [BWRAP, "--die-with-parent", "--new-session", "--unshare-pid", "--unshare-ipc",
         "--unshare-uts", "--unshare-cgroup-try", "--hostname", "aios-sandbox",
         "--unshare-net"]      # always: with network on, netbox.py connects this empty network to the outside
    for d in ("/usr", "/etc", "/opt"):
        if os.path.isdir(d):
            a += ["--ro-bind", d, d]
    for link, target in (("/bin", "usr/bin"), ("/sbin", "usr/sbin"), ("/lib", "usr/lib"),
                         ("/lib64", "usr/lib64"), ("/lib32", "usr/lib32")):
        if os.path.islink(link):
            a += ["--symlink", target, link]
        elif os.path.isdir(link):
            a += ["--ro-bind", link, link]
    a += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run",
          "--tmpfs", "/var", "--dir", "/var/tmp", "--tmpfs", "/home", "--tmpfs", "/mnt", "--tmpfs", "/media",
          "--dir", home]
    for p in ro:
        if os.path.exists(p):
            a += ["--ro-bind", p, p]
    for p in rw:
        if os.path.exists(p):
            a += ["--bind", p, p]
    granted = [os.path.realpath(x) for x in list(ro) + list(rw)]
    a += _hide([h for h in hide if any(h == g or h.startswith(g.rstrip("/") + "/") for g in granted)])
    a += ["--setenv", "HOME", home, "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
          "--unsetenv", "WAYLAND_DISPLAY", "--unsetenv", "DISPLAY", "--unsetenv", "DBUS_SESSION_BUS_ADDRESS",
          "--unsetenv", "XDG_RUNTIME_DIR", "--unsetenv", "AIOS_TOKEN", "--chdir", cwd or home]
    limits = ["prlimit", f"--as={int(mem_mb) * 1024 * 1024}", f"--cpu={int(cpu_s)}", "--core=0", "--"]
    if not shutil.which("prlimit"):
        limits = []
    argv = a + ["--"] + limits + ["/bin/bash", "--noprofile", "--norc", "-c", cmd]
    if network:
        # netbox.py starts the box, connects its network through pasta with this computer's loopback out of reach,
        # and only then lets the command run; with pasta missing it refuses with a plain message.
        tp = [x for p in test_ports for x in ("--test-port", str(int(p)))]
        argv = [sys.executable, "-I", NETBOX, "--pasta", PASTA] + tp + ["--"] + argv
    return argv


def build_look(cmd, home, hide=(), ro=(), mem_mb=512, cpu_s=120, processes=False, host_net=False, audio_sock=None):
    """A box for read-only checks (df, lsblk, journalctl ...): the whole system is visible read-only so the answers
    are true, but every home folder, the AI's own data and the desktop session are hidden, nothing can be written
    outside a scratch /tmp, and there is no network. It has its own process space, so /proc/<pid>/root of a
    real process can't be used to reach hidden files; `processes=True` (a lone ps, pgrep, top ... that reads no
    files) shares the real one so the list of programs is true.
    `host_net=True` (a network check: ip, ss, ping, nmcli, resolvectl) shares the real network, so the check sees the
    real adapters and connection instead of an empty box; it still changes nothing. `audio_sock` (wpctl status) is the
    sound server's socket, shown read-only so the check can list the real sound devices."""
    a = [BWRAP, "--die-with-parent", "--new-session", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try"]
    if not host_net:
        a.append("--unshare-net")
    if not processes:
        a.append("--unshare-pid")
    a += ["--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
          "--tmpfs", "/home", "--tmpfs", "/root", "--tmpfs", "/run/user", "--dir", home]
    # USB drives, data disks and other mounted folders stay hidden unless you allowed one (bound back below)
    for d in ("/mnt", "/media", "/srv", "/var/tmp"):
        if os.path.isdir(d):
            a += ["--tmpfs", d]
    for p in ro:
        if os.path.exists(p):
            a += ["--ro-bind", p, p]
    a += _hide(hide)
    a += ["--setenv", "HOME", home, "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
          "--unsetenv", "WAYLAND_DISPLAY", "--unsetenv", "DISPLAY", "--unsetenv", "DBUS_SESSION_BUS_ADDRESS",
          "--unsetenv", "XDG_RUNTIME_DIR", "--unsetenv", "AIOS_TOKEN", "--chdir", home]
    if audio_sock and os.path.exists(audio_sock):
        # Only the sound server's socket, in a run folder of its own (the rest of /run/user stays hidden).
        rdir = os.path.dirname(audio_sock)
        a += ["--dir", rdir, "--ro-bind", audio_sock, audio_sock, "--setenv", "XDG_RUNTIME_DIR", rdir]
    # A read-only check never starts a program that a repository's own settings name (fsmonitor, diff and
    # pager programs), whatever the repository says.
    git_env = [("core.fsmonitor", "false"), ("core.pager", "cat"), ("core.hooksPath", "/dev/null"),
               ("pager.diff", "false"), ("pager.log", "false"), ("pager.show", "false"), ("pager.status", "false")]
    a += ["--setenv", "GIT_CONFIG_COUNT", str(len(git_env)), "--setenv", "GIT_CONFIG_NOSYSTEM", "1",
          "--setenv", "GIT_PAGER", "cat", "--unsetenv", "GIT_EXTERNAL_DIFF"]
    for i, (k, v) in enumerate(git_env):
        a += ["--setenv", f"GIT_CONFIG_KEY_{i}", k, "--setenv", f"GIT_CONFIG_VALUE_{i}", v]
    limits = ["prlimit", f"--as={int(mem_mb) * 1024 * 1024}", f"--cpu={int(cpu_s)}", "--core=0", "--"]
    if not shutil.which("prlimit"):
        limits = []
    return a + ["--"] + limits + ["/bin/bash", "--noprofile", "--norc", "-c", cmd]


def describe(rw=(), ro=(), network=False, mem_mb=1024, timeout_s=120):
    lines = ["Runs in a sandbox:"]
    lines.append("  can change: " + (", ".join(rw) if rw else "nothing (no writable folders)"))
    if ro:
        lines.append("  can read: " + ", ".join(ro))
    lines.append("  network: " + (("allowed (not this computer's own services)" if net_ready()
                                     else "allowed, but the network helper pasta is missing, so it won't run")
                                    if network else "off"))
    lines.append(f"  limits: {timeout_s // 60 or 1} min, {mem_mb} MB memory")
    lines.append("  your other files, passwords and browser data are not visible")
    return "\n".join(lines)
