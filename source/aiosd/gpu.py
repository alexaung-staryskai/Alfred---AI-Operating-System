"""Find NVIDIA graphics cards so Settings can offer the driver and CUDA.

The ISO ships without NVIDIA firmware or drivers to stay small. When a card is found,
Settings offers (after an OK card):
  * "driver": the NVIDIA driver Ubuntu recommends for the card, plus the CUDA runtime
    libraries. llama.cpp then uses the card through its Vulkan backend (shipped in the
    ISO) with all model layers on the GPU.
  * "sdk": the full CUDA toolkit for developers (a large download).

Licensed under the Apache License, Version 2.0.
"""
import glob
import os
import subprocess

PCI = "/sys/bus/pci/devices"


def _read(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ""


def nvidia_cards():
    cards = []
    for dev in sorted(glob.glob(os.path.join(PCI, "*"))):
        if _read(os.path.join(dev, "vendor")).lower() != "0x10de":
            continue
        cls = _read(os.path.join(dev, "class")).lower()
        if not cls.startswith("0x03"):          # display controllers only
            continue
        slot = os.path.basename(dev)
        name = ""
        try:
            r = subprocess.run(["lspci", "-s", slot], capture_output=True, text=True, timeout=5)
            name = r.stdout.split(": ", 1)[1].strip() if ": " in r.stdout else ""
        except Exception:  # noqa: BLE001
            pass
        cards.append({"slot": slot, "device": _read(os.path.join(dev, "device")), "name": name or "NVIDIA graphics card"})
    return cards


def driver_version():
    v = _read("/proc/driver/nvidia/version")
    return v.split("Kernel Module")[1].split()[0] if "Kernel Module" in v else ""


def status(live):
    cards = nvidia_cards()
    return {"cards": cards, "driver": driver_version(),
            "cuda_runtime": bool(glob.glob("/usr/lib/x86_64-linux-gnu/libcudart.so*")),
            "cuda_sdk": os.path.exists("/usr/bin/nvcc"),
            "vulkan_backend": os.path.exists("/opt/aios/llama/lib/libggml-vulkan.so"),
            "live": live,
            "note": ("You're running from the USB stick, so the driver would be gone after a restart. "
                     "Install the OS to disk first.") if live and cards else ""}
