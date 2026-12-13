import QtQuick
import QtQuick.Controls.Basic

// A one-line text box in the current theme.
TextField {
    id: f
    property string placeholder: ""
    property alias value: f.text
    signal edited(string v)
    placeholderText: placeholder
    placeholderTextColor: app.th.muted
    color: app.th.text
    font.family: app.th.font; font.pixelSize: app.fs(14)
    selectByMouse: true
    implicitHeight: 34
    leftPadding: 10; rightPadding: 10
    background: Rectangle {
        radius: app.th.radius
        color: app.th.card
        border.width: f.activeFocus ? 2 : 1
        border.color: f.activeFocus ? app.th.accent : app.th.line
    }
    onTextEdited: f.edited(f.text)
}
