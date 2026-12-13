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
        if (k === "working") return shortDur(t.elapsed)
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
            var w = t.paused ? "Paused" : t.waiting === "model" ? "Waiting for the model" : step.replace(/^─+\s*|\s*─+$/g, "")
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
        add("stopped", "Stopped", by("stopped", loose))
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
    // Pinned tiles: "<id>|<size>" in the task order
    readonly property string tileKey: dash.tasks.filter(function(t) { return t.pinned }).map(function(t) { return t.id + "|" + (t.tile || "narrow") }).join("\n")
    readonly property var tileIds: tileKey ? tileKey.split("\n") : []

    // Place the tiles on a three-column grid, first free cell first.
    function place(width) {
        var cols = width < 700 ? 2 : 3, cw = (width - (cols - 1) * gap) / cols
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
                                    Text { Layout.fillWidth: true; text: row.t.title || ""; elide: Text.ElideRight
                                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold
                                           color: row.t.state === "done" ? app.th.muted : app.th.text }
                                    Rectangle { visible: !!row.t.unread; width: 7; height: 7; radius: 4; color: app.th.primary }
                                    Text { text: row.head ? "" : dash.timeOf(row.t); font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                                Text { visible: row.sub !== ""; Layout.fillWidth: true; Layout.leftMargin: 16; text: row.sub; elide: Text.ElideRight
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
            Text { Layout.fillWidth: true; elide: Text.ElideRight; text: "Pin any task's answer here. Repeating tasks keep their tile fresh."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
        }
        Btn { visible: dash.tileIds.length > 0; text: app.dashEdit ? "Done editing" : "Edit tiles"; kind: app.dashEdit ? "primary" : "normal"
              onClicked: app.dashEdit = !app.dashEdit }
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
                readonly property var cell: dash.grid.cells[index] || ({ x: 0, y: 0, w: 100, h: 100 })
                x: cell.x; y: cell.y; width: cell.w; height: cell.h
                t: app.taskById(modelData.split("|")[0])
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
    }
}
