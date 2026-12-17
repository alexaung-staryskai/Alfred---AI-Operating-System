// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 DK-2: the desk's start screen. Until the service answers and your account has been read, the desk shows this
// solid screen (Svareon's wings and one line) and takes no clicks or keys, so nothing can be started before the desk
// knows whether a computer password must be chosen first. If the service doesn't answer in time, or the account
// can't be read after a few tries, it says so plainly with Try again and Power (log out, restart, shut down). It
// never lets the desk be used without the account (a first start must choose the computer password first).
// The Stop key is the compositor's, so it works here too.
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: ds
    property bool waiting: true          // set by main.qml: not online, or the account not read yet
    property bool skip: false            // test pictures and fixture runs
    readonly property bool shown: waiting && !skip
    property real since: Date.now()
    property real nowMs: Date.now()
    readonly property bool slow: nowMs - since > 40000
    readonly property bool stuck: (app.online && app.acctFailed) || (!app.online && slow)
    signal power()

    visible: shown
    color: app.th.bg
    Accessible.role: Accessible.Pane
    Accessible.name: line.text
    onShownChanged: if (shown) { since = Date.now(); nowMs = since }
    Timer { interval: 2000; repeat: true; running: ds.shown && !ds.slow; onTriggered: ds.nowMs = Date.now() }

    // swallow every click and key while it shows
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons; onWheel: function(w) { w.accepted = true } }
    focus: shown
    Keys.onPressed: function(e) { e.accepted = true }

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(460, parent.width - 48)
        spacing: 16
        Image {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 72; Layout.preferredHeight: 54
            source: app.th.dark ? "brand/wings-dark.png" : "brand/wings-light.png"
            fillMode: Image.PreserveAspectFit; smooth: true; mipmap: true
            sourceSize.width: 192; sourceSize.height: 144
            Accessible.ignored: true
        }
        Text { textFormat: Text.PlainText;
            id: line
            Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
            text: ds.stuck ? (app.online ? "Svareon couldn't read your account." : "The Svareon service isn't answering yet.")
                           : app.online ? "Reading your account…" : "Starting Svareon…"
            font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.DemiBold; color: app.th.text
        }
        Text {
            visible: ds.stuck
            Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
            text: "Try again in a moment. If it keeps happening, restart the computer from Power."
            font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted
        }
        Row {                            // three quiet dots while it waits (no animation once it shows the desk)
            visible: !ds.stuck
            Layout.alignment: Qt.AlignHCenter
            spacing: 8
            Repeater {
                model: 3
                delegate: Rectangle {
                    width: 8; height: 8; radius: 4; color: app.th.accent
                    opacity: app.motion ? 0.3 : 0.8
                    SequentialAnimation on opacity {
                        running: ds.shown && !ds.stuck && app.motion; loops: Animation.Infinite
                        PauseAnimation { duration: index * 200 }
                        NumberAnimation { to: 1; duration: 300 } NumberAnimation { to: 0.3; duration: 300 }
                        PauseAnimation { duration: (2 - index) * 200 }
                    }
                }
            }
        }
        RowLayout {
            visible: ds.stuck
            Layout.alignment: Qt.AlignHCenter
            spacing: 10
            Btn { text: "Try again"; kind: "primary"
                  onClicked: { ds.since = Date.now(); ds.nowMs = ds.since; if (app.online) app.retryAcct(); else app.refresh() } }
            Btn { text: "Power"; onClicked: ds.power() }
        }
    }
}
