import QtQuick
// Section label inside a panel.
Text {
    font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold
    font.letterSpacing: app.th.caps ? 1.5 : 0; color: app.th.helm ? app.th.c1 : app.th.muted
    property string label: ""
    text: app.th.up(label)
}
