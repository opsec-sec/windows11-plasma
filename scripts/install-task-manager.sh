#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
manager="$data/windows-modern/task-manager/taskmgr.py"
/usr/bin/python -c 'import psutil, gi; gi.require_version("Gtk","3.0"); gi.require_foreign("cairo"); from gi.repository import Gtk' || {
    echo "Install gtk3, python-gobject, python-cairo and python-psutil first." >&2
    exit 1
}
install -Dm755 "$repo/task-manager/taskmgr.py" "$manager"
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
protocol="$(pkg-config --variable=pkgdatadir wayland-protocols)/staging/ext-background-effect/ext-background-effect-v1.xml"
wayland-scanner client-header "$protocol" "$build/background-effect.h"
wayland-scanner private-code "$protocol" "$build/protocol.c"
cc -shared -fPIC -O2 -I"$build" "$repo/task-manager/blur.c" "$build/protocol.c" \
    $(pkg-config --cflags --libs gtk+-wayland-3.0 wayland-client) -o "$build/backdrop.so"
install -m755 "$build/backdrop.so" "$(dirname "$manager")/backdrop.so.new"
mv "$(dirname "$manager")/backdrop.so.new" "$(dirname "$manager")/backdrop.so"
install -d "$(dirname "$manager")/icons"
install -m644 "$repo"/task-manager/icons/*.svg "$repo/assets/fluent/LICENSE" "$(dirname "$manager")/icons/"
mkdir -p "$data/applications"
cat > "$data/applications/windows11-task-manager.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Task Manager
Name[ru]=Диспетчер задач
Comment=Processes and performance
Exec="$manager"
Icon=utilities-system-monitor
Categories=System;Monitor;
OnlyShowIn=KDE;
X-KDE-Shortcuts=Ctrl+Shift+Esc
EOF
kbuildsycoca6
/usr/bin/python - "$1/scripts/windows-shortcuts.py" <<'PY'
import runpy, sys
module = runpy.run_path(sys.argv[1])
accel = module["GlobalAccel"]()
shortcut = module["parse"]("Ctrl+Shift+Esc")
for old in ("org.kde.plasma-systemmonitor.desktop", "io.missioncenter.MissionCenter.desktop"):
    action = [old, "_launch", "", ""]
    keys = accel.keys(action)
    if shortcut in keys: accel.set_keys(action, [k for k in keys if k != shortcut])
action = ["windows11-task-manager.desktop", "_launch", "Task Manager", "Task Manager"]
accel.register(action)
accel.set_keys(action,[shortcut],present=True)
assert shortcut in accel.keys(action), "Ctrl+Shift+Esc is assigned to another application"
PY
