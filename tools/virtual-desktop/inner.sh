#!/bin/bash
# Uruchamiane przez run.sh wewnątrz prywatnego dbus.
pipewire & sleep 1                          # bez wireplumbera: przejmowałby urządzenia hosta
X=/tmp/.X11-unix; before=$(ls $X 2>/dev/null)
kwin_wayland --virtual --width "${SIZE%x*}" --height "${SIZE#*x}" \
  --no-lockscreen $(command -v Xwayland >/dev/null && [ -d $X ] && echo --xwayland) --socket wayland-nest & sleep 3
own=$(comm -13 <(echo "$before") <(ls $X 2>/dev/null) | head -1)     # tylko własny XWayland, nigdy ten z prawdziwego pulpitu
[ -n "$own" ] && export DISPLAY=:${own#X}
export WAYLAND_DISPLAY=wayland-nest QT_QPA_PLATFORM=wayland
dbus-update-activation-environment WAYLAND_DISPLAY QT_QPA_PLATFORM XDG_CURRENT_DESKTOP XDG_RUNTIME_DIR
/usr/lib/x86_64-linux-gnu/libexec/xdg-desktop-portal-kde & sleep 1
/usr/libexec/xdg-desktop-portal --replace & sleep 2   # --replace: kwin zdążył obudzić portal bez backendu
# Zgoda na sterowanie TYLKO w tym jednorazowym pulpicie; na prawdziwym klika ją użytkownik.
gdbus call --session -d org.freedesktop.impl.portal.PermissionStore \
  -o /org/freedesktop/impl/portal/PermissionStore \
  -m org.freedesktop.impl.portal.PermissionStore.SetPermission \
  kde-authorized true remote-desktop '' "['yes']"
"$@" >&3 2>&4; code=$?
kill $(jobs -p); exit $code
