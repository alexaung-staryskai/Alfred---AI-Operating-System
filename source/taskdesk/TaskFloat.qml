// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 Home: the card of the picked task (or of an item on the rings), floating over the field. It can be moved:
// drag the strip at its top, or focus the strip and use the arrow keys (16 px, Shift for 64 px); Home or a
// double-click puts it back. It stays between the bars. What it offers depends on the task: Review or Don't allow
// when it needs you, Open window and Pause while it runs, Open result and Run again when it is done.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "homeicons.js" as Ico
import "ringopen.js" as RingOpen
import "esc.js" as Esc

Rectangle {
    id: tf
    property var t: ({})                  // the task, from the state
    property var node: null               // or an item on the rings (RingMap's node)
    property real homeX: 0
    property real homeY: 0
    property bool moved: false
    property real ownX: 0
    property real ownY: 0
    signal closed()
    signal historyFor(string id, string q)
    readonly property bool isTask: !!t && !!t.id
    readonly property string key: isTask ? app.stateKey(t) : ""
    readonly property bool needs: key === "needs"
    readonly property bool runs: key === "working" || key === "queued"
    readonly property bool done: key === "done" || key === "stopped"
    readonly property var steps: isTask ? (t.steps || []) : []
    readonly property int total: isTask ? Math.max(t.steps_total || steps.length, 1) : 1
    readonly property int stepNo: isTask ? (done ? total : Math.max(0, (t.steps_total || steps.length) - (runs ? 1 : 0))) : 0
    readonly property var think: isTask ? (t.think || {}) : ({})
    readonly property string understood: String(think.understood || think.kind_label || "").replace(/^Understood as:\s*/i, "")
    readonly property string uses: {
        if (!isTask) return ""
        var u = (t.use || {}), names = []
        ;["skills", "apps", "tools"].forEach(function(k) { (u[k] || []).slice(0, 3).forEach(function(x) { var n = typeof x === "string" ? x : (x.label || x.name || x.app || ""); if (n && names.indexOf(n) < 0) names.push(n) }) })
        return names.slice(0, 4).join(", ")
    }
    readonly property color stColor: app.frozen && runs ? app.th.danger : needs ? app.th.amberText : runs ? app.th.text : done ? app.th.text : app.th.muted
    readonly property string stWord: app.frozen && runs ? "Frozen by Stop" : isTask ? app.stateName(t) : ""

    function clampX(v) { return Math.max(8, Math.min((parent ? parent.width : 1000) - width - 8, v)) }
    function clampY(v) { return Math.max(8, Math.min((parent ? parent.height : 700) - height - 8, v)) }
    function moveBy(dx, dy) { ownX = clampX(x + dx); ownY = clampY(y + dy); moved = true }
    function reset() { moved = false }
    x: moved ? clampX(ownX) : clampX(homeX)
    y: moved ? clampY(ownY) : clampY(homeY)
    width: 290; height: col.implicitHeight + 16
    radius: app.th.cardRadius
    color: app.th.card; border.width: 1; border.color: needs ? app.th.amber : app.th.line
    Accessible.role: Accessible.Dialog
    Accessible.name: isTask ? "Picked task: " + (t.title || "") : "Picked: " + ((node || {}).name || "")
    Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: dragA.drag.active ? 10 : 5; radius: parent.radius
                color: Qt.rgba(0, 0, 0, app.th.dark ? 0.55 : 0.16) }
    Keys.onEscapePressed: tf.closed()

    ColumnLayout {
        id: col
        width: parent.width; spacing: 10
        // the strip that moves the card
        Rectangle {
            id: grip
            Layout.fillWidth: true; Layout.preferredHeight: 28
            color: activeFocus ? app.th.hover : "transparent"; radius: app.th.cardRadius
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line }
            activeFocusOnTab: true
            Accessible.role: Accessible.Grip
            Accessible.name: "Move the card: arrow keys, Shift for bigger steps, Home puts it back"
            Keys.onPressed: function(e) {
                var s = (e.modifiers & Qt.ShiftModifier) ? 64 : 16
                if (e.key === Qt.Key_Left) tf.moveBy(-s, 0)
                else if (e.key === Qt.Key_Right) tf.moveBy(s, 0)
                else if (e.key === Qt.Key_Up) tf.moveBy(0, -s)
                else if (e.key === Qt.Key_Down) tf.moveBy(0, s)
                else if (e.key === Qt.Key_Home) tf.reset()
                else return
                e.accepted = true
            }
            Row {
                anchors.centerIn: parent; spacing: 3
                Repeater { model: 6; Rectangle { width: 3; height: 3; radius: 1.5; color: app.th.muted } }
            }
            MouseArea {
                id: dragA; anchors.fill: parent
                cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                property real sx: 0; property real sy: 0; property real ox: 0; property real oy: 0
                onPressed: function(m) { var p = mapToItem(tf.parent, m.x, m.y); sx = p.x; sy = p.y; ox = tf.x; oy = tf.y; grip.forceActiveFocus() }
                onPositionChanged: function(m) { if (!pressed) return; var p = mapToItem(tf.parent, m.x, m.y)
                                                 tf.ownX = tf.clampX(ox + p.x - sx); tf.ownY = tf.clampY(oy + p.y - sy); tf.moved = true }
                onDoubleClicked: tf.reset()
            }
            ToolTip.visible: dragA.containsMouse && !dragA.pressed; ToolTip.delay: 700; ToolTip.text: "Drag to move. Double-click to put it back."
        }
        // kind, state and close
        RowLayout {
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 12; spacing: 6
            Rectangle {
                implicitWidth: kt.implicitWidth + 16; implicitHeight: 22; radius: app.th.helm ? 3 : 6; color: app.th.soft
                Text { textFormat: Text.PlainText; id: kt; anchors.centerIn: parent; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text
                       text: tf.isTask ? (app.repeats(tf.t) ? "Routine" : tf.think.kind_label || "Task") : (tf.node && tf.node.kind === "dot" ? ({ apps: "App", skills: "Skill", memory: "Memory", tools: "Tool", routines: "Routine" })[tf.node.ring] || "Item" : "Item") }
            }
            Rectangle {
                visible: tf.stWord !== ""
                implicitWidth: sw.implicitWidth + 16; implicitHeight: 22; radius: app.th.helm ? 3 : 6
                color: tf.needs ? app.th.amberSoft : app.th.soft; border.width: tf.needs ? 1 : 0; border.color: app.th.amber
                Text { textFormat: Text.PlainText; id: sw; anchors.centerIn: parent; text: tf.stWord; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: tf.stColor }
            }
            Item { Layout.fillWidth: true }
            Rectangle {
                implicitWidth: 28; implicitHeight: 28; radius: app.th.helm ? 4 : 14
                color: xma.containsMouse || activeFocus ? app.th.hover : "transparent"
                border.width: activeFocus ? 2 : 0; border.color: app.th.primary
                activeFocusOnTab: true
                Accessible.role: Accessible.Button; Accessible.name: "Close the card"
                Keys.onReturnPressed: tf.closed()
                PathIcon { anchors.centerIn: parent; width: 14; height: 14; d: Ico.close }
                MouseArea { id: xma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tf.closed() }
            }
        }
        Text { textFormat: Text.PlainText;
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16
            wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
            text: tf.isTask ? (tf.t.title || "") : ((tf.node || {}).name || "")
            font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text
        }
        Text {
            visible: tf.isTask && tf.understood !== ""
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
            textFormat: Text.StyledText
            text: "<b>Understood as:</b> " + Esc.esc(tf.understood)
            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
        }
        Text {
            visible: tf.isTask && tf.uses !== ""
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
            textFormat: Text.StyledText
            text: "<b>Uses:</b> " + Esc.esc(tf.uses)
            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
        }
        // a ring item: what it is
        Text { textFormat: Text.PlainText;
            visible: !tf.isTask && !!tf.node
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight
            text: { var n = tf.node || {}, r = n.ring
                    return n.line ? n.line : r === "apps" ? "Svareon can open it for you, or a task can use it with your OK."
                         : r === "skills" ? "A skill the agent can use. Ask for it by name in the request box."
                         : r === "memory" ? "A note in Memory. Tasks read it when it is relevant."
                         : r === "tools" ? "A tool the agent uses inside tasks. The Safety page says which ones ask you first."
                         : "" }
            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text
        }
        // the latest step or the answer
        Text { textFormat: Text.PlainText;
            visible: tf.isTask && text !== ""
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
            text: { if (!tf.isTask) return ""
                    if (app.frozen && tf.runs) return "Paused by Stop. Nothing more is sent until you press Resume all."
                    if (tf.needs && tf.t.request) return tf.t.request.kind === "card" ? "Asks you a question." : app.askLine(tf.t.request)
                    return tf.steps.length ? String(tf.steps[tf.steps.length - 1].text || "").replace(/^─+\s*|\s*─+$/g, "")
                                           : app.firstLine(tf.t.last_result || tf.t.output || "") }
            font.family: app.th.font; font.pixelSize: app.fs(13); color: tf.needs ? app.th.amberText : app.th.muted
        }
        // steps, as a segmented bar
        ColumnLayout {
            visible: tf.isTask && !app.repeats(tf.t) || (tf.isTask && tf.runs)
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; spacing: 6
            RowLayout {
                Layout.fillWidth: true
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: "Steps " + Math.min(tf.stepNo, tf.total) + " of " + tf.total
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Text { textFormat: Text.PlainText; text: tf.isTask ? app.timeLine(tf.t) : ""; elide: Text.ElideLeft; Layout.maximumWidth: 150
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            }
            Row {
                Layout.fillWidth: true; spacing: 4
                readonly property int n: Math.min(10, tf.total)
                Repeater {
                    model: parent.n
                    delegate: Rectangle {
                        width: (parent.width - 4 * (parent.n - 1)) / Math.max(1, parent.n); height: 8; radius: 3
                        color: index < Math.round(tf.stepNo / tf.total * parent.n) ? (tf.needs ? app.th.amber : app.frozen ? app.th.danger : app.th.primary) : app.th.soft
                    }
                }
            }
        }
        UseCounts { Layout.leftMargin: 16; t: tf.isTask ? tf.t : ({}) }
        // what you can do
        Flow {
            Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.bottomMargin: 6; spacing: 8
            // needs you
            Btn { visible: tf.needs && !app.frozen; kind: "primary"; text: "Review"; onClicked: app.openApprovals() }
            Btn { visible: tf.needs && !app.frozen && !!(tf.t.request || {}).id; text: "Don't allow"
                  onClicked: app.decide(tf.t.id, tf.t.request.id, "deny") }
            // running
            Btn { visible: tf.isTask && !tf.needs && !tf.done; kind: "primary"; text: "Open window"; onClicked: app.openDetails(tf.t.id) }
            Btn { visible: tf.isTask && tf.runs && !app.frozen; text: tf.t.paused ? "Resume" : "Pause"
                  onClicked: app.api("POST", "/api/tasks/" + tf.t.id + (tf.t.paused ? "/resume" : "/pause"), {}, function() { app.refresh() }) }
            Btn { visible: tf.isTask && tf.key === "later"; text: "Run now"; onClicked: app.runNow(tf.t) }
            // done
            Btn { visible: tf.isTask && tf.done; kind: "primary"; text: "Open result"; onClicked: app.openDetails(tf.t.id) }
            Btn { visible: tf.isTask && tf.done; text: "Run again"
                  onClicked: app.api("POST", "/api/history/" + tf.t.id + "/rerun", {}, function() { app.refresh() }) }
            Btn { visible: tf.isTask && tf.runs; kind: "ghost"; text: "Stop this task"
                  onClicked: { app.api("POST", "/api/tasks/" + tf.t.id + "/stop", {}, function() { app.refresh() }); tf.closed() } }
            // a ring item
            Btn { visible: !tf.isTask && !!tf.node; kind: "primary"; text: tf.node ? RingOpen.label(tf.node) : ""
                  onClicked: { var n1 = tf.node; tf.closed(); RingOpen.open(app, n1) } }
            Btn { visible: !tf.isTask && !!tf.node && tf.node.ring !== "tools" && tf.node.ring !== "apps"; text: "Show in History"
                  onClicked: { var n2 = tf.node; tf.closed(); app.showInHistory("", n2.name || "") } }
        }
    }
}
