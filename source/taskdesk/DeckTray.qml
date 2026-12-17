// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 bottom bar: the Deck as a handle. Closed it is a round button with the Deck mark and how many cards need
// you; pointing at it (or Tab) widens it to show the cards' colours, and the tray of cards opens above it: chips to
// filter, four cards a page, a pin to keep it open. Clicking a card picks that task on Home (its card opens there).
// "Open the full Deck" goes to the Deck screen, which keeps Arrange, the wallpapers, Clean layout and the Writer.
// Cards you closed on the Deck stay off here too (GET /api/deck, read when the tray opens).
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "homeicons.js" as Ico

Item {
    id: dt
    property bool pinned: false
    property bool forceOpen: false        // tests
    property var hidden: []
    property string chip: "all"
    property int page: 0
    readonly property bool hovering: hh.hovered || th.hovered
    property bool want: false
    readonly property bool open: pinned || forceOpen || want
    readonly property bool wide: open || hovering || btn.activeFocus
    onHoveringChanged: if (hovering) { outT.stop(); inT.restart() } else { inT.stop(); outT.restart() }
    onOpenChanged: if (open) { loadHidden(); page = 0 }
    Timer { id: inT; interval: app.motion ? 120 : 0; onTriggered: dt.want = true }
    Timer { id: outT; interval: 260; onTriggered: dt.want = false }
    function loadHidden() {
        if (app.fixtureDirs.length) return
        app.api("GET", "/api/deck", null, function(o, code) { if (code === 200 && o) dt.hidden = o.hidden || [] })
    }
    readonly property var order: ({ needs: 0, working: 1, queued: 2, later: 3, done: 4, stopped: 5 })
    readonly property var cards: {
        var now = Date.now() / 1000
        return (app.st.tasks || []).filter(function(t) {
            if (dt.hidden.indexOf(t.id) >= 0) return false
            var k = app.stateKey(t)
            if (k === "done" || k === "stopped") { var ts = t.closed_at || t.finished || t.last_result_at || t.created || 0; return ts > 0 && now - ts < 3 * 86400 }
            return true
        }).sort(function(a, b) {
            var d = dt.order[app.stateKey(a)] - dt.order[app.stateKey(b)]
            return d !== 0 ? d : (b.last_result_at || b.created || 0) - (a.last_result_at || a.created || 0)
        })
    }
    readonly property var chips: [["all", "All"], ["needs", "Needs you"], ["working", "Running"], ["later", "Scheduled"], ["done", "Done"]]
    readonly property var shownCards: cards.filter(function(t) { var k = app.stateKey(t)
        return dt.chip === "all" || k === dt.chip || (dt.chip === "working" && k === "queued") || (dt.chip === "done" && k === "stopped") })
    readonly property int pages: Math.max(1, Math.ceil(shownCards.length / 4))
    readonly property var pageCards: shownCards.slice(page * 4, page * 4 + 4)
    readonly property int needN: cards.filter(function(t) { return app.stateKey(t) === "needs" }).length
    function kindColor(t) { var k = app.stateKey(t); return k === "needs" ? app.th.amber : k === "working" ? app.th.primary : k === "done" ? app.th.good : app.th.muted }
    function meta(t) {
        var k = app.stateKey(t)
        return k === "needs" ? (t.request ? (t.request.kind === "card" ? "Asks you a question" : app.askLine(t.request)) : "Waiting for you")
             : k === "working" ? (t.paused ? "Paused" : (t.steps || []).length ? String(t.steps[t.steps.length - 1].text).replace(/^─+\s*|\s*─+$/g, "") : "Starting")
             : k === "queued" ? "Starts when a task finishes"
             : k === "later" ? app.schedText(t) + (t.next_run ? " · next " + app.when(t.next_run) : "")
             : app.firstLine(t.last_result || t.output) || app.stateName(t)
    }
    function pick(id) { app.mapPick = id; if (app.page !== "desk" || app.deskView !== "home") app.setView("home"); if (!pinned) want = false }

    implicitWidth: btn.width; implicitHeight: 48
    width: implicitWidth; height: 48

    // the tray, above the handle
    Rectangle {
        id: tray
        objectName: "deckTray"
        visible: dt.open
        x: 0; y: -height - 10
        width: Math.min(776, (dt.parent ? dt.parent.width : 800) - 48); height: tcol.implicitHeight + 24
        radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
        HoverHandler { id: th }
        Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) }
        ColumnLayout {
            id: tcol; x: 16; y: 12; width: parent.width - 32; spacing: 10
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Text { textFormat: Text.PlainText; text: app.th.up("Deck"); font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.text }
                Text { textFormat: Text.PlainText; text: dt.cards.length + (dt.cards.length === 1 ? " card" : " cards"); font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted; Layout.rightMargin: 6 }
                Repeater {
                    model: dt.chips
                    delegate: Rectangle {
                        readonly property bool on: dt.chip === modelData[0]
                        implicitWidth: chl.implicitWidth + 20; implicitHeight: 26; radius: 13
                        color: on ? app.th.primary : (chm.containsMouse || activeFocus ? app.th.hover : app.th.button)
                        border.width: activeFocus ? 2 : 1; border.color: on ? app.th.primary : activeFocus ? app.th.primary : app.th.line
                        activeFocusOnTab: true
                        Accessible.role: Accessible.RadioButton; Accessible.name: modelData[1]; Accessible.checked: on
                        Keys.onReturnPressed: { dt.chip = modelData[0]; dt.page = 0 }
                        Keys.onSpacePressed: { dt.chip = modelData[0]; dt.page = 0 }
                        Text { textFormat: Text.PlainText; id: chl; anchors.centerIn: parent; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(12)
                               color: parent.on ? app.th.inkAccent : app.th.text }
                        MouseArea { id: chm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { dt.chip = modelData[0]; dt.page = 0 } }
                    }
                }
                Item { Layout.fillWidth: true }
                Repeater {
                    model: [["left", -1, "Previous cards"], ["right", 1, "Next cards"]]
                    delegate: Rectangle {
                        readonly property bool can: modelData[1] < 0 ? dt.page > 0 : dt.page < dt.pages - 1
                        implicitWidth: 28; implicitHeight: 28; radius: 14; opacity: can ? 1 : 0.45
                        color: pnm.containsMouse && can ? app.th.hover : app.th.button; border.width: 1; border.color: app.th.line
                        Accessible.role: Accessible.Button; Accessible.name: modelData[2]
                        PathIcon { anchors.centerIn: parent; width: 14; height: 14; line: 2; d: modelData[0] === "left" ? Ico.left : Ico.right }
                        MouseArea { id: pnm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: if (parent.can) dt.page += modelData[1] }
                    }
                }
                Rectangle {
                    implicitWidth: 28; implicitHeight: 28; radius: 14
                    color: dt.pinned ? app.th.soft : (pim.containsMouse ? app.th.hover : app.th.button); border.width: 1; border.color: dt.pinned ? app.th.primary : app.th.line
                    Accessible.role: Accessible.CheckBox; Accessible.name: "Keep the Deck open"; Accessible.checked: dt.pinned
                    PathIcon { anchors.centerIn: parent; width: 14; height: 14; d: Ico.pin; ink: dt.pinned ? app.th.primary : app.th.text }
                    MouseArea { id: pim; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: dt.pinned = !dt.pinned }
                }
            }
            GridLayout {
                Layout.fillWidth: true; columns: 4; columnSpacing: 10; rowSpacing: 10
                visible: dt.pageCards.length > 0
                Repeater {
                    model: 4
                    delegate: Rectangle {
                        id: cd
                        readonly property var t: dt.pageCards[index] || null
                        readonly property bool needs: !!t && app.stateKey(t) === "needs"
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: 120
                        visible: !!t
                        radius: app.th.radius
                        color: cma.containsMouse || activeFocus ? app.th.hover : app.th.card
                        border.width: needs || activeFocus || (t && app.mapPick === t.id) ? 2 : 1
                        border.color: activeFocus ? app.th.primary : needs ? app.th.amber : (t && app.mapPick === t.id) ? app.th.primary : app.th.line
                        activeFocusOnTab: !!t
                        Accessible.role: Accessible.Button; Accessible.name: t ? (t.title || "") + ", " + app.stateName(t) : ""
                        Keys.onReturnPressed: dt.pick(t.id)
                        Keys.onSpacePressed: dt.pick(t.id)
                        ColumnLayout {
                            x: 12; y: 10; width: parent.width - 24; spacing: 6
                            Rectangle {
                                implicitWidth: cst.implicitWidth + 14; implicitHeight: 20; radius: app.th.helm ? 3 : 5
                                color: cd.needs ? app.th.amberSoft : app.th.soft
                                Text { textFormat: Text.PlainText; id: cst; anchors.centerIn: parent; text: cd.t ? app.stateName(cd.t) : ""; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold
                                       color: cd.needs ? app.th.amberText : app.th.text }
                            }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                   text: cd.t ? String(cd.t.title || "").replace(/\s+/g, " ") : ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: cd.t ? dt.meta(cd.t) : ""
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                        MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (cd.t) dt.pick(cd.t.id)
                                    onDoubleClicked: if (cd.t) app.openDetails(cd.t.id) }
                    }
                }
            }
            Text { textFormat: Text.PlainText; visible: dt.pageCards.length === 0; Layout.fillWidth: true; Layout.preferredHeight: 60; verticalAlignment: Text.AlignVCenter
                   text: dt.chip === "all" ? "No cards yet. Tasks you start show here." : "No cards here."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                Text { Layout.fillWidth: true; elide: Text.ElideRight; text: "Click a card to pick it on Home. Double-click opens its window."
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Text { text: "Open the full Deck"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                       font.underline: true; color: app.th.text
                       Accessible.role: Accessible.Link; Accessible.name: text
                       MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: { dt.pinned = false; dt.want = false; app.setView("deck") } } }
            }
        }
    }

    // the handle
    Rectangle {
        id: btn
        objectName: "deckHandle"
        width: dt.wide ? Math.min(320, hrow.implicitWidth + 28) : 48; height: 48
        Behavior on width { enabled: app.motion; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        radius: app.th.helm ? 4 : 24; clip: true
        color: bma.containsMouse || dt.open ? app.th.hover : app.th.button
        border.width: activeFocus ? 2 : 1; border.color: activeFocus || dt.open ? app.th.primary : app.th.line
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: "Deck, " + dt.cards.length + " cards" + (dt.needN ? ", " + dt.needN + " need you" : "")
        Keys.onReturnPressed: dt.pinned = !dt.pinned
        Keys.onSpacePressed: dt.pinned = !dt.pinned
        HoverHandler { id: hh }
        Row {
            id: hrow
            x: 14; anchors.verticalCenter: parent.verticalCenter; spacing: 10
            Item {
                width: 20; height: 20; anchors.verticalCenter: parent.verticalCenter
                PathIcon { anchors.fill: parent; d: Ico.deck }
                Rectangle {
                    visible: dt.needN > 0 && !dt.wide
                    x: 12; y: -8; width: Math.max(16, bn.implicitWidth + 7); height: 16; radius: 8; color: app.th.amber
                    Text { textFormat: Text.PlainText; id: bn; anchors.centerIn: parent; text: dt.needN; font.family: app.th.font; font.pixelSize: 10; font.weight: Font.Bold; color: app.th.inkAmber }
                }
            }
            Text { textFormat: Text.PlainText; text: app.th.up("Deck"); anchors.verticalCenter: parent.verticalCenter; opacity: dt.wide ? 1 : 0
                   font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.text }
            Row {
                anchors.verticalCenter: parent.verticalCenter; spacing: 4; opacity: dt.wide ? 1 : 0
                Repeater { model: Math.min(6, dt.cards.length)
                           delegate: Rectangle { width: 8; height: 8; radius: 4; color: dt.kindColor(dt.cards[index] || {}) } }
            }
            Rectangle {
                visible: dt.needN > 0; opacity: dt.wide ? 1 : 0
                anchors.verticalCenter: parent.verticalCenter
                width: nt.implicitWidth + 14; height: 20; radius: 10; color: app.th.amberSoft
                Text { textFormat: Text.PlainText; id: nt; anchors.centerIn: parent; text: dt.needN === 1 ? "1 needs you" : dt.needN + " need you"
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
            }
            PathIcon { anchors.verticalCenter: parent.verticalCenter; width: 16; height: 16; line: 2; opacity: dt.wide ? 1 : 0; d: dt.open ? Ico.down : Ico.up }
        }
        MouseArea { id: bma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: dt.pinned = !dt.pinned }
    }
}
