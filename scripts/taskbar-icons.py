"""Match the painted icon sizes without shrinking the panel or its click targets."""
import os
from pathlib import Path

plasma = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "plasma"
applets = plasma / "plasmoids"
start = applets / "menu.11.next/contents/ui/CompactRepresentation.qml"
text = start.read_text()
for dimension in ("width", "height"):
    for scale in ("1.15", "0.9"):
        text = text.replace(f"parent.{dimension} * {scale}\n",
                            f"parent.{dimension} * 0.96\n")
start.write_text(text)

for widget in ("search", "taskview"):
    path = applets / f"org.kde.windowsmodern.{widget}/contents/ui/TaskbarButton.qml"
    text = path.read_text().replace(
        "Math.max(Kirigami.Units.iconSizes.small, Math.min(width, height) - 2 * tileInset)",
        "Math.min(Kirigami.Units.iconSizes.smallMedium, Math.min(width, height))",
    )
    text = text.replace(
        "Kirigami.Units.iconSizes.roundedIconSize(\n"
        "        Math.min(Kirigami.Units.iconSizes.smallMedium, Math.min(width, height)))",
        "Math.min(Kirigami.Units.iconSizes.smallMedium + 2, width, height)",
    )
    path.write_text(text)

tasks = plasma / "desktoptheme/Windows-modern-dark/widgets/tasks.svg"
text = tasks.read_text()
for side in ("top", "bottom", "left", "right"):
    vertical = side in ("top", "bottom")
    prefix = f'<rect id="normal-hint-{side}-margin" x="-80" y="-80"'
    old = prefix + (' width="1" height="9"/>' if vertical else ' width="7" height="1"/>')
    new = prefix + (' width="1" height="8"/>' if vertical else ' width="6" height="1"/>')
    text = text.replace(old, new)
    if new not in text:
        text = text.replace("</svg>", new + "\n</svg>")
tasks.write_text(text)
