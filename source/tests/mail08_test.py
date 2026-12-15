#!/usr/bin/env python3
"""v0.8 Thunderbird tests: "make sure Thunderbird has no issues in v0.8".

Three parts (tests/run-mail08-test.sh runs all three):
  --phase unit    no service: plain failure words, briefings never install (BR-1), Thunderbird found running, the
                  add-on's on/off state, profile folders, Flathub ESR/Release choice with a fake flatpak, the ARM64
                  Snap Store helper with fake apt and snap (the no-snap pin is never lost), the pins with the real apt,
                  the Flathub check script, the image files (Firefox default, portal, AppArmor bwrap, /snap/bin).
  --phase amd64   the service as an Intel/AMD computer: Get Thunderbird from Flathub, failed cards, a failed install
                  closing itself, the Mail page's states, the add-on's folder, slow and partial searches, files on
                  drafts, briefings that never offer installs, and moving from the old Flathub name.
  --phase arm64   the service as ARM64: Get Thunderbird from the Snap Store, the password box closed, the snap profile.

Prints "RESULT n/m passed" and exits non-zero when anything fails. Nothing reaches the internet.
Licensed under the Apache License, Version 2.0.
"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

ap = argparse.ArgumentParser()
ap.add_argument("--phase", required=True, choices=["unit", "amd64", "arm64"])
ap.add_argument("--src", required=True)
ap.add_argument("--base", default="")
ap.add_argument("--home", default="")
ap.add_argument("--tmp", required=True)
ap.add_argument("--pid", default="")
ap.add_argument("--results", default="")
a = ap.parse_args()
SRC, PHASE = os.path.abspath(a.src), a.phase
TOKEN = os.environ.get("AIOS_TOKEN", "")
SCALE = max(1.0, float(os.environ.get("AIOS_TEST_TIMEOUT_SCALE") or 1))
sys.path.insert(0, os.path.join(SRC, "aiosd"))
res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} [{PHASE}] {name}" + (f" -- {str(detail)[:500]}" if detail and not ok else ""), flush=True)


def finish():
    line = f"RESULT {sum(res)}/{len(res)} passed"
    print(line)
    if a.results:
        with open(os.path.join(a.results, f"results-{PHASE}"), "w") as f:
            f.write(line + "\n")
    sys.exit(0 if all(res) else 1)


def write(p, text, mode=0o644):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    os.chmod(p, mode)


def read(p):
    try:
        with open(p) as f:
            return f.read()
    except OSError:
        return ""


def fake_proc(d, pid, age, comm="thunderbird", argv0="/app/thunderbird/thunderbird"):
    """A /proc/<pid> entry for tbapp.running() (AIOS_PROC): a Thunderbird that started age seconds ago."""
    up = float(open("/proc/uptime").read().split()[0])
    hz = os.sysconf("SC_CLK_TCK")
    start = int(max(0.0, up - age) * hz)
    write(os.path.join(d, str(pid), "comm"), comm + "\n")
    with open(os.path.join(d, str(pid), "cmdline"), "wb") as f:
        f.write(argv0.encode() + b"\0-P\0")
    fields = ["S"] + ["0"] * 18 + [str(start)] + ["0"] * 10
    write(os.path.join(d, str(pid), "stat"), f"{pid} ({comm}) " + " ".join(fields) + "\n")


def profile_at(root, name="abcd.default-release"):
    write(os.path.join(root, "profiles.ini"), f"[Install4F96D1932A9F858E]\nDefault={name}\nLocked=1\n\n"
          f"[Profile0]\nName=default-release\nIsRelative=1\nPath={name}\n")
    os.makedirs(os.path.join(root, name), exist_ok=True)
    return os.path.join(root, name)


# ====================================================================================================== unit
def unit():
    T = os.path.abspath(a.tmp)
    shutil.rmtree(T, ignore_errors=True)
    os.makedirs(T)
    OUTER = os.path.dirname(T)                  # run-mail08-test.sh's folder: fake flatpak in bin/, its state in fp/
    os.environ["AIOS_TEST_MODE"] = "1"
    os.environ["HOME"] = os.path.join(T, "home")
    os.makedirs(os.environ["HOME"])
    import failplain
    import mailapps
    import mailbridge
    import tbapp

    print("--- plain words on failed cards (idea 4)")
    raw = "error: Unable to load summary from remote flathub: Could not resolve hostname dl.flathub.org\n(exit code 1)"
    c = failplain.failed_card(raw, "Installing GIMP")
    first = failplain.first_line(c)
    check("a failed install's card starts with plain words, not the command's output", first.startswith("Svareon couldn't reach")
          and "exit code" not in first and "error:" not in first, first)
    check("the card says what to do, and keeps the raw output under Details", "What you can do: Check the network" in c
          and "Details:\n```" in c and "Could not resolve hostname" in c, c)
    for raw2, want in (("E: Could not get lock /var/lib/dpkg/lock-frontend", "Another install"),
                       ("Error: No space left on device", "enough free disk space"),
                       ("error: No remote refs found for ‘org.x.Y’", "no app by that name"),
                       ("mount: /mnt/data: target is busy.", "disk is in use"),
                       ("something odd happened\n(exit code 3)", "Installing GIMP didn't finish.")):
        f = failplain.first_line(failplain.failed_card(raw2, "Installing GIMP"))
        check(f"plain words for: {raw2.splitlines()[0][:40]}", want in f and "exit code" not in f, f)
    check("install, disk, GPU, OS install, app removal and the Thunderbird move run no model",
          set(failplain.NO_MODEL_KINDS) >= {"install", "storage", "gpu", "install_os", "app_remove", "tbmove"}
          and failplain.NO_MODEL_WORDS == "No model, a fixed step")

    print("--- briefings and routines never offer installs (BR-1)")

    class FT:
        def __init__(self, title="Find my invoice", meta=None, schedule=None, trigger=None, label="", skills=()):
            self.title, self.meta, self.schedule, self.trigger, self.run_label = title, meta or {}, schedule, trigger, label
            self.used = {"skills": set(skills)}
            self.steps = []

        def unattended(self):
            return (self.run_label.startswith("Run ") and "by you" not in self.run_label) or self.run_label.startswith("Rerun:")

        def step(self, s):
            self.steps.append(s)
    check("your own request is attended", not tbapp.unattended(FT()))
    check("a repeating task is unattended", tbapp.unattended(FT(schedule={"every": "day", "at": "07:00"})))
    check("a file or mail trigger is unattended", tbapp.unattended(FT(trigger={"type": "mail"})))
    check("a routine and a reminder are unattended", tbapp.unattended(FT(meta={"routine": True}))
          and tbapp.unattended(FT(meta={"reminder": "x"})))
    check("a run that started on its own is unattended", tbapp.unattended(FT(label="Run 3 at 07:00")))
    check("a morning briefing (by title or by its skill) is unattended", tbapp.unattended(FT(title="Morning briefing"))
          and tbapp.unattended(FT(skills=["daily-brief"])))
    t = FT(title="Morning briefing")
    line = tbapp.not_set_up(t, "thunderbird", "Thunderbird")
    check("it says Thunderbird isn't set up, in one line that points to the Mail page",
          line == "Mail: Thunderbird isn't set up. Get it on the Mail page in Tools and connections." and t.steps == [line], line)

    print("--- is Thunderbird running? (Mail page, fix part 10)")
    proc = os.path.join(T, "proc")
    os.environ["AIOS_PROC"] = proc
    os.makedirs(proc)
    check("nothing running: None", tbapp.running() is None)
    fake_proc(proc, 4242, 12)
    fake_proc(proc, 4243, 500, comm="python3", argv0="/usr/bin/python3")
    r = tbapp.running()
    check("a Thunderbird that started 12 s ago is seen, with its age", r and r["pid"] == 4242 and 8 <= (r["age"] or 0) <= 20, r)
    fake_proc(proc, 4244, 300, comm="thunderbird-bin")
    r = tbapp.running()
    check("the oldest Thunderbird process counts (the main one)", r and r["pid"] == 4244, r)
    del os.environ["AIOS_PROC"]
    # a real process whose program file is named thunderbird (as the real one is), seen in the real /proc
    tbfile = os.path.join(T, "bin", "thunderbird")
    write(tbfile, "#!/usr/bin/python3\nimport time\ntime.sleep(30)\n", 0o755)
    p = subprocess.Popen([tbfile], start_new_session=True)
    try:
        r = None
        for _ in range(40):
            r = tbapp.running()
            if r and r["pid"] == p.pid:
                break
            time.sleep(0.1)
        check("a real process named thunderbird is found in /proc", r and r["pid"] == p.pid and r["age"] is not None, r)
    finally:
        p.kill()
        p.wait()

    print("--- the add-on's state in Thunderbird's own file")
    prof = os.path.join(T, "prof")
    os.makedirs(os.path.join(prof, "extensions"))
    check("no add-on file: missing", tbapp.addon_state(prof) == "missing")
    write(os.path.join(prof, "extensions", tbapp.ADDON_ID + ".xpi"), "x")
    check("file there, Thunderbird hasn't started since: not_loaded", tbapp.addon_state(prof) == "not_loaded")
    write(os.path.join(prof, "extensions.json"), json.dumps({"addons": [{"id": tbapp.ADDON_ID, "active": False, "userDisabled": True}]}))
    check("turned off in Add-ons and Themes: off", tbapp.addon_state(prof) == "off")
    write(os.path.join(prof, "extensions.json"), json.dumps({"addons": [{"id": tbapp.ADDON_ID, "active": True, "userDisabled": False}]}))
    check("turned on: on", tbapp.addon_state(prof) == "on")
    check("the steps to turn it on name Add-ons and Themes and Svareon mail bridge",
          any("Add-ons and Themes" in s for s in tbapp.TURN_ON_STEPS) and any("Svareon mail bridge" in s for s in tbapp.TURN_ON_STEPS))

    print("--- profile folders: the add-on goes where this Thunderbird keeps its profile")
    H = os.environ["HOME"]
    check("Flatpak ESR profile folder", tbapp.profile_root({"kind": "flatpak", "ref": "org.mozilla.thunderbird_esr"}, H)
          == os.path.join(H, ".var/app/org.mozilla.thunderbird_esr/.thunderbird"))
    check("snap profile folder", tbapp.profile_root({"kind": "snap", "ref": "thunderbird"}, H) ==
          os.path.join(H, "snap/thunderbird/common/.thunderbird"))
    check(".deb profile folder", tbapp.profile_root({"kind": "deb", "ref": ""}, H) == os.path.join(H, ".thunderbird"))
    for root in mailapps.profile_roots(H):
        check(f"every profile folder is closed to the AI: {root[len(H):]}", any(root.startswith(os.path.join(H, m)) for m in mailapps.MAIL_FOLDERS))
    mb = mailbridge.MailBridge(os.path.join(T, "secrets"), H, 7700)
    old = profile_at(os.path.join(H, ".thunderbird"), "old.default")       # a leftover .deb profile
    snapp = profile_at(os.path.join(H, "snap/thunderbird/common/.thunderbird"))
    r = mb.install(tbapp.profile_root({"kind": "snap", "ref": "thunderbird"}, H))
    check("the add-on goes into the snap profile, not a leftover one", os.path.isfile(os.path.join(snapp, "extensions", tbapp.ADDON_ID + ".xpi"))
          and not os.path.exists(os.path.join(old, "extensions")) and mb.addon_profile() == snapp, r)
    fp = profile_at(os.path.join(H, ".var/app/org.mozilla.thunderbird_esr/.thunderbird"))
    mb.install(tbapp.profile_root({"kind": "flatpak", "ref": "org.mozilla.thunderbird_esr"}, H))
    check("the add-on goes into the Flatpak ESR profile", os.path.isfile(os.path.join(fp, "extensions", tbapp.ADDON_ID + ".xpi")))
    mb.moved_profile(os.path.join(H, ".var/app/org.mozilla.thunderbird_esr/.thunderbird"), os.path.join(H, "elsewhere"))
    check("after a move the add-on's folder follows", mb.addon_profile() == os.path.join(H, "elsewhere", "abcd.default-release"),
          mb.addon_profile())

    print("--- /snap/bin on the service's PATH (BR-1)")
    env = {"PATH": "/usr/bin:/bin"}
    tbapp.ensure_snap_path(env)
    check("/snap/bin is added at the end", env["PATH"] == "/usr/bin:/bin:/snap/bin", env)
    tbapp.ensure_snap_path(env)
    check("and only once", env["PATH"].count("/snap/bin") == 1)
    aios_session = read(os.path.join(SRC, "overlay/opt/aios/bin/aios-session"))
    check("the session puts /snap/bin on the PATH before it starts the service",
          "/snap/bin" in aios_session and aios_session.index("/snap/bin") < aios_session.index("aiosd"))

    print("--- Get Thunderbird from Flathub: ESR first, Release only if Flathub lacks ESR, never the old name")
    fpbin = os.path.join(OUTER, "bin")
    os.environ["PATH"] = fpbin + os.pathsep + os.environ.get("PATH", "")
    FP = os.path.join(OUTER, "fp")
    os.makedirs(os.path.join(FP, "installed"), exist_ok=True)

    class IT:
        def __init__(self):
            self.steps, self.pgids, self.cancelled, self.meta = [], [], False, {}

        def step(self, s):
            self.steps.append(s)

    def hub(*refs, down=False):
        write(os.path.join(FP, "flathub.txt"), "\n".join(refs) + "\n")
        if down:
            write(os.path.join(FP, "down"), "")
        elif os.path.exists(os.path.join(FP, "down")):
            os.remove(os.path.join(FP, "down"))
        for f in os.listdir(os.path.join(FP, "installed")):
            os.remove(os.path.join(FP, "installed", f))
        write(os.path.join(FP, "flatpak.log"), "")

    def fplog():
        return read(os.path.join(FP, "flatpak.log"))

    hub("org.mozilla.thunderbird_esr", "org.mozilla.thunderbird", "org.mozilla.Thunderbird")
    it = IT()
    got = tbapp.get_flatpak(it, "esr")
    check("ESR is picked when Flathub has it", got == "org.mozilla.thunderbird_esr"
          and "install -y --user --noninteractive flathub org.mozilla.thunderbird_esr" in fplog(), fplog())
    check("Flathub is asked first (remote-info), so an install that can't work never starts",
          fplog().index("remote-info") < fplog().index("install -y"))
    hub("org.mozilla.thunderbird", "org.mozilla.Thunderbird")
    it = IT()
    got = tbapp.get_flatpak(it, "esr")
    check("no ESR on Flathub: Release is taken, and the task says so", got == "org.mozilla.thunderbird"
          and any("no Thunderbird ESR" in s for s in it.steps), it.steps)
    hub("org.mozilla.thunderbird_esr", "org.mozilla.thunderbird")
    check("Release is taken first when you pick Release", tbapp.get_flatpak(IT(), "release") == "org.mozilla.thunderbird")
    hub("org.mozilla.Thunderbird")
    try:
        tbapp.get_flatpak(IT(), "esr")
        e = None
    except tbapp.InstallError as x:
        e = x
    check("Flathub with only the old name: nothing installed, plain words, and the old name is never installed",
          e and e.plain.startswith("Flathub has no Thunderbird") and "org.mozilla.Thunderbird" not in
          [ln.split()[-1] for ln in fplog().splitlines() if ln.startswith("install")], (e and e.plain, fplog()))
    hub("org.mozilla.thunderbird_esr", down=True)
    try:
        tbapp.get_flatpak(IT(), "esr")
        e = None
    except tbapp.InstallError as x:
        e = x
    check("Flathub unreachable: plain words, the raw output kept for Details", e and e.plain ==
          "Svareon couldn't reach Flathub. Nothing was installed." and "Could not resolve" in e.raw and "install -y" not in fplog(),
          e and (e.plain, e.raw))
    hub()

    print("--- ARM64 route A: the Snap Store helper never leaves snapd unpinned")
    helper = os.path.join(SRC, "overlay/opt/aios/bin/aios-thunderbird-snap")
    R = os.path.join(T, "root")
    FB = os.path.join(T, "fakebin")
    LOG = os.path.join(T, "tools.log")

    def fake_tools(apt_fail="", snap_fail=False, leak=False, snapd=False):
        shutil.rmtree(FB, ignore_errors=True)
        os.makedirs(FB)
        pre = os.path.join(R, "etc/apt/preferences.d")
        write(os.path.join(FB, "apt-get"), f"""#!/bin/bash
