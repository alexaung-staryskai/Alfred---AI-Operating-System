import QtQuick
import QtQuick.Layouts

// v0.7: the Themes side menu (app menu > Look > Themes). The themes (v0.8.2: three), each with a small
// preview (background, card, action and needs-you colours) and a tick on the one in use,
// then a row to Settings, Appearance for the wallpaper and the rest.
// Licensed under the Apache License, Version 2.0. See LICENSE.
Rectangle {
    id: tm
    signal picked(string id)
    signal more()
    width: 300
    implicitHeight: tcol.implicitHeight + 12
    radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
    Accessible.role: Accessible.PopupMenu; Accessible.name: "Themes"
    Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 3; radius: parent.radius
                color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.12) }
    ColumnLayout {
        id: tcol; x: 6; y: 6; width: parent.width - 12; spacing: 2
        Text { Layout.fillWidth: true; leftPadding: 10; topPadding: 6; bottomPadding: 4; text: "THEMES"
               font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; font.letterSpacing: 0.8; color: app.th.muted }
        Repeater {
            model: app.th.all
            delegate: Rectangle {
                id: trow
                readonly property bool on: app.themeName === modelData[0]
                Layout.fillWidth: true; implicitHeight: Math.max(54, tname.implicitHeight + tnote.implicitHeight + 16)
                radius: app.th.radius
                color: tma.containsMouse ? app.th.hover : on ? app.th.soft : "transparent"
                Accessible.role: Accessible.RadioButton; Accessible.name: "Theme " + modelData[1]; Accessible.checked: on
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 10; spacing: 10
                    Rectangle {     // the preview: page, card, an action bar and a needs-you dot
                        Layout.preferredWidth: 52; Layout.preferredHeight: 36; radius: 6; clip: true
                        color: modelData[3]; border.width: 1; border.color: app.th.line
                        Rectangle { x: 6; y: 6; width: 28; height: 18; radius: 3; color: modelData[4] }
                        Rectangle { x: 6; y: parent.height - 9; width: 20; height: 4; radius: 2; color: modelData[5] }
                        Rectangle { x: parent.width - 13; y: 6; width: 8; height: 8; radius: 4; color: modelData[6] }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 1
                        Text { textFormat: Text.PlainText; id: tname; Layout.fillWidth: true; text: modelData[1]; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                        Text { textFormat: Text.PlainText; id: tnote; Layout.fillWidth: true; text: modelData[2]; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                    LineIcon { visible: trow.on; width: 16; height: 16; name: "tick"; ink: app.th.primary }
                }
                MouseArea { id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tm.picked(modelData[0]) }
            }
        }
        Rectangle { Layout.fillWidth: true; Layout.topMargin: 4; Layout.bottomMargin: 4; implicitHeight: 1; color: app.th.line }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 36; radius: app.th.radius
            color: mma.containsMouse ? app.th.hover : "transparent"
            Accessible.role: Accessible.MenuItem; Accessible.name: "Wallpaper and more in Settings"
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 10
                LineIcon { width: 16; height: 16; name: "wallpaper"; ink: app.th.muted }
                Text { Layout.fillWidth: true; text: "Wallpaper and more in Settings"; elide: Text.ElideRight
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            MouseArea { id: mma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tm.more() }
        }
    }
}
