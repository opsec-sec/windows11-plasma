import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kwin as KWin
import org.kde.kirigami as Kirigami

KWin.SceneEffect {
    id: effect
    KWin.ShortcutHandler {
        name: "Windows11TaskView"
        text: qsTr("Task View")
        sequence: "Meta+Tab"
        onActivated: effect.visible = !effect.visible
    }
    delegate: FocusScope {
        id: screenView
        focus: true
        readonly property var output: KWin.SceneView.screen
        readonly property var desktop: KWin.SceneView.currentDesktop
        KWin.WindowModel { id: windows }
        KWin.VirtualDesktopModel { id: desktops }
        Repeater {
            model: KWin.WindowFilterModel {
                windowModel: windows
                desktop: screenView.desktop
                screenName: screenView.output.name
                windowType: KWin.WindowFilterModel.Desktop
            }
            KWin.WindowThumbnail { anchors.fill: parent; wId: model.window.internalId }
        }
        Rectangle {
            anchors.fill: parent
            color: "#ad101319"
            TapHandler { onTapped: effect.visible = false }
        }
        Keys.onEscapePressed: effect.visible = false
        GridView {
            id: cards
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            anchors.topMargin: Math.max(30, parent.height * 0.09)
            anchors.bottom: desktopRow.top
            anchors.bottomMargin: 24
            readonly property int columns: Math.max(1, Math.min(4, count, Math.floor(screenView.width / 270)))
            width: Math.min(screenView.width - 32, columns * 310)
            cellWidth: width / columns
            cellHeight: cellWidth * 0.61 + 36
            focus: true
            clip: true
            model: KWin.WindowFilterModel {
                activity: KWin.Workspace.currentActivity
                desktop: screenView.desktop
                screenName: screenView.output.name
                windowModel: windows
                minimizedWindows: true
                windowType: KWin.WindowFilterModel.Normal | KWin.WindowFilterModel.Dialog
            }
            function activate(client) {
                if (!client) return
                client.minimized = false
                KWin.Workspace.activeWindow = client
                effect.visible = false
            }
            Keys.onReturnPressed: if (currentItem) activate(currentItem.client)
            Keys.onSpacePressed: if (currentItem) activate(currentItem.client)
            delegate: Item {
                id: tile
                required property var window
                required property int index
                readonly property var client: window
                width: cards.cellWidth
                height: cards.cellHeight
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 8
                    radius: 9
                    color: "#ee262626"
                    border.color: hover.hovered || (cards.activeFocus && tile.GridView.isCurrentItem) ? "#70c4f0" : "#565656"
                    HoverHandler { id: hover }
                    TapHandler { onTapped: cards.activate(tile.client) }
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        RowLayout {
                            Kirigami.Icon { source: tile.client.icon; implicitWidth: 18; implicitHeight: 18 }
                            Text { Layout.fillWidth: true; color: "white"; text: tile.client.caption; elide: Text.ElideRight }
                            Controls.ToolButton { text: "×"; Accessible.name: qsTr("Close window"); onClicked: tile.client.closeWindow() }
                        }
                        KWin.WindowThumbnail { wId: tile.client.internalId; Layout.fillWidth: true; Layout.fillHeight: true }
                    }
                }
            }
        }
        RowLayout {
            id: desktopRow
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 24
            spacing: 10
            Repeater {
                model: desktops
                Controls.Button {
                    required property var desktop
                    text: desktop.name
                    highlighted: desktop === screenView.desktop
                    onClicked: screenView.KWin.SceneView.currentDesktop = desktop
                }
            }
            Controls.Button { text: qsTr("+ New desktop"); onClicked: desktops.create(desktops.rowCount()) }
        }
    }
}
