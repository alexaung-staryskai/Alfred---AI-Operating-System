"""Network for a sandboxed command, without the computer's own local services (v0.8.2).

A command box (sandbox.py) always gets a network namespace of its own. When the person allowed network on the card,
this helper starts the box (bubblewrap), connects its empty network to the outside through pasta (package passt) and
only then lets the command run. pasta is started with every port forward off and without mapping the gateway to the
host, so 127.0.0.1 inside the box is the box's own loopback: the AI engine, the API, the browser's control port and
other services listening on the computer's loopback can't be reached from the box. Name lookups go to one address that
pasta answers by passing the query on to the computer's own resolver.

If pasta is missing or can't connect the box, the command doesn't run (it never falls back to the shared network).

    python3 -I netbox.py [--pasta PATH] [--test-port N] -- bwrap ARGS...

Licensed under the Apache License, Version 2.0.
"""
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

# The address the box sends name lookups to; pasta passes them on to the computer's resolver. Link-local, never a
# real server.
DNS_ADDR = "169.254.53.53"
NO_PASTA = ("Network for this command needs the network helper pasta (package passt), and it is missing. "
            "The command did not run. Network stays off rather than sharing this computer's own network.")
NO_LINK = "The command did not run: its private network couldn't be connected ({why}). Nothing was shared with this computer's network."


def pasta_bin():
    return shutil.which("pasta") or "/usr/bin/pasta"


def pasta_ok(path=None):
    p = path or pasta_bin()
    return os.path.isfile(p) and os.access(p, os.X_OK)


def pasta_args(pasta, netns, userns, pidfile, test_ports=()):
    """pasta joins the box's network with no way back to this computer: no port forwards in either direction (the
    default would forward every port listening here into the box) and the gateway address is not mapped to this
    computer's loopback. `netns` and `userns` are paths of the box's network namespace and of the user namespace
    that owns it."""
    # test_ports: only aiosd's own tests, for their stand-in web server on this computer (never set otherwise)
    tcp_ns = ",".join(str(int(x)) for x in test_ports) or "none"
    a = [pasta, "--config-net", "--quiet", "--no-map-gw",
         "--tcp-ports", "none", "--udp-ports", "none", "--tcp-ns", tcp_ns, "--udp-ns", "none",
         "--dns-forward", DNS_ADDR, "--pid", pidfile]
    if os.geteuid() == 0:
        # only in the build machine's tests: pasta would switch to nobody and lose the box; the netns path is our fd
        # there (see _netns_path), which pasta can't watch, so netbox stops pasta itself when the box ends
        a += ["--runas", "0", "--no-netns-quit"]
    # userns None: the network belongs to the user namespace pasta is already in (a box started by root)
    return a + (["--userns", userns] if userns else ["--netns-only"]) + ["--netns", netns]


def _netns_path(pid, fd):
    """The path pasta gets for the box's network. pasta looks at it once a second and quits when it is gone, so it
    must stay valid exactly while the box runs: the box's own /proc/PID/ns/net. A /proc/self/fd/N path (v0.8.2) is
    gone as soon as pasta runs on its own, so pasta quit about a second after the box started and every name lookup
    after that failed. Only root (the build machine's tests, where pasta drops its rights before it opens the path)
    keeps the fd path; netbox stops that pasta itself (`--no-netns-quit` in pasta_args)."""
    return f"/proc/self/fd/{fd}" if os.geteuid() == 0 else f"/proc/{int(pid)}/ns/net"


def _owner_userns(netns_fd):
    """The user namespace that owns a network namespace (NS_GET_USERNS). The box's own process may sit in a user
    namespace nested below it, which can't configure the network."""
    import fcntl
    return fcntl.ioctl(netns_fd, 0xb701)


def _servers(path):
    out, search = [], ""
    try:
        for l in open(path, encoding="utf-8", errors="replace"):
            w = l.split()
            if len(w) > 1 and w[0] == "nameserver":
                out.append(w[1])
            elif len(w) > 1 and w[0] in ("search", "domain") and not search and w[1:] != ["."]:   # "." = none
                search = " ".join(w[1:])[:250]
    except OSError:
        pass
    return out, search


def _loopback(addr):
    return addr.startswith("127.") or addr in ("::1", "0.0.0.0", "::") or addr.startswith("::ffff:127.")


def _ipv4(addr):
    return addr.count(".") == 3 and ":" not in addr


def resolv_conf(paths=("/etc/resolv.conf", "/run/systemd/resolve/resolv.conf")):
    """The box's resolv.conf. It never names this computer's loopback (systemd-resolved's 127.0.0.53 can't be reached
    from the box anyway).

    pasta, started with --dns-forward, reads this computer's own /etc/resolv.conf (`paths[0]`): when it names a name
    server that isn't on the loopback (NetworkManager writes the DHCP one there, as on Svareon), pasta passes the
    box's queries to DNS_ADDR on to that server, and it also answers every reply from that server as DNS_ADDR. So the
    box must ask DNS_ADDR alone: a query sent straight to that server gets its answer from the wrong address, the
    box's resolver throws it away and the lookup fails with "Temporary failure in name resolution" (v0.8.2 bug).
    When this computer's resolv.conf names only the loopback (systemd-resolved), pasta has nowhere to forward to, so
    the box asks the real name servers behind it instead, the same ones this computer uses."""
    host, search = _servers(paths[0])
    if any(_ipv4(x) and not _loopback(x) for x in host):
        lines = [f"nameserver {DNS_ADDR}"]
    else:
        real = [x for x in host if not _loopback(x)]
        for path in paths[1:]:
            if real:
                break
            ns, se = _servers(path)
            search = search or se
            real = [x for x in ns if not _loopback(x)]
        lines = [f"nameserver {x}" for x in real[:3]] or [f"nameserver {DNS_ADDR}"]
    if search:
        lines.append("search " + search)
    return "\n".join(lines) + "\n"


