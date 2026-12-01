#include <Plasma/Containment>
#include <Plasma/ContainmentActions>
#include <KPluginFactory>
#include <QAction>
#include <QProcess>
#include <QStandardPaths>
#include <QLocale>

class PanelMenu final : public Plasma::ContainmentActions
{
    Q_OBJECT
public:
    PanelMenu(QObject *parent, const QVariantList &args) : ContainmentActions(parent, args)
    {
        const bool ru = QLocale().language() == QLocale::Russian;
        monitor = new QAction(QIcon::fromTheme(QStringLiteral("utilities-system-monitor")),
                              ru ? QStringLiteral("Диспетчер задач") : QStringLiteral("Task Manager"), this);
        settings = new QAction(QIcon::fromTheme(QStringLiteral("configure")),
                               ru ? QStringLiteral("Параметры панели задач") : QStringLiteral("Taskbar settings"), this);
        connect(monitor, &QAction::triggered, this, [] {
            const QString manager = QStandardPaths::locate(QStandardPaths::GenericDataLocation, QStringLiteral("windows-modern/task-manager/taskmgr.py"));
            if (manager.isEmpty() || !QProcess::startDetached(manager, {}))
                QProcess::startDetached(QStringLiteral("plasma-systemmonitor"), {});
        });
        connect(settings, &QAction::triggered, this, [this] {
            if (auto *panel = containment()) Q_EMIT panel->configureRequested(panel);
        });
    }
    QList<QAction *> contextualActions() override { return {monitor, settings}; }
private:
    QAction *monitor;
    QAction *settings;
};

K_PLUGIN_CLASS_WITH_JSON(PanelMenu, "metadata.json")
#include "panelmenu.moc"