echo "apt-get $* allow=$([ -f {pre}/00-svareon-allow-snapd ] && echo yes || echo no) pin=$([ -f {pre}/no-snap ] && echo yes || echo no)" >> {LOG}
[ "$1" = update ] && [ "{apt_fail}" = update ] && exit 100
if [ "$1" = install ]; then
  [ "{apt_fail}" = install ] && exit 100
  printf '#!/bin/bash\\n{FB}/snap-impl "$@"\\n' > {FB}/snap; chmod +x {FB}/snap
fi
exit 0
""", 0o755)
        write(os.path.join(FB, "apt-cache"), f"""#!/bin/bash
echo "apt-cache $*" >> {LOG}
echo "$2:"; echo "  Installed: (none)"
{"echo '  Candidate: 1:1snap1-0ubuntu5'" if leak else "echo '  Candidate: (none)'"}
""", 0o755)
        write(os.path.join(FB, "snap-impl"), f"""#!/bin/bash
echo "snap $*" >> {LOG}
case "$1" in
  list) [ -f {T}/snap-tb ] ;;
  install) {"exit 1" if snap_fail else f"touch {T}/snap-tb"} ;;
  *) exit 0 ;;
esac
""", 0o755)
        if snapd:
            write(os.path.join(FB, "snap"), f'#!/bin/bash\n{FB}/snap-impl "$@"\n', 0o755)
        for tool in ("systemctl", "apparmor_parser"):
            write(os.path.join(FB, tool), f'#!/bin/bash\necho "{tool} $*" >> {LOG}\nexit 0\n', 0o755)
        if os.path.exists(os.path.join(T, "snap-tb")):
            os.remove(os.path.join(T, "snap-tb"))
        write(LOG, "")

    def run_helper(arch="arm64", *args):
        e = {"PATH": FB + ":/usr/bin:/bin", "AIOS_TEST_MODE": "1", "AIOS_TB_ROOT": R, "AIOS_TB_ARCH": arch, "HOME": T}
        p = subprocess.run(["bash", helper] + list(args or ["install"]), capture_output=True, text=True, env=e, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def pins():
        pre = os.path.join(R, "etc/apt/preferences.d")
        return (os.path.isfile(os.path.join(pre, "no-snap")), os.path.exists(os.path.join(pre, "00-svareon-allow-snapd")),
                os.path.isfile(os.path.join(pre, "svareon-no-snap-standins")))

    shutil.rmtree(R, ignore_errors=True)
    os.makedirs(os.path.join(R, "etc/apt/preferences.d"))
    os.makedirs(os.path.join(R, "etc/apparmor.d"))
    write(os.path.join(R, "etc/apt/preferences.d/no-snap"), "Package: snapd\nPin: release *\nPin-Priority: -10\n")
    shutil.copy(os.path.join(SRC, "overlay/etc/apparmor.d/bwrap"), os.path.join(R, "etc/apparmor.d/bwrap"))
    pin_sum = hashlib.sha256(open(os.path.join(R, "etc/apt/preferences.d/no-snap"), "rb").read()).hexdigest()
    fake_tools()
    rc, out = run_helper()
    lg = read(LOG)
    check("the helper installs snapd and then the Thunderbird snap on the ESR channel", rc == 0 and "DONE" in out
          and "snap install thunderbird --channel=esr/stable" in lg, (rc, out, lg))
    check("apt ran with the narrow allow file in place and the no-snap pin still there",
          "apt-get install -y -q --no-install-recommends snapd allow=yes pin=yes" in lg, lg)
    check("afterwards: the pin is untouched, the allow file is gone, the stand-ins are blocked",
          pins() == (True, False, True) and hashlib.sha256(open(os.path.join(R, "etc/apt/preferences.d/no-snap"), "rb").read()).hexdigest()
          == pin_sum, pins())
    check("the bwrap AppArmor profile is loaded, then snapd started", "apparmor_parser -r" in lg and "systemctl enable --now snapd.socket" in lg, lg)
    check("progress comes as PROGRESS lines in plain words", "PROGRESS 45 Downloading Thunderbird ESR" in out, out)
    for what, kw in (("apt update fails", {"apt_fail": "update"}), ("apt install fails", {"apt_fail": "install"}),
                     ("the Snap Store fails", {"snap_fail": True})):
        fake_tools(**kw)
        rc, out = run_helper()
        check(f"{what}: plain ERROR line, the pin stays and the allow file goes", rc != 0 and "\nERROR " in "\n" + out
              and pins() == (True, False, True), (rc, out, pins()))
    fake_tools(leak=True)
    rc, out = run_helper()
    check("a snap stand-in that isn't blocked stops the helper before any snap install",
          rc != 0 and "stand-in isn't blocked" in out and "snap install" not in read(LOG) and pins()[1] is False, (out, read(LOG)))
    fake_tools(snapd=True)
    write(os.path.join(R, "etc/apt/preferences.d/00-svareon-allow-snapd"), "left from a killed run")
    rc, out = run_helper()
    check("an allow file left by a killed run is removed; with snapd already here apt isn't touched",
          rc == 0 and pins() == (True, False, True) and "apt-get" not in read(LOG), (out, read(LOG)))
    os.remove(os.path.join(R, "etc/apt/preferences.d/no-snap"))
    fake_tools()
    rc, out = run_helper()
    check("a missing no-snap pin is put back", pins()[0] and "Pin-Priority: -10" in read(os.path.join(R, "etc/apt/preferences.d/no-snap")))
    fake_tools()
    rc, out = run_helper("amd64")
    check("on Intel/AMD the helper refuses: Thunderbird comes from Flathub there", rc != 0 and "comes from Flathub" in out
          and read(LOG) == "", out)
    rc, out = run_helper("arm64", "status")
    check("status answers one JSON line", rc == 0 and json.loads(out.strip().splitlines()[-1]).get("pin") is True, out)
    pol = read(os.path.join(SRC, "overlay/usr/share/polkit-1/actions/org.svareon.thunderbird.policy"))
    check("the helper runs only behind the system password box (polkit auth_admin, no stored yes)",
          "<allow_active>auth_admin</allow_active>" in pol and "auth_admin_keep" not in pol
          and "/opt/aios/bin/aios-thunderbird-snap" in pol, pol[-400:])
    sud = read(os.path.join(SRC, "overlay/etc/sudoers.d/aios"))
    check("the helper is not in the password-free sudo list", "aios-thunderbird-snap" not in sud)

    print("--- the pins with the real apt (Ubuntu's package lists, if this computer has them)")
    lists = "/var/lib/apt/lists"
    have = os.path.isdir(lists) and any("_Packages" in f and "ubuntu" in f for f in os.listdir(lists))
    if not have or not shutil.which("apt-cache"):
        print("SKIP [unit] no Ubuntu package lists here; the fake apt above covers the helper")
    else:
        parts = os.path.join(T, "prefs")
        os.makedirs(parts)

        def cand(pkg):
            p = subprocess.run(["apt-cache", "-o", f"Dir::Etc::PreferencesParts={parts}", "-o", "Dir::Etc::Preferences=/dev/null",
                                "policy", pkg], capture_output=True, text=True, timeout=60)
            ln = next((x for x in p.stdout.splitlines() if "Candidate:" in x), "")
            return ln.split("Candidate:")[-1].strip()
        shutil.copy(os.path.join(R, "etc/apt/preferences.d/no-snap"), os.path.join(parts, "no-snap"))
        shutil.copy(os.path.join(SRC, "overlay/etc/apt/preferences.d/svareon-no-snap-standins"), os.path.join(parts, "svareon-no-snap-standins"))
        s0 = cand("snapd")
        check("real apt: with the image's pins, snapd can't be installed", s0 == "(none)", s0)
        stand = {p: cand(p) for p in ("firefox", "thunderbird")}
        check("real apt: Ubuntu's Firefox and Thunderbird snap stand-ins can't be installed",
              all(v in ("(none)", "") for v in stand.values()), stand)
        write(os.path.join(parts, "00-svareon-allow-snapd"), "Package: snapd\nPin: release o=Ubuntu\nPin-Priority: 500\n")
        s1 = cand("snapd")
        stand1 = {p: cand(p) for p in ("firefox", "thunderbird")}
        check("real apt: the helper's allow file lets snapd alone through, the stand-ins stay blocked",
              s1 not in ("(none)", "") and all(v in ("(none)", "") for v in stand1.values()), (s1, stand1))

    print("--- the Flathub check script (run it in the VM)")
    chk = os.path.join(SRC, "overlay/opt/aios/bin/aios-check-flathub")
    ce = dict(os.environ, AIOS_CODE_DIR=os.path.join(SRC, "aiosd"), PATH=fpbin + ":/usr/bin:/bin")
    allrefs = ["org.mozilla.thunderbird_esr", "org.mozilla.thunderbird", "org.mozilla.Thunderbird", "org.mozilla.firefox",
               "org.libreoffice.LibreOffice", "org.gimp.GIMP", "org.videolan.VLC", "org.keepassxc.KeePassXC", "org.inkscape.Inkscape"]
    hub(*allrefs)
    p = subprocess.run([sys.executable, chk], capture_output=True, text=True, env=ce, timeout=120)
    asked = {ln.split()[-1] for ln in fplog().splitlines() if ln.startswith("remote-info")}
    check("it checks every app Svareon offers, Thunderbird's three names among them", p.returncode == 0 and set(allrefs) <= asked
          and "All found." in p.stdout, (p.returncode, p.stdout, asked))
    hub(*[r for r in allrefs if r != "org.gimp.GIMP"])
    p = subprocess.run([sys.executable, chk], capture_output=True, text=True, env=ce, timeout=120)
    check("an app missing from Flathub is named and the exit code is 1", p.returncode == 1 and "MISSING" in p.stdout
          and "org.gimp.GIMP" in p.stdout, p.stdout)
    hub(down=True)
    p = subprocess.run([sys.executable, chk], capture_output=True, text=True, env=ce, timeout=120)
    check("Flathub unreachable: said plainly, exit code 2", p.returncode == 2 and "can't be reached" in p.stdout, p.stdout)
    hub()
    st = os.path.join(SRC, "overlay/opt/aios/bin/aios-mail-selftest")
    check("the mail self-test is in the image, executable, and only reads", os.access(st, os.X_OK)
          and subprocess.run(["sh", "-n", st]).returncode == 0 and " rm " not in read(st) and "apt-get" not in read(st))

    print("--- the image: Firefox the default browser, the desktop portal, the sandbox profile")
    mime = read(os.path.join(SRC, "overlay/etc/xdg/mimeapps.list"))
    dflt = mime.split("[Added Associations]")[0]
    for k in ("x-scheme-handler/http=", "x-scheme-handler/https=", "text/html=", "application/xhtml+xml="):
        line = next((x for x in dflt.splitlines() if x.startswith(k)), "")
        check(f"{k[:-1]} opens in Firefox first", line.split("=", 1)[-1].startswith("org.mozilla.firefox.desktop;"), line)
    check("Markdown opens in Svareon's Markdown editor", "text/markdown=svareon-markdown.desktop;" in dflt)
    portal = read(os.path.join(SRC, "overlay/etc/xdg/xdg-desktop-portal/labwc-portals.conf"))
    check("labwc's portal config picks the GTK portal (links from snap and Flatpak apps)", "[preferred]" in portal and "default=gtk" in portal)
    build = read(os.path.join(SRC, "build/build-iso.sh"))
    check("the image installs xdg-desktop-portal and xdg-desktop-portal-gtk", "xdg-desktop-portal xdg-desktop-portal-gtk" in build)
    check("the image keeps the no-snap pin", "preferences.d/no-snap" in build and "Pin-Priority: -10" in build)
    aa = read(os.path.join(SRC, "overlay/etc/apparmor.d/bwrap"))
    check("AppArmor profile for /usr/bin/bwrap allows user namespaces", "profile bwrap /usr/bin/bwrap" in aa and "userns," in aa)
    sti = read(os.path.join(SRC, "overlay/etc/apt/preferences.d/svareon-no-snap-standins"))
    check("the stand-in pin covers firefox and thunderbird", "firefox" in sti and "thunderbird" in sti and "Pin-Priority: -10" in sti)

    print("--- the add-on: subject and sender first, files on drafts, still never sends")
    js = read(os.path.join(SRC, "thunderbird-addon/background.js"))
    man = json.loads(read(os.path.join(SRC, "thunderbird-addon/manifest.json")))
    check("search looks at subject and sender first, then the full text", "subject" in js and "author" in js and "fullText" in js
          and js.index("partial") < js.rindex("fullText"))
    check("drafts take the files you OK'd (compose.addAttachment)", "addAttachment" in js)
    check("the add-on still has no permission to send", "compose.send" not in man.get("permissions", [])
          and "sendMessage" not in js.replace("compose.sendMessage, and this file never calls it", ""))
    check("the add-on is version 0.8", str(man.get("version", "")).startswith("0.8"))
    qml = read(os.path.join(SRC, "taskdesk/AccessCard.qml"))
    check("the desk's cards have buttons for files on a draft and for the move", '"mail.attach"' in qml and '"mail.move"' in qml)
    mp = read(os.path.join(SRC, "taskdesk/MailPage.qml"))
    check("the Mail page gets Thunderbird with your edition and offers the move", "/api/mail/get" in mp and "edition" in mp
          and "/api/mail/move" in mp and "turn_on" in mp)
    shutil.rmtree(T, ignore_errors=True)


# ====================================================================================================== service
B, HOME = a.base, a.home
DECIDED = set()


def call(method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", "X-AIOS-Token": TOKEN} if headers is None else headers
    req = urllib.request.Request(B + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60 * SCALE) as r:
            b = r.read()
            out = json.loads(b) if b.strip() else {}
            if isinstance(out, dict):
                out.setdefault("_code", r.status)
            return out
    except urllib.error.HTTPError as e:
        try:
            return {"_code": e.code, **json.loads(e.read() or b"{}")}
        except ValueError:
            return {"_code": e.code}


def wait(pred, timeout=40, step=0.25):
    t0 = time.time()
    while time.time() - t0 < timeout * SCALE:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def task(tid):
    return call("GET", f"/api/tasks/{tid}")


def seq(*calls, **extra):
    body = {"prompt": "SCN seq " + base64.b64encode(json.dumps(list(calls)).encode()).decode()}
    body.update(extra)
    return call("POST", "/api/tasks", body)["id"]


def card(tid, timeout=30, kind=None):
    def look():
        t = task(tid)
        r = t.get("request")
        if r and r["id"] not in DECIDED and not r.get("building") and (kind is None or r.get("kind") == kind):
            return r
        if t.get("status") in ("done", "failed", "stopped") and not r:
            return {"_none": True}
        return None
    r = wait(look, timeout)
    return None if (not r or r.get("_none")) else r


def decide(tid, decision, req):
    call("POST", f"/api/tasks/{tid}/decide", {"request": req["id"], "decision": decision})
    DECIDED.add(req["id"])


def settled(tid, timeout=60):
    return wait(lambda: (lambda t: t if t["status"] in ("done", "failed", "stopped") and not t.get("request") else None)(task(tid)), timeout)


def steps(tid):
    return " | ".join(s.get("text", "") if isinstance(s, dict) else str(s) for s in task(tid).get("steps") or [])


def mail():
    return call("GET", "/api/mail")


def tb_log():
    try:
        with open(os.path.join(HOME, "tb-log.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def all_tasks():
    return call("GET", "/api/state").get("tasks", [])


def installs():
    return [t for t in all_tasks() if t.get("kind") == "install"]


TT = os.path.abspath(a.tmp)
FP = os.path.join(TT, "fp")
PROC = os.path.join(TT, f"proc-{PHASE}")


def fplog():
    return read(os.path.join(FP, "flatpak.log"))


def hub(*refs, down=False):
    write(os.path.join(FP, "flathub.txt"), "\n".join(refs) + "\n")
    if down:
        write(os.path.join(FP, "down"), "")
    elif os.path.exists(os.path.join(FP, "down")):
        os.remove(os.path.join(FP, "down"))


def fresh():
    time.sleep(5.5)             # tbapp caches where Thunderbird is for 5 s


def get_tb(edition="esr"):
    r = call("POST", "/api/mail/get", {"confirmed": True, "edition": edition})
    return r, r.get("task")


def failed_card_checks(tid, what, first_want):
    t = settled(tid, 90) or task(tid)
    o = t.get("output", "")
    first = o.splitlines()[0] if o else ""
    check(f"{what}: the card's first line is plain words", t.get("status") == "failed" and first.startswith(first_want)
          and "exit code" not in first and "error:" not in first.lower(), (t.get("status"), o[:400]))
    check(f"{what}: it says what to do and keeps the details", "What you can do:" in o and "Details:" in o, o[:600])
    check(f"{what}: no model is named, because none ran", t.get("model") == "", t.get("model"))
    h = call("GET", f"/api/history/{tid}")
    check(f"{what}: History's Used line says no model ran", "No model, a fixed step" in json.dumps(h), str(h)[:300])
    return t


def amd64():
    print("--- the Mail page before Thunderbird is here")
    v = mail()
    tb = v.get("tb") or {}
    check("state missing; Get Thunderbird comes from Flathub on this computer", tb.get("state") == "missing"
          and v["get"]["route"] == "flatpak" and v["get"]["title"] == "Get Thunderbird from Flathub?", v.get("get"))

    print("--- briefings and routines never offer installs (BR-1)")
    n0 = len(installs())
    t = seq(["mail_search", {"query": "report"}], schedule={"every": "day", "at": "07:00"})
    st = settled(t, 60)
    o = (st or {}).get("output", "")
    check("a repeating task that needs mail says Thunderbird isn't set up, in one line, with no card",
          "Thunderbird isn't set up. Get it on the Mail page in Tools and connections." in steps(t)
          and not DECIDED and "app.get" not in json.dumps(task(t)), (o, steps(t)))
    check("and no install task was started", len(installs()) == n0)
    t = seq(["read_web_page", {"url": "https://example.com/"}], schedule={"every": "day", "at": "07:00"})
    c = card(t, kind="web.read")
    if c:
        decide(t, "once", c)
    settled(t, 60)
    check("a repeating task that needs Firefox says Firefox isn't set up, with no card",
          "Firefox isn't set up" in steps(t) and len(installs()) == n0, steps(t))
    t = seq(["mail_search", {"query": "report"}])
    c = card(t, kind="app.get")
    check("your own request still offers Get Thunderbird on a card, naming Flathub", c and "Flathub" in (c.get("preview") or ""), c)
    if c:
        decide(t, "deny", c)
    settled(t)
    check("saying no starts no install", len(installs()) == n0)

    print("--- Get Thunderbird from Flathub")
    r = call("POST", "/api/mail/get", {"edition": "esr"})
    check("Get Thunderbird needs your press", r.get("_code") == 400, r)
    hub("org.mozilla.thunderbird_esr", "org.mozilla.thunderbird", down=True)
    r, t1 = get_tb()
    check("the Mail page starts one install task", t1 and r.get("installing"), r)
    failed_card_checks(t1, "Flathub unreachable", "Svareon couldn't reach Flathub.")
    check("the old Flathub name was never installed", "org.mozilla.Thunderbird" not in
          [ln.split()[-1] for ln in fplog().splitlines() if ln.startswith("install")], fplog())
    hub("org.mozilla.thunderbird_esr", "org.mozilla.thunderbird")
    r, t2 = get_tb()
    st = settled(t2, 90) or {}
    path = read(os.path.join(FP, "path.txt"))
    check("programs the service starts have the snap folder on their PATH (BR-1)", os.path.join(TT, "snapbin") in path.split(":"), path)
    check("with Flathub back, Thunderbird ESR is installed", st.get("status") == "done" and
          "install -y --user --noninteractive flathub org.mozilla.thunderbird_esr" in fplog(), (st.get("output"), fplog()))
    check("after the install, the AI's sandbox is checked", "sandbox still works" in steps(t2), steps(t2))
    check("the earlier failed install task closed by itself", task(t1).get("closed") and "installed now" in steps(t1), steps(t1))
    fresh()
    v = mail()
    check("the Mail page: Thunderbird ESR from Flathub is here, the add-on isn't yet", v["tb"]["state"] == "no_addon"
          and v["tb"]["kind"] == "flatpak" and v["tb"]["ref"] == "org.mozilla.thunderbird_esr" and v.get("thunderbird"), v["tb"])
    r = call("POST", "/api/mail/get", {"confirmed": True})
    check("Get again: already here, nothing installed twice", "already here" in r.get("said", "") and
          fplog().count("install -y") == 1, (r.get("said"), fplog()))
    # a failed install that you stopped also closes once the app is in
    lst = call("GET", "/api/allapps")
    tbrow = next((x for x in lst.get("apps", []) if x.get("id") == "thunderbird"), {})
    check("All apps shows Thunderbird installed, added from Flathub", tbrow.get("kind") == "mine"
          and tbrow.get("source") == "Added from Flathub", tbrow)

    print("--- the add-on goes into the Flatpak ESR profile")
    root = os.path.join(HOME, ".var/app/org.mozilla.thunderbird_esr/.thunderbird")
    prof = profile_at(root)
    deb = profile_at(os.path.join(HOME, ".thunderbird"), "left.default")      # a leftover from another Thunderbird
    r = call("POST", "/api/mail/addon", {})
    xpi = os.path.join(prof, "extensions", "svareon-mail@svareon.org.xpi")
    check("Add puts the add-on into Thunderbird ESR's own profile, not a leftover one", os.path.isfile(xpi)
          and not os.path.exists(os.path.join(deb, "extensions")) and "Add-ons and Themes" in r.get("said", ""), r.get("said"))
    v = mail()
    check("Thunderbird closed: the page says closed and shows the add-on's folder", v["tb"]["state"] == "closed"
          and v["tb"]["addon_folder"] == prof, v["tb"])

    print("--- the Mail page's real states (fix part 10)")
    fake_proc(PROC, 5151, 10)
    v = mail()
    check("Thunderbird started 10 s ago: starting, not closed", v["tb"]["state"] == "starting" and v["tb"]["running"], v["tb"])
    shutil.rmtree(PROC)
    fake_proc(PROC, 5151, 200)
    v = mail()
    check("open for minutes and the add-on never checked in: add-on off, with the steps to turn it on",
          v["tb"]["state"] == "addon_off" and len(v["tb"]["turn_on"]) == 4 and "Restart" in v["tb"]["words"], v["tb"])
    write(os.path.join(prof, "extensions.json"), json.dumps({"addons": [{"id": "svareon-mail@svareon.org", "active": False,
                                                                        "userDisabled": True}]}))
    v = mail()
    check("Thunderbird read the add-on but it is turned off: the page says so", v["tb"]["addon_state"] == "off"
          and "isn't turned on" in v["tb"]["words"], v["tb"])
    t = seq(["mail_search", {"query": "report"}])
    st = settled(t, 30)
    o = (st or {}).get("output", "")
    check("a task needing mail then says the add-on isn't turned on, with the steps, and offers no Open card",
          "isn't turned on" in o and "Add-ons and Themes" in o and not any(k in json.dumps(task(t)) for k in ("mail.open",)), o)
    shutil.rmtree(PROC)
    fake_proc(PROC, 5151, 55)
    t = seq(["mail_search", {"query": "report"}])
    st = settled(t, 40)
    check("Thunderbird that just started gets the rest of its minute before the task gives up",
          "waiting for the Svareon add-on" in steps(t) and "isn't turned on" in (st or {}).get("output", ""), steps(t))
    shutil.rmtree(PROC)
    os.makedirs(PROC)
    os.remove(os.path.join(prof, "extensions.json"))

    print("--- mail through the add-on: open, search, slow search, partial results")
    t = seq(["mail_search", {"query": "report"}])
    c = card(t, kind="mail.open")
    check("Thunderbird closed: the task asks to open it", c and "Open Thunderbird" in c.get("reason", ""), c)
    if c:
        decide(t, "once", c)
    c = card(t, kind="connector.read", timeout=60)
    if c:
        decide(t, "once", c)
    st = settled(t, 60) or {}
    check("Thunderbird ESR started through Flatpak with its own profile, and the search worked",
          "Quarterly report" in st.get("output", "") and "run org.mozilla.thunderbird_esr" in fplog()
          and any(x.get("argv") and "--root" in x["argv"] and root in x["argv"] for x in tb_log() if "started" in x),
          (st.get("output"), tb_log()[:2]))
    check("the Mail page says connected", mail()["tb"]["state"] == "connected")
    write(os.path.join(TT, "state/search-delay"), "5")
    t = seq(["mail_search", {"query": "page 3"}])
    c = card(t, kind="connector.read")
    if c:
        decide(t, "once", c)
    st = settled(t, 60) or {}
    check("a slow full-text search says Thunderbird is still searching, then gives the results",
          "Thunderbird is still searching" in steps(t) and "Quarterly report" in st.get("output", ""), (steps(t), st.get("output")))
    write(os.path.join(TT, "state/search-delay"), "14")
    t = seq(["mail_search", {"query": "report"}])
    c = card(t, kind="connector.read")
    if c:
        decide(t, "once", c)
    st = settled(t, 60) or {}
    o = st.get("output", "")
    check("a search that runs out of time answers with the subject and sender matches it already had",
          "Quarterly report" in o and ("first results" in o.lower() or "still searching" in o.lower()), o)
    write(os.path.join(TT, "state/search-delay"), "0")
    wait(lambda: mail()["tb"]["state"] == "connected", 30)
    time.sleep(8)               # the fake finishes its slow search before the next job

    print("--- files on a draft (idea 2)")
    rep = os.path.join(HOME, "Documents", "report.txt")
    write(rep, "Quarterly numbers\n" * 50)
    n = len([x for x in tb_log() if "draft" in x])
    t = seq(["mail_draft", {"to": ["dana@work.example"], "subject": "Report", "body": "Here it is.",
                            "attachments": ["~/Documents/report.txt"]}])
    c = card(t, kind="mail.attach")
    check("a draft with a file asks first, naming the file and its size", c and "report.txt" in (c.get("preview") or "")
          and c.get("options") == ["once", "deny"], c)
    if c:
        decide(t, "once", c)
    st = settled(t, 60) or {}
    drafts = [x["draft"] for x in tb_log() if "draft" in x][n:]
    check("the file reaches the draft in Thunderbird, and nothing is sent", drafts and drafts[-1]["attachments"] ==
          [{"name": "report.txt", "type": "text/plain", "size": 900}] and "Nothing was sent" in st.get("output", ""),
          (drafts, st.get("output")))
    n = len([x for x in tb_log() if "draft" in x])
    t = seq(["mail_draft", {"to": ["dana@work.example"], "subject": "Report", "body": "x", "attachments": ["~/Documents/report.txt"]}])
    c = card(t, kind="mail.attach")
    if c:
        decide(t, "deny", c)
    st = settled(t, 60) or {}
    check("saying no to the files opens no draft", len([x for x in tb_log() if "draft" in x]) == n
          and "No draft was opened" in st.get("output", ""), st.get("output"))
    for bad in ("~/.var/app/org.mozilla.thunderbird_esr/.thunderbird/profiles.ini", "~/.thunderbird/profiles.ini",
                "~/.local/share/aios/secrets/mail.json"):
        t = seq(["mail_draft", {"to": ["dana@work.example"], "subject": "x", "body": "x", "attachments": [bad]}])
        st = settled(t, 60) or {}
        check(f"a protected file can't go on a draft: {bad}", "No draft was opened" in st.get("output", "")
              and len([x for x in tb_log() if "draft" in x]) == n and not DECIDED & {(task(t).get("request") or {}).get("id")},
              st.get("output"))

    print("--- moving from the old Flathub name (idea 6)")
    # a computer from v0.7: Thunderbird under the old Flathub name, with the add-on in its profile
    subprocess.run(["pkill", "-f", os.path.join(TT, "tb", "thunderbird")], check=False)
    call("POST", "/api/mail/addon", {"remove": True})
    for f in os.listdir(os.path.join(FP, "installed")):
        os.remove(os.path.join(FP, "installed", f))
    shutil.rmtree(os.path.join(HOME, ".var/app/org.mozilla.thunderbird_esr"))
    open(os.path.join(FP, "installed", "org.mozilla.Thunderbird"), "w").close()
    oldroot = os.path.join(HOME, ".var/app/org.mozilla.Thunderbird/.thunderbird")
    oldprof = profile_at(oldroot, "old1.default")
    write(os.path.join(oldprof, "prefs.js"), "// my settings\n")
    fresh()
    call("POST", "/api/mail/addon", {})
    check("the add-on goes into the old Thunderbird's profile", os.path.isfile(os.path.join(oldprof, "extensions",
                                                                                       "svareon-mail@svareon.org.xpi")))
    v = mail()
    mv = v.get("move") or {}
    check("Thunderbird under the old name: found, counted as installed, and the page offers the move naming both folders",
          v["tb"]["old"] and v.get("thunderbird") and mv.get("from") == oldroot
          and mv.get("to") == os.path.join(HOME, ".var/app/org.mozilla.thunderbird_esr/.thunderbird"), (v["tb"], mv))
    fake_proc(PROC, 6161, 300)
    r = call("POST", "/api/mail/move", {})
    st = settled(r.get("task"), 30) or {}
    check("with Thunderbird open, nothing moves, and the card says to quit it first",
          st.get("status") == "failed" and st.get("output", "").startswith("Thunderbird is open") and os.path.isdir(oldprof), st.get("output"))
    shutil.rmtree(PROC)
    os.makedirs(PROC)
    r = call("POST", "/api/mail/move", {})
    tid = r.get("task")
    c = card(tid, kind="mail.move")
    check("the move asks first, naming both folders, and no model is named", c and oldroot in (c.get("preview") or "")
          and mv["to"] in (c.get("preview") or "") and c.get("options") == ["once", "deny"] and not c.get("model"), c)
    if c:
        decide(tid, "once", c)
    st = settled(tid, 90) or {}
    newprof = os.path.join(mv["to"], "old1.default")
    check("Thunderbird ESR is installed, the profile moved with your settings, the old app is removed",
          st.get("status") == "done" and read(os.path.join(newprof, "prefs.js")) == "// my settings\n"
          and not os.path.exists(oldroot) and "uninstall" in fplog() and "org.mozilla.Thunderbird" in fplog().split("uninstall")[-1]
          and os.listdir(os.path.join(FP, "installed")) == ["org.mozilla.thunderbird_esr"], (st.get("output"), fplog()))
    fresh()
    v = mail()
    check("afterwards no move is offered and the add-on's folder is the new one", not v.get("move")
          and v["tb"]["ref"] == "org.mozilla.thunderbird_esr" and v["tb"]["addon_folder"] == newprof
          and os.path.isfile(os.path.join(newprof, "extensions", "svareon-mail@svareon.org.xpi")), (v["tb"], v.get("move")))


def arm64():
    print("--- Get Thunderbird on ARM64: the Snap Store")
    v = mail()
    check("the Mail page says the Snap Store, and why", v["get"]["route"] == "snap" and
          v["get"]["title"] == "Get Thunderbird from the Snap Store?" and "ARM64" in v["get"]["detail"]
          and "password" in v["get"]["detail"], v.get("get"))
    t = seq(["mail_search", {"query": "x"}])
    c = card(t, kind="app.get")
    check("a task's Get Thunderbird card names the Snap Store", c and "Snap Store" in (c.get("preview") or ""), c)
    if c:
        decide(t, "deny", c)
    settled(t)
    row = next((x for x in call("GET", "/api/allapps").get("apps", []) if x.get("id") == "thunderbird"), {})
    check("All apps offers Thunderbird from the Snap Store", row.get("kind") == "ready" and "Snap Store" in row.get("source", ""), row)
    write(os.path.join(TT, "state/snap-rc"), "126")
    r, t1 = get_tb()
    failed_card_checks(t1, "password box closed", "The password box was closed")
    write(os.path.join(TT, "state/snap-rc"), "1")
    r, t2 = get_tb()
    failed_card_checks(t2, "the Snap Store failed", "The Snap Store didn't finish")
    check("Flathub is never asked on ARM64", "remote-info" not in fplog() and "install" not in fplog(), fplog())
    write(os.path.join(TT, "state/snap-rc"), "0")
    r, t3 = get_tb("release")
    st = settled(t3, 60) or {}
    check("the helper adds the Thunderbird ESR snap, with its progress on the task", st.get("status") == "done"
          and "Downloading Thunderbird ESR from the Snap Store" in steps(t3) and "install" in read(os.path.join(TT, "state/snap-helper.log")),
          (st.get("output"), steps(t3)))
    check("both failed install tasks closed by themselves", task(t1).get("closed") and task(t2).get("closed"))
    fresh()
    v = mail()
    check("the Mail page: the Thunderbird snap is here", v["tb"]["kind"] == "snap" and v["tb"]["state"] == "no_addon", v["tb"])
    row = next((x for x in call("GET", "/api/allapps").get("apps", []) if x.get("id") == "thunderbird"), {})
    check("All apps: Thunderbird added from the Snap Store", row.get("kind") == "mine"
          and row.get("source") == "Added from the Snap Store" and row.get("no_remove"), row)
    root = os.path.join(HOME, "snap/thunderbird/common/.thunderbird")
    prof = profile_at(root)
    call("POST", "/api/mail/addon", {})
    check("the add-on goes into the snap's profile folder", os.path.isfile(os.path.join(prof, "extensions", "svareon-mail@svareon.org.xpi")))
    t = seq(["mail_search", {"query": "report"}])
    c = card(t, kind="mail.open")
    if c:
        decide(t, "once", c)
    c = card(t, kind="connector.read", timeout=60)
    if c:
        decide(t, "once", c)
    st = settled(t, 60) or {}
    check("the snap Thunderbird starts and mail search works", "Quarterly report" in st.get("output", ""), st.get("output"))


if PHASE == "unit":
    unit()
elif PHASE == "amd64":
    amd64()
else:
    arm64()
finish()
