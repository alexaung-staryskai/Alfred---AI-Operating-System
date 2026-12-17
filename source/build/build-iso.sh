#!/usr/bin/env bash
# Build the Svareon live ISO: amd64 (BIOS + UEFI hybrid) or arm64 (UEFI, for Apple Silicon Macs in UTM).
#
# Usage (as root, on a Debian or Ubuntu build machine):
#   sudo ./build/build-iso.sh                 # Debian 13 "trixie" base (the target base)
#   sudo DISTRO=ubuntu ./build/build-iso.sh   # Ubuntu 24.04 base (used for the test ISOs)
#   sudo DISTRO=ubuntu ARCH=arm64 ./build/build-iso.sh   # arm64 from an x86 build machine
#     (needs qemu-user-static with binfmt for the arm64 chroot, and gcc-aarch64-linux-gnu)
#
# Stages can be run one by one: ./build/build-iso.sh base|packages|llama|install|iso|all
# "packages" brings an existing rootfs up to date with the package list below
# (faster than "base", which starts again from debootstrap).
# Set LLAMA_VULKAN=0 to leave out the Vulkan graphics backend
# (an amd64 build needs libvulkan-dev, glslc and spirv-headers on the build machine).
# Output: dist/svareon-<version>-<distro>-<arch>.iso
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DISTRO="${DISTRO:-debian}"
ARCH="${ARCH:-amd64}"
VERSION="$(cat "$HERE/VERSION")"
WORK="${WORK:-$HERE/work-$DISTRO-$ARCH}"
ROOTFS="$WORK/rootfs"
ISODIR="$WORK/iso"
DIST="${DIST:-$HERE/dist}"
LLAMA_SRC="${LLAMA_SRC:-$WORK/llama.cpp}"
# Pinned: the commit after it (d6d4bb9, 14 Dec 2026) downloads Shaderc from codeload.github.com at build time.
LLAMA_REF="${LLAMA_REF:-6f57741}"
STAGE="${1:-all}"

case "$DISTRO" in
  debian)
    SUITE="${SUITE:-trixie}"
    MIRROR="${MIRROR:-http://deb.debian.org/debian}"
    COMPONENTS="main,contrib,non-free-firmware"
    KERNEL_PKG="linux-image-amd64"
    LIVE_PKGS="live-boot live-boot-initramfs-tools"
    EXTRA_PKGS="firefox-esr firmware-linux-free"
    # Debian has no ubuntu-drivers; the NVIDIA setup script is Ubuntu-only for now.
    ;;
  ubuntu)
    SUITE="${SUITE:-noble}"
    if [ "$ARCH" = arm64 ]; then MIRROR="${MIRROR:-http://ports.ubuntu.com/ubuntu-ports}"; SECMIRROR="$MIRROR"
    else MIRROR="${MIRROR:-http://archive.ubuntu.com/ubuntu}"; SECMIRROR="${SECMIRROR:-http://security.ubuntu.com/ubuntu}"; fi
    COMPONENTS="main,universe"
    KERNEL_PKG="linux-image-generic"
    LIVE_PKGS="live-boot live-boot-initramfs-tools"
    # Ubuntu ships Firefox only as a snap; the OS offers it through Flatpak instead.
    EXTRA_PKGS="ubuntu-drivers-common"
    # Wi-Fi and graphics firmware for real PCs. Not needed in a VM, so arm64 (UTM) leaves it out.
    [ "$ARCH" = amd64 ] && EXTRA_PKGS="$EXTRA_PKGS linux-firmware"
    ;;
  *) echo "DISTRO must be debian or ubuntu" >&2; exit 1 ;;
esac

case "$ARCH" in
  amd64) GRUB_PKGS="grub-pc-bin grub-efi-amd64-bin wlrctl"; CROSS="" ;;
  # Ubuntu 24.04 has no ARM64 build of wlrctl (the minimized-apps stack); stage_packages
  # adds the one from Ubuntu 25.04, which needs nothing newer than 24.04 has.
  # GCC 14 is needed for the newest ARM variants (SME); Ubuntu 24.04's libstdc++ is from GCC 14.
  arm64) GRUB_PKGS="grub-efi-arm64-bin"; CROSS="aarch64-linux-gnu-"; CROSS_GCC_SUFFIX="${CROSS_GCC_SUFFIX:--14}" ;;
  *) echo "ARCH must be amd64 or arm64" >&2; exit 1 ;;
