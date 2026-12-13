import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Deck: the status dial in the middle, running work on the left, what needs you and the
// latest results on the right, and suggestions underneath. Nothing starts until you press Go.
Item {
    id: deck
    readonly property var tasks: app.st.tasks || []
    function by(keys) { return deck.tasks.filter(function(t) { return keys.indexOf(app.stateKey(t)) >= 0 }) }
    readonly property var needs: by(["needs"])
    // Up next in the order the tasks will start (oldest first), not newest first.
    readonly property var work: by(["working"]).concat(by(["queued"]).slice().sort(function(a, b) { return (a.created || 0) - (b.created || 0) }))
                                 .concat(by(["stopped"]))
    readonly property int nWorking: by(["working"]).filter(function(t) { return !t.paused }).length
    readonly property int nPaused: by(["working"]).filter(function(t) { return t.paused }).length
    readonly property int nQueued: by(["queued"]).length
    // Done means you marked it done (closed) today; an answer still waiting for you is "ready", not done.
    readonly property int doneToday: {
        var mid = new Date(); mid.setHours(0, 0, 0, 0)
        return deck.tasks.filter(function(t) {
            return t.state === "done" && t.closed_at && t.closed_at * 1000 >= mid.getTime()
        }).length
    }
    readonly property int nReady: deck.tasks.filter(function(t) { return t.state === "ready" }).length
    readonly property int nStopped: by(["stopped"]).length
    readonly property var ring: needs.concat(work)
    // A string, so the cards are only rebuilt when the lists change
    readonly property string leftKey: work.slice(0, 4).map(function(t) { return t.id }).join(",")
    readonly property string rightKey: {
        var r = needs.map(function(t) { return t.id })
        by(["done"]).filter(function(t) { return t.state === "ready" }).forEach(function(t) { r.push(t.id) })
        by(["later"]).forEach(function(t) { r.push(t.id) })
        return r.slice(0, 3).join(",")
    }
    readonly property var sugs: {
        var out = []
        deck.tasks.filter(function(t) { return t.last_result && !t.reminder && ["ready", "scheduled", "done"].indexOf(t.state) >= 0 }).slice(0, 2).forEach(function(t) {
            out.push({ title: "Build on “" + app.shortTitle(t) + "”", why: "Start a new task that gets its answer: " + app.firstLine(t.last_result),
                       a: "Uses a result", b: app.repeats(t) ? "Updates with it" : "One-off", btn: "Use this result", use: t.id, fill: "" })
        })
        var ideas = [["Tidy my Downloads folder", "Find large or old files and suggest what to move. Nothing is deleted without asking.", "2 min", "One-off", "Tidy my Downloads folder"],
                     ["Summarize a document", "Pick any PDF or text file and get five bullet points.", "1 min", "One-off", "Summarize the newest document in my Documents folder"],
                     ["Plan my week", "Your calendar for the next seven days, with what to get ready.", "2 min", "One-off", "Plan my week from my calendar"]]
        for (var i = 0; out.length < 3 && i < ideas.length; i++)
            out.push({ title: ideas[i][0], why: ideas[i][1], a: ideas[i][2], b: ideas[i][3], btn: "Put in the box", use: "", fill: ideas[i][4] })
        return out
    }
    readonly property bool fromResults: sugs.length > 0 && sugs[0].use !== ""

    function shortDur(s) {
        s = Math.max(0, Math.round(s || 0))
        return s < 60 ? s + "s" : s < 3600 ? Math.floor(s / 60) + "m" : Math.floor(s / 3600) + "h"
    }

    component Lab: Text {
        font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
        font.letterSpacing: app.th.caps ? 1.2 : 0.4; color: app.th.muted
    }

    // ---------------------------------------------------------------- left: running work
    ColumnLayout {
        id: left
        x: 20; y: 14; width: Math.min(330, (deck.width - 380) / 2 - 20)
        spacing: 10
        Lab { text: app.th.up("Working · " + deck.nWorking + (deck.nPaused ? "   Paused · " + deck.nPaused : "") + (deck.nQueued ? "   Up next · " + deck.nQueued : "") + (deck.nStopped ? "   Stopped · " + deck.nStopped : "")) }
        Rectangle {
            visible: deck.work.length === 0
            Layout.fillWidth: true; implicitHeight: 52; radius: app.th.cardRadius; color: "transparent"
            border.width: 1; border.color: app.th.line
            Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: "Nothing running."; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
        }
        Repeater {
            model: deck.leftKey ? deck.leftKey.split(",") : []
            delegate: Rectangle {
                readonly property var t: app.taskById(modelData)
                readonly property string k: app.stateKey(t)
                Layout.fillWidth: true; implicitHeight: 76
                radius: app.th.cardRadius; color: lma.containsMouse ? app.th.hover : app.th.card
                border.width: 1; border.color: app.th.line
                Rectangle { visible: app.th.helm; width: 6; height: parent.height; color: app.stateColor(parent.t) }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 14 + (app.th.helm ? 4 : 0); anchors.rightMargin: 14; spacing: 12
                    Rectangle {
                        width: 40; height: 40; radius: app.th.radius; color: app.th.soft
                        Text { anchors.centerIn: parent; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold
                               color: app.stateColor(t)
                               text: t.paused ? "II" : k === "working" ? deck.shortDur(t.elapsed) : k === "queued" ? "Next" : "–" }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Text { Layout.fillWidth: true; text: String(t.title || "").replace(/\s+/g, " "); maximumLineCount: 1; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight
                            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                            text: {
                                if (k === "queued") return t.ahead ? "Starts when " + t.ahead + (t.ahead === 1 ? " task finishes" : " tasks finish") : "Starts when a task finishes"
                                if (k === "stopped") return app.stateName(t)
                                if (t.paused) return "Paused · " + app.dur(t.elapsed) + " so far"
                                if (t.waiting === "model") return "Waiting for the model"
                                var st = (t.steps || []).length ? t.steps[t.steps.length - 1].text.replace(/^─+\s*|\s*─+$/g, "") : "Starting"
                                return st + " · " + app.dur(t.elapsed)
                            }
                        }
                    }
                    Text { text: "›"; font.pixelSize: app.fs(20); color: app.th.muted }
                }
                MouseArea { id: lma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.openDetails(t.id) }
            }
        }
        Text {
            visible: deck.work.length > 4
            text: "+" + (deck.work.length - 4) + " more · see them all on the Dashboard"
            font.family: app.th.font; font.pixelSize: app.fs(12); font.underline: true; color: app.th.dark ? app.th.text : app.th.accent
            MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: app.setView("dashboard") }
        }
    }

    // ---------------------------------------------------------------- the dial
    Item {
        id: dialBox
        width: 340; height: 340
        x: (deck.width - width) / 2; y: 8
        readonly property real cpu: (app.st.load || {}).cpu || 0
        Canvas {
            id: dial
            anchors.fill: parent
            property string key: deck.ring.map(function(t) { return app.stateKey(t) + (t.paused ? "p" : "") }).join(",") + "|" + Math.round(dialBox.cpu) + "|" + app.themeName
            onKeyChanged: requestPaint()
            onPaint: {
                var c = getContext("2d"), cx = 170, cy = 170
                c.clearRect(0, 0, width, height)
                c.lineCap = "butt"
                c.lineWidth = 18; c.strokeStyle = app.th.soft
                c.beginPath(); c.arc(cx, cy, 150, 0, Math.PI * 2); c.stroke()
                var n = deck.ring.length, gap = n > 1 ? 10 / 150 : 0
                for (var i = 0; i < n; i++) {
                    var k = app.stateKey(deck.ring[i])
                    c.strokeStyle = k === "needs" ? app.th.amber : k === "working" && !deck.ring[i].paused ? app.th.accent : app.th.line
                    var a0 = -Math.PI / 2 + i * 2 * Math.PI / n, a1 = a0 + 2 * Math.PI / n - gap
                    c.beginPath(); c.arc(cx, cy, 150, a0, a1); c.stroke()
                }
                c.lineWidth = 6; c.strokeStyle = app.th.soft
                c.beginPath(); c.arc(cx, cy, 122, 0, Math.PI * 2); c.stroke()
                c.strokeStyle = app.th.muted
                c.beginPath(); c.arc(cx, cy, 122, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * Math.min(100, dialBox.cpu) / 100); c.stroke()
                c.lineWidth = 1; c.fillStyle = app.th.card; c.strokeStyle = app.th.line
                c.beginPath(); c.arc(cx, cy, 108, 0, Math.PI * 2); c.fill(); c.stroke()
            }
        }
        ColumnLayout {
            anchors.centerIn: parent; width: 200; spacing: 2
            Lab { Layout.alignment: Qt.AlignHCenter
                  text: app.th.up(deck.needs.length ? "Your turn" : deck.tasks.length ? "Working now" : "Agent-OS") }
            Text { Layout.alignment: Qt.AlignHCenter
                   text: deck.needs.length ? deck.needs.length : deck.tasks.length ? deck.nWorking : "Ready"
                   font.family: app.th.font; font.pixelSize: app.fs(deck.tasks.length ? 52 : 40); font.weight: Font.Bold
                   color: deck.needs.length ? app.th.amber : app.th.text }
            Text { Layout.alignment: Qt.AlignHCenter; horizontalAlignment: Text.AlignHCenter; Layout.maximumWidth: 190; wrapMode: Text.WordWrap
                   text: deck.needs.length ? (deck.needs.length === 1 ? "task needs you" : "tasks need you")
                       : deck.tasks.length ? (deck.nWorking === 1 ? "task working" : "tasks working") : "Nothing running"
                   font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
            Btn { visible: deck.needs.length > 0; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 6; kind: "amber"; text: "Review"; onClicked: app.openNeeds() }
        }
    }
    // The four counts, and what the rings mean
    ColumnLayout {
        x: dialBox.x + dialBox.width / 2 - width / 2; y: dialBox.y + dialBox.height + 4
        width: Math.min(520, deck.width - 2 * left.width - 80); spacing: 4
        Row {
            Layout.alignment: Qt.AlignHCenter; spacing: 16
            Repeater {
                model: [[deck.nWorking, "running", app.th.accent]].concat(deck.nPaused ? [[deck.nPaused, "paused", app.th.muted]] : []).concat([[deck.needs.length, deck.needs.length === 1 ? "needs you" : "need you", app.th.amber],
                        [deck.nReady, "ready for you", app.th.c4], [deck.doneToday, "done today", app.th.good], [deck.nQueued, "queued", app.th.muted]])
                delegate: Row {
                    spacing: 6
                    Rectangle { width: 8; height: 8; radius: app.th.helm ? 0 : 4; color: modelData[2]; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: modelData[0] + " " + modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                }
            }
        }
        Text {
            Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
            text: "Outer ring: one piece per task · Inner ring: CPU " + Math.round(dialBox.cpu) + "%" +
                  ((app.st.load || {}).mem_total ? " · " + ((app.st.load.mem_used || 0) / 1073741824).toFixed(1) + " of " + (app.st.load.mem_total / 1073741824).toFixed(0) + " GB memory" : "")
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
        }
    }

    // ---------------------------------------------------------------- right: needs you, results, repeats
    ColumnLayout {
        id: right
        x: deck.width - width - 20; y: 14; width: left.width
        spacing: 10
        Lab { text: app.th.up(deck.needs.length ? "Needs you first" : "Results and repeats") }
        Rectangle {
            visible: deck.rightKey === ""
            Layout.fillWidth: true; implicitHeight: 52; radius: app.th.cardRadius; color: "transparent"
            border.width: 1; border.color: app.th.line
            Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: "Answers show up here."; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted }
        }
        Repeater {
            model: deck.rightKey ? deck.rightKey.split(",") : []
            delegate: Rectangle {
                id: rc
                readonly property var t: app.taskById(modelData)
                readonly property string k: app.stateKey(t)
                Layout.fillWidth: true; implicitHeight: Math.max(74, rcol.implicitHeight + 20)
                radius: app.th.cardRadius
                color: k === "needs" ? app.th.amberSoft : (rma.containsMouse ? app.th.hover : app.th.card)
                border.width: k === "needs" ? 2 : 1; border.color: k === "needs" ? app.th.amber : app.th.line
                MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.openDetails(rc.t.id) }
                RowLayout {
                    id: rrow; x: 14; y: 10; width: parent.width - 28; spacing: 12
                    Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 5; width: 10; height: 10; radius: app.th.helm ? 0 : 5; color: app.stateColor(rc.t) }
                    ColumnLayout {
                        id: rcol; Layout.fillWidth: true; spacing: 2
                        Lab { text: app.th.up(app.stateName(rc.t)); color: rc.k === "needs" ? app.th.amberText : rc.k === "done" ? app.th.good : app.th.muted }
                        Text { Layout.fillWidth: true; text: String(rc.t.title || "").replace(/\s+/g, " "); maximumLineCount: 1; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        Text {
                            Layout.fillWidth: true; elide: Text.ElideRight
                            font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
                            text: rc.k === "needs" ? (rc.t.request ? (rc.t.request.kind === "card" ? "Asks you a question" : app.askLine(rc.t.request)) : "Waiting for you")
                                : rc.k === "later" ? app.schedText(rc.t) + (rc.t.next_run ? " · next " + app.when(rc.t.next_run) : "")
                                : app.firstLine(rc.t.last_result || rc.t.output)
                        }
                        NeedActions { visible: rc.k === "needs" && !!rc.t.request; Layout.topMargin: 6; Layout.fillWidth: true; small: true
                                      req: rc.t.request || ({}); taskId: rc.t.id || "" }
                    }
                }
            }
        }
    }

    // ---------------------------------------------------------------- suggestions
    RowLayout {
        id: sugHead
        x: 20; width: deck.width - 40
        y: Math.max(dialBox.y + dialBox.height + 52, left.y + left.implicitHeight + 16, right.y + right.implicitHeight + 16)
        spacing: 8
        Canvas {
            width: 16; height: 16
            property string key: app.themeName
            onKeyChanged: requestPaint()
            onPaint: {
                var c = getContext("2d"); c.clearRect(0, 0, 16, 16)
                c.strokeStyle = app.th.primary; c.lineWidth = 1.6; c.lineJoin = "round"
                c.beginPath(); c.moveTo(8, 1.5); c.lineTo(9.6, 6.4); c.lineTo(14.5, 8); c.lineTo(9.6, 9.6); c.lineTo(8, 14.5)
                c.lineTo(6.4, 9.6); c.lineTo(1.5, 8); c.lineTo(6.4, 6.4); c.closePath(); c.stroke()
            }
        }
        Text { text: app.th.up(deck.fromResults ? "Suggestions from your results" : "Ideas to start with")
               font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1.2 : 0; color: app.th.text }
        Text { Layout.fillWidth: true; elide: Text.ElideRight; text: "Nothing starts until you press Go."
               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
    }
    RowLayout {
        x: 20; width: deck.width - 40
        y: sugHead.y + sugHead.height + 12
        height: Math.max(150, Math.min(214, deck.height - y - 100))
        spacing: 14
        Repeater {
            model: deck.sugs
            delegate: Rectangle {
                id: sc
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
                clip: true
                ColumnLayout {
                    x: 16; y: 14; width: parent.width - 32; height: parent.height - 28; spacing: 6
                    Text { Layout.fillWidth: true; text: modelData.title; elide: Text.ElideRight
                           font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                    Text { Layout.fillWidth: true; text: modelData.why; wrapMode: Text.WordWrap; elide: Text.ElideRight
                           maximumLineCount: sc.height >= 190 ? 3 : 2
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Item { Layout.fillHeight: true }
                    Row {
                        visible: sc.height >= 180
                        spacing: 6
                        Repeater {
                            model: [modelData.a, modelData.b]
                            delegate: Rectangle {
                                width: tg.implicitWidth + 16; height: 22; radius: app.th.helm ? 2 : 11; color: app.th.soft
                                Text { id: tg; anchors.centerIn: parent; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                            }
                        }
                    }
                    Btn { small: sc.height < 180; text: modelData.btn; onClicked: modelData.use ? app.useResult(modelData.use) : app.fillBox(modelData.fill) }
                }
            }
        }
    }
}
