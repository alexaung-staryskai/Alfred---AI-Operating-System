import QtQuick

// A card. In the HUD theme it gets a glowing edge and corner marks.
Rectangle {
    id: p
    property color edge: app.th.cardLine
    property color stripe: app.th.accent      // Helm: coloured block on the left edge
    property bool glow: false
    default property alias content: inner.data
    property int pad: 16
    color: app.th.card
    radius: app.th.cardRadius
    border.width: 1
    border.color: app.th.helm ? app.th.line : edge
    implicitHeight: inner.childrenRect.height + pad * 2

    // HUD glow
    Rectangle {
        visible: app.th.hud && p.glow
        anchors.fill: parent
        anchors.margins: -3
        radius: p.radius + 3
        color: "transparent"
        border.width: 2
        border.color: Qt.rgba(p.edge.r, p.edge.g, p.edge.b, 0.35)
        z: -1
    }
    // HUD corner marks
    Repeater {
        model: app.th.hud ? 4 : 0
        delegate: Item {
            width: 14; height: 14
            x: (index % 2 === 0) ? -1 : p.width - 13
            y: (index < 2) ? -1 : p.height - 13
            Rectangle { width: 14; height: 2; color: p.edge; y: index < 2 ? 0 : 12 }
            Rectangle { width: 2; height: 14; color: p.edge; x: index % 2 === 0 ? 0 : 12 }
        }
    }
    // Helm: 8 px block down the left edge
    Rectangle {
        visible: app.th.helm
        width: 8; height: p.height; radius: 0
        color: p.stripe
    }
    Item {
        id: inner
        x: p.pad + (app.th.helm ? 8 : 0); y: p.pad
        width: p.width - p.pad * 2 - (app.th.helm ? 8 : 0)
        height: childrenRect.height
    }
}