esac

# Everything the OS needs. Names are the same on Debian 13 and Ubuntu 24.04.
PKGS="systemd-sysv udev dbus dbus-user-session sudo locales tzdata ca-certificates
  $KERNEL_PKG $LIVE_PKGS initramfs-tools
  network-manager iproute2 iputils-ping wpasupplicant
  python3 sqlite3 parted e2fsprogs dosfstools rsync
  plymouth polkitd pkexec lxqt-policykit
  bubblewrap passt systemd-zram-generator libvulkan1 grub2-common $GRUB_PKGS iw wireless-regdb swaylock
  labwc swaybg foot xwayland wlr-randr grim xdg-utils xdg-desktop-portal xdg-desktop-portal-gtk
  pcmanfm-qt qtwayland5 qt5ct qt6-wayland qml-qt6 qml6-module-qtquick qml6-module-qtquick-controls
  qml6-module-qtquick-layouts qml6-module-qtquick-window qml6-module-qtquick-templates
  qml6-module-qtqml-workerscript qml6-module-qt-labs-folderlistmodel qml6-module-qtqml
  fonts-ubuntu fonts-inter fonts-dejavu-core fonts-noto-color-emoji
  flatpak libreoffice-writer libreoffice-calc libreoffice-gtk3 libreoffice-script-provider-python python3-uno
  nano less htop zstd curl poppler-utils git
  pipewire pipewire-pulse pipewire-alsa wireplumber alsa-utils
  brightnessctl wl-clipboard slurp qrencode python3-cryptography openssl openssh-client
  libgl1-mesa-dri libegl-mesa0 libegl1 libgles2 $EXTRA_PKGS"
# Voice (whisper.cpp, espeak-ng, ffmpeg) and screen reading (tesseract) are not in the ISO:
# Settings > AI vision and voice installs them with /opt/aios/bin/aios-addon. The whisper.cpp program is a
# signed Svareon pack built by the "whisper" stage (packs/ next to the ISO).

log() { printf '\n==> %s\n' "$*"; }
in_chroot() { chroot "$ROOTFS" /usr/bin/env -i HOME=/root PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive LC_ALL=C "$@"; }

mount_chroot() {
  for d in dev dev/pts proc sys run; do mountpoint -q "$ROOTFS/$d" || mount --bind "/$d" "$ROOTFS/$d"; done
}
umount_chroot() {
  for d in run sys proc dev/pts dev; do mountpoint -q "$ROOTFS/$d" && umount -l "$ROOTFS/$d" || true; done
}
trap umount_chroot EXIT

stage_base() {
  log "debootstrap $DISTRO $SUITE"
  rm -rf "$ROOTFS"; mkdir -p "$ROOTFS"
  debootstrap --arch="$ARCH" --variant=minbase --components="$COMPONENTS" "$SUITE" "$ROOTFS" "$MIRROR"
  if [ "$DISTRO" = ubuntu ]; then
    cat > "$ROOTFS/etc/apt/sources.list" <<EOF
deb $MIRROR $SUITE main universe
deb $MIRROR $SUITE-updates main universe
deb $SECMIRROR $SUITE-security main universe
EOF
  else
    cat > "$ROOTFS/etc/apt/sources.list" <<EOF
deb $MIRROR $SUITE main contrib non-free-firmware
deb $MIRROR $SUITE-updates main contrib non-free-firmware
deb http://security.debian.org/debian-security $SUITE-security main contrib non-free-firmware
EOF
  fi
  # No recommends: keeps the image small. Ubuntu: keep snapd out.
  printf 'APT::Install-Recommends "false";\nAPT::Install-Suggests "false";\n' > "$ROOTFS/etc/apt/apt.conf.d/90aios"
  printf 'Package: snapd\nPin: release *\nPin-Priority: -10\n' > "$ROOTFS/etc/apt/preferences.d/no-snap"
  # v0.8 (ARM64 route A): the pin stays; Get Thunderbird allows snapd alone for a moment
  # (/opt/aios/bin/aios-thunderbird-snap). Ubuntu's firefox/thunderbird snap stand-ins stay blocked by
  # overlay/etc/apt/preferences.d/svareon-no-snap-standins.
  echo aios > "$ROOTFS/etc/hostname"
  stage_packages
}

