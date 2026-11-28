#!/usr/bin/env bash
set -euo pipefail
repo=$1 cache=$2 theme=$3
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
mkdir -p "$data/windows-modern/Explorer Home" "$data/wallpapers"
fetch_verified() {
    local url=$1 checksum=$2 output=$3
    if ! echo "$checksum  $output" | sha256sum --check --status 2>/dev/null; then
        curl --fail --location --retry 2 "$url" -o "$output.partial"
        echo "$checksum  $output.partial" | sha256sum --check --status
        mv "$output.partial" "$output"
    fi
}
fetch_verified 'https://static.wikitide.net/windowswallpaperwiki/f/f3/Img19_%28Windows_11%29.jpg' \
    d54262032574b15ccf541e40fa13475ffb39d8682c19383e917f3ed5e8bbca71 "$data/wallpapers/Windows-11-Bloom-Dark.jpg"
fetch_verified 'https://store-images.s-microsoft.com/image/apps.23920.9007199266252480.ef650c0b-5855-42e5-95aa-16fe9d95c138.a336dde8-771a-4160-a7dc-b2f0cc3f4b6b' \
    705de8820b0293986c91687e263c529b1583efedb931376d5493c2417aad233f "$cache/store.png"
icons="$data/icons/windows-modern"
python3 - "$cache/store.png" "$icons/apps" <<'PY'
import base64, sys
from pathlib import Path
png = base64.b64encode(Path(sys.argv[1]).read_bytes()).decode()
svg = f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 300 300"><image width="300" height="300" xlink:href="data:image/png;base64,{png}"/></svg>'
for name in ['org.kde.discover.svg', 'plasmadiscover.svg']:
    (Path(sys.argv[2]) / name).write_text(svg)
PY
for name in folder-steam folder-mega folder-snap folder-vbox folder-games; do
    cp "$icons/places/folder.svg" "$icons/places/$name.svg"
done
ln -sfn microsoft-edge.svg "$icons/apps/librewolf.svg"
gtk-update-icon-cache -f "$icons"
install -Dm644 "$repo/assets/ExplorerWindowsDark.colors" "$data/color-schemes/ExplorerWindowsDark.colors"
install -Dm644 "$repo/assets/dolphinui.rc" "$data/kxmlgui5/dolphin/dolphinui.rc"
for entry in 'General AlwaysShowTabBar true' 'General HomeUrl placeholder' 'General RememberOpenedTabs false' \
    'General ModifiedStartupSettings true' 'General SortingChoice NaturalSorting' 'General DynamicView false' \
    'General GlobalViewProps false' 'General ShowFullPath false' 'General ShowStatusBar FullWidth' \
    'General ShowZoomSlider false' \
    'DetailsMode ExpandableFolders false' 'DetailsMode PreviewSize 16' 'DetailsMode IconSize 16' \
    'UiSettings ColorScheme ExplorerWindowsDark'; do
    read -r group key value <<<"$entry"
    [[ "$key" != HomeUrl ]] || value="$data/windows-modern/Explorer Home"
    kwriteconfig6 --file dolphinrc --group "$group" --key "$key" "$value"
done
props="$data/dolphin/view_properties/global/.directory"
mkdir -p "$(dirname "$props")"
for entry in 'Version=4' 'ViewMode=1' 'SortRole=text' 'SortOrder=0' 'SortFoldersFirst=true' \
    'GroupedSorting=false' 'PreviewsShown=false' 'VisibleRoles=Details_text,Details_modificationtime,Details_type,Details_size'; do
    kwriteconfig6 --file "$props" --group Dolphin --key "${entry%%=*}" "${entry#*=}"
done
kwriteconfig6 --notify --file plasmanotifyrc --group Notifications --key PopupPosition BottomRight
kwriteconfig6 --notify --file plasmanotifyrc --group Notifications --key ShowPopupTimeout false
kwriteconfig6 --notify --file plasmanotifyrc --group Notifications --key LowPriorityPopups false
kwriteconfig6 --notify --file plasmanotifyrc --group Notifications --key LowPriorityHistory true
install -Dm644 "$repo/task-view/metadata.json" "$data/kwin/effects/windows11taskview/metadata.json"
install -Dm644 "$repo/task-view/contents/ui/main.qml" "$data/kwin/effects/windows11taskview/contents/ui/main.qml"
kwriteconfig6 --file kwinrc --group Plugins --key windows11taskviewEnabled true
kwriteconfig6 --notify --file kdeglobals --group Colors:Selection --key BackgroundNormal '0,120,215'
kwriteconfig6 --notify --file kdeglobals --group KDE --key AnimationDurationFactor 1.0
for effect in squash scale maximize slidingnotifications slidingpopups fadingpopups overview; do
    kwriteconfig6 --file kwinrc --group Plugins --key "${effect}Enabled" true
done
for effect in magiclamp translucency; do
    kwriteconfig6 --file kwinrc --group Plugins --key "${effect}Enabled" false
done
if grep -qFx '[caelestia-opacity]' "$config/kwinrulesrc" 2>/dev/null; then
    kwriteconfig6 --file kwinrulesrc --group caelestia-opacity --key opacityinactive 100
fi
kwriteconfig6 --file kwinrc --group TabBox --key LayoutName org.kde.windowsmodern.alttab
for variant in Windows-modern Windows-modernDark; do
    sed -i 's/^animate_states=false$/animate_states=true/' "$config/Kvantum/Windows-modern/$variant.kvconfig"
done
busctl --user call org.kde.KWin /KWin org.kde.KWin reconfigure
python3 - "$theme/scripts/windows-shortcuts.py" <<'PY'
import runpy, sys
module = runpy.run_path(sys.argv[1])
accel = module['GlobalAccel']()
meta = 0x01000022
for action in ['launcher', 'overview', 'windowSwitcher', 'windowSwitcherReverse']:
    aid = ['caelestia-shell', 'caelestia-shortcut-' + action, '', '']
    old = accel.keys(aid)
    removed = {meta, *map(module['parse'], ['Meta+Tab','Alt+Tab','Alt+Shift+Tab'])}
    if removed.intersection(old):
        accel.set_keys(aid, [key for key in old if key not in removed])
for component, action, keys in [
    ('plasmashell','activate application launcher',[meta, 0x09000030]),
    ('kwin','Overview',[k for k in accel.keys(['kwin','Overview','','']) if k != module['parse']('Meta+Tab')]),
    ('kwin','Windows11TaskView',[module['parse']('Meta+Tab')]),
    ('kwin','Walk Through Windows',[module['parse']('Alt+Tab')]),
    ('kwin','Walk Through Windows (Reverse)',[module['parse']('Alt+Shift+Tab')])
]:
    accel.set_keys([component, action, '', ''], keys)
PY
