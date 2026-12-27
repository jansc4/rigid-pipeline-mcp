#!/bin/bash
# Wirtualny pulpit KDE: ./run.sh POLECENIE [ARG...]
# Prywatny dbus, HOME i XDG_RUNTIME_DIR, więc prawdziwy pulpit zostaje nietknięty.
# NAME=a: nazwa pulpitu (kilka naraz), T=90: limit w sekundach, SIZE=1280x800.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
export N=${VD_DIR:-/tmp/rigid-vd}/${NAME:-a} SIZE=${SIZE:-1280x800}
export XDG_RUNTIME_DIR=/tmp/rpn-${NAME:-a}   # krótko: gniazda mają limit 108 znaków
rm -rf "$XDG_RUNTIME_DIR"; mkdir -m700 "$XDG_RUNTIME_DIR"
export HOME=$N/home; unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME
mkdir -p "$HOME"/.config "$HOME"/.local/share "$HOME"/.local/state "$HOME"/.cache
export XDG_CURRENT_DESKTOP=KDE XDG_SESSION_TYPE=wayland
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent   # bez wpływu na dźwięk i Bluetooth hosta
unset WAYLAND_DISPLAY DISPLAY DBUS_SESSION_BUS_ADDRESS
cd "$N"; ulimit -c 0   # procesy portalu padają przy zamykaniu i zostawiałyby pliki core
exec 3>&1 4>&2   # wynik polecenia; szum dbus i usług idzie do services.log
timeout -k 5 "${T:-90}" dbus-run-session -- bash "$HERE/inner.sh" "$@" >"$N/services.log" 2>&1
