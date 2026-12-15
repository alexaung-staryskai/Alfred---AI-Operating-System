import QtQuick
import QtQuick.Controls.Basic

// v0.8: the task window's ⋯ menu. Copy conversation puts every message and answer, in order, on the clipboard as plain
// text ("You" and "Svareon" with the time), with keys and tokens replaced by [hidden] (copytext.js).
//
// Licensed under the Apache License, Version 2.0.
Btn {
    id: cm
    signal copyAll()
    small: true; kind: "ghost"; text: "⋯"
    onClicked: pop.open()
    Popup {
        id: pop
        y: cm.height + 4; x: cm.width - width
        padding: 6
        background: Rectangle { color: app.th.card; radius: app.th.radius; border.width: 1; border.color: app.th.line }
        contentItem: Rectangle {
            implicitWidth: row.implicitWidth + 28; implicitHeight: 36; radius: app.th.radius
            color: rma.containsMouse ? app.th.hover : "transparent"
            Text { id: row; anchors.verticalCenter: parent.verticalCenter; x: 14; text: "Copy conversation"
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { pop.close(); cm.copyAll() } }
        }
    }
}
