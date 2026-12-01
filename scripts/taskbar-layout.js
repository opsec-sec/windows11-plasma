for (const panel of panels()) {
    const widgets = panel.widgets();
    if (panel.location !== "bottom" || !widgets.some(w => w.type === "menu.11.next")) continue;
    panel.height = 44;
    panel.floating = false;
    panel.opacity = "translucent";
    for (const widget of widgets) {
        if (widget.type === "org.kde.plasma.icontasks") {
            widget.currentConfigGroup = ["General"];
            widget.writeConfig("iconSpacing", 0);
        }
        if (widget.type !== "org.kde.windowsmodern.digitalclock") continue;
        widget.currentConfigGroup = ["General"];
        widget.writeConfig("use24hFormat", 2);
        widget.writeConfig("dateFormat", "custom");
        widget.writeConfig("customDateFormat", "dd.MM.yyyy");
    }
}
