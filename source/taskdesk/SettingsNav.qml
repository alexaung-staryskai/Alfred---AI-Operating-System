import QtQuick
import QtQuick.Controls.Basic
import "settingsnav.js" as SN

// v0.8: the Settings list down the left side, in groups (You, AI, Safety, Look, System; settingsnav.js). It shows on the
// Settings page and beside every page that moved into Settings (Model library, Skills, Routines, Tools and connections,
// Safety, Action log, Access, Apps inventory). A lock marks a page only you can change; the Safety row shows how many
// attempts were blocked today. To add a row, see the HOOK note in settingsnav.js.
// Licensed under the Apache License, Version 2.0.
Rectangle {
    id: nav
    color: app.th.dark ? Qt.darker(app.th.bg, 1.15) : Qt.darker(app.th.bg, 1.02)
    readonly property var have: (app.pages || []).map(function(p) { return p[0] })
    function shown(t) { return t.indexOf("settings/") === 0 || nav.have.indexOf(t) >= 0 }
    function isCur(t) {
        if (t.indexOf("settings/") === 0) return app.page === "settings" && app.settingsTab === t.substring(9)
        if (t === "tools") return ["tools", "mail", "google", "microsoft", "zoom", "git"].indexOf(app.page) >= 0
        return app.page === t
    }
    function go(t) { if (t.indexOf("settings/") === 0) app.openSettings(t.substring(9)); else app.page = t }
    readonly property int rowH: height < 620 ? 28 : 32
    Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: app.th.line }
    Flickable {
        id: fl
        anchors.fill: parent; anchors.rightMargin: 1
        contentWidth: width; contentHeight: col.implicitHeight + 24
        clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: fl.contentHeight > fl.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
        Column {
            id: col
            x: 12; y: 16; width: fl.width - 24; spacing: 1
            Text { textFormat: Text.PlainText; x: 8; bottomPadding: 6; text: app.th.up("Settings"); font.family: app.th.font; font.pixelSize: app.fs(app.th.helm ? 18 : 20); font.weight: Font.Bold
                   font.letterSpacing: app.th.caps ? 2 : 0; color: app.th.text }
            Repeater {
                model: SN.GROUPS
                delegate: Column {
                    width: col.width; spacing: 1
                    Text { textFormat: Text.PlainText; x: 8; topPadding: 10; bottomPadding: 3; text: modelData[0].toUpperCase(); font.family: app.th.font; font.pixelSize: app.fs(11)
                           font.weight: Font.DemiBold; font.letterSpacing: 1.2; color: app.th.muted }
                    Repeater {
                        model: modelData[1].filter(function(r) { return nav.shown(r[0]) })
                        delegate: Rectangle {
                            id: row
                            readonly property bool cur: nav.isCur(modelData[0])
                            readonly property int blocked: modelData[0] === "safety" ? (app.safety.blocked_today || 0) : 0
                            objectName: "nav-" + modelData[0]
                            width: col.width; height: nav.rowH; radius: app.th.radius
                            color: cur ? app.th.card : (rma.containsMouse ? app.th.hover : "transparent")
                            border.width: cur ? 1 : 0; border.color: app.th.line
                            Accessible.name: modelData[1] + (modelData[2] ? ", locked to you" : "")
                            Rectangle { visible: row.cur; x: 0; y: 7; width: 3; height: parent.height - 14; radius: 1; color: app.th.accent }
                            Text { textFormat: Text.PlainText; id: rt; x: 12; width: parent.width - 20 - (lk.visible ? 18 : 0) - (bd.visible ? bd.width + 6 : 0)
                                   anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight
                                   text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(13.5); font.letterSpacing: app.th.caps ? 1 : 0
                                   font.weight: row.cur ? Font.Bold : Font.Normal; color: row.cur ? app.th.text : app.th.muted }
                            Rectangle { id: bd; visible: row.blocked > 0; anchors.verticalCenter: parent.verticalCenter
                                        x: parent.width - width - (lk.visible ? 26 : 8); height: 18; width: bdt.implicitWidth + 12; radius: 9
                                        color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                                        Text { textFormat: Text.PlainText; id: bdt; anchors.centerIn: parent; text: row.blocked + " blocked"; font.family: app.th.font; font.pixelSize: app.fs(10.5)
                                               font.weight: Font.DemiBold; color: app.th.amberText } }
                            LineIcon { id: lk; visible: !!modelData[2]; name: "lock"; width: 13; height: 13
                                       x: parent.width - 21; anchors.verticalCenter: parent.verticalCenter; ink: row.cur ? app.th.text : app.th.muted }
                            MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: nav.go(modelData[0]) }
                        }
                    }
                }
            }
        }
    }
}
