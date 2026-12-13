#!/bin/bash
# Boot an Agent-OS ISO in QEMU (the engine inside UTM) once per display card, with no change to any setting,
# and take a screenshot every minute. A card passes when the desk is on screen and the last two screenshots,
# a minute apart, both show it (judged by eye from the pictures; the script only flags blank or changing screens).
#
#   build/vm/display-matrix.sh amd64 dist/agent-os-0.6.0-ubuntu-amd64.iso out/ [card ...]
#   build/vm/display-matrix.sh arm64 dist/agent-os-0.6.0-ubuntu-arm64.iso out/ [card ...]
#
# Cards (UTM's names): arm64 ramfb virtio-gpu-pci virtio-gpu-gl-pci; amd64 virtio-vga VGA bochs-display qxl-vga
# cirrus-vga vmware-svga, plus "bios-VGA" (the x86 ISO booted with BIOS instead of UEFI).
# Env: MINUTES (most minutes to wait per card, default 14), MEM (MB, default 6144), CPUS (default 4).
# Writes out/<card>-<n>min.png, out/<card>.txt (what was seen) and out/summary.txt.
#
# Licensed under the Apache License, Version 2.0.
set -u
ARCH=$1; ISO=$2; OUT=$3; shift 3
MIN="${MINUTES:-14}"; MEM="${MEM:-6144}"; CPUS="${CPUS:-4}"
mkdir -p "$OUT"
if [ $# -eq 0 ]; then
  if [ "$ARCH" = arm64 ]; then set -- ramfb virtio-gpu-pci virtio-gpu-gl-pci
  else set -- virtio-vga VGA bochs-display qxl-vga cirrus-vga vmware-svga bios-VGA; fi
fi
HERE="$(cd "$(dirname "$0")" && pwd)"

shot() {   # shot <qmp socket> <png>
  local ppm="${2%.png}.ppm"
  printf '{"execute":"qmp_capabilities"}\n{"execute":"screendump","arguments":{"filename":"%s"}}\n' "$ppm" |
    socat -t 5 - "UNIX-CONNECT:$1" >/dev/null 2>&1
  sleep 2
  [ -s "$ppm" ] && python3 "$HERE/shotinfo.py" convert "$ppm" "$2" && rm -f "$ppm"
}

for card in "$@"; do
  T="$(mktemp -d /tmp/aios-vm.XXXX)"
  q="$T/qmp"
  if [ "$ARCH" = arm64 ]; then
    cp /usr/share/AAVMF/AAVMF_VARS.fd "$T/vars.fd"
    dev="-device $card"
    [ "$card" = virtio-gpu-gl-pci ] && dev="-device virtio-gpu-gl-pci -display egl-headless,rendernode=/dev/dri/renderD128"
    # shellcheck disable=SC2086
    timeout $(( (MIN + 2) * 60 )) qemu-system-aarch64 -M virt -cpu max -smp "$CPUS" -m "$MEM" \
      -drive if=pflash,format=raw,readonly=on,file=/usr/share/AAVMF/AAVMF_CODE.no-secboot.fd \
      -drive if=pflash,format=raw,file="$T/vars.fd" \
      -device qemu-xhci -device usb-kbd -device usb-tablet $dev \
      -drive if=none,id=cd,media=cdrom,readonly=on,file="$ISO" -device usb-storage,drive=cd \
      -netdev user,id=n0 -device virtio-net-pci,netdev=n0 \
      -display none -qmp "unix:$q,server,nowait" -serial "file:$T/serial.log" > "$T/qemu.log" 2>&1 &
  else
    fw=(); vga=(-vga none -device "$card")
    if [ "$card" = bios-VGA ]; then vga=(-vga std)
    else
      cp /usr/share/OVMF/OVMF_VARS_4M.fd "$T/vars.fd"
      fw=(-drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd -drive if=pflash,format=raw,file="$T/vars.fd")
    fi
    timeout $(( (MIN + 2) * 60 )) qemu-system-x86_64 -M q35 -cpu max -smp "$CPUS" -m "$MEM" "${fw[@]}" "${vga[@]}" \
      -cdrom "$ISO" -usb -device usb-tablet -netdev user,id=n0 -device virtio-net-pci,netdev=n0 \
      -display none -qmp "unix:$q,server,nowait" -serial "file:$T/serial.log" > "$T/qemu.log" 2>&1 &
  fi
  pid=$!
  sleep 5
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "$card: QEMU did not start: $(tail -n 3 "$T/qemu.log" | tr '\n' ' ')" | tee "$OUT/$card.txt" >> "$OUT/summary.txt"
    rm -rf "$T"; continue
  fi
  verdict="no desk seen in $MIN minutes"
  for m in $(seq 2 "$MIN"); do
    sleep 60
    kill -0 "$pid" 2>/dev/null || { verdict="QEMU stopped after $m minutes"; break; }
    shot "$q" "$OUT/$card-${m}min.png"
    info=$(python3 "$HERE/shotinfo.py" info "$OUT/$card-${m}min.png" 2>/dev/null)
    echo "$m min: $info" >> "$OUT/$card.txt"
    prev="$OUT/$card-$((m - 1))min.png"
    if [ -f "$prev" ] && python3 "$HERE/shotinfo.py" desk "$prev" "$OUT/$card-${m}min.png"; then
      verdict="desk steady at $m minutes, $(echo "$info" | cut -d' ' -f1)"
      break
    fi
  done
  kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  echo "$card: $verdict" | tee -a "$OUT/$card.txt" >> "$OUT/summary.txt"
  rm -rf "$T"
done
cat "$OUT/summary.txt"
