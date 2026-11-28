"""Update only the widgets and ordering of a Windows Modern panel, with Plasma stopped."""
from pathlib import Path
import os
import re

path = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")) / "plasma-org.kde.plasma.desktop-appletsrc"
text = path.read_text()
parts = re.split(r"(?m)^(?=\[)", text)
next_id = max(map(int, re.findall(r"\[(\d+)\]", text)), default=0) + 1
changed_tray = False
for index, part in enumerate(parts.copy()):
    match = re.match(r"(\[Containments\]\[\d+\])\[Applets\]\[(\d+)\]\n", part)
    if not match:
        continue
    panel, start_id = match.groups()
    if re.search(r"(?m)^plugin=(org\.kde\.windowsmodern\.startmenu|menu\.11\.next)$", part):
        parts[index] = re.sub(r"(?m)^plugin=.*$", "plugin=menu.11.next", part)
        general = f"{panel}[Applets][{start_id}][Configuration][General]"
        entry = next((i for i, s in enumerate(parts) if s.startswith(general + "\n")), None)
        if entry is None:
            parts.append(general + "\n")
            entry = len(parts) - 1
        for key, value in {"icon": "start-here", "numberColumns": "6", "numberRows": "3", "displayPosition": "2"}.items():
            section = re.sub(rf"(?m)^{key}=.*\n?", "", parts[entry])
            parts[entry] = section.rstrip() + f"\n{key}={value}\n\n"
        order_idx = next((i for i,s in enumerate(parts) if s.startswith(panel+"[General]\n") and "AppletOrder=" in s), None)
        if order_idx is not None:
            order = re.search(r"(?m)^AppletOrder=(.*)$", parts[order_idx])[1].split(";")
            position = order.index(start_id) + 1 if start_id in order else len(order)
            for widget in ("search", "taskview"):
                if any(s.startswith(panel+"[Applets]") and f"plugin=org.kde.windowsmodern.{widget}\n" in s for s in parts):
                    continue
                ident = str(next_id)
                next_id += 1
                prefix = f"{panel}[Applets][{ident}]"
                parts.append(f"{prefix}\nplugin=org.kde.windowsmodern.{widget}\nimmutability=1\n\n")
                if widget == "search":
                    parts.append(f"{prefix}[Configuration][General]\nsearchMode=1\n\n")
                order.insert(position, ident)
                position += 1
            parts[order_idx] = re.sub(r"(?m)^AppletOrder=.*$", "AppletOrder="+";".join(order), parts[order_idx])
    if re.search(r"(?m)^plugin=org.kde.plasma.systemtray$", part):
        parts[index] = part.replace("plugin=org.kde.plasma.systemtray", "plugin=org.kde.windowsmodern.systemtray")
        changed_tray = True
content = "".join(parts)
for plugin, shortcut in (("org.kde.windowsmodern.systemtray", "Meta+A"), ("org.kde.plasma.notifications", "Meta+N")):
    for match in list(re.finditer(r"(?m)^(\[Containments\](?:\[\d+\]|\[Applets\])+)\n((?:[^\[\n][^\n]*\n)+)", content)):
        if f"plugin={plugin}\n" not in match[2]:
            continue
        header = match[1] + "[Shortcuts]"
        if header not in content:
            content += f"\n{header}\nglobal={shortcut}\n"
content = re.sub(r"(?m)(^\[ActionPlugins\]\[1\]\n(?:[^\[\n][^\n]*\n)*?^RightButton;NoModifier=)[^\n]+",
                 r"\g<1>windows11.panelmenu", content)
if not changed_tray and "plugin=org.kde.windowsmodern.systemtray" not in content:
    raise SystemExit("No panel system tray was found; existing layout left intact.")
tmp = path.with_suffix(".windows-modern-new")
tmp.write_text(content)
tmp.chmod(path.stat().st_mode & 0o777)
tmp.replace(path)
