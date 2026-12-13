import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Map: tasks as boxes, with an arrow from a task to every task that uses its result.
// Click a box to see what it uses and where its result goes; double-click opens it.
Item {
    id: map
    property var mapData: ({ nodes: [], edges: [] })
    readonly property int nodeW: 210
    readonly property int nodeH: 86
    readonly property int colW: 306
    readonly property int rowH: 118

    function load() {
        app.api("GET", "/api/map", null, function(o, code) { if (code === 200 && o) map.mapData = o })
    }
    function changed() { load(); app.refresh() }
    Timer { interval: 1500; running: map.visible && app.online; repeat: true; triggeredOnStart: true; onTriggered: map.load() }

    readonly property var nodeById: { var d = {}; (mapData.nodes || []).forEach(function(n) { d[n.id] = n }); return d }
    function task(id) { var t = app.taskById(id); return t.id ? t : (map.nodeById[id] || ({})) }
    function usesOf(id) {       // a task's links, as the service has them
        return (mapData.edges || []).filter(function(e) { return e.to === id }).map(function(e) { return { id: e.from, reruns: !!e.reruns } })
    }
    function upstream(id) {     // every task whose result reaches this one
        var seen = {}, todo = [id]
        while (todo.length) {
            var x = todo.pop()
            ;(mapData.edges || []).forEach(function(e) { if (e.to === x && !seen[e.from]) { seen[e.from] = true; todo.push(e.from) } })
        }
        return seen
    }
    function blocked(id) {
        return (mapData.edges || []).some(function(e) { return e.to === id && ["needs_you", "stopped", "failed"].indexOf((map.task(e.from).state || "")) >= 0 })
    }
    function kindOf(t) { return app.repeats(t) ? "↻ " + app.everyWord(t) : app.kindWord(t) }
    function setUses(id, uses) {
        app.api("POST", "/api/tasks/" + id + "/settings", { uses: uses }, function() { map.changed() })
    }

    // Columns by how far a task is from the start of its chain; tasks with no links go underneath.
    readonly property var layout: {
        var nodes = mapData.nodes || [], edges = mapData.edges || [], ins = {}, linked = {}
        edges.forEach(function(e) { (ins[e.to] = ins[e.to] || []).push(e.from); linked[e.from] = linked[e.to] = true })
        var col = {}
        function depth(id, guard) {
            if (col[id] !== undefined) return col[id]
            if (guard > 20) return 0
            var d = 0
            ;(ins[id] || []).forEach(function(f) { if (map.nodeById[f]) d = Math.max(d, depth(f, guard + 1) + 1) })
            col[id] = d
            return d
        }
        var cols = [], pos = {}, maxY = 0, maxX = 0
        nodes.slice().reverse().forEach(function(n) { if (linked[n.id]) { var c = depth(n.id, 0); (cols[c] = cols[c] || []).push(n.id) } })
        for (var c = 0; c < cols.length; c++) {
            var list = cols[c] || []
            if (c > 0) list.sort(function(a, b) {
                function avg(id) { var s = 0, k = 0; (ins[id] || []).forEach(function(f) { if (pos[f]) { s += pos[f].y; k++ } }); return k ? s / k : 0 }
                return avg(a) - avg(b)
            })
            var used = {}
            list.forEach(function(id, i) {
                var want = 0
                if (c > 0) { var s = 0, k = 0; (ins[id] || []).forEach(function(f) { if (pos[f]) { s += pos[f].row; k++ } }); want = k ? Math.round(s / k) : 0 }
                var r = want; while (used[r]) r++
                used[r] = true
                pos[id] = { x: 24 + c * map.colW, y: 56 + r * map.rowH, row: r }
                maxY = Math.max(maxY, pos[id].y + map.nodeH); maxX = Math.max(maxX, pos[id].x + map.nodeW)
            })
        }
        var loose = nodes.filter(function(n) { return !linked[n.id] })
        var looseY = maxY > 0 ? maxY + 52 : 56
        var per = Math.max(1, Math.floor((canvasArea.width - 24 - map.nodeW) / map.colW) + 1)
        loose.forEach(function(n, i) {
            pos[n.id] = { x: 24 + (i % per) * map.colW, y: looseY + Math.floor(i / per) * map.rowH, row: -1 }
            maxY = Math.max(maxY, pos[n.id].y + map.nodeH); maxX = Math.max(maxX, pos[n.id].x + map.nodeW)
        })
        return { pos: pos, w: maxX + 40, h: maxY + 110, looseY: loose.length && maxY > 0 && Object.keys(linked).length ? looseY - 26 : -1 }
    }
    readonly property string nodeKey: (mapData.nodes || []).map(function(n) { return n.id }).join(",")

    readonly property var picked: app.mapPick ? task(app.mapPick) : ({})
    readonly property bool hasPick: !!picked.id
    readonly property var ins: hasPick ? usesOf(picked.id) : []
    readonly property var outs: hasPick ? (mapData.edges || []).filter(function(e) { return e.from === picked.id }) : []
    property bool connecting: false
    onPickedChanged: if (!hasPick) connecting = false

    // ---------------------------------------------------------------- the map
    Item {
        id: canvasArea
        width: parent.width - side.width; height: parent.height
        clip: true
        Canvas {        // dotted paper
            id: dots
            anchors.fill: parent
            property string key: app.themeName + width + "x" + height
            onKeyChanged: requestPaint()
            onPaint: {
                var c = getContext("2d"); c.clearRect(0, 0, width, height)
                c.fillStyle = app.th.line
                for (var x = 11; x < width; x += 22) for (var y = 11; y < height; y += 22) c.fillRect(x - 0.6, y - 0.6, 1.4, 1.4)
            }
        }
        RowLayout {
            x: 24; y: 12; width: parent.width - 48; spacing: 16; z: 2
            Text { text: app.th.up("Task map"); font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.Bold
                   font.letterSpacing: app.th.caps ? 2 : 0; color: app.th.text }
            Row { spacing: 6; Rectangle { width: 22; height: 2; color: app.th.muted; anchors.verticalCenter: parent.verticalCenter }
                  Text { text: "sends its result"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
            Row { spacing: 6
                  Row { spacing: 3; anchors.verticalCenter: parent.verticalCenter
                        Repeater { model: 3; Rectangle { width: 6; height: 2; color: app.th.amber } } }
                  Text { text: "waiting on you"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
            Text { Layout.fillWidth: true; elide: Text.ElideRight; text: "↻ runs again when the source updates"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }

        // Nothing on the map yet
        ColumnLayout {
            visible: (map.mapData.nodes || []).length === 0
            anchors.horizontalCenter: parent.horizontalCenter; y: 110
            width: Math.min(600, parent.width - 40); spacing: 18
            Row {
                Layout.alignment: Qt.AlignHCenter
                Repeater {
                    model: [["Repeats hourly", "Unread mail"], ["", ""], ["Repeats daily", "Morning brief"]]
                    delegate: Item {
                        width: index === 1 ? 80 : 200; height: 66
                        Rectangle { visible: index === 1; width: 80; height: 2; color: app.th.line; anchors.verticalCenter: parent.verticalCenter }
                        Canvas {
                            visible: index !== 1; anchors.fill: parent
                            property string key: app.themeName
                            onKeyChanged: requestPaint()
                            onPaint: { var c = getContext("2d"); c.clearRect(0, 0, width, height); c.strokeStyle = app.th.line; c.lineWidth = 2; c.setLineDash([6, 5])
                                       c.beginPath(); c.roundedRect(1, 1, width - 2, height - 2, app.th.cardRadius, app.th.cardRadius); c.stroke() }
                        }
                        Column {
                            visible: index !== 1; x: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 1
                            Text { text: app.th.up(modelData[0]); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.muted }
                            Text { text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        }
                    }
                }
            }
            Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                   text: "Connect tasks so one result feeds the next"; font.family: app.th.font; font.pixelSize: app.fs(20); font.weight: Font.Bold; color: app.th.text }
            Text { Layout.alignment: Qt.AlignHCenter; Layout.maximumWidth: 480; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                   text: "Any finished answer can be passed to a new task, and a repeating task can update the tasks that use it."
                   font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
            Rectangle {
                Layout.alignment: Qt.AlignHCenter
                implicitWidth: tryT.implicitWidth + 32; implicitHeight: 40; radius: app.th.hud ? 2 : app.th.helm ? 4 : 20
                color: tma.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.th.line
                Text { id: tryT; anchors.centerIn: parent; text: "Try: \u201cEvery hour, count my unread mail\u201d"
                       font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                MouseArea { id: tma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: app.fillBox("Every hour, count my unread mail") }
            }
        }

        Flickable {
            id: fl
            anchors.fill: parent
            contentWidth: Math.max(width, map.layout.w); contentHeight: Math.max(height, map.layout.h)
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            ScrollBar.horizontal: ScrollBar {}
            MouseArea { width: fl.contentWidth; height: fl.contentHeight; onClicked: app.mapPick = "" }
            Canvas {        // the arrows
                id: arrows
                width: fl.contentWidth; height: fl.contentHeight
                property string key: JSON.stringify(map.mapData.edges || []) + JSON.stringify(map.layout.pos) + app.mapPick + app.themeName +
                                     (map.mapData.nodes || []).map(function(n) { return n.state }).join(",")
                onKeyChanged: requestPaint()
                onPaint: {
                    var c = getContext("2d"); c.clearRect(0, 0, width, height)
                    var P = map.layout.pos
                    ;(map.mapData.edges || []).forEach(function(e) {
                        var a = P[e.from], b = P[e.to]
                        if (!a || !b) return
                        var x1 = a.x + map.nodeW, y1 = a.y + map.nodeH / 2, x2 = b.x - 4, y2 = b.y + map.nodeH / 2
                        var wait = ["needs_you", "stopped", "failed"].indexOf(map.task(e.from).state || "") >= 0
                        var hot = e.from === app.mapPick || e.to === app.mapPick
                        var col = wait ? app.th.amber : hot ? app.th.primary : app.th.muted
                        c.strokeStyle = col; c.fillStyle = col; c.lineWidth = hot ? 2.5 : 1.6
                        c.setLineDash(wait ? [6, 5] : [])
                        c.beginPath(); c.moveTo(x1, y1); c.bezierCurveTo(x1 + 50, y1, x2 - 50, y2, x2, y2); c.stroke()
                        c.setLineDash([])
                        c.beginPath(); c.moveTo(x2 + 4, y2); c.lineTo(x2 - 7, y2 - 5); c.lineTo(x2 - 7, y2 + 5); c.closePath(); c.fill()
                        if (e.reruns) {
                            c.font = "12px '" + app.th.font + "'"; c.textAlign = "center"
                            c.fillText("↻ reruns", (x1 + x2) / 2, (y1 + y2) / 2 - 8)
                        }
                    })
                }
            }
            Text {
                visible: map.layout.looseY >= 0
                x: 24; y: map.layout.looseY
                text: "Not connected to other tasks"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
            }
            Repeater {
                model: map.nodeKey ? map.nodeKey.split(",") : []
                delegate: Rectangle {
                    id: nd
                    readonly property var t: map.task(modelData)
                    readonly property var p: map.layout.pos[modelData] || ({ x: 0, y: 0 })
                    readonly property bool on: app.mapPick === modelData
                    readonly property bool needs: t.state === "needs_you"
                    readonly property bool wait: map.blocked(modelData)
                    x: p.x; y: p.y; width: map.nodeW; height: map.nodeH
                    radius: app.th.cardRadius
                    color: needs ? app.th.amberSoft : nma.containsMouse ? app.th.hover : app.th.card
                    border.width: on || needs ? 2 : 1
                    border.color: on ? app.th.primary : needs ? app.th.amber : app.th.line
                    Rectangle { z: -1; visible: nd.on; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) }
                    ColumnLayout {
                        x: 12; y: 10; width: parent.width - 24; spacing: 3
                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Rectangle { width: 8; height: 8; radius: app.th.helm ? 0 : 4; color: app.stateColor(nd.t) }
                            Text { text: app.th.up(app.stateName(nd.t)); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold
                                   color: nd.needs ? app.th.amberText : app.stateColor(nd.t) }
                            Item { Layout.fillWidth: true }
                            Text { text: map.kindOf(nd.t); font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                        Text { Layout.fillWidth: true; text: nd.t.title || ""; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight
                            text: nd.wait ? "Waiting for an earlier task" : nd.t.last_result ? app.firstLine(nd.t.last_result) : "Result: when it finishes"
                            font.family: app.th.font; font.pixelSize: app.fs(12); color: nd.wait ? app.th.amberText : app.th.muted
                        }
                    }
                    MouseArea { id: nma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { app.mapPick = modelData; map.connecting = false }
                                onDoubleClicked: app.openDetails(modelData) }
                }
            }
        }
    }

    // ---------------------------------------------------------------- the side panel
    Rectangle {
        id: side
        x: parent.width - width; width: 400; height: parent.height
        color: app.th.card
        Rectangle { width: 1; height: parent.height; color: app.th.line }
        ScrollView {
            id: psv
            anchors.fill: parent; anchors.leftMargin: 19; anchors.rightMargin: 12; anchors.topMargin: 18
            clip: true; contentWidth: availableWidth
            ColumnLayout {
                width: psv.availableWidth - 6; spacing: 14

                // nothing picked
                ColumnLayout {
                    visible: !map.hasPick
                    Layout.fillWidth: true; spacing: 10
                    Text { text: app.th.up("How it works"); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                           font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Click a task on the map to see what it uses and where its result goes."
                           font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "From any finished task you can press Use this result in a new task, or connect it to a task you already have. The request box then shows which result the new task will get."
                           font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
                }

                // a task picked
                ColumnLayout {
                    visible: map.hasPick
                    Layout.fillWidth: true; spacing: 14
                    readonly property var t: map.picked
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Text { Layout.fillWidth: true; text: map.picked.title || ""; wrapMode: Text.WordWrap
                               font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text }
                        Text { Layout.fillWidth: true; textFormat: Text.StyledText; wrapMode: Text.WordWrap
                               text: "<font color='" + (map.picked.state === "needs_you" ? app.th.amberText : app.stateColor(map.picked)) + "'><b>" + app.stateName(map.picked) + "</b></font> · " +
                                     (app.repeats(map.picked) ? app.schedText(map.picked) : app.kindWord(map.picked) + (map.picked.project ? ": " + map.picked.project : ""))
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: rcol.implicitHeight + 20; radius: app.th.radius; color: app.th.soft
                        ColumnLayout {
                            id: rcol; x: 12; y: 10; width: parent.width - 24; spacing: 3
                            Text { text: app.th.up("Its result"); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                                   font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted }
                            Text {
                                Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 6; elide: Text.ElideRight
                                text: map.picked.state === "needs_you" ? "Not ready. It needs your OK first."
                                    : map.picked.last_result ? app.plain(map.picked.last_result).slice(0, 6).join("\n")
                                    : map.picked.state === "queued" ? "Not started yet." : map.picked.state === "working" ? "Not ready yet." : "No result."
                                font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                            }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true; spacing: 8
                        Btn { visible: !!map.picked.last_result && !map.picked.reminder; kind: "primary"; text: "Use this result in a new task"; onClicked: app.useResult(map.picked.id) }
                        Btn { text: "Open conversation"; onClicked: app.openDetails(map.picked.id) }
                        Btn {
                            readonly property bool ok: app.repeats(map.picked) || ["ready", "done", "scheduled"].indexOf(map.picked.state) >= 0
                            visible: ok
                            text: map.picked.pinned ? "Pinned to dashboard" : "Pin to dashboard"
                            onClicked: { app.pin(map.picked.id, !map.picked.pinned); map.load() }
                        }
                    }

                    Text { text: app.th.up("Gets results from"); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                           font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted }
                    Text { visible: map.ins.length === 0; text: "Nothing. It starts from your request."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Repeater {
                        model: map.ins
                        delegate: Rectangle {
                            Layout.fillWidth: true; implicitHeight: 52; radius: app.th.radius; color: "transparent"; border.width: 1; border.color: app.th.line
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8; spacing: 8
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 0
                                    Text { Layout.fillWidth: true; text: map.task(modelData.id).title || ""; elide: Text.ElideRight
                                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Text { text: modelData.reruns ? "Runs this task again when it updates" : "Passes its latest answer"
                                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                                Btn {
                                    small: true; text: "↻ " + (modelData.reruns ? "Reruns" : "Uses latest"); kind: modelData.reruns ? "primary" : "normal"
                                    onClicked: map.setUses(map.picked.id, map.ins.map(function(u) { return u.id === modelData.id ? { id: u.id, reruns: !u.reruns } : u }))
                                }
                                Btn { small: true; text: "×"; kind: "ghost"
                                      onClicked: map.setUses(map.picked.id, map.ins.filter(function(u) { return u.id !== modelData.id })) }
                            }
                        }
                    }

                    Text { text: app.th.up("Sends its result to"); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                           font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted }
                    Text { visible: map.outs.length === 0; text: "No other task uses it yet."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Repeater {
                        model: map.outs
                        delegate: Rectangle {
                            Layout.fillWidth: true; implicitHeight: 52; radius: app.th.radius; color: "transparent"; border.width: 1; border.color: app.th.line
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8; spacing: 8
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 0
                                    Text { Layout.fillWidth: true; text: map.task(modelData.to).title || ""; elide: Text.ElideRight
                                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Text { text: modelData.reruns ? "Runs again when this one updates" : "Gets its latest answer"
                                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                                Btn { small: true; text: "×"; kind: "ghost"
                                      onClicked: map.setUses(modelData.to, map.usesOf(modelData.to).filter(function(u) { return u.id !== map.picked.id })) }
                            }
                        }
                    }
                    Btn { text: map.connecting ? "Close the list" : "Connect to another task…"; kind: "ghost"; onClicked: map.connecting = !map.connecting }
                    Repeater {
                        model: {
                            if (!map.connecting || !map.hasPick) return []
                            var up = map.upstream(map.picked.id), taken = {}
                            map.outs.forEach(function(e) { taken[e.to] = true })
                            return (map.mapData.nodes || []).filter(function(n) {
                                return n.id !== map.picked.id && !taken[n.id] && !up[n.id] && n.state !== "done"
                            }).map(function(n) { return n.id })
                        }
                        delegate: Rectangle {
                            Layout.fillWidth: true; implicitHeight: 40; radius: app.th.radius; color: app.th.soft
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 6; spacing: 8
                                Text { Layout.fillWidth: true; text: map.task(modelData).title || ""; elide: Text.ElideRight
                                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                Btn { small: true; text: "Send result here"
                                      onClicked: { map.setUses(modelData, map.usesOf(modelData).concat([{ id: map.picked.id, reruns: app.repeats(map.picked) }])); map.connecting = false } }
                            }
                        }
                    }
                }
                Item { Layout.preferredHeight: 30 }
            }
        }
    }
}
