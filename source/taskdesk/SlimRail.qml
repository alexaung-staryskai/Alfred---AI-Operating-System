// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 Home: a slim side panel. Closed it is a 64 px strip of icons; pointing at it (or moving the keyboard into it)
// opens it to its full width over the field, and it closes a moment after the pointer leaves. The pin keeps it open
// (for this session). Solid panel, no blur: the desk has no GPU to spare. With reduced motion it opens at once.
import QtQuick
import QtQuick.Controls.Basic
import "homeicons.js" as Ico

Rectangle {
    id: rl
    property string side: "left"          // left | right
    property string title: ""
    property int slimW: 64
    property int fullW: 300
    property bool pinned: false
    property bool forceOpen: false        // tests
    default property alias content: fullBox.data
    property alias tiles: tileBox.data
    readonly property bool hovering: hv.hovered
    readonly property bool focusInside: { var f = Window.activeFocusItem; while (f) { if (f === rl) return true; f = f.parent } return false }
    property bool want: false
    readonly property bool open: pinned || forceOpen || want
    function openNow() { outT.stop(); want = true }

    width: open ? fullW : slimW
    clip: true
    radius: app.th.cardRadius
    color: app.th.card
    border.width: 1; border.color: app.th.line
    Accessible.role: Accessible.Pane
    Accessible.name: title + (open ? "" : ", closed. Point at it or Tab into it to open.")
    Behavior on width { enabled: app.motion; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    Rectangle {     // a soft shadow when it lies open over the field
        z: -1; visible: rl.open && !rl.pinned; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4
        radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14)
    }

    HoverHandler { id: hv; onHoveredChanged: if (hovered) { outT.stop(); inT.restart() } else { inT.stop(); if (!rl.focusInside) outT.restart() } }
    onFocusInsideChanged: if (focusInside) openNow(); else if (!hovering) outT.restart()
    Timer { id: inT; interval: app.motion ? 120 : 0; onTriggered: rl.want = true }
    Timer { id: outT; interval: 260; onTriggered: rl.want = false }

    // closed: the strip of icons
    Item {
        id: tileBox
        visible: opacity > 0
        opacity: rl.open ? 0 : 1
        Behavior on opacity { enabled: app.motion; NumberAnimation { duration: 120 } }
        x: rl.side === "left" ? 0 : rl.width - rl.slimW
        width: rl.slimW; height: rl.height
    }
    // open: everything
    Item {
        id: fullBox
        visible: opacity > 0
        opacity: rl.open ? 1 : 0
        Behavior on opacity { enabled: app.motion; NumberAnimation { duration: 160 } }
        x: rl.side === "left" ? 0 : rl.width - rl.fullW
        width: rl.fullW; height: rl.height
    }
    // the pin: keep this panel open
    Rectangle {
        visible: rl.open
        x: rl.width - width - 10; y: 10; z: 3
        width: 30; height: 30; radius: app.th.helm ? 4 : 15
        color: rl.pinned ? app.th.soft : (pma.containsMouse || activeFocus ? app.th.hover : app.th.button)
        border.width: activeFocus ? 2 : 1; border.color: rl.pinned || activeFocus ? app.th.primary : app.th.line
        activeFocusOnTab: true
        Accessible.role: Accessible.CheckBox; Accessible.name: "Keep this panel open"; Accessible.checked: rl.pinned
        Keys.onSpacePressed: rl.pinned = !rl.pinned
        Keys.onReturnPressed: rl.pinned = !rl.pinned
        PathIcon { anchors.centerIn: parent; width: 15; height: 15; d: Ico.pin; ink: rl.pinned ? app.th.primary : app.th.text }
        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: rl.pinned = !rl.pinned }
        ToolTip.visible: pma.containsMouse; ToolTip.delay: 400; ToolTip.text: rl.pinned ? "Let this panel close again" : "Keep this panel open"
    }
}
