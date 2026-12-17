import QtQuick
import QtQuick.Layouts

// A section heading. Helm draws it as a soft bar with a coloured block on the left.
Rectangle {
    id: h
    property string text: ""
    property color block: app.th.c1
    property bool big: false
    Layout.fillWidth: true
    implicitHeight: app.th.helm ? 30 : label.implicitHeight
    color: app.th.helm ? app.th.soft : "transparent"
    radius: app.th.helm ? 2 : 0
    Rectangle { visible: app.th.helm; width: 6; height: parent.height; color: h.block }
    Text { textFormat: Text.PlainText;
        id: label
        anchors.verticalCenter: parent.verticalCenter
        x: app.th.helm ? 14 : 0
        text: app.th.up(h.text)
        font.family: app.th.font
        font.pixelSize: app.fs(h.big ? (app.th.caps ? 14 : 22) : 13)
        font.weight: Font.Bold
        font.letterSpacing: app.th.caps ? 2 : 0
        color: h.big || app.th.helm ? app.th.text : app.th.muted
    }
}
