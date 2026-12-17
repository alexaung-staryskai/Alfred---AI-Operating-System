import QtQuick
import QtQuick.Layouts

// v0.8.2 (bug MEM-1): the early warning when memory runs low, at the top right of the desk. The service fills
// st.memory_warning (syswatch.py) and clears it once there is room again; Hide keeps this one out of the way until
// memory runs low the next time.
// Licensed under the Apache License, Version 2.0.
Rectangle {
    id: mw
    readonly property var w: (app.st && app.st.memory_warning) || null
    property int hiddenSince: -1
    visible: !!w && w.since !== hiddenSince
    width: 330; height: visible ? mcol.implicitHeight + 22 : 0
    radius: app.th.cardRadius
    color: app.th.card; border.width: 1; border.color: app.th.amber
    Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 3; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.12) }
    Rectangle { width: app.th.helm ? 6 : 4; height: parent.height - (app.th.helm ? 0 : 2 * parent.radius)
                y: app.th.helm ? 0 : parent.radius; color: app.th.amber }
    RowLayout {
        id: mcol; x: 16; y: 11; width: parent.width - 30; spacing: 10
        ColumnLayout {
            Layout.fillWidth: true; spacing: 3
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: app.th.up(mw.w ? mw.w.title : "")
                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.amberText }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: mw.w ? mw.w.text : ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); lineHeight: 1.15; color: app.th.text }
        }
        Text { Layout.alignment: Qt.AlignTop; text: "×"; font.pixelSize: app.fs(16); color: app.th.muted
               Accessible.name: "Hide the memory warning"
               MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor
                           onClicked: mw.hiddenSince = mw.w ? mw.w.since : -1 } }
    }
}
