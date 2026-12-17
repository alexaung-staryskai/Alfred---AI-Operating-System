// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 top bar: Stop. While the AI is idle it is a quiet round icon; while the AI acts (mouse and keyboard, a
// setting, mail, the screen) it becomes a red "AI acting · Stop" pill with a pulsing light (still with reduced
// motion). After Stop it reads "Stopped" until Resume all. A click always stops everything, as Super + Esc does.
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: sc
    readonly property bool acting: !!app.acting && !app.frozen
    readonly property string mode: app.frozen ? "stopped" : acting ? "acting" : "idle"
    // ink on the filled red: white on Default, the theme's dark ink on Helm and Aurora (their reds are light)
    readonly property color ink: app.th.dark ? app.th.inkAccent : "#ffffff"
    readonly property string label: mode === "acting" ? "AI acting · Stop" : mode === "stopped" ? "Stopped" : ""
    readonly property bool pulsing: pulse.running

    implicitHeight: 36
    implicitWidth: mode === "idle" ? 36 : row.implicitWidth + 30

    radius: app.th.helm ? 4 : 18
    color: mode !== "idle" ? (ma.containsMouse ? Qt.darker(app.th.danger, 1.08) : app.th.danger)
         : ma.containsMouse || activeFocus ? app.th.hover : app.th.button
    border.width: activeFocus ? 2 : 1
    border.color: activeFocus ? app.th.text : mode !== "idle" ? app.th.danger : app.th.line
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: mode === "acting" ? "AI is acting" + (app.acting && app.acting.what ? ": " + app.acting.what : "") + ". Stop all AI actions."
                   : mode === "stopped" ? "All AI actions are stopped" : "Stop all AI actions"
    Keys.onReturnPressed: app.stopAll()
    Keys.onSpacePressed: app.stopAll()

    // idle: a small red square in a quiet circle
    Rectangle {
        visible: sc.mode === "idle"
        anchors.centerIn: parent; width: 12; height: 12; radius: 2; color: ma.containsMouse ? app.th.danger : app.th.muted
    }
    Row {
        id: row
        visible: sc.mode !== "idle"
        anchors.centerIn: parent; spacing: 8
        Rectangle {             // the light: pulses while the AI acts, steady when motion is reduced
            objectName: "stopLight"
            width: 10; height: 10; radius: app.th.helm ? 1 : 5; anchors.verticalCenter: parent.verticalCenter
            color: sc.mode === "stopped" ? "transparent" : sc.ink
            border.width: sc.mode === "stopped" ? 0 : 0
            SequentialAnimation on opacity {
                id: pulse
                running: sc.mode === "acting" && app.motion; loops: Animation.Infinite
                onRunningChanged: if (!running) parent.opacity = 1
                NumberAnimation { to: 0.3; duration: 650; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 650; easing.type: Easing.InOutSine }
            }
            Rectangle { visible: sc.mode === "stopped"; anchors.centerIn: parent; width: 10; height: 10; radius: 2; color: sc.ink }
        }
        Text { textFormat: Text.PlainText;
            text: app.th.up(sc.label); anchors.verticalCenter: parent.verticalCenter
            font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1 : 0
            color: sc.ink
        }
    }
    MouseArea {
        id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
        onClicked: app.stopAll()
    }
    ToolTip.visible: ma.containsMouse; ToolTip.delay: 400
    ToolTip.text: sc.mode === "acting" ? (app.acting.title ? app.acting.title + ": " : "") + (app.acting.what || "The AI is acting") + ". Click or press Super + Esc to stop."
                : sc.mode === "stopped" ? "All AI actions are stopped. Resume all is in the red bar."
                : "Stop all AI actions (Super + Esc)"
}
