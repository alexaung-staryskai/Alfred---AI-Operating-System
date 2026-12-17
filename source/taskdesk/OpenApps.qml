// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8 Open apps: the desk's window button counts every open window (real labwc windows, from aiosd's /api/windows,
// which reads them with wlrctl) and lists them, open ones first and minimized ones after. Press a row to bring that
// window to the front (a minimized one is restored first); Minimize and Close act on it. The desk itself isn't listed.
// v0.8.2 strip: on Home and History the button is a strip right of the ask box with one mark per window (dim and
// dashed when minimized, a line under the one in front); a click opens the same list.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: ob
    readonly property var all: app.wins || []
    readonly property var openOnes: all.filter(function(w) { return !w.minimized })
    readonly property var minOnes: all.filter(function(w) { return !!w.minimized })
    property bool barStrip: false
    property bool strip: false          // v0.8.2: the windows strip in the bottom bar
    readonly property var shown: openOnes.concat(minOnes).slice(0, 6)
    width: strip ? (shown.length ? Math.min(248, 50 + 35 * shown.length) : noWin.implicitWidth + 54) : barStrip ? 52 : 56
    height: strip ? 48 : width
    radius: app.th.hud ? 2 : app.th.helm ? 4 : height / 2
    color: app.fanOpen ? app.th.hover : strip ? app.th.button : app.th.card
    border.width: strip ? (activeFocus ? 2 : 1) : 2; border.color: app.fanOpen || activeFocus ? app.th.accent : app.th.line
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: tip()
    Keys.onReturnPressed: toggle()
    Keys.onSpacePressed: toggle()

    function tip() {
        var n = all.length
        return n === 0 ? "Open apps: none open" : "Open apps · " + n + (n === 1 ? " window" : " windows")
    }
    function toggle() { app.refreshWindows(); app.fanOpen = !app.fanOpen }
    function act(w, action) {
        app.api("POST", "/api/windows", { app: w.app, title: w.title, action: action }, function(o, code) {
            if (code !== 200) app.say((o && o.error) || "Couldn't do that to the window.")
            app.refreshWindows()
        })
        if (action === "focus") app.fanOpen = false
    }
    function letter(w) {
        var n = String(w.name || w.app || w.title || "?")
        if (/terminal/i.test(n)) return ">"
        return n.replace(/^Svareon\s*/, "").charAt(0).toUpperCase() || "S"
    }

    // the button: a quiet stack of up to three marks and the count of every window
    Row {           // v0.8.2 strip: a mark for each window
        visible: ob.strip
        x: 9; anchors.verticalCenter: parent.verticalCenter; spacing: 5
        Repeater {
            model: ob.shown.length
            delegate: Rectangle {
                readonly property var w: ob.shown[index] || ({})
                width: 30; height: 30; radius: app.th.helm ? 4 : 8
                color: w.minimized ? "transparent" : app.th.soft
                border.width: 1; border.color: w.minimized ? app.th.muted : app.th.line
                opacity: w.minimized ? 0.75 : 1
                Text { anchors.centerIn: parent; text: ob.letter(parent.w); font.family: app.th.font
                       font.pixelSize: app.fs(12); font.weight: Font.Bold; color: app.th.text }
                Rectangle { visible: !!parent.w.focused; anchors.horizontalCenter: parent.horizontalCenter; y: parent.height + 2
                            width: 12; height: 3; radius: 1.5; color: app.th.accent }
            }
        }
        Text { id: noWin; visible: ob.all.length === 0; anchors.verticalCenter: parent.verticalCenter; leftPadding: 4
               text: "No windows"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    }
    Text {
        visible: ob.strip && ob.all.length > ob.shown.length
        anchors.right: chev.left; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
        text: "+" + (ob.all.length - ob.shown.length); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: app.th.text
    }
    PathIcon { id: chev; visible: ob.strip; anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter
               width: 14; height: 14; d: app.fanOpen ? "M6 9l6 6 6-6" : "M6 15l6-6 6 6"; line: 2 }
    Repeater {
        model: ob.strip ? 0 : Math.min(3, ob.all.length)
        delegate: Rectangle {
            readonly property var w: ob.all[Math.min(3, ob.all.length) - 1 - index] || null
            x: 11 + index * 5; y: 17 - index * 5; width: 26; height: 26; radius: app.th.hud ? 2 : 7
            rotation: -6 + index * 6
            color: app.th.soft; border.width: 2; border.color: app.th.card
            Text { anchors.centerIn: parent; text: parent.w ? ob.letter(parent.w) : ""; font.family: app.th.font
                   font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.text }
        }
    }
    Item {
        visible: ob.all.length === 0 && !ob.strip
        anchors.centerIn: parent; width: 26; height: 24; opacity: 0.6
        Rectangle { x: 6; y: 0; width: 20; height: 16; radius: 4; color: "transparent"; border.width: 2; border.color: app.th.muted }
        Rectangle { x: 0; y: 6; width: 20; height: 16; radius: 4; color: app.th.card; border.width: 2; border.color: app.th.muted }
    }
    Rectangle {
        visible: ob.all.length > 0 && !ob.strip
        x: parent.width - 13; y: -5; width: Math.max(18, bc.implicitWidth + 8); height: 18; radius: 9; color: app.th.accent
        Text { id: bc; anchors.centerIn: parent; text: ob.all.length; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.inkAccent }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ob.toggle() }
    ToolTip.visible: ma.containsMouse && !app.fanOpen; ToolTip.delay: 500; ToolTip.text: tip()

    Popup {
        id: pop
        visible: app.fanOpen && ob.visible        // v0.8.2: two buttons share the list; only the one on screen opens it
        onClosed: if (ob.visible) app.fanOpen = false
        width: 400
        x: ob.width - width; y: -height - 10
        padding: 12
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line }
        contentItem: ColumnLayout {
            spacing: 6
            Text { text: app.th.up("Open apps") + (ob.all.length ? " · " + ob.all.length : ""); font.family: app.th.font
                   font.pixelSize: app.fs(13); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.text }
            Text { visible: ob.all.length === 0; text: "No apps open. Apps you open from the menu or a task show here."
                   Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            Flickable {
                id: fl
                visible: ob.all.length > 0
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(col.implicitHeight, 7 * 56 + 40)
                contentHeight: col.implicitHeight; clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: col.implicitHeight > fl.height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }
                ColumnLayout {
                    id: col
                    width: fl.width - (col.implicitHeight > fl.height ? 12 : 0)
                    spacing: 6
                    Repeater {
                        model: [["Open", ob.openOnes], ["Minimized", ob.minOnes]]
                        delegate: ColumnLayout {
                            readonly property var grp: modelData
                            visible: grp[1].length > 0
                            Layout.fillWidth: true; spacing: 6
                            Text { text: app.th.up(grp[0]) + " · " + grp[1].length; font.family: app.th.font; font.pixelSize: app.fs(12)
                                   font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.muted; Layout.topMargin: 4 }
                            Repeater {
                                model: grp[1]
                                delegate: Rectangle {
                                    id: rowR
                                    readonly property var w: modelData
                                    Layout.fillWidth: true; implicitHeight: 52
                                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 10
                                    color: rma.containsMouse || rowR.activeFocus ? app.th.hover : "transparent"
                                    border.width: w.focused ? 2 : 1; border.color: w.focused ? app.th.accent : app.th.line
                                    activeFocusOnTab: true
                                    Accessible.role: Accessible.Button
                                    Accessible.name: (w.minimized ? "Restore " : "Switch to ") + (w.title || w.name)
                                    Keys.onReturnPressed: ob.act(w, "focus")
                                    Keys.onSpacePressed: ob.act(w, "focus")
                                    MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                onClicked: ob.act(rowR.w, "focus") }
                                    RowLayout {
                                        anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 6; spacing: 10
                                        Rectangle {
                                            Layout.preferredWidth: 36; Layout.preferredHeight: 36; radius: app.th.hud ? 2 : 9
                                            color: app.th.soft
                                            Text { anchors.centerIn: parent; text: ob.letter(rowR.w); font.family: app.th.font
                                                   font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true; spacing: 0
                                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: rowR.w.title || rowR.w.name
                                                   font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: rowR.w.name || rowR.w.app
                                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                        }
                                        Btn {
                                            visible: !rowR.w.minimized; small: true; kind: "ghost"; text: "Minimize"
                                            onClicked: ob.act(rowR.w, "minimize")
                                        }
                                        Rectangle {
                                            visible: !!rowR.w.minimized
                                            Layout.preferredHeight: 26; Layout.preferredWidth: mint.implicitWidth + 16
                                            radius: app.th.hud ? 2 : 13; color: "transparent"; border.width: 1; border.color: app.th.line
                                            Text { id: mint; anchors.centerIn: parent; text: "Minimized"; font.family: app.th.font
                                                   font.pixelSize: app.fs(12); color: app.th.muted }
                                        }
                                        Btn {
                                            small: true; kind: "ghost"; text: "Close"
                                            onClicked: ob.act(rowR.w, "close")
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Text { visible: ob.all.length > 0; text: "Super+Esc stops the AI from any window."; font.family: app.th.font
                   font.pixelSize: app.fs(12); color: app.th.muted; Layout.topMargin: 2 }
        }
    }
}
