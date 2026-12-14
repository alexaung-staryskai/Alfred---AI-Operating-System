[ -f ~/.bashrc ] && . ~/.bashrc
if [ -z "$WAYLAND_DISPLAY" ] && [ "$(tty)" = /dev/tty1 ]; then
  mkdir -p "$HOME/.local/state"
  exec labwc >"$HOME/.local/state/labwc.log" 2>&1
fi