stage_packages() {
  log "install packages"
  # NVIDIA firmware (~100 MB) is left out of the image: Settings installs NVIDIA's own
  # driver, with its firmware, when a card is found. Other cards keep their firmware.
  mkdir -p "$ROOTFS/etc/dpkg/dpkg.cfg.d"
  printf 'path-exclude=/usr/lib/firmware/nvidia/*\npath-exclude=/lib/firmware/nvidia/*\n' > "$ROOTFS/etc/dpkg/dpkg.cfg.d/90aios-no-nvidia-firmware"
  # Server network cards and other large firmware that a desktop never uses.
  for d in netronome mellanox mrvl/prestera liquidio qed cxgb4 dpaa2 qcom/sm8* qcom/sc8* qcom/x1e80100 mediatek/mt8* intel/ipu ti-keystone; do
    printf 'path-exclude=/usr/lib/firmware/%s/*\n' "$d"
  done > "$ROOTFS/etc/dpkg/dpkg.cfg.d/91aios-no-server-firmware"
  # Name lookups for apt inside the image; emptied again before the ISO is made.
  cp --remove-destination /etc/resolv.conf "$ROOTFS/etc/resolv.conf"
  mount_chroot
  in_chroot apt-get update
  # shellcheck disable=SC2086
  in_chroot apt-get install -y $PKGS
  if [ "$ARCH" = arm64 ] && ! in_chroot dpkg -s wlrctl >/dev/null 2>&1; then
    curl -fsSL -o "$ROOTFS/tmp/wlrctl.deb" "https://ports.ubuntu.com/ubuntu-ports/pool/universe/w/wlrctl/wlrctl_0.2.2-2_arm64.deb"
    echo "46e081aee0869f40485e19994c6f46fc9a3112f5c5ff40e8f7b9d4ab6ac88e99  $ROOTFS/tmp/wlrctl.deb" | sha256sum -c -
    in_chroot dpkg -i /tmp/wlrctl.deb
    rm -f "$ROOTFS/tmp/wlrctl.deb"
  fi
  in_chroot apt-get clean
  rm -rf "$ROOTFS/usr/lib/firmware/nvidia" "$ROOTFS/lib/firmware/nvidia"
  umount_chroot
}

