import QtQuick

// A row of buttons where one is picked (sign-in length, answer detail, history days...).
// options: [[value, label], ...]
Rectangle {
    id: sg
    property var options: []
    property var value
    property bool small: false          // a lower row (lists of many picks)
    property var tones: ({})            // value -> colour of the picked button (default: the theme's primary)
    signal picked(var v)
    implicitWidth: srow.implicitWidth + 6; implicitHeight: small ? 28 : 34
    radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
    Row {
        id: srow; anchors.centerIn: parent; spacing: 2
        Repeater {
            model: sg.options
            delegate: Rectangle {
                readonly property bool on: sg.value === modelData[0]
                width: sl.implicitWidth + (sg.small ? 16 : 24); height: sg.small ? 22 : 28; radius: app.th.radius
                color: on ? (sg.tones[modelData[0]] || app.th.primary) : (sma.containsMouse ? app.th.hover : "transparent")
                Text { textFormat: Text.PlainText; id: sl; anchors.centerIn: parent; text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(sg.small ? 12 : 13)
                       font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0; color: parent.on ? app.th.inkAccent : app.th.text }
                MouseArea { id: sma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: sg.picked(modelData[0]) }
            }
        }
    }
}
