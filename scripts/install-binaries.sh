#!/usr/bin/env bash
set -euo pipefail
build_dolphin=${1:?Dolphin build directory required}
build_tray=${2:?Tray build directory required}
data=${XDG_DATA_HOME:-$HOME/.local/share}
config=${XDG_CONFIG_HOME:-$HOME/.config}
prefix="$data/windows-modern/dolphin-app"
mkdir -p "$prefix/bin" "$prefix/lib" "$data/applications"
install -m755 "$build_dolphin/bin/dolphin" "$prefix/bin/dolphin.new"
cmake "-Dexe=$prefix/bin/dolphin.new" -P "$(dirname "$0")/rpath.cmake"
mv -f "$prefix/bin/dolphin.new" "$prefix/bin/dolphin"
for library in "$build_dolphin"/bin/libdolphin*.so.6; do
    name=${library##*/}
    install -m755 "$library" "$prefix/lib/$name.new"
    mv -f "$prefix/lib/$name.new" "$prefix/lib/$name"
done
install -m755 "$(dirname "$0")/explorer-launcher" "$prefix/explorer-launcher"
assets="$(dirname "$0")/../assets"
install -m644 "$assets/explorer.qss" "$prefix/explorer.qss"
mkdir -p "$prefix/fluent"
install -m644 "$assets/fluent/"*.svg "$assets/fluent/LICENSE" "$prefix/fluent/"
python3 - "$prefix/explorer-launcher" "$data/applications/org.kde.dolphin.desktop" <<'PY'
from pathlib import Path
import sys
launcher, target = sys.argv[1:]
source = Path('/usr/share/applications/org.kde.dolphin.desktop').read_text()
lines = [line.replace('Exec=dolphin ', f'Exec="{launcher}" ', 1)
         if line.startswith('Exec=dolphin ') else line for line in source.splitlines()]
Path(target).write_text('\n'.join(lines) + '\n')
PY
plugin=org.kde.windowsmodern.systemtray.so
plugins="$data/windows-modern/qt-plugins"
mkdir -p "$plugins/plasma/applets"
install -m755 "$build_tray/lib/plasma/applets/$plugin" "$plugins/plasma/applets/$plugin.new"
mv -f "$plugins/plasma/applets/$plugin.new" "$plugins/plasma/applets/$plugin"
mkdir -p "$config/systemd/user/plasma-plasmashell.service.d"
printf '[Service]\nEnvironment="QT_PLUGIN_PATH=%s%s"\n' "$plugins" "${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}" \
    > "$config/systemd/user/plasma-plasmashell.service.d/30-windows-modern-tray.conf"
systemctl --user daemon-reload
kbuildsycoca6