stage_llama() {
  log "build llama.cpp for $ARCH (CPU, all variants, picks the best one at run time)"
  local xflags=""
  if [ "$ARCH" = arm64 ] && [ "$(uname -m)" != aarch64 ]; then
    xflags="-DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64 -DCMAKE_C_COMPILER=${CROSS}gcc${CROSS_GCC_SUFFIX} -DCMAKE_CXX_COMPILER=${CROSS}g++${CROSS_GCC_SUFFIX}"
  fi
  if [ ! -d "$LLAMA_SRC" ]; then
    git clone --filter=blob:none https://github.com/ggml-org/llama.cpp "$LLAMA_SRC"
  fi
  git -C "$LLAMA_SRC" checkout -q "$LLAMA_REF" 2>/dev/null || { git -C "$LLAMA_SRC" fetch -q --depth 400 origin master && git -C "$LLAMA_SRC" checkout -q "$LLAMA_REF"; }
  # shellcheck disable=SC2086
  cmake -S "$LLAMA_SRC" -B "$LLAMA_SRC/build" -DCMAKE_BUILD_TYPE=Release $xflags \
    -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DBUILD_SHARED_LIBS=ON \
    -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON \
    -DCMAKE_INSTALL_RPATH='$ORIGIN/../lib'
  cmake --build "$LLAMA_SRC/build" -j"$(nproc)"
  rm -rf "$WORK/llama-install"; mkdir -p "$WORK/llama-install/bin" "$WORK/llama-install/lib"
  # All libraries, including one CPU backend per x86 generation, go in lib/;
  # bin/llama-server is a small wrapper that points the loader there.
  cp -a "$LLAMA_SRC"/build/bin/*.so* "$LLAMA_SRC/build/bin/llama-server" "$WORK/llama-install/lib/"
  printf '#!/bin/sh\nexport LD_LIBRARY_PATH=/opt/aios/llama/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}\nexec /opt/aios/llama/lib/llama-server "$@"\n' > "$WORK/llama-install/bin/llama-server"
  chmod 0755 "$WORK/llama-install/bin/llama-server"
  cp "$LLAMA_SRC/LICENSE" "$WORK/llama-install/LICENSE.llama.cpp"
  if [ "${LLAMA_VULKAN:-1}" = 1 ] && [ "$ARCH" = amd64 ]; then
    log "build the Vulkan backend (graphics cards: NVIDIA with its driver, AMD, Intel)"
    cmake -S "$LLAMA_SRC" -B "$LLAMA_SRC/build-vk" -DCMAKE_BUILD_TYPE=Release \
      -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU=OFF -DGGML_VULKAN=ON -DBUILD_SHARED_LIBS=ON \
      -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=OFF \
      -DCMAKE_INSTALL_RPATH='$ORIGIN'
    cmake --build "$LLAMA_SRC/build-vk" --target ggml-vulkan -j"$(nproc)"
    cp "$LLAMA_SRC/build-vk/bin/libggml-vulkan.so" "$WORK/llama-install/lib/"
  fi
}

stage_whisper() {
  # whisper.cpp (MIT): speech to text for voice requests and meeting notes. CPU only.
  # Speech models (Whisper, MIT) are downloaded from Settings > AI vision and voice, not shipped.
  log "build whisper.cpp for $ARCH"
  local xflags="" src="${WHISPER_SRC:-$WORK/whisper.cpp}"
  if [ "$ARCH" = arm64 ] && [ "$(uname -m)" != aarch64 ]; then
    xflags="-DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64 -DCMAKE_C_COMPILER=${CROSS}gcc${CROSS_GCC_SUFFIX} -DCMAKE_CXX_COMPILER=${CROSS}g++${CROSS_GCC_SUFFIX}"
  fi
  [ -d "$src" ] || git clone --depth 1 --branch "${WHISPER_REF:-master}" https://github.com/ggml-org/whisper.cpp "$src"
  # shellcheck disable=SC2086
  cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release $xflags \
    -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DBUILD_SHARED_LIBS=ON \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON -DWHISPER_SDL2=OFF -DWHISPER_CURL=OFF \
    -DCMAKE_INSTALL_RPATH='$ORIGIN'
  cmake --build "$src/build" --target whisper-cli -j"$(nproc)"
  rm -rf "$WORK/whisper-install"; mkdir -p "$WORK/whisper-install/bin" "$WORK/whisper-install/lib"
  cp -a "$src"/build/bin/*.so* "$src"/build/bin/whisper-cli "$WORK/whisper-install/lib/" 2>/dev/null || true
  find "$src/build" -name 'lib*.so*' -exec cp -a {} "$WORK/whisper-install/lib/" \;
  printf '#!/bin/sh\nexport LD_LIBRARY_PATH=/opt/aios/whisper/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}\nexec /opt/aios/whisper/lib/whisper-cli "$@"\n' > "$WORK/whisper-install/bin/whisper-cli"
  chmod 0755 "$WORK/whisper-install/bin/whisper-cli"
  cp "$src/LICENSE" "$WORK/whisper-install/LICENSE.whisper.cpp"
}

stage_vec() {
  # sqlite-vec: vector search inside SQLite, for meaning search in memory (Apache-2.0 / MIT).
  local v="${SQLITE_VEC_VERSION:-0.1.6}"
  if [ ! -f "$WORK/vec/vec0.so" ]; then
    mkdir -p "$WORK/vec"
    local va=x86_64; [ "$ARCH" = arm64 ] && va=aarch64
    curl -fsSL -o "$WORK/vec/vec.tgz" "https://github.com/asg017/sqlite-vec/releases/download/v$v/sqlite-vec-$v-loadable-linux-$va.tar.gz"
    tar -xzf "$WORK/vec/vec.tgz" -C "$WORK/vec"
    curl -fsSL -o "$WORK/vec/LICENSE-APACHE" "https://raw.githubusercontent.com/asg017/sqlite-vec/v$v/LICENSE-APACHE" || true
  fi
}

stage_pack() {
  # The voice add-on's speech-to-text program, signed with the Svareon key (INDEX + INDEX.sig).
  [ -d "$WORK/whisper-install" ] || { echo "run the whisper stage first" >&2; exit 1; }
  local pd="$DIST/packs/v$VERSION" key="${AIOS_SIGN_KEY:-/home/user/aios/keys/agent-os.key}"
  mkdir -p "$pd"
  tar -C "$WORK/whisper-install" --owner=0 --group=0 -czf "$pd/whisper-cli-$ARCH.tar.gz" .
  ( cd "$pd" && sha256sum whisper-cli-*.tar.gz | sed 's/  / /' > INDEX )
  openssl pkeyutl -sign -inkey "$key" -rawin -in "$pd/INDEX" -out "$pd/INDEX.sig"
  openssl pkeyutl -verify -pubin -inkey "$HERE/keys/trusted/agent-os.pem" -rawin -in "$pd/INDEX" -sigfile "$pd/INDEX.sig"
  ls -la "$pd"
}

# v0.8.2 (#81, BS-4): on ARM64 the start-up logo stayed dark in UTM (ramfb and virtio-gpu-pci): Plymouth ignores the
# firmware screen (simpledrm) until its display wait runs out, and the real driver loads late under emulation. So the
# ARM64 image lets Plymouth draw on the firmware screen at once (plymouth.use-simpledrm on the Start entry) and waits
# longer for a display (DeviceTimeout). amd64 keeps its settings.
ARM64_PLYMOUTH_ARG="plymouth.use-simpledrm"
ARM64_DEVICE_TIMEOUT=30

arm64_boot_settings() {  # arm64_boot_settings <rootfs>: the ARM64 display wait in plymouthd.conf (nothing on amd64)
  [ "$ARCH" = arm64 ] || return 0
  sed -i "s/^DeviceTimeout=.*/DeviceTimeout=$ARM64_DEVICE_TIMEOUT/" "$1/etc/plymouth/plymouthd.conf"
}

