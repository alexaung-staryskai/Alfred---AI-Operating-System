import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Dashboard (the desk's home): your tasks on the left, and the answers you pinned as tiles.
// A repeating task keeps its tile fresh. Tiles are narrow, wide (two columns) or tall (two rows).
Item {
    id: dash
    readonly property var tasks: app.st.tasks || []
    readonly property int gap: 16
    readonly property int rowH: 214

    function shortDur(s) {
        s = Math.max(0, Math.round(s || 0))
        if (s < 60) return s + " s"
        if (s < 3600) return Math.floor(s / 60) + " min"
        return Math.floor(s / 3600) + " h " + Math.floor((s % 3600) / 60) + " min"
    }
    function timeOf(t) {
        var k = app.stateKey(t)
        if (k === "working") return shortDur(app.el(t))
        if (k === "queued") return t.ahead ? t.ahead + " ahead" : "next"
        if (k === "later") return t.next_run ? app.when(t.next_run) : ""
        if (k === "needs") return t.request && t.request.asked ? app.hm(t.request.asked) : ""
        return app.hm(t.finished || t.last_result_at || t.created)
    }
    function subOf(t, inProject) {
        var k = app.stateKey(t)
        if (k === "needs") return t.request ? (t.request.kind === "card" ? "Asks you a question" : app.askLine(t.request)) : "Waiting for you"
        if (k === "later") return app.schedText(t)
        var step = (t.steps || []).length ? t.steps[t.steps.length - 1].text : ""
        if (k === "working") {
            var w = t.paused ? "Paused" : t.waiting === "model" ? "Waiting for the model"
                  : t.browser && t.browser.state === "working" ? "Working in Firefox" + (t.browser.host ? " · " + t.browser.host : "")
                  : t.browser && t.browser.state === "take" ? "You have the tab in Firefox"
                  : step.replace(/^─+\s*|\s*─+$/g, "")
            return inProject ? "Working · " + w : w
        }
        if (inProject) return app.stateName(t)
        return ""
    }

    // The list on the left as rows: "h|<key>|<label>" for a heading, "t|<id>" for a task.
    // A string, so the rows are only rebuilt when the list itself changes.
    readonly property string sideKey: {
        var rows = [], ts = dash.tasks
        function add(key, label, list) {
            if (!list.length) return
            rows.push("h|" + key + "|" + label)
            list.forEach(function(t) { rows.push("t|" + t.id + "|" + (key === "project" ? "p" : "")) })
        }
        function by(k, list) { return list.filter(function(t) { return app.stateKey(t) === k }) }
        add("needs", "Needs you", by("needs", ts))
        var rest = ts.filter(function(t) { return app.stateKey(t) !== "needs" })
        var loose = rest.filter(function(t) { return !t.project })
        add("stopped", "Didn't finish", by("stopped", loose))     // v0.8 (BR-3): the same words as the briefing
        add("working", "Working", by("working", loose))
        add("queued", "Up next", by("queued", loose))
        var projs = []
        rest.forEach(function(t) { if (t.project && projs.indexOf(t.project) < 0) projs.push(t.project) })
        projs.forEach(function(p) { add("project", "Project: " + p, rest.filter(function(t) { return t.project === p })) })
        add("later", "Repeats", by("later", loose))
        // Answered and waiting for you to read, continue or mark done; then what you marked done.
        add("done", "Ready for you", by("done", loose).filter(function(t) { return t.state !== "done" }))
        add("done", "Done", by("done", loose).filter(function(t) { return t.state === "done" }))
        return rows.join("\n")
    }
    // Pinned tiles: "<id>|<size>", in your saved order (v0.6 drag to rearrange), then any new pins in task order.
    // While a card is being moved, liveOrder holds where it would land.
    property var savedOrder: []
    property var liveOrder: null
    property string dragId: ""          // moved with the mouse or a long press
    property string kbId: ""            // picked up with the keyboard
    property var moveFrom: null         // the order before this move, for Esc and Undo
    property string toast: ""
    property var undoTo: null
    property string announce: ""        // read out by a screen reader
    property bool askReset: false
    readonly property var pinnedIds: dash.tasks.filter(function(t) { return t.pinned }).map(function(t) { return t.id + "|" + (t.tile || "narrow") })
    function ordered(order) {
        var size = {}, ids = []
        pinnedIds.forEach(function(k) { var p = k.split("|"); size[p[0]] = p[1]; ids.push(p[0]) })
        var out = []
        ;(order || []).forEach(function(id) { if (size[id] !== undefined && out.indexOf(id) < 0) out.push(id) })
        ids.forEach(function(id) { if (out.indexOf(id) < 0) out.push(id) })
        return out.map(function(id) { return id + "|" + size[id] })
    }
    readonly property string tileKey: ordered(liveOrder || savedOrder).join("\n")
    readonly property var tileIds: tileKey ? tileKey.split("\n") : []
    readonly property var order: tileIds.map(function(k) { return k.split("|")[0] })
    readonly property int cols: tileArea.width < 700 ? 2 : 3
    function titleOf(id) { var t = app.taskById(id); return (t && t.title) || "card" }
    function loadOrder() { app.api("GET", "/api/dashboard", null, function(o, c) { if (c === 200 && o && o.order) dash.savedOrder = o.order }) }
    Component.onCompleted: loadOrder()
    // snapshot hook: "dashmove" picks the first card up with the keyboard and moves it one step right
    Connections { target: app; function onDashDemoChanged() { if (app.dashDemo === "move" && dash.order.length > 1) { dash.keyMove(dash.order[0], Qt.Key_Space); dash.keyMove(dash.order[0], Qt.Key_Right) }
                                                              else if (app.dashDemo === "saved" && dash.order.length > 1) { var o = dash.order.slice(); dash.commit(dash.moved(o, o[0], 2), o, "Layout saved. " + dash.titleOf(o[0]) + " is now card 3 of " + o.length + ".") }
                                                              else if (app.dashDemo === "reset") { app.dashEdit = true; dash.askReset = true } } }
    onVisibleChanged: if (visible) loadOrder()
    function moved(list, id, to) { var a = list.filter(function(x) { return x !== id }); a.splice(Math.max(0, Math.min(a.length, to)), 0, id); return a }
    function commit(next, from, text) {
        savedOrder = next; liveOrder = null; dragId = ""; kbId = ""; moveFrom = null; askReset = false
        app.api("POST", "/api/dashboard", { order: next }, function(o, c) {
            if (c !== 200) { dash.toast = "That layout couldn't be saved."; dash.undoTo = null; return }
        })
        toast = text; undoTo = from; toastTimer.restart(); announce = text
    }
    // ---- moving with the mouse or a long press
    function beginDrag(id) {
        if (dragId !== "" || kbId !== "") return
        moveFrom = order.slice(); liveOrder = order.slice(); dragId = id; toast = ""
        announce = "Picked up " + titleOf(id) + ". Let go where you want it, or press Escape."
    }
    function dragOver(px, py) {         // a point in the tile area's content
        if (dragId === "") return
        var cells = grid.cells, best = -1, bd = 1e12
        for (var i = 0; i < tileIds.length; i++) {
            var c = cells[i]; if (!c) continue
            if (px >= c.x && px <= c.x + c.w && py >= c.y && py <= c.y + c.h) { best = i; break }
            var dx = px - (c.x + c.w / 2), dy = py - (c.y + c.h / 2), d = dx * dx + dy * dy
            if (d < bd) { bd = d; best = i }
        }
        if (best < 0) return
        var cur = liveOrder || order
        if (cur[best] === dragId) return
        var next = moved(cur, dragId, best)
        if (next.join() !== cur.join()) liveOrder = next
    }
    function endDrag() {
        if (dragId === "") return
        var id = dragId, next = (liveOrder || order).slice(), from = moveFrom || order
        if (next.join() === from.join()) { liveOrder = null; dragId = ""; moveFrom = null; announce = titleOf(id) + " stayed where it was."; return }
        commit(next, from, "Layout saved. " + titleOf(id) + " is now card " + (next.indexOf(id) + 1) + " of " + next.length + ".")
    }
    function cancelMove() {
        var id = dragId || kbId
        if (id === "") return
        liveOrder = null; dragId = ""; kbId = ""; moveFrom = null
        announce = "Move cancelled. " + titleOf(id) + " is back where it was."
    }
    // ---- moving with the keyboard: Space picks up and drops, arrows move, Esc puts it back
    function keyMove(id, key) {
        if (key === Qt.Key_Space || key === Qt.Key_Return || key === Qt.Key_Enter) {
            if (kbId === id) {
                var next = (liveOrder || order).slice(), from = moveFrom || order
                if (next.join() === from.join()) { liveOrder = null; kbId = ""; moveFrom = null; announce = "Dropped. " + titleOf(id) + " stayed where it was." }
                else commit(next, from, "Layout saved. " + titleOf(id) + " is now card " + (next.indexOf(id) + 1) + " of " + next.length + ".")
            } else if (dragId === "") {
                moveFrom = order.slice(); liveOrder = order.slice(); kbId = id; toast = ""
                announce = "Picked up " + titleOf(id) + ". Card " + (order.indexOf(id) + 1) + " of " + order.length +
                           ". Use the arrow keys to move it, Space to drop, Escape to cancel."
            }
            return true
        }
        if (key === Qt.Key_Escape && (kbId === id || dragId === id)) { cancelMove(); return true }
        if (kbId !== id) return false
        var step = key === Qt.Key_Left ? -1 : key === Qt.Key_Right ? 1 : key === Qt.Key_Up ? -cols : key === Qt.Key_Down ? cols : 0
        if (!step) return false
        var cur = liveOrder || order, n = moved(cur, id, cur.indexOf(id) + step)
        liveOrder = n
        announce = titleOf(id) + ", card " + (n.indexOf(id) + 1) + " of " + n.length + "."
        return true
    }
    function undo() { if (!undoTo) return; var u = undoTo; undoTo = null; commit(u, null, "Undone."); undoTo = null }
    Timer { id: toastTimer; interval: 10000; onTriggered: { dash.toast = ""; dash.undoTo = null } }

    // Place the tiles on a three-column grid, first free cell first.
    function place(width) {
        var cols = dash.cols, cw = (width - (cols - 1) * gap) / cols
        var used = {}, out = [], maxRow = 0
        function free(r, c, w, h) {
            if (c + w > cols) return false
            for (var i = 0; i < h; i++) for (var j = 0; j < w; j++) if (used[(r + i) + ":" + (c + j)]) return false
            return true
        }
        function put(w, h) {
            w = Math.min(w, cols)
            for (var r = 0; r < 200; r++) for (var c = 0; c < cols; c++) if (free(r, c, w, h)) {
                for (var i = 0; i < h; i++) for (var j = 0; j < w; j++) used[(r + i) + ":" + (c + j)] = true
                maxRow = Math.max(maxRow, r + h)
                return { x: c * (cw + gap), y: r * (rowH + gap), w: w * cw + (w - 1) * gap, h: h * rowH + (h - 1) * gap }
            }
            return { x: 0, y: 0, w: cw, h: rowH }
        }
        dash.tileIds.forEach(function(k) {
            var s = k.split("|")[1]
            out.push(put(s === "wide" ? 2 : 1, s === "tall" ? 2 : 1))
        })
        var ghosts = dash.ideas.length
        for (var g = 0; g < ghosts; g++) out.push(put(1, 1))
        return { cells: out, height: maxRow * (rowH + gap) }
    }
    readonly property var grid: place(tileArea.width)

    // Ideas for empty spots. The last field goes into the request box; a request that starts with a repeat
    // phrase ("Every Monday at 9:30, ...") becomes a repeating task, so the hint shows the phrase itself.
    // Starter ideas stay after the first pin, fewer as the dashboard fills, so there is always something to try.
    readonly property var ideas: dash.tileIds.length
        ? [["Add a tile", "Pin another answer", "Ask for anything below. When the answer is ready, open the task and pin it to the dashboard.", "", "Every Monday at 09:30, plan my week from my calendar"]]
              .concat(dash.starters.slice(0, Math.max(0, 4 - dash.tileIds.length)))
        : dash.starters
    readonly property var starters: [["Repeats every weekday", "Morning brief", "Your meetings, new mail and bills, ready when you start.", "", "Every weekday at 07:30, give me my morning brief from my calendar and new mail"],
           ["Repeats twice a week", "New invoices", "A count of new invoices in Downloads, on Mondays and Thursdays.", "", "Each Mon and Thu at 16:00, count the new invoices in my Downloads folder"],
           ["Repeats monthly", "Month-end reminder", "A plain reminder on the last day of every month.", "", "Remind me on the last day of every month at 17:00 to send my invoices"],
           ["Repeats weekly", "Follow-ups this week", "Every Monday morning, the follow-ups you owe this week, from your mail and calendar.", "", "Every Monday at 08:00, list the follow-ups I owe this week from my mail and calendar"],
           ["One-off", "Demo follow-up", "A draft email for the client after today's demo, for you to check and send yourself.", "", "Draft a follow-up email to a client after today's demo"],
           ["One-off", "Quarter pipeline", "A short summary of this quarter's deals from your pipeline file.", "", "Summarise this quarter's pipeline from ~/Documents/pipeline.csv"]]
    // ---------------------------------------------------------------- the task list
    Rectangle {
        id: side
        width: 300; height: parent.height
        color: app.th.card
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: app.th.line }
        ScrollView {
            id: ssv
            anchors.fill: parent; anchors.topMargin: 14; anchors.leftMargin: 10; anchors.rightMargin: 11
            clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: ssv.availableWidth; spacing: 2
                Text { Layout.leftMargin: 8; Layout.bottomMargin: 4; text: app.th.up("Tasks")
                       font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted }
                Text { visible: dash.tasks.length === 0; Layout.fillWidth: true; Layout.margins: 8; wrapMode: Text.WordWrap
                       text: "No tasks yet. What you ask below shows up here."; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
                Repeater {
                    model: dash.sideKey ? dash.sideKey.split("\n") : []
                    delegate: Item {
                        id: row
                        readonly property var parts: modelData.split("|")
                        readonly property bool head: parts[0] === "h"
                        readonly property var t: head ? ({}) : app.taskById(parts[1])
                        readonly property string k: head ? "" : app.stateKey(t)
                        readonly property string sub: head ? "" : dash.subOf(t, parts[2] === "p")
                        Layout.fillWidth: true
                        implicitHeight: head ? hd.implicitHeight : card.implicitHeight
                        Btn {       // v0.8 (BR-3): close every task in the Didn't finish group at once
                            visible: row.head && row.parts[1] === "stopped"; z: 2
                            anchors.right: parent.right; anchors.rightMargin: 4; anchors.bottom: parent.bottom; anchors.bottomMargin: 1
                            small: true; kind: "ghost"; text: "Close all"
                            onClicked: app.api("POST", "/api/think/close_unfinished", {}, function(o, code) {
                                if (code === 200 && o) app.say("Closed " + o.closed + (o.closed === 1 ? " task" : " tasks") + " that didn't finish.")
                                app.refresh() })
                        }
                        Text {
                            id: hd; visible: row.head; width: parent.width
                            leftPadding: 8; topPadding: 12; bottomPadding: 4; elide: Text.ElideRight
                            text: row.head ? app.th.up(row.parts[2]) : ""
                            font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.4
                            color: row.head && row.parts[1] === "needs" ? app.th.amberText : app.th.muted
                        }
                        Rectangle {
                            id: card; visible: !row.head; width: parent.width
                            implicitHeight: ccol.implicitHeight + 14
                            radius: app.th.radius
                            color: row.k === "needs" ? app.th.amberSoft : (rma.containsMouse ? app.th.hover : "transparent")
                            border.width: row.k === "needs" ? 1 : 0; border.color: app.th.amber
                            MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.openDetails(row.t.id) }
                            ColumnLayout {
                                id: ccol; x: 8; y: 7; width: parent.width - 16; spacing: 3
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 8
                                    Rectangle { width: 8; height: 8; radius: app.th.helm ? 0 : 4; color: row.head ? "transparent" : app.stateColor(row.t) }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: row.t.title || ""; elide: Text.ElideRight
                                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold
                                           color: row.t.state === "done" ? app.th.muted : app.th.text }
                                    Rectangle { visible: !!row.t.unread; width: 7; height: 7; radius: 4; color: app.th.primary }
                                    Text { text: row.head ? "" : dash.timeOf(row.t); font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                                UnderstoodLine { Layout.fillWidth: true; Layout.leftMargin: 16; compact: true; t: row.t
                                                 visible: !row.head && ["needs", "working", "queued", "stopped"].indexOf(row.k) >= 0 && !!(row.t.think || {}).understood }
                                Text { textFormat: Text.PlainText; visible: row.sub !== ""; Layout.fillWidth: true; Layout.leftMargin: 16; text: row.sub; elide: Text.ElideRight
                                       font.family: app.th.font; font.pixelSize: app.fs(12); color: row.k === "needs" ? app.th.amberText : app.th.muted }
                                NeedActions { visible: row.k === "needs" && !!row.t.request; Layout.leftMargin: 16; Layout.topMargin: 3; Layout.fillWidth: true
                                              req: row.t.request || ({}); taskId: row.t.id || "" }
                            }
                        }
                    }
                }
                Item { Layout.preferredHeight: 100 }
            }
        }
    }

    // ---------------------------------------------------------------- heading
    RowLayout {
        id: head
        x: side.width + 20; y: 12; width: parent.width - side.width - 40; height: 50
        spacing: 12
        ColumnLayout {
            Layout.fillWidth: true; spacing: 0
            Text { text: app.th.up("My dashboard"); font.family: app.th.font; font.pixelSize: app.fs(20); font.weight: Font.Bold
                   font.letterSpacing: app.th.caps ? 2 : 0; color: app.th.text }
            Text { Layout.fillWidth: true; elide: Text.ElideRight
                   text: app.dashEdit ? "Drag a card by its handle, or Tab to a handle and press Space. Changes save as soon as you drop."
                                      : "Pin any task's answer here. Repeating tasks keep their tile fresh. Drag a card's handle to move it."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
        }
        Btn { id: resetBtn; visible: app.dashEdit && dash.tileIds.length > 1; text: "Reset order"; onClicked: dash.askReset = !dash.askReset }
        Btn { visible: dash.tileIds.length > 0; text: app.dashEdit ? "Done" : "Arrange"; kind: app.dashEdit ? "primary" : "normal"
              onClicked: { app.dashEdit = !app.dashEdit; dash.askReset = false } }
    }

    // ---------------------------------------------------------------- tiles
    Flickable {
        id: tileArea
        x: side.width + 20; y: 74; width: parent.width - side.width - 40; height: parent.height - y
        contentWidth: width; contentHeight: dash.grid.height + 110
        clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Repeater {
            model: dash.tileIds
            delegate: DeskTile {
                id: dt
                readonly property var cell: dash.grid.cells[index] || ({ x: 0, y: 0, w: 100, h: 100 })
                readonly property string tid: modelData.split("|")[0]
                readonly property bool lifted: dash.dragId === tid
                readonly property bool grabbed: dash.kbId === tid
                x: cell.x; y: cell.y; width: cell.w; height: cell.h
                z: lifted || grabbed ? 3 : 0
                opacity: lifted ? 0.35 : 1
                border.width: grabbed ? 2 : 1
                border.color: grabbed || lifted ? app.th.primary : app.dashEdit ? app.th.primary : app.th.line
                t: app.taskById(tid)
                Behavior on x { enabled: dash.dragId !== "" || dash.kbId !== ""; NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                Behavior on y { enabled: dash.dragId !== "" || dash.kbId !== ""; NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
                // a long press anywhere on the card picks it up (touch screens); buttons on the card still work
                MouseArea {
                    z: -1; anchors.fill: parent; pressAndHoldInterval: 500; acceptedButtons: Qt.LeftButton
                    onPressAndHold: function(m) { dash.beginDrag(dt.tid); grip.forceActiveFocus() }
                    onPositionChanged: function(m) { if (dash.dragId === dt.tid) { var p = mapToItem(tileArea.contentItem, m.x, m.y); dash.dragOver(p.x, p.y); lift.follow(p.x, p.y) } }
                    onReleased: if (dash.dragId === dt.tid) dash.endDrag()
                    onCanceled: if (dash.dragId === dt.tid) dash.cancelMove()
                }
                // the handle: drag it, or Tab to it and press Space
                Rectangle {
                    id: grip
                    anchors.horizontalCenter: parent.horizontalCenter; y: 3
                    width: 44; height: 12; radius: 6
                    color: activeFocus || dt.grabbed ? app.th.soft : gma2.containsMouse ? app.th.hover : "transparent"
                    border.width: activeFocus ? 1 : 0; border.color: app.th.primary
                    opacity: app.dashEdit || gma2.containsMouse || activeFocus || dt.grabbed || dt.lifted || tileHover.hovered ? 1 : 0
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: "Move " + dash.titleOf(dt.tid) + ", card " + (index + 1) + " of " + dash.tileIds.length
                    Accessible.description: "Space picks it up, arrow keys move it, Space drops it, Escape puts it back."
                    Row { anchors.centerIn: parent; spacing: 3
                          Repeater { model: 6; Rectangle { width: 3; height: 3; radius: 1.5; color: app.th.muted } } }
                    MouseArea {
                        id: gma2; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true
                        cursorShape: dash.dragId === dt.tid ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        property real sx: 0; property real sy: 0
                        onPressed: function(m) { sx = m.x; sy = m.y; grip.forceActiveFocus() }
                        onPositionChanged: function(m) {
                            if (!pressed) return
                            if (dash.dragId === "" && Math.abs(m.x - sx) + Math.abs(m.y - sy) > 6) dash.beginDrag(dt.tid)
                            if (dash.dragId === dt.tid) { var p = mapToItem(tileArea.contentItem, m.x, m.y); dash.dragOver(p.x, p.y); lift.follow(p.x, p.y) }
                        }
                        onReleased: if (dash.dragId === dt.tid) dash.endDrag()
                        onCanceled: if (dash.dragId === dt.tid) dash.cancelMove()
                    }
                    Keys.onPressed: function(e) { if (dash.keyMove(dt.tid, e.key)) e.accepted = true }
                    onActiveFocusChanged: if (!activeFocus && dash.kbId === dt.tid) dash.cancelMove()
                }
                HoverHandler { id: tileHover }
            }
        }
        Repeater {
            model: dash.ideas
            delegate: Rectangle {
                readonly property var cell: dash.grid.cells[dash.tileIds.length + index] || ({ x: 0, y: 0, w: 100, h: 100 })
                x: cell.x; y: cell.y; width: cell.w; height: cell.h
                radius: app.th.cardRadius; color: gma.containsMouse ? app.th.soft : "transparent"
                Canvas {         // dashed edge
                    id: dashEdge
                    anchors.fill: parent
                    onWidthChanged: requestPaint()
                    onHeightChanged: requestPaint()
                    Connections { target: app; function onThemeNameChanged() { dashEdge.requestPaint() } }
                    onPaint: {
                        var c = getContext("2d"), r = app.th.cardRadius, w = width - 2, h = height - 2
                        c.clearRect(0, 0, width, height)
                        c.strokeStyle = app.th.line; c.lineWidth = 2; c.setLineDash([6, 5])
                        c.beginPath(); c.roundedRect(1, 1, w, h, r, r); c.stroke()
                    }
                }
                ColumnLayout {
                    x: 16; y: 16; width: parent.width - 32; height: parent.height - 32; spacing: 6
                    Text { text: app.th.up(modelData[0]); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                           font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted }
                    Text { Layout.fillWidth: true; text: modelData[1]; wrapMode: Text.WordWrap
                           font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold; color: app.th.text }
                    Text { Layout.fillWidth: true; text: modelData[2]; wrapMode: Text.WordWrap
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Item { Layout.fillHeight: true }
                    Text { Layout.fillWidth: true; text: "Try: \u201c" + modelData[4] + "\u201d"; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight
                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.primary }
                }
                MouseArea { id: gma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.fillBox(modelData[4]) }
            }
        }
        // the card that follows the pointer while you drag
        Rectangle {
            id: lift
            visible: dash.dragId !== ""
            z: 10; width: 240; height: 56; radius: app.th.cardRadius
            color: app.th.card; border.width: 2; border.color: app.th.primary
            function follow(px, py) { x = px - 28; y = py - 22 }
            Text { textFormat: Text.PlainText; anchors.fill: parent; anchors.margins: 12; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                   text: dash.dragId ? dash.titleOf(dash.dragId) : ""
                   font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
        }
    }

    // ---------------------------------------------------------------- reset, saved, undo
    Rectangle {
        visible: dash.askReset
        z: 20
        x: Math.min(parent.width - width - 20, resetBtn.mapToItem(dash, 0, 0).x)
        y: head.y + head.height + 4
        width: 320; height: rcol.implicitHeight + 24; radius: app.th.cardRadius
        color: app.th.card; border.width: 1; border.color: app.th.line
        ColumnLayout {
            id: rcol; x: 12; y: 12; width: parent.width - 24; spacing: 10
            Text { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "Put the cards back in the order you pinned them? Your pins and sizes stay, and you can undo it."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            RowLayout { Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { small: true; text: "Cancel"; onClicked: dash.askReset = false }
                Btn { small: true; kind: "primary"; text: "Reset order"; onClicked: dash.commit([], dash.order.slice(), "Back to the order you pinned them in.") } }
        }
    }
    Rectangle {
        visible: dash.toast !== "" && dash.dragId === ""
        z: 20
        anchors.bottom: parent.bottom; anchors.bottomMargin: 110
        x: side.width + (parent.width - side.width - width) / 2
        width: trow.implicitWidth + 28; height: trow.implicitHeight + 16; radius: app.th.radius; color: app.th.text
        RowLayout { id: trow; anchors.centerIn: parent; spacing: 14
            Text { textFormat: Text.PlainText; text: dash.toast; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.bg }
            Text { visible: !!dash.undoTo; text: "Undo"; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.bg; font.underline: true
                   MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: dash.undo() } } }
    }
    Text { textFormat: Text.PlainText; visible: false; text: dash.announce; Accessible.role: Accessible.StaticText; Accessible.name: dash.announce }
}
