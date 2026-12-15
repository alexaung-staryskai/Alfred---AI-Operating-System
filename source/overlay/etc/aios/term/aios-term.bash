# Svareon Terminal: the bash hook (v0.8). Licensed under the Apache License, Version 2.0.
#
#   ? <what you want>   Svareon proposes the command(s), with why; each runs only after your key
#   F1 or `ai fix`      after a failed command: what happened, and one or two fixes
#   Ctrl+Shift+A        puts "? " at the start of the line (again: takes it away); Enter then asks
#   Ctrl+Shift+P        pause / resume: Svareon doesn't see this terminal while paused (the recorder does this)
#
# It marks where each command starts and ends (with its exit code) for the recorder, in the window only (OSC 133).
# Approved steps run here, in your own shell, as you: never in the AI sandbox. Nothing here sends anything to the
# AI by itself; only your "?", F1 or `ai fix` does, or your setting "Explain it straight away".
[[ $- == *i* ]] || return 0
[[ -n $AIOS_TERM_SOCK ]] || return 0
[[ -z $__AIOS_HOOKED ]] || return 0
__AIOS_HOOKED=1
__AIOS_HELPER=${AIOS_TERMAI:-/opt/aios/bin/aios-termai}
HISTIGNORE=${HISTIGNORE:+$HISTIGNORE:}'__aios_ask *:__aios_fix'

__aios_osc() { printf '\e]133;%s\a' "$1"; }
__aios_b64() { printf '%s' "$1" | base64 -w0; }

# Runs what the helper approved (fd 3 of the helper): "RUN <plan> <step> <mark>" and the exact command, or "PUT" and
# the command that was typed into your prompt (it runs only when you press Enter).
__aios_run() {
  local __aios_r=$1 __aios_h __aios_c __aios_p __aios_s __aios_m __aios_rc
  while [[ -n $__aios_r ]]; do
    __aios_h=${__aios_r%%$'\n'*}
    __aios_c=${__aios_r#*$'\n'}
    __aios_c=${__aios_c%$'\n'}
    case $__aios_h in
      "RUN "*)
        read -r _ __aios_p __aios_s __aios_m <<<"$__aios_h"
        history -s -- "$__aios_c"
        __aios_osc "C;$(__aios_b64 "$__aios_c")"
        __AIOS_RUNNING="$__aios_p $__aios_s $__aios_m"
        eval -- "$__aios_c"
        __aios_rc=$?
        __AIOS_RUNNING=
        __aios_osc "D;$__aios_rc"
        __aios_r=$("$__AIOS_HELPER" done "$__aios_p" "$__aios_s" "$__aios_rc" "$__aios_m" 3>&1 1>/dev/tty) ;;
      PUT) __AIOS_PUT=$__aios_c; __aios_r= ;;
      *) __aios_r= ;;
    esac
  done
}

__aios_ask() {
  __AIOS_NOFAIL=1
  history -s -- "? $*"
  # Show your "? ..." line again where bash drew the call it was turned into (when it fits on one row).
  local __aios_p=${PS1@P}
  __aios_p=${__aios_p//$'\001'/}; __aios_p=${__aios_p//$'\002'/}; __aios_p=${__aios_p//$'\e]133;B\a'/}
  local __aios_l="__aios_ask $(printf '%q' "$*")"
  if (( ${#__aios_p} + ${#__aios_l} < ${COLUMNS:-80} )); then
    printf '\e[1A\r\e[2K%s? %s\n' "$__aios_p" "$*"
  fi
  __aios_run "$("$__AIOS_HELPER" ask "$*" 3>&1 1>/dev/tty)"
}

__aios_fix() {
  __AIOS_NOFAIL=1
  __aios_run "$("$__AIOS_HELPER" fix 3>&1 1>/dev/tty)"
}

ai() {
  if [[ $1 == fix && $# == 1 ]]; then __aios_fix; else command ai "$@"; fi
}

# Enter: "? ..." becomes an ask; a fix put in your prompt is logged when you run it; the recorder gets the start mark.
__aios_accept() {
  local line=$READLINE_LINE
  if [[ $line =~ ^[[:space:]]*\?[[:space:]]+(.+)$ ]]; then
    READLINE_LINE="__aios_ask $(printf '%q' "${BASH_REMATCH[1]}")"
    READLINE_POINT=${#READLINE_LINE}
    return
  fi
  if [[ $line =~ ^[[:space:]]*(ai[[:space:]]+fix|__aios_fix)[[:space:]]*$ ]]; then
    return
  fi
  if [[ -n $__AIOS_PUT && $line == "$__AIOS_PUT" ]]; then
    __AIOS_PUT=
    if ! "$__AIOS_HELPER" ranput "$line" 3>/dev/null; then
      READLINE_LINE=
      READLINE_POINT=0
      return
    fi
  fi
  [[ -n ${line//[[:space:]]/} ]] || return
  __AIOS_RAN=1
  __aios_osc "C;$(__aios_b64 "$line")"
}

__aios_f1() {
  if [[ -z ${READLINE_LINE//[[:space:]]/} ]]; then
    READLINE_LINE=__aios_fix
    READLINE_POINT=${#READLINE_LINE}
  fi
}

__aios_ctrl_a() {
  if [[ $READLINE_LINE =~ ^[[:space:]]*\?[[:space:]]+(.*)$ ]]; then
    READLINE_LINE=${BASH_REMATCH[1]}
  else
    READLINE_LINE="? ${READLINE_LINE#"${READLINE_LINE%%[![:space:]]*}"}"
  fi
  READLINE_POINT=${#READLINE_LINE}
}

__aios_prompt() {
  local rc=$?
  if [[ -n $__AIOS_RUNNING ]]; then          # a step was interrupted (Ctrl+C, or Svareon was stopped)
    local __a=($__AIOS_RUNNING)
    __AIOS_RUNNING=
    __aios_osc "D;130"
    "$__AIOS_HELPER" done "${__a[0]}" "${__a[1]}" 130 "${__a[2]}" --interrupted 3>/dev/null
  fi
  if [[ -n $__AIOS_RAN ]]; then
    __AIOS_RAN=
    __aios_osc "D;$rc"
    if (( rc != 0 && rc != 130 )) && [[ -z $__AIOS_NOFAIL ]]; then
      __aios_run "$("$__AIOS_HELPER" failed "$rc" 3>&1 1>/dev/tty)"
    fi
  fi
  __AIOS_NOFAIL=
  [[ $PS1 == *'133;B'* ]] || PS1+='\[\e]133;B\a\]'
  __aios_osc A
  return $rc
}

PROMPT_COMMAND="__aios_prompt${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
PS1+='\[\e]133;B\a\]'
bind -x '"\C-x\C-a": __aios_accept'
bind '"\C-m": "\C-x\C-a\C-j"'
bind -x '"\e[65;6u": __aios_ctrl_a'
bind -x '"\e[97;6u": __aios_ctrl_a'
bind -x '"\C-x\C-f": __aios_f1'
bind '"\eOP": "\C-x\C-f\C-m"'
bind '"\e[11~": "\C-x\C-f\C-m"'
