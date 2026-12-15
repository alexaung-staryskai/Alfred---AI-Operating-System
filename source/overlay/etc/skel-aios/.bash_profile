[ -f ~/.bashrc ] && . ~/.bashrc
if [ -z "$WAYLAND_DISPLAY" ] && [ "$(tty)" = /dev/tty1 ]; then
  mkdir -p "$HOME/.local/state"
  # v0.8: the start-up screen may still be showing (plymouth quit --retain-splash). Make sure tty1, where the desk
  # starts, is the screen in front (VT_GETSTATE, VT_ACTIVATE, VT_WAITACTIVE); usually it already is, and then nothing changes.
  timeout 3 python3 -c 'import fcntl, os, struct
fd = os.open("/dev/tty1", os.O_RDWR)
if struct.unpack("HHH", fcntl.ioctl(fd, 0x5603, bytes(6)))[0] != 1:
    fcntl.ioctl(fd, 0x5606, 1); fcntl.ioctl(fd, 0x5607, 1)' 2>/dev/null
  start=$(date +%s)
  labwc >"$HOME/.local/state/labwc.log" 2>&1
  # v0.8: if labwc stopped within a minute, give the screen back as text (KDSETMODE, KD_TEXT) and say so, so a
  # problem never hides behind the logo.
  if [ $(( $(date +%s) - start )) -lt 60 ]; then
    python3 -c 'import fcntl, os; fcntl.ioctl(os.open("/dev/tty1", os.O_RDWR), 0x4B3A, 0)' 2>/dev/null
    clear 2>/dev/null
    echo "The Svareon desk stopped while starting. Its log is in ~/.local/state/labwc.log (last lines below)."
    echo "Restart and pick Safe graphics in the boot menu if this happens again."
    echo
    tail -n 15 "$HOME/.local/state/labwc.log" 2>/dev/null
    sleep 20
  fi
  exit
fi
