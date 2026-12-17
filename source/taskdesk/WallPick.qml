import QtQuick
import QtQuick.Layouts

// v0.7: the Deck wallpaper choices, as a grid of small previews: the eight photos that come with Svareon
// (made with ChatGPT, see wallpapers/CREDITS.txt), Calm (the v0.6 gradient in your theme's colours) and
// your own picture. Used by the Deck's Wallpaper button and by Settings, Appearance.
// Licensed under the Apache License, Version 2.0. See LICENSE.
GridLayout {
    id: wp
    property string wall: "wave-glow"
    property string pictureUrl: ""
    property var photos: []                 // [{id, name, file}] from GET /api/deck
    property int thumbH: 58
    signal picked(string id)
    signal pickOwn()
    columns: 4; columnSpacing: 10; rowSpacing: 10
    readonly property var legacy: ({ plain: "Plain", horizon: "Horizon", dots: "Soft dots", grid: "Grid" })
    readonly property var items: {
        var out = (wp.photos || []).map(function(p) { return { id: p.id, name: p.name, thumb: Qt.resolvedUrl("wallpapers/thumbs/" + p.file) } })
        out.push({ id: "calm", name: "Calm", thumb: "" })
        if (wp.legacy[wp.wall]) out.push({ id: wp.wall, name: wp.legacy[wp.wall], thumb: "" })   // a pattern picked before v0.7
        out.push({ id: "picture", name: "Your picture", thumb: wp.pictureUrl })
        return out
    }
    Accessible.role: Accessible.List; Accessible.name: "Deck wallpaper"
    Repeater {
        model: wp.items
        delegate: ColumnLayout {
            id: tile
            Layout.fillWidth: true; Layout.preferredWidth: 1; spacing: 4
            readonly property bool on: wp.wall === modelData.id
            readonly property bool own: modelData.id === "picture"
            Accessible.role: Accessible.RadioButton; Accessible.name: modelData.name; Accessible.checked: on
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: wp.thumbH; radius: app.th.radius; clip: true
                color: app.th.soft; border.width: tile.on ? 2 : 1; border.color: tile.on ? app.th.primary : tma.containsMouse ? app.th.muted : app.th.line
                DeckWall { anchors.fill: parent; anchors.margins: 2; visible: modelData.thumb === "" && !tile.own; kind: modelData.id }
                Image { anchors.fill: parent; anchors.margins: tile.on ? 2 : 1; visible: modelData.thumb !== ""
                        source: modelData.thumb; fillMode: Image.PreserveAspectCrop; sourceSize.width: 240; asynchronous: true; smooth: true }
                Text { visible: tile.own && modelData.thumb === ""; anchors.centerIn: parent; text: "+ Pick"
                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.primary }
                Rectangle { visible: tile.on; x: parent.width - 22; y: 4; width: 18; height: 18; radius: 9; color: app.th.primary
                            LineIcon { anchors.centerIn: parent; width: 12; height: 12; name: "tick"; ink: app.th.inkAccent } }
                MouseArea {
                    id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { if (tile.own && !wp.pictureUrl) wp.pickOwn(); else wp.picked(modelData.id) }
                }
            }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.name; elide: Text.ElideRight
                   font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: tile.on ? Font.Bold : Font.Normal; color: app.th.text }
        }
    }
}
