// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 Home, the middle: Core. One AI core in the centre (the model, what it is doing, how many tasks work and
// how many need you) and the tasks around it as cards, each tied to the core by a line: amber for what needs you,
// dashed for routines and finished work. Clicking a card picks the task (its card opens beside the field).
// Nothing here moves on its own: no endless animation, so an idle desk draws nothing.
import QtQuick

Item {
    id: cv
    property var items: []                // [{ id, title, line, kind: needs|work|idle|routine|done }]
    property int more: 0                  // tasks left off the field
    property string picked: ""
    property string hoverId: ""
    property string centreName: ""
    property string centreWord: ""
    property int working: 0
    property int needs: 0
    signal pick(string id)
    signal showMore()

    readonly property real cx: width / 2
    readonly property real cy: height / 2
    readonly property int cardW: Math.min(230, Math.max(170, (width - 220) / 4))
    readonly property int cardH: 62
    // the cards on an ellipse round the core, the first (what needs you most) at the top right
    readonly property var spots: {
        var n = items.length, out = []
        var rx = Math.max(150, Math.min(width / 2 - cardW / 2 - 10, 420)), ry = Math.max(120, Math.min(height / 2 - cardH / 2 - 8, 250))
        for (var i = 0; i < n; i++) {
            var a = -Math.PI / 3.2 + i * 2 * Math.PI / Math.max(n, 5)
            var x = cx + rx * Math.cos(a) - cardW / 2, y = cy + ry * Math.sin(a) - cardH / 2
            out.push({ x: Math.round(Math.max(0, Math.min(width - cardW, x))), y: Math.round(Math.max(0, Math.min(height - cardH, y))) })
        }
        return out
    }
    readonly property string paintKey: JSON.stringify(spots) + "|" + items.map(function(c) { return c.id + c.kind }).join(",") + "|" + picked + "|" + app.themeName + width + "x" + height

    // a soft glow behind the core (drawn once; no blur)
    Rectangle {
        width: 300; height: 300; radius: 150; x: cv.cx - 150; y: cv.cy - 150
        color: app.th.primary; opacity: app.th.dark ? 0.08 : 0.06
    }
    Rectangle {
        width: 220; height: 220; radius: 110; x: cv.cx - 110; y: cv.cy - 110
        color: "transparent"; border.width: 1; border.color: app.th.line
    }
    // the tethers
    Canvas {
        id: lines
        anchors.fill: parent
        renderStrategy: Canvas.Cooperative
        property string key: cv.paintKey
        onKeyChanged: requestPaint()
        onPaint: {
            var c = getContext("2d")
            c.clearRect(0, 0, width, height)
            for (var i = 0; i < cv.items.length; i++) {
                var it = cv.items[i], s = cv.spots[i]
                if (!s) continue
                var lx = Math.min(Math.max(cv.cx, s.x), s.x + cv.cardW), ly = Math.min(Math.max(cv.cy, s.y), s.y + cv.cardH)
                var needs = it.kind === "needs"
                c.strokeStyle = needs ? String(app.th.amber) : String(app.th.muted)
                c.globalAlpha = needs || it.id === cv.picked ? 1 : 0.6
                c.lineWidth = needs || it.id === cv.picked ? 2 : 1.2
                c.setLineDash(it.kind === "routine" || it.kind === "done" ? [3, 5] : [])
                c.beginPath(); c.moveTo(cv.cx, cv.cy); c.lineTo(lx, ly); c.stroke()
                c.setLineDash([]); c.globalAlpha = 1
                c.fillStyle = c.strokeStyle
                c.beginPath(); c.arc((cv.cx + lx) / 2, (cv.cy + ly) / 2, 3.5, 0, 2 * Math.PI); c.fill()
            }
        }
    }
    // the core
    Rectangle {
        objectName: "core"
        width: 160; height: 160; radius: 80; x: cv.cx - 80; y: cv.cy - 80
        color: app.th.card; border.width: 2; border.color: app.th.primary
        Accessible.role: Accessible.StaticText
        Accessible.name: "Your agent: " + cv.centreName + ", " + cv.centreWord + ". " + cv.working + " working, " + cv.needs + " need you."
        Rectangle { anchors.fill: parent; anchors.margins: 10; radius: width / 2; color: app.th.soft }
        Column {
            anchors.centerIn: parent; width: parent.width - 24; spacing: 2
            Text { textFormat: Text.PlainText; width: parent.width; horizontalAlignment: Text.AlignHCenter; text: app.th.up(cv.centreWord)
                   font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0.4; color: app.th.muted }
            Text { textFormat: Text.PlainText; width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; text: cv.centreName || "No model"
                   font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
            Text { textFormat: Text.PlainText; width: parent.width; horizontalAlignment: Text.AlignHCenter; text: cv.working ? cv.working + " working" : "Nothing running"
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Text { textFormat: Text.PlainText; visible: cv.needs > 0; width: parent.width; horizontalAlignment: Text.AlignHCenter
                   text: cv.needs === 1 ? "1 needs you" : cv.needs + " need you"
                   font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.amberText }
        }
    }
    // the task cards
    Repeater {
        model: cv.items.length          // a count, so cards are not rebuilt on every refresh
        delegate: Rectangle {
            id: card
            readonly property var it: cv.items[index] || ({})
            readonly property var sp: cv.spots[index] || ({ x: 0, y: 0 })
            readonly property bool needs: it.kind === "needs"
            readonly property bool on: it.id === cv.picked
            objectName: "coreCard"
            x: sp.x; y: sp.y; width: cv.cardW; height: cv.cardH
            radius: app.th.radius
            color: needs ? app.th.amberSoft : (cma.containsMouse || activeFocus ? app.th.hover : app.th.card)
            border.width: on || activeFocus ? 2 : 1
            border.color: on ? (needs ? app.th.amber : app.th.primary) : activeFocus ? app.th.primary : needs ? app.th.amber : app.th.line
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: (it.title || "") + ". " + (it.line || "")
            Keys.onReturnPressed: cv.pick(it.id)
            Keys.onSpacePressed: cv.pick(it.id)
            Rectangle { z: -1; anchors.fill: parent; anchors.topMargin: 3; anchors.margins: -1; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.35 : 0.08) }
            Column {
                x: 12; y: 9; width: parent.width - 24; spacing: 3
                Row {
                    width: parent.width; spacing: 7
                    Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter
                                color: card.needs ? app.th.amber : card.it.kind === "work" ? app.th.primary : card.it.kind === "done" ? app.th.good : app.th.muted }
                    Text { textFormat: Text.PlainText; width: parent.width - 15; elide: Text.ElideRight; text: card.it.title || ""
                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.text }
                }
                Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: card.it.line || ""
                       font.family: app.th.font; font.pixelSize: app.fs(12)
                       color: card.needs ? app.th.amberText : app.th.muted }
            }
            MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: cv.pick(card.it.id)
                        onContainsMouseChanged: cv.hoverId = containsMouse ? card.it.id : (cv.hoverId === card.it.id ? "" : cv.hoverId) }
        }
    }
    // tasks that don't fit
    Rectangle {
        visible: cv.more > 0
        anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom
        width: mt.implicitWidth + 28; height: 30; radius: 15
        color: mma.containsMouse || activeFocus ? app.th.hover : app.th.card; border.width: activeFocus ? 2 : 1; border.color: activeFocus ? app.th.primary : app.th.line
        activeFocusOnTab: true
        Accessible.role: Accessible.Button; Accessible.name: mt.text
        Keys.onReturnPressed: cv.showMore()
        Text { textFormat: Text.PlainText; id: mt; anchors.centerIn: parent; text: cv.more + " more in the Deck"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
        MouseArea { id: mma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: cv.showMore() }
    }
}
