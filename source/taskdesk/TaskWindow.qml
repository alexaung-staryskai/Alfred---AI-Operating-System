import QtQuick
import QtQuick.Window
import QtQuick.Layouts

// v0.8: one task in its own top-level window (Alex: "treat it like a normal window like firefox or thunderbird").
// labwc gives windows titled "<task> · Svareon" a title bar (move, resize, minimize, maximize, close; see the window rule
// in ~/.config/labwc/rc.xml), they show in Open apps and Alt+Tab, and clicking outside no longer closes them. Closing the
// window never stops the task. While the AI acts in this task the title starts with ● and the acting strip shows a Stop
// button; Super+Esc (labwc's own key) stops every AI action whichever window is in front.
//
// Licensed under the Apache License, Version 2.0.
Window {
    id: tw
    property string taskId: ""
    readonly property var t: taskId ? app.taskById(taskId) : ({})
    property bool demoActing: false     // test pictures only: show the acting strip
    readonly property bool actingHere: demoActing || !!app.acting && app.acting.task === taskId
    signal gone(string taskId)

    transientParent: null          // a window of its own, not a dialog over the desk
    flags: Qt.Window
    color: app.th.bg
    minimumWidth: 420; minimumHeight: 360
    width: app.taskWinW; height: app.taskWinH
    title: (actingHere ? "● " : "") + (t.title || "Task") + " · Svareon"
    visible: true

    // The size you leave a window at is the size the next one opens at (a plain screen preference, kept by the service).
    onWidthChanged: sizeSave.restart()
    onHeightChanged: sizeSave.restart()
    Timer { id: sizeSave; interval: 1500; onTriggered: if (tw.visibility === Window.Windowed) app.keepTaskWinSize(tw.width, tw.height) }
    onClosing: tw.gone(tw.taskId)

    property alias details: det
    readonly property alias body: frame     // the window's drawing, for test pictures

    Rectangle {
        id: frame
        anchors.fill: parent
        color: app.th.bg
        ColumnLayout {
            anchors.fill: parent; spacing: 0
            // The AI-acting strip: the same light as the desk's, for this task only
            Rectangle {
                Layout.fillWidth: true
                visible: tw.actingHere || app.frozen
                implicitHeight: 46
                color: app.frozen ? app.th.dangerSoft : app.th.amberSoft
                Rectangle { width: 4; height: parent.height; color: app.frozen ? app.th.danger : app.th.amber }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12; spacing: 10
                    Rectangle { Layout.preferredWidth: 10; Layout.preferredHeight: 10; radius: app.th.helm ? 0 : 5
                                color: app.frozen ? app.th.danger : app.th.amber
                                SequentialAnimation on opacity { running: tw.actingHere && app.motion; loops: Animation.Infinite
                                    NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 } } }
                    Text { textFormat: Text.PlainText;
                        Layout.fillWidth: true; elide: Text.ElideRight
                        text: app.frozen ? "All AI actions are stopped. Resume all is on the desk's top bar."
                                         : "AI is acting" + (app.acting && app.acting.what ? " · " + app.acting.what : "")
                        font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                        color: app.frozen ? app.th.text : app.th.amberText
                    }
                    Text { visible: !app.frozen; text: "Super+Esc"; font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.amberText }
                    Btn { visible: !app.frozen; kind: "danger"; text: "Stop"; onClicked: app.stopAll() }
                }
            }
            TaskDetails {
                id: det
                Layout.fillWidth: true; Layout.fillHeight: true
                t: tw.t
                inWindow: true
                radius: 0; border.width: 0
                onClosed: tw.close()
            }
        }
    }
}
