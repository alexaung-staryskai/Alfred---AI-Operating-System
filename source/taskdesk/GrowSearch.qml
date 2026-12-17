// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 top bar: search, a round icon that grows into a box while the pointer is on it, it has the keyboard, or it
// holds words (Ctrl+F). Enter shows the matches in History, which finds running, finished and stopped tasks, the
// files they made and the apps they used.
import QtQuick
import QtQuick.Controls.Basic
import "homeicons.js" as Ico

Rectangle {
    id: gs
    property int openWidth: 420
    property bool forceOpen: false        // tests
    readonly property bool open: forceOpen || hov.hovered || field.activeFocus || field.text !== ""
    implicitWidth: open ? openWidth : 36; implicitHeight: 36
    radius: app.th.helm ? 4 : 18
    clip: true
    color: app.th.button
    border.width: 1; border.color: open ? app.th.primary : app.th.line
    Behavior on implicitWidth { enabled: app.motion; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    Accessible.role: Accessible.EditableText
    Accessible.name: "Search tasks, notes and files"
    HoverHandler { id: hov }
    function go() {
        var q = field.text.trim()
        if (!q) return
        app.showInHistory("", q)
        field.text = ""; field.focus = false
    }
    Shortcut { sequence: "Ctrl+F"; enabled: app.page === "desk" && app.deskView !== "deck"; onActivated: { field.forceActiveFocus(); field.selectAll() } }
    PathIcon { x: 10; anchors.verticalCenter: parent.verticalCenter; width: 16; height: 16; d: Ico.search; line: 2 }
    MouseArea { anchors.fill: parent; cursorShape: Qt.IBeamCursor; onClicked: field.forceActiveFocus() }
    TextField {
        id: field
        x: 32; width: gs.openWidth - 32 - 58; anchors.verticalCenter: parent.verticalCenter
        opacity: gs.open ? 1 : 0
        placeholderText: "Search tasks, notes, files, also finished ones"
        placeholderTextColor: app.th.muted; color: app.th.text
        font.family: app.th.font; font.pixelSize: app.fs(14)
        background: Item {}
        activeFocusOnTab: true
        Accessible.name: "Search tasks, notes and files"
        onAccepted: gs.go()
        Keys.onEscapePressed: { text = ""; focus = false }
    }
    Text {
        x: gs.openWidth - 52; anchors.verticalCenter: parent.verticalCenter
        opacity: gs.open ? 1 : 0
        text: "Ctrl+F"; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted
    }
}