live_grub_cfg() {  # live_grub_cfg <out>: the live boot menu for $ARCH and $VERSION
  cp "$HERE/build/grub.cfg" "$1"
  sed -i "s/@VERSION@/$VERSION/g" "$1"
  if [ "$ARCH" = arm64 ]; then
    # Apple Silicon and other arm64 machines start from UEFI only; the serial port is ttyAMA0.
    sed -i 's/console=ttyS0,115200/console=ttyAMA0,115200/' "$1"
    sed -i "s/ quiet splash / quiet splash $ARM64_PLYMOUTH_ARG /" "$1"
  fi
}

stage_install() {
  log "install Svareon files into the image"
  [ -d "$WORK/llama-install" ] || { echo "run the llama stage first" >&2; exit 1; }
  mount_chroot
  # Overlay: config files, labwc session, systemd units, scripts.
  # The source tree may be owned by a normal user: copy without its owner and
  # make every path the overlay touches root-owned (sudo refuses a sudoers.d
  # that isn't owned by root, and /, /etc, /usr must stay root's).
  cp -a --no-preserve=ownership "$HERE/overlay/." "$ROOTFS/"
  ( cd "$HERE/overlay" && find . -print0 ) | ( cd "$ROOTFS" && xargs -0 chown -h 0:0 )
  arm64_boot_settings "$ROOTFS"     # v0.8.2 (#81): before update-initramfs below, which copies plymouthd.conf
  mkdir -p "$ROOTFS/opt/aios"
  # sign the OS skills (the private key stays on the build machine, never in the ISO)
  bash "$HERE/build/sign-skills.sh"
  rm -rf "$ROOTFS/opt/aios/aiosd" "$ROOTFS/opt/aios/taskdesk" "$ROOTFS/opt/aios/skills" "$ROOTFS/opt/aios/tests" "$ROOTFS/opt/aios/llama" "$ROOTFS/opt/aios/keys" "$ROOTFS/opt/aios/thunderbird-addon"
  cp -a --no-preserve=ownership "$HERE/aiosd" "$HERE/taskdesk" "$HERE/skills" "$HERE/tests" "$HERE/thunderbird-addon" "$ROOTFS/opt/aios/"
  mkdir -p "$ROOTFS/opt/aios/keys" && cp -a --no-preserve=ownership "$HERE/keys/trusted" "$ROOTFS/opt/aios/keys/"
  if find "$ROOTFS/opt/aios" -name '*.key' | grep -q .; then echo "a private key got into the image" >&2; exit 1; fi
  find "$ROOTFS/opt/aios" -name __pycache__ -prune -exec rm -rf {} +
  cp -a "$WORK/llama-install" "$ROOTFS/opt/aios/llama"
  rm -rf "$ROOTFS/opt/aios/whisper"   # an add-on now (Settings > AI vision and voice), see stage_pack
  sed -i "s/@VERSION@/$VERSION/" "$ROOTFS/etc/aios/addons.conf"
  chown -R 0:0 "$ROOTFS/opt/aios"
  stage_vec
  mkdir -p "$ROOTFS/opt/aios/lib"
  cp "$WORK/vec/vec0.so" "$ROOTFS/opt/aios/lib/vec0.so"
  [ -f "$WORK/vec/LICENSE-APACHE" ] && cp "$WORK/vec/LICENSE-APACHE" "$ROOTFS/opt/aios/lib/LICENSE.sqlite-vec"
  cp "$HERE/LICENSE" "$ROOTFS/opt/aios/LICENSE"
  mkdir -p "$ROOTFS/opt/aios/docs"
  cp "$HERE/README.md" "$HERE"/docs/*.md "$ROOTFS/opt/aios/docs/"
  echo "$VERSION" > "$ROOTFS/opt/aios/VERSION"
  chmod 0755 "$ROOTFS"/opt/aios/bin/* "$ROOTFS"/usr/local/bin/* "$ROOTFS"/opt/aios/tests/*.sh "$ROOTFS"/opt/aios/tests/*.py 2>/dev/null || true
  chmod 0440 "$ROOTFS/etc/sudoers.d/aios"
  # v0.8 (bug BS-1): the boot menu theme for the installed disk, and the scripts update-grub and update-initramfs run
  make_grub_theme "$ROOTFS/usr/share/grub/themes/svareon"
  chown -R 0:0 "$ROOTFS/usr/share/grub/themes/svareon"
  chmod 0755 "$ROOTFS/etc/grub.d/11_svareon_safe_graphics" "$ROOTFS/etc/initramfs-tools/hooks/svareon-display"
  # The Apps page tells what came with Svareon from what was added later by this list of what the image holds.
  { echo "# Packages that came with Svareon $VERSION (written by build-iso.sh, read by the Apps page)"
    in_chroot dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' | awk '$1 ~ /^ii/ {print $2}'
    in_chroot flatpak list --system --app --columns=application 2>/dev/null | sed 's/^/flatpak:/' || true
  } > "$ROOTFS/opt/aios/base-packages.txt"
  chmod 0644 "$ROOTFS/opt/aios/base-packages.txt"
  in_chroot /bin/sh -c '
    set -e
    sed -i "s/^# *en_US.UTF-8/en_US.UTF-8/" /etc/locale.gen; locale-gen
    echo LANG=en_US.UTF-8 > /etc/default/locale
    id aios >/dev/null 2>&1 || useradd -m -s /bin/bash -G sudo,video,render,input,dialout,netdev aios 2>/dev/null || useradd -m -s /bin/bash -G sudo,video,input,dialout aios
    # v0.8: no shared password. The account starts with none (the automatic log-in needs none); an installed computer
    # asks you to choose one at first start (aios-set-password), and the live USB sets a random one at every start
    # (aios-live-setup), with no sudo. Nothing runs through sudo without a password (etc/sudoers.d/aios).
    usermod -p "!" aios
    rm -f /etc/polkit-1/rules.d/49-svareon-live.rules
    chown root:root /opt/aios/bin/aios-live-setup /opt/aios/bin/aios-set-password
    chmod 0755 /opt/aios/bin/aios-live-setup /opt/aios/bin/aios-set-password
    chmod 0644 /usr/share/polkit-1/actions/org.svareon.system.policy
    systemctl enable aios-live-setup.service >/dev/null 2>&1
    cp -a /etc/skel-aios/. /home/aios/ && mkdir -p /home/aios/.local/state /home/aios/.local/share && chown -R aios:aios /home/aios
    mkdir -p /var/lib/aios/models /var/lib/aios-data /mnt/aios-models
    # v0.7 protected settings: a system account owns them; the aios account (the AI service, its sandbox, every app) can
    # read them but never write them. Only /opt/aios/bin/aios-guard-save, run through pkexec with your password, writes.
    id aios-guard >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /var/lib/aios-guard --shell /usr/sbin/nologin aios-guard
    mkdir -p /var/lib/aios-guard/history
    chown -R aios-guard:aios-guard /var/lib/aios-guard
    chmod 0755 /var/lib/aios-guard /var/lib/aios-guard/history
    echo "{\"on\": true, \"off_switch\": false, \"note\": \"The injection guard is always on. It has no setting.\"}" > /var/lib/aios-guard/guard.json
    chown aios-guard:aios-guard /var/lib/aios-guard/guard.json; chmod 0644 /var/lib/aios-guard/guard.json
    chown root:root /opt/aios/bin/aios-guard-save; chmod 0755 /opt/aios/bin/aios-guard-save
    chmod 0644 /usr/share/polkit-1/actions/org.svareon.guard.policy
    # v0.8 mail: the Snap Store helper for Thunderbird on ARM64 (pkexec, your password) and the pins it keeps.
    chown root:root /opt/aios/bin/aios-thunderbird-snap; chmod 0755 /opt/aios/bin/aios-thunderbird-snap
    chmod 0644 /usr/share/polkit-1/actions/org.svareon.thunderbird.policy /etc/apparmor.d/bwrap /etc/apt/preferences.d/svareon-no-snap-standins /etc/xdg/mimeapps.list
    chown aios:aios /var/lib/aios /var/lib/aios/models
    systemctl enable NetworkManager >/dev/null 2>&1 || true
    # Start-up never waits for a network: wired joins in the background or not at all.
    systemctl disable NetworkManager-wait-online.service >/dev/null 2>&1 || true
    systemctl mask systemd-networkd-wait-online.service >/dev/null 2>&1 || true
    chmod 600 /etc/NetworkManager/system-connections/*.nmconnection 2>/dev/null || true
    systemctl set-default graphical.target
    systemctl enable aios-mounts.service >/dev/null 2>&1
    # v0.7: the Svareon start-up and shut-down screen (Plymouth). Set before update-initramfs, so the
    # initramfs carries the theme (its hook copies the default theme and the script plugin).
    if [ -f /usr/share/plymouth/themes/svareon/svareon.plymouth ]; then
      update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth \
        /usr/share/plymouth/themes/svareon/svareon.plymouth 300 >/dev/null
      update-alternatives --set default.plymouth /usr/share/plymouth/themes/svareon/svareon.plymouth >/dev/null
      command -v plymouth-set-default-theme >/dev/null 2>&1 && plymouth-set-default-theme svareon || true
    fi
    update-initramfs -u -k all
  '
  umount_chroot
}

# v0.7: the Svareon boot menu (logo above the choices) for amd64 BIOS + UEFI and arm64 UEFI.
# The fonts are made here with grub-mkfont from DejaVu Sans, which the image ships (fonts-dejavu-core),
# so they match the GRUB that boots the ISO. A font that can't be made only costs the look: grub.cfg
# falls back to GRUB's own font, and to the plain text menu when the theme can't load at all.
# v0.8 (bug BS-1): the same theme also goes into the image (/usr/share/grub/themes/svareon, see stage_install), so
# aios-install can copy it to the installed disk's /boot/grub/themes/svareon.
stage_grub_theme() {
  make_grub_theme "$ISODIR/boot/grub/themes/svareon"
}

make_grub_theme() {  # make_grub_theme <theme folder to make>
  local td="$1" fd="$ROOTFS/usr/share/fonts/truetype/dejavu"
  mkdir -p "$(dirname "$td")"
  rm -rf "$td"; cp -a --no-preserve=ownership "$HERE/build/grub-theme/svareon" "$td"
  [ -f "$fd/DejaVuSans.ttf" ] || fd=/usr/share/fonts/truetype/dejavu
  local r="0x20-0x7E,0xA0-0x17F,0x2010-0x2027"
  local f size
  for f in "DejaVuSans.ttf:dejavu-sans:16" "DejaVuSans.ttf:dejavu-sans:20" "DejaVuSans-Bold.ttf:dejavu-sans-bold:20"; do
    size="${f##*:}"
    if ! grub-mkfont -r "$r" -s "$size" -o "$td/$(echo "$f" | cut -d: -f2)-$size.pf2" "$fd/${f%%:*}"; then
      echo "warning: could not make the boot menu font ${f%%:*} $size; the boot menu uses GRUB's own font" >&2
    fi
  done
}

stage_iso() {
  log "make squashfs and ISO"
  rm -rf "$ISODIR"; mkdir -p "$ISODIR/live" "$ISODIR/boot/grub" "$DIST"
  local kver; kver="$(ls "$ROOTFS/boot" | sed -n 's/^vmlinuz-//p' | sort -V | tail -1)"
  cp "$ROOTFS/boot/vmlinuz-$kver" "$ISODIR/live/vmlinuz"
  cp "$ROOTFS/boot/initrd.img-$kver" "$ISODIR/live/initrd.img"
  : > "$ROOTFS/etc/resolv.conf"   # never ship the build machine's DNS settings
  rm -f "$ISODIR/live/filesystem.squashfs"
  # zstd: a little bigger than xz, but much faster to read, so the OS starts and runs faster.
  mksquashfs "$ROOTFS" "$ISODIR/live/filesystem.squashfs" -comp zstd -Xcompression-level 19 -b 1M -noappend \
    -e boot/vmlinuz-"$kver" -e boot/initrd.img-"$kver" -wildcards -e 'proc/*' -e 'sys/*' -e 'dev/*' -e 'run/*' -e 'tmp/*'
  live_grub_cfg "$ISODIR/boot/grub/grub.cfg"
  stage_grub_theme
  local out="$DIST/svareon-$VERSION-$DISTRO-$ARCH.iso"
  if [ "$ARCH" = arm64 ]; then
    grub-mkrescue -d "$ROOTFS/usr/lib/grub/arm64-efi" -o "$out" "$ISODIR" -- -volid AIOS_LIVE
  else
    grub-mkrescue -o "$out" "$ISODIR" -- -volid AIOS_LIVE
  fi
  ( cd "$DIST" && sha256sum "$(basename "$out")" > "$(basename "$out").sha256" )
  ls -lh "$out"
}

# The tests source this file to call one function (tests/boot08_test.py); nothing runs then.
if [ "${BASH_SOURCE[0]}" != "$0" ]; then trap - EXIT; return 0; fi

case "$STAGE" in
  base) stage_base ;;
  packages) stage_packages ;;
  llama) stage_llama ;;
  whisper) stage_whisper ;;
  pack) stage_pack ;;
  install) stage_install ;;
  iso) stage_iso ;;
  all) stage_base; stage_llama; stage_whisper; stage_install; stage_pack; stage_iso ;;
  *) echo "unknown stage $STAGE" >&2; exit 1 ;;
esac
