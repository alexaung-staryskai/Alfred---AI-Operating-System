import QtQuick
import QtQuick.Controls.Basic

// Apps inventory, left: search, where it came from (Flatpak, apt, .deb), and the list. Each row says whether you
// installed it or it came with Svareon.
//   items: the rows to show (already filtered by the page); sources: [[value, label], ...]
Item {
    id: al
    property var items: []
    property var sources: []
    property string src: "all"
    property string query: ""
    property string current: ""          // the selected row's id
    property string noun: "apps"
    readonly property int chipLetters: sources.reduce(function(n, s) { return n + s[1].length + 4 }, 0) || 1
    signal searched(string q)
    signal sourcePicked(string v)
    signal picked(string id)

    Column {
        id: head
        x: 12; y: 14; width: parent.width - 24; spacing: 10
        Field {
            id: qf
            width: parent.width
            placeholder: al.noun === "models" ? "Search models" : "Search apps"
            text: al.query
            onEdited: function(v) { al.searched(v) }
        }
        Row {
            width: parent.width; spacing: 4
            Repeater {
                model: al.sources
                delegate: Rectangle {
                    readonly property bool on: al.src === modelData[0]
                    width: (head.width - 4 * (al.sources.length - 1)) * (modelData[1].length + 4) / al.chipLetters; height: 28
                    radius: app.th.radius
                    color: on ? app.th.primary : (cma.containsMouse ? app.th.hover : app.th.card)
                    border.width: 1; border.color: on ? app.th.primary : app.th.line
                    Text { textFormat: Text.PlainText;
                        anchors.centerIn: parent; width: parent.width - 6; horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight; fontSizeMode: Text.HorizontalFit; minimumPixelSize: 9
                        text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(11.5); font.weight: Font.DemiBold
                        font.letterSpacing: app.th.caps ? 0.6 : 0
                        color: parent.on ? app.th.inkAccent : app.th.text
                    }
                    MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: al.sourcePicked(modelData[0]) }
                }
            }
        }
    }

    ListView {
        id: lv
        anchors.top: head.bottom; anchors.topMargin: 10
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.leftMargin: 12; anchors.rightMargin: 8; anchors.bottomMargin: 6
        clip: true; spacing: 2
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: lv.contentHeight > lv.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
        model: al.items
        delegate: Rectangle {
            readonly property bool cur: al.current === modelData.id
            width: lv.width - 4; height: rc.implicitHeight + 14
            radius: app.th.radius
            color: cur ? app.th.soft : (rma.containsMouse ? app.th.hover : "transparent")
            border.width: cur && app.th.dark ? 1 : 0; border.color: app.th.line
            Column {
                id: rc
                x: 10; y: 7; width: parent.width - 20; spacing: 1
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: modelData.name
                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight
                       text: modelData.source + (modelData.size_h ? " · " + modelData.size_h : "") + (modelData.kind === "tool" ? " · command" : "")
                       font.family: app.th.font; font.pixelSize: app.fs(11.5); color: app.th.muted }
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight
                       text: modelData.by === "you" ? (modelData.model ? "You added" : "You installed") : modelData.by_words
                       font.family: app.th.font; font.pixelSize: app.fs(11.5)
                       color: modelData.by === "you" ? app.th.primary : app.th.muted }
            }
            MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: al.picked(modelData.id) }
        }
        Text { textFormat: Text.PlainText;
            visible: lv.count === 0
            x: 10; y: 10; width: lv.width - 20; wrapMode: Text.Wrap
            text: "No " + al.noun + " match."
            font.family: app.th.font; font.pixelSize: app.fs(12.5); color: app.th.muted
        }
    }
}
