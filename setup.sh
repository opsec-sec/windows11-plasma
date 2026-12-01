#!/usr/bin/env bash
# Arch Linux / Plasma 6.8. Run as the logged-in KDE user.
set -euo pipefail
repo="$(cd -- "$(dirname -- "$0")" && pwd)"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
root="$data/windows-modern"
cache="${XDG_CACHE_HOME:-$HOME/.cache}/windows11-plasma"
if [[ $EUID == 0 || ":${XDG_CURRENT_DESKTOP:-}:" != *:KDE:* ]]; then
    echo "Run from your Plasma session, without sudo." >&2
    exit 1
fi
if [[ "$data" != "$HOME/.local/share" || "$config" != "$HOME/.config" ]]; then
    echo "The upstream theme installer requires default KDE data/config paths." >&2
    exit 1
fi
if [[ "$(dolphin --version)" != *26.08.3* || "$(plasmashell --version)" != *6.8.* ]]; then
    echo "This native build targets Dolphin 26.08.3 and Plasma 6.8.x." >&2
    exit 1
fi
for cmd in git cmake ninja curl patch kwriteconfig6 kvantummanager kpackagetool6 flock gtk-update-icon-cache; do
    command -v "$cmd" >/dev/null || { echo "Missing dependency: $cmd" >&2; exit 1; }
