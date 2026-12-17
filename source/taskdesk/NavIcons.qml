// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 top bar: the desk's views as three round icons (Home, Dashboard, History), next to the Svareon menu.
// The Deck is no longer a view of its own: its cards open from the Deck handle in the bottom bar (DeckTray.qml).
import QtQuick
import QtQuick.Controls.Basic
import "homeicons.js" as Ico

Rectangle {
    id: nv
    readonly property var views: [["home", "Home", Ico.home], ["dashboard", "Dashboard", Ico.dashboard], ["history", "History", Ico.history]]
    implicitWidth: row.implicitWidth + 8; implicitHeight: 40
    radius: app.th.helm ? 4 : height / 2
    color: app.th.button; border.width: 1; border.color: app.th.line
    Accessible.role: Accessible.PageTabList
    Accessible.name: "Desk views"
    Row {
        id: row; anchors.centerIn: parent; spacing: 2
        Repeater {
            model: nv.views
            delegate: Rectangle {
                id: b
                // the Deck's own screen (still reachable from the Deck handle) lights Home, where its cards live now
                readonly property bool on: app.page === "desk" && (app.deskView === modelData[0] || (modelData[0] === "home" && app.deskView === "deck"))
                width: 32; height: 32; radius: app.th.helm ? 3 : 16
                color: on ? app.th.primary : (ma.containsMouse || activeFocus ? app.th.hover : "transparent")
                border.width: activeFocus ? 2 : 0; border.color: app.th.primary
                activeFocusOnTab: true
                Accessible.role: Accessible.PageTab
                Accessible.name: modelData[1]
                Accessible.selected: on
                Keys.onReturnPressed: app.setView(modelData[0])
                Keys.onSpacePressed: app.setView(modelData[0])
                PathIcon { anchors.centerIn: parent; width: 18; height: 18; d: modelData[2]; line: 1.9
                           ink: b.on ? app.th.inkAccent : app.th.text }
                MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.setView(modelData[0]) }
                ToolTip.visible: ma.containsMouse; ToolTip.delay: 400; ToolTip.text: modelData[1]
            }
        }
    }
}
