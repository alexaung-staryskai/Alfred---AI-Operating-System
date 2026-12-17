import QtQuick

// A button drawn in the current theme. kind: normal | primary | amber | danger | ghost
Rectangle {
    id: b
    property string text: ""
    property string kind: "normal"
    property bool enabled2: true
    property bool small: false
    signal clicked()
    implicitHeight: small ? 28 : 34
    implicitWidth: Math.ceil(label.implicitWidth) + (small ? 22 : 28) + (b.text.indexOf("…") >= 0 ? 6 : 0)
    radius: app.th.radius
    opacity: enabled2 ? 1 : 0.45
    color: {
        if (kind === "primary") return ma.containsMouse ? Qt.darker(app.th.primary, 1.1) : app.th.primary
        if (kind === "amber") return ma.containsMouse ? Qt.darker(app.th.amber, 1.1) : app.th.amber
        if (kind === "danger") return ma.containsMouse ? Qt.darker(app.th.danger, 1.1) : app.th.danger
        if (kind === "ghost") return ma.containsMouse ? app.th.hover : "transparent"
        return ma.containsMouse ? app.th.hover : app.th.button
    }
    border.width: (kind === "normal" || kind === "ghost") ? 1 : 0
    border.color: app.th.line
    Text { textFormat: Text.PlainText;
        id: label
        anchors.centerIn: parent
        // shrinks a little, then elides, when the button is narrower than its words
        width: Math.min(implicitWidth, b.width - 10)
        fontSizeMode: Text.HorizontalFit; minimumPixelSize: Math.min(font.pixelSize, 10)
        elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter
        text: app.th.helm ? b.text.toUpperCase() : b.text
        font.letterSpacing: app.th.helm ? 1 : 0
        font.family: app.th.font
        font.pixelSize: app.fs(b.small ? 12 : 13)
        font.weight: Font.DemiBold
        color: (b.kind === "primary" || b.kind === "danger") ? app.th.inkAccent
             : (b.kind === "amber" ? app.th.inkAmber : app.th.text)
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: if (b.enabled2) b.clicked()
    }
}
