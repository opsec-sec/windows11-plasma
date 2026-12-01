"""Match the painted icon sizes without shrinking the panel or its click targets."""
import os
from pathlib import Path

plasma = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "plasma"
applets = plasma / "plasmoids"
start = applets / "menu.11.next/contents/ui/CompactRepresentation.qml"
text = start.read_text()
for dimension in ("width", "height"):
    text = text.replace(f"parent.{dimension} * 1.15", f"parent.{dimension} * 0.9")
start.write_text(text)

for widget in ("search", "taskview"):
    path = applets / f"org.kde.windowsmodern.{widget}/contents/ui/TaskbarButton.qml"
    text = path.read_text().replace(
        "Math.max(Kirigami.Units.iconSizes.small, Math.min(width, height) - 2 * tileInset)",
        "Math.min(Kirigami.Units.iconSizes.smallMedium, Math.min(width, height))",
    )
    path.write_text(text)

tasks = plasma / "desktoptheme/Windows-modern-dark/widgets/tasks.svg"
text = tasks.read_text()
if 'id="normal-hint-top-margin"' not in text:
    hints = []
    for side in ("top", "bottom", "left", "right"):
        width, height = (1, 9) if side in ("top", "bottom") else (7, 1)
        hints.append(f'<rect id="normal-hint-{side}-margin" x="-80" y="-80" width="{width}" height="{height}"/>')
    tasks.write_text(text.replace("</svg>", "\n".join(hints) + "\n</svg>"))
