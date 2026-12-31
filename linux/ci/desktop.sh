#!/usr/bin/env bash
# desktop.sh COMMAND...: runs a command inside an X server without a screen,
# with a D-Bus session and Marco, the window manager of Sona's desktop.
set -eu
exec xvfb-run -a -s "-screen 0 1024x768x24" dbus-run-session --config-file="$DBUS_SESSION_CONF" -- bash -c '
  marco --no-composite --sm-disable > "${RUNNER_TEMP:-/tmp}/marco.txt" 2>&1 &
  for i in $(seq 100); do xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q "window id" && break; sleep 0.1; done
  xprop -root _NET_SUPPORTING_WM_CHECK
  "$@"' desktop "$@"
