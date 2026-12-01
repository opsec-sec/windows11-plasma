# Windows 11 for KDE Plasma

**English** · [Русский](README.ru.md)

A Windows 11-style dark theme, taskbar, Start menu, system tray, window switcher, and customized Dolphin file manager. Dolphin places tabs above the navigation bar and the search box on the right. Its Home page shows Quick access, Favorites, and recent local files.

**Ctrl+Shift+Esc** opens the Windows-style Task Manager (GTK 3, PyGObject, Pycairo, and psutil). It is also available from the taskbar context menu.

![Start menu](assets/start-menu.jpg)

![Explorer and Task Manager](assets/explorer-task-manager.jpg)

## Installation

Target system: Arch Linux with KDE Plasma 6.8.x and Dolphin 26.08.3. You need the build dependencies for Dolphin and Plasma applets (a C++20 compiler, Qt 6, KDE Frameworks 6, libplasma, KF6 Purpose, ECM, CMake, and Ninja), plus Git, Python 3, curl, and Kvantum.

From the repository directory, run this as your regular user in a KDE graphical session:

```sh
./setup.sh
```

The script downloads pinned versions of Dolphin, KDE-Windows-Modern, and menu-11-next, applies patches, and builds the components. Installation **replaces your current Plasma panel layout**. Before making changes, the script backs up your panel and Dolphin settings to `~/.local/share/windows-modern/before-setup.*`. To limit the build to two parallel jobs, run `JOBS=2 ./setup.sh`.

The system `/usr/bin/dolphin` stays in place. The desktop launcher opens the customized Dolphin in KDE and the system version in other sessions. The installer downloads the wallpaper and Store icon separately and verifies their checksums.

This is a KDE implementation: system dialogs, context menus, and some layout details differ from Windows. A full installation on a fresh profile has not yet been tested.
