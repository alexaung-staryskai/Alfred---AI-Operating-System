#!/bin/bash
# Boot an Agent-OS ISO in QEMU with aios.selftest=1 (the same as the boot menu's self-test entry) and keep what the
# self-test writes to the serial port.
#
#   build/vm/selftest.sh amd64|arm64 <iso> <log file>
#
# Env: MINUTES (how long to let it run, default 180), MEM (MB, default 8192), CPUS (default 4).
# The kernel and initrd are taken out of the ISO and started directly, with the ISO attached as the live medium.
#
# Licensed under the Apache License, Version 2.0.
set -u
ARCH=$1; ISO=$2; LOG=$3
MIN="${MINUTES:-180}"; MEM="${MEM:-8192}"; CPUS="${CPUS:-4}"
T="$(mktemp -d /tmp/aios-selftest.XXXX)"
xorriso -osirrox on -indev "$ISO" -extract /live/vmlinuz "$T/vmlinuz" -extract /live/initrd.img "$T/initrd.img" >/dev/null 2>&1 || {
  echo "couldn't take the kernel out of $ISO" >&2; exit 1; }
CMD="boot=live components overlay-size=80% noeject username=aios hostname=aios aios.selftest=1"
if [ "$ARCH" = arm64 ]; then
  cp /usr/share/AAVMF/AAVMF_VARS.fd "$T/vars.fd"
  timeout $(( MIN * 60 )) qemu-system-aarch64 -M virt -cpu max -smp "$CPUS" -m "$MEM" \
    -kernel "$T/vmlinuz" -initrd "$T/initrd.img" -append "$CMD console=tty0 console=ttyAMA0,115200" \
    -device qemu-xhci -device usb-kbd -device usb-tablet -device virtio-gpu-pci \
    -drive if=none,id=cd,media=cdrom,readonly=on,file="$ISO" -device usb-storage,drive=cd \
    -netdev user,id=n0 -device virtio-net-pci,netdev=n0 -display none -serial "file:$LOG"
else
  timeout $(( MIN * 60 )) qemu-system-x86_64 -M q35 -cpu max -smp "$CPUS" -m "$MEM" \
    -kernel "$T/vmlinuz" -initrd "$T/initrd.img" -append "$CMD console=tty0 console=ttyS0,115200" \
    -cdrom "$ISO" -vga std -netdev user,id=n0 -device virtio-net-pci,netdev=n0 -display none -serial "file:$LOG"
fi
rm -rf "$T"
grep -a "AIOS-SELFTEST" "$LOG" | grep -aE "RESULT|passed|FAIL" | tail -n 40
