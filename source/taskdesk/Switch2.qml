import QtQuick

// An on/off switch drawn in the current theme (used by the v0.5 settings sections).
Rectangle {
    id: sw
    property bool on: false
    property bool enabled2: true
    signal toggled()
    implicitWidth: 44; implicitHeight: 26; radius: app.th.helm ? 4 : 13
    opacity: enabled2 ? 1 : 0.45
    color: on ? app.th.primary : app.th.switchOff      // v0.8.2 (#98): the off track keeps 3:1
    Rectangle { width: 20; height: 20; radius: app.th.helm ? 3 : 10; y: 3; x: sw.on ? 21 : 3; color: "#ffffff"
                Behavior on x { NumberAnimation { duration: app.motion ? 120 : 0 } } }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: if (sw.enabled2) sw.toggled() }
}