def _resolv_target():
    """Where resolv.conf lives inside the box: /etc/resolv.conf, or the file it points to when that is under /run
    (systemd-resolved), which the box has as an empty tmpfs."""
    try:
        real = os.path.realpath("/etc/resolv.conf")
        if real != "/etc/resolv.conf" and real.startswith("/run/"):
            return real
    except OSError:
        pass
    return "/etc/resolv.conf"


def _read_info(fd, timeout):
    buf, end = b"", time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], max(0.0, end - time.time()))
        if not r:
            break
        chunk = os.read(fd, 4096)
        if not chunk:
            break
        buf += chunk
        try:
            return json.loads(buf.decode())
        except ValueError:
            continue
    return None


def run(bwrap_argv, pasta=None, timeout=15, test_ports=()):
    pasta = pasta or pasta_bin()
    if not pasta_ok(pasta):
        print(NO_PASTA, file=sys.stderr, flush=True)
        return 126
    info_r, info_w = os.pipe()
    block_r, block_w = os.pipe()
    data_r, data_w = os.pipe()
    os.write(data_w, resolv_conf().encode())
    os.close(data_w)
    # the resolv.conf bind goes last among the box's options, after the system folders are bound
    rest = list(bwrap_argv[1:])
    cut = rest.index("--") if "--" in rest else len(rest)
    argv = ([bwrap_argv[0], "--info-fd", str(info_w), "--block-fd", str(block_r)] + rest[:cut]
            + ["--ro-bind-data", str(data_r), _resolv_target()] + rest[cut:])
    keep = [info_w, block_r, data_r]
    p = subprocess.Popen(argv, pass_fds=keep)
    for fd in keep:
        os.close(fd)

    def stop(*_):
        try:
            p.terminate()
        except OSError:
            pass
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, stop)
    info = _read_info(info_r, timeout) or {}
    os.close(info_r)
    pid = info.get("child-pid")
    tmp = tempfile.mkdtemp(prefix="aios-netbox-")
    pidfile = os.path.join(tmp, "pasta.pid")
    why = ""
    fds = []
    if not pid:
        why = "the box didn't start"
    else:
        try:
            fds.append(os.open(f"/proc/{int(pid)}/ns/net", os.O_RDONLY | os.O_CLOEXEC))
            fds.append(_owner_userns(fds[0]))
            same = os.fstat(fds[1]).st_ino == os.stat("/proc/self/ns/user").st_ino
            r = subprocess.run(pasta_args(pasta, _netns_path(pid, fds[0]), None if same else f"/proc/self/fd/{fds[1]}", pidfile,
                                          test_ports),
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               timeout=timeout, pass_fds=fds)
            if r.returncode != 0:
                why = "pasta: " + (r.stderr.decode(errors="replace").strip().splitlines() or ["failed"])[-1][:200]
            elif os.stat(_netns_path(pid, fds[0])).st_ino != os.fstat(fds[0]).st_ino:
                why = "the box's network changed while it was being connected"
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            why = f"pasta: {e}"
    for fd in fds:
        os.close(fd)
    if why:
        # Fail closed: the box is killed while its command still waits, and the wait is never released.
        print(NO_LINK.format(why=why), file=sys.stderr, flush=True)
        for target in ([pid] if pid else []):
            try:
                os.kill(int(target), signal.SIGKILL)
            except (OSError, ValueError):
                pass
        p.kill()
        p.wait()
        os.close(block_w)
        _stop_pasta(pidfile, tmp)
        return 126
    os.write(block_w, b"1")
    os.close(block_w)
    rc = p.wait()
    _stop_pasta(pidfile, tmp)
    return rc


def _stop_pasta(pidfile, tmp):
    """pasta also quits by itself once the box's network is gone; this makes sure of it."""
    try:
        pid = int(open(pidfile).read().strip())
        os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            time.sleep(0.1)
            os.kill(pid, 0)
        os.kill(pid, signal.SIGKILL)
    except (OSError, ValueError):
        pass
    shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    pasta, ports = None, []
    while argv[:1] in (["--pasta"], ["--test-port"]) and len(argv) > 1:
        if argv[0] == "--pasta":
            pasta = argv[1]
        else:
            ports.append(int(argv[1]))
        argv = argv[2:]
    if argv[:1] != ["--"] or len(argv) < 2:
        print("usage: netbox.py [--pasta PATH] [--test-port N] -- bwrap ARGS...", file=sys.stderr)
        return 2
    return run(argv[1:], pasta, test_ports=ports)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
