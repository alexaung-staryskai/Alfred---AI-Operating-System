// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 Home: one icon in a closed side panel, with its caption and an optional count. Clicking or Enter opens the panel.
import QtQuick

Item {
    id: tl
    property string d: ""
    property string cap: ""
    property string label: cap
    property string badge: ""
    property color badgeColor: app.th.primary
    property color badgeInk: app.th.inkAccent
    property color tint: app.th.button
    property color edge: app.th.line
    signal activated()
    width: 64; height: 64
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: label + (badge ? ", " + badge : "")
    Keys.onReturnPressed: activated()
    Keys.onSpacePressed: activated()
    Rectangle {
        id: box
        anchors.horizontalCenter: parent.horizontalCenter; y: 2
        width: 44; height: 44; radius: app.th.helm ? 4 : 12
        color: ma.containsMouse ? app.th.hover : tl.tint
        border.width: tl.activeFocus ? 2 : 1; border.color: tl.activeFocus ? app.th.primary : tl.edge
        PathIcon { anchors.centerIn: parent; width: 20; height: 20; d: tl.d; ink: app.th.text }
        Rectangle {
            visible: tl.badge !== ""
            x: parent.width - width / 2 - 4; y: -6
            width: Math.max(18, bt.implicitWidth + 8); height: 18; radius: 9
            color: tl.badgeColor
            Text { textFormat: Text.PlainText; id: bt; anchors.centerIn: parent; text: tl.badge; font.family: app.th.font; font.pixelSize: 11; font.weight: Font.Bold; color: tl.badgeInk }
        }
    }
    Text { textFormat: Text.PlainText;
        anchors.top: box.bottom; anchors.topMargin: 3; anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width - 2; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
        text: tl.cap; font.family: app.th.font; font.pixelSize: 11; color: app.th.muted
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tl.activated() }
}