done
mkdir -p "$cache" "$root"
exec 9>"$cache/setup.lock"
flock -n 9 || { echo "Setup is already running." >&2; exit 1; }
checkout() {
    local url=$1 rev=$2 dir=$3
    if [[ ! -d "$dir/.git" ]]; then
        git init -q "$dir"
        git -C "$dir" remote add origin "$url"
    fi
    if ! git -C "$dir" rev-parse --verify HEAD >/dev/null 2>&1; then
        git -C "$dir" fetch --depth 1 origin "$rev"
        git -C "$dir" checkout --detach FETCH_HEAD
    fi
    [[ "$(git -C "$dir" rev-parse HEAD)" == "$rev" ]] || { echo "Unexpected revision: $dir" >&2; return 1; }
}
apply_patch() {
    local dir=$1 file=$2
    if ! git -C "$dir" apply --reverse --check "$file" 2>/dev/null; then
        git -C "$dir" apply --check "$file"
        git -C "$dir" apply "$file"
    fi
}
theme="$cache/theme"
dolphin="$cache/dolphin"
menu="$cache/menu11"
checkout https://github.com/Jeysef/KDE-Windows-Modern.git f5d537260c0979eff8e175ed9b9b1218bacb3452 "$theme"
checkout https://github.com/KDE/dolphin.git 2fdee206603fd3a21928984e9a3d404e82ae9890 "$dolphin"
checkout https://github.com/Eisteed/menu-11-next.git eda5490e4e0b66c2bf7fe1c9594ab9ba605545c7 "$menu"
dolphin_patches=(dolphin dolphin-appearance explorer-home tab-edge command-icons icon-size folder-sidebar explorer-drives explorer-focus explorer-caption explorer-opaque)
# Later patches can modify the context of earlier patches. Resume after the
# newest installed patch rather than reverse-checking from the beginning.
for ((i=${#dolphin_patches[@]}-1; i>=0; i--)); do
    if git -C "$dolphin" apply --reverse --check "$repo/patches/${dolphin_patches[i]}.patch" 2>/dev/null; then break; fi
done
for patch_name in "${dolphin_patches[@]:i+1}"; do
    apply_patch "$dolphin" "$repo/patches/$patch_name.patch"
done
if ! git -C "$menu" apply --reverse --check "$repo/patches/start-categories.patch" 2>/dev/null; then
    apply_patch "$menu" "$repo/patches/menu11.patch"
    apply_patch "$menu" "$repo/patches/start-categories.patch"
fi
apply_patch "$theme" "$repo/patches/tray-flyouts.patch"
# Migrate cached copies of the previously patched Task View button.
sed -i 's/arguments: \["Windows11TaskView", "default"\]/arguments: ["Overview", "default"]/' "$theme/plasma/applets/org.kde.windowsmodern.taskview/contents/ui/main.qml"
cmake -S "$repo/panel-menu" -B "$cache/build-panel-menu" -G Ninja
cmake --build "$cache/build-panel-menu"
bash "$repo/scripts/install-task-manager.sh" "$theme"
install -Dm755 "$cache/build-panel-menu/windows11.panelmenu.so" "$root/qt-plugins/plasma/containmentactions/windows11.panelmenu.so.new"
mv -f "$root/qt-plugins/plasma/containmentactions/windows11.panelmenu.so.new" "$root/qt-plugins/plasma/containmentactions/windows11.panelmenu.so"
for component in dolphin tray; do
    src="$dolphin"
    target=dolphin
    if [[ "$component" == tray ]]; then
        src="$theme/plasma/applets/org.kde.windowsmodern.systemtray"
        target=all
    fi
    cmake -S "$src" -B "$cache/build-$component" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
    cmake --build "$cache/build-$component" --target "$target" --parallel "${JOBS:-3}"
done
backup=$(mktemp -d "$root/before-setup.XXXXXX")
for path in .config/dolphinrc .config/plasmashellrc .config/plasma-org.kde.plasma.desktop-appletsrc \
    .local/share/applications/org.kde.dolphin.desktop .local/share/kxmlgui5/dolphin/dolphinui.rc \
    .config/plasmanotifyrc .config/kwinrulesrc .config/kxkbrc .local/state/dolphinstaterc; do
    if [[ -f "$HOME/$path" ]]; then
        mkdir -p "$backup/$(dirname "$path")"
        cp -p "$HOME/$path" "$backup/$path"
    fi
done
source "$theme/scripts/install-lib.sh"
source "$theme/scripts/config-backup.sh"
snapshot_configs "Windows 11 Plasma setup"
if systemctl --user cat driftwm.service >/dev/null 2>&1 &&
   ! systemctl --user cat driftwm.service | grep -F 'appearance-profile' >/dev/null; then
    install -Dm755 "$repo/scripts/driftwm-profile" "$root/driftwm-profile"
    "$root/driftwm-profile" init
    mkdir -p "$config/systemd/user/driftwm.service.d"
    printf '[Service]\nExecStartPre="%s" enter\nExecStopPost="%s" leave\n' "$root/driftwm-profile" "$root/driftwm-profile" \
        > "$config/systemd/user/driftwm.service.d/20-windows11-appearance.conf"
fi
export WM_BATCH=1
for part in themes icons startmenu digitalclock showdesk taskbarbuttons layout lookfeel alttab; do
    bash "$theme/scripts/install-$part.sh"
done
unset WM_BATCH
if [[ -d "$data/plasma/plasmoids/menu.11.next" ]]; then op=--upgrade; else op=--install; fi
kpackagetool6 --type Plasma/Applet "$op" "$menu"
python3 "$repo/scripts/taskbar-icons.py"
"$repo/scripts/install-binaries.sh" "$cache/build-dolphin" "$cache/build-tray"
# Build a complete shell overlay. KPackage rejects symlinks into the system shell.
overlay="$data/plasma/shells/org.kde.plasma.desktop"
mkdir -p "$(dirname "$overlay")"
stage=$(mktemp -d "$(dirname "$overlay")/.windows11-shell.XXXXXX")
cp -aL /usr/share/plasma/shells/org.kde.plasma.desktop/. "$stage/"
cp -a "$theme/plasma/shells/org.kde.windowsmodern.lockscreen/contents/lockscreen/." "$stage/contents/lockscreen/"
patch -d "$stage/contents/views" -p1 < "$repo/patches/desktop-selection.patch"
if [[ -e "$overlay" ]]; then mv "$overlay" "$backup/previous-shell"; fi
mv "$stage" "$overlay"
kwriteconfig6 --file plasmashellrc --group Shell --key ShellPackage org.kde.plasma.desktop
if systemctl --user cat caelestia-shell.service >/dev/null 2>&1; then
    systemctl --user disable --now caelestia-shell.service
fi
apply_lookandfeel org.kde.windowsmodern.dark reset
apply_kvantum_engine dark
post_kwin_borders
post_kwin_alt_tab_switcher
bash "$repo/scripts/appearance.sh" "$repo" "$cache" "$theme"
systemctl --user stop plasma-plasmashell.service
trap 'systemctl --user start plasma-plasmashell.service' EXIT
if ! python3 "$repo/scripts/panel.py"; then
    echo "Panel changes were not applied; settings were saved to $backup" >&2
    exit 1
fi
systemctl --user start plasma-plasmashell.service
trap - EXIT
qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript "$(cat "$repo/scripts/taskbar-layout.js")"
plasma-apply-wallpaperimage "$data/wallpapers/Windows-11-Bloom-Dark.jpg"
echo "Installed. Original settings: $backup"
