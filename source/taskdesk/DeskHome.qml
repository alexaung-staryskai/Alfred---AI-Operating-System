import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Home (v0.5): the first screen after start.
//   Left: Today (date, time, this session, coming up, this week, pinned results).
//   Centre: Your agent, a ring map (or a timeline) of apps, routines, memory, skills and tasks.
//   Right: Needs you, Running now, Everyday skills, Routines and the Safety line.
// Draws from GET /api/home; anything the service doesn't send yet comes from /api/state or shows an empty state.
Item {
    id: hm
    property var d: ({})
    property var override: null         // tests only
    readonly property var h: override || d
    function load() { app.api("GET", "/api/home", null, function(o, code) { if (code === 200 && o) hm.d = o }) }
    Timer { interval: 3000; running: hm.visible && !hm.override; repeat: true; triggeredOnStart: true; onTriggered: hm.load() }

    property string cview: "rings"       // rings | timeline
    property string area: "all"
    property string stF: ""
    property var cardNode: null          // the open task card
    readonly property bool wide: width >= 1600
    // Narrower columns on small screens (an 800x600 VM shows 1067x800); under 900 px the Today column folds away.
    readonly property int leftW: wide ? 340 : width >= 1200 ? 296 : width >= 900 ? 236 : 0
    readonly property int rightW: wide ? 380 : width >= 1200 ? 320 : width >= 900 ? 284 : 260

    // ---------------------------------------------------------------- data, with fallbacks from the state
    readonly property var tasks: app.st.tasks || []
    readonly property var today: h.today || ({})
    readonly property var pending: app.st.pending || []
    function dayStart() { var n = new Date(); n.setHours(0, 0, 0, 0); return n.getTime() / 1000 }
    function markerState(t) {
        var k = app.stateKey(t)
        if (k === "needs") return "need"
        if (k === "working" || k === "queued") return "run"
        if (k === "later") return "sched"
        if (k === "done" && (t.finished || 0) >= dayStart()) return "done"
        return ""
    }
    readonly property var markers: {
        if (h.markers) return h.markers
        return tasks.map(function(t) {
            var s = hm.markerState(t)
            return { id: t.id, title: t.title || "", state: s, ring: app.repeats(t) ? "routines" : "skills",
                     line: ({ need: "Needs you", run: "Running", sched: "Scheduled", done: "Done today" })[s] + (app.repeats(t) ? " · " + app.everyWord(t) : "") }
        }).filter(function(m) { return m.state !== "" })
    }
    readonly property var dots: h.dots || []
    readonly property var running: {
        if (h.running) return h.running
        return tasks.filter(function(t) { return ["working", "queued"].indexOf(app.stateKey(t)) >= 0 })
                    .map(function(t) { return { id: t.id, title: t.title || "", state: app.stateName(t), pct: t.pct } })
    }
    readonly property var routines: {
        if (h.routines) return h.routines
        return tasks.filter(function(t) { return app.repeats(t) })
                    .map(function(t) { return { id: t.id, title: t.title || "", when: app.everyWord(t), next: t.next_run ? app.when(t.next_run) : "" } })
    }
    readonly property var skills: h.skills || [
        { name: "proofread", label: "Proofread", tip: "Fix spelling and grammar in any app", prompt: "Proofread " },
        { name: "inbox", label: "Inbox triage", tip: "Sort mail and draft replies for your yes", prompt: "Sort my inbox and draft replies" },
        { name: "tidy", label: "Tidy files", tip: "Sort a folder, find duplicates", prompt: "Tidy my Downloads folder" },
        { name: "translate", label: "Translate", tip: "Translate text, files or the screen", prompt: "Translate " },
        { name: "fix", label: "Fix my PC", tip: "Find and fix common problems", prompt: "Fix my PC: " },
        { name: "meeting", label: "Meetings", tip: "Record and summarise a meeting", prompt: "Take notes of my meeting" }]
    readonly property bool firstStart: tasks.length === 0 && markers.length === 0 && (h.markers === undefined || h.markers.length === 0)
    function iconFor(s) {
        var n = String((s.name || "") + " " + (s.label || "")).toLowerCase()
        return n.indexOf("proof") >= 0 ? "proofread" : n.indexOf("inbox") >= 0 || n.indexOf("mail") >= 0 ? "mail"
             : n.indexOf("tidy") >= 0 || n.indexOf("file") >= 0 ? "files" : n.indexOf("transl") >= 0 ? "translate"
             : n.indexOf("fix") >= 0 ? "fix" : n.indexOf("meeting") >= 0 || n.indexOf("voice") >= 0 ? "meeting" : "spark"
    }
    // the week: from /api/home, or counted from finished tasks
    readonly property var week: {
        if (today.week && today.week.length) return today.week
        var out = [], names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], now = new Date()
        var mon = new Date(now); mon.setHours(0, 0, 0, 0); mon.setDate(mon.getDate() - ((mon.getDay() + 6) % 7))
        for (var i = 0; i < 7; i++) out.push({ d: names[i], n: 0, today: i === (now.getDay() + 6) % 7 })
        tasks.forEach(function(t) { if (t.finished && t.finished * 1000 >= mon.getTime()) { var k = (new Date(t.finished * 1000).getDay() + 6) % 7; out[k].n++ } })
        return out
    }
    readonly property int weekTotal: week.reduce(function(a, w) { return a + (w.n || 0) }, 0)
    readonly property var pinned: today.pinned || tasks.filter(function(t) { return !!t.pinned }).map(function(t) {
        return { id: t.id, title: t.title || "", value: app.firstLine(t.last_result || t.output || ""), when: app.repeats(t) ? app.everyWord(t) : "" } })
    readonly property string agentLine: {
        if (h.agent_line) return h.agent_line
        var r = markers.filter(function(m) { return m.state === "run" }).length, n = pending.length
        if (!tasks.length) return "Ready. Nothing set up yet."
        return [r ? r + " running" : "", n ? n + (n === 1 ? " needs you" : " need you") : "", routines.length ? routines.length + (routines.length === 1 ? " routine" : " routines") : ""]
               .filter(function(x) { return x }).join(" · ") || "Nothing running"
    }
    readonly property string safetyLine: {
        if (app.frozen) return "Stopped at " + app.hm(app.safety.frozen_at) + " · nothing sent"
        if (h.safety_line) return h.safety_line
        var s = app.safety
        if (s.guard_on === undefined) return "See what the AI did today"
        return (s.guard_on ? "Guard on" : "Guard off") + " · " + (s.blocked_today || 0) + " blocked today"
    }
    // area chips: by area when the items carry one, else by ring
    readonly property bool byArea: dots.some(function(x) { return !!x.area }) || markers.some(function(x) { return !!x.area })
    readonly property var chips: {
        var counts = {}, order = [], all = dots.concat(markers)
        all.forEach(function(x) {
            var k = hm.byArea ? (x.area || "other") : (["apps", "routines", "memory", "skills"].indexOf(x.ring) >= 0 ? x.ring : "routines")
            if (counts[k] === undefined) { counts[k] = 0; order.push(k) }
            counts[k]++
        })
        if (!hm.byArea) order = ["apps", "routines", "memory", "skills"].filter(function(k) { return counts[k] !== undefined })
        var names = { apps: "Apps", routines: "Routines", memory: "Memory", skills: "Skills" }
        return [{ k: "all", label: "All", n: all.length }].concat(order.map(function(k) {
            return { k: k, label: names[k] || (k.charAt(0).toUpperCase() + k.slice(1)), n: counts[k] } }))
    }
    function needTitle(p) {
        var c = p.card || {}
        if (c.type === "mail") return (/^re:/i.test(c.subject || "") ? "Send the reply to " : "Send the email to ") + ((c.to || [])[0] || "someone") + "?"
        if (c.type === "invite") return ({ decline: "Decline", tentative: "Answer maybe to" })[c.answer] ? ({ decline: "Decline", tentative: "Answer maybe to" })[c.answer] + " “" + (c.title || "") + "”?" : "Accept “" + (c.title || "") + "”?"
        if (c.type === "system") return ({ display: "Change the display?", volume: "Change the volume?", brightness: "Change the brightness?", wifi: "Change the Wi-Fi?" })[c.what] || "Change a setting?"
        return p.kind === "card" ? (p.title || "A task") + " asks you something" : app.askLine(p) || "A task needs your OK"
    }
    // What makes a one-click answer unsafe: shown in full, and the quick button becomes Review.
    function needWarn(p) {
        var c = p.card || {}
        if (app.frozen) return "Paused by Stop. Press Resume all to answer it."
        if (c.type === "mail") return c.payee_warning || c.warning || ""
        if (c.type === "invite") return c.clash || ""
        return ""
    }
    function needSub(p) {
        var c = p.card || {}
        if (c.type === "mail") return c.subject || ""
        if (c.type === "invite") return c.when || ""
        if (c.type === "system") return c.why || ""
        return p.title ? "Asked by " + p.title : ""
    }
    function hook(what) {
        if (what === "empty") {
            for (var i = 0; i < app.fixtureDirs.length; i++) { var v = app.readJson(app.fixtureDirs[i] + "/states/home-empty.json"); if (v) { hm.override = v; break } }
        } else if (what === "rings-timeline") cview = "timeline"
        else {
            var m = markers.filter(function(x) { return x.state === "run" })[0] || markers[0]
            if (!m) return
            if (what === "tip") ring.hover = m.id
            else hm.cardNode = { id: m.id, name: m.title, line: m.line || "", kind: "mark", m: m }
        }
    }
    function openTask(id) { if (app.taskById(id).id) app.openDetails(id); else app.showInHistory(id) }

    component Lab: Text {
        font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6
        color: app.th.muted
    }
    component Pill: Rectangle {        // a chip that filters
        id: pl
        property string text: ""
        property string n: ""
        property bool on: false
        property color dot: "transparent"
        property string glyph: ""      // need | run | sched | done: the legend's marker
        signal clicked()
        implicitHeight: 28; implicitWidth: prow.implicitWidth + 20
        radius: app.th.helm ? 3 : 14
        color: on ? app.th.soft : (pma.containsMouse ? app.th.hover : app.th.card)
        border.width: 1; border.color: on ? app.th.text : app.th.line
        Row {
            id: prow; anchors.centerIn: parent; spacing: 6
            Rectangle { visible: pl.glyph === "" && pl.dot !== Qt.color("transparent"); width: 8; height: 8; radius: 4; color: pl.dot; anchors.verticalCenter: parent.verticalCenter }
            Item {
                visible: pl.glyph !== ""; width: 16; height: 16; anchors.verticalCenter: parent.verticalCenter
                Rectangle { visible: pl.glyph === "need"; anchors.centerIn: parent; width: 14; height: 14; radius: 7; color: app.th.amber
                            Text { anchors.centerIn: parent; text: "!"; font.pixelSize: 10; font.weight: Font.Black; color: "#ffffff" } }
                Rectangle { visible: pl.glyph === "run"; anchors.centerIn: parent; width: 13; height: 13; radius: 6.5; color: "transparent"; border.width: 1.5; border.color: app.th.primary
                            Rectangle { anchors.centerIn: parent; width: 7; height: 7; radius: 3.5; color: app.th.primary } }
                Rectangle { visible: pl.glyph === "sched"; anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: app.th.card; border.width: 2; border.color: app.th.muted }
                Rectangle { visible: pl.glyph === "done"; anchors.centerIn: parent; width: 12; height: 12; radius: 6; color: app.th.good
                            Text { anchors.centerIn: parent; text: "✓"; font.pixelSize: 8; font.weight: Font.Bold; color: "#ffffff" } }
            }
            Text { text: pl.text; anchors.verticalCenter: parent.verticalCenter; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
            Text { visible: pl.n !== ""; text: pl.n; anchors.verticalCenter: parent.verticalCenter; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
        }
        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pl.clicked() }
    }
    component Link: Text {
        signal clicked()
        font.family: app.th.font; font.pixelSize: app.fs(12); font.underline: true; color: app.th.dark ? app.th.primary : app.th.accent
        MouseArea { anchors.fill: parent; anchors.margins: -3; cursorShape: Qt.PointingHandCursor; onClicked: parent.clicked() }
    }

    // ================================================================ left: Today
    Item {
        id: leftCol
        width: hm.leftW; height: parent.height
        visible: hm.leftW > 0
        clip: true
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: app.th.line }
        ColumnLayout {
            x: 20; y: 18; width: parent.width - 40; spacing: 18
            ColumnLayout {
                Layout.fillWidth: true; spacing: 0
                Lab { text: app.th.up("Today") }
                Text { Layout.fillWidth: true; elide: Text.ElideRight
                       text: hm.today.date_line || Qt.formatDate(new Date(), "dddd d MMMM yyyy")
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Text {
                    id: bigClock; Layout.topMargin: 6
                    font.family: app.th.mono; font.pixelSize: 46; font.weight: Font.Medium; color: app.th.helm ? app.th.c1 : app.th.text
                    Timer { interval: 1000; running: hm.visible; repeat: true; triggeredOnStart: true; onTriggered: bigClock.text = Qt.formatTime(new Date(), "hh:mm") }
                }
                Flow {
                    Layout.fillWidth: true; spacing: 0
                    readonly property var started: (app.st.session || {}).started || hm.today.started
                    Text { visible: !!parent.started; text: "Agent-OS started at " + (typeof parent.started === "number" ? app.hm(parent.started) : parent.started) + " · "
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Link { text: "see this session"; font.pixelSize: app.fs(13); onClicked: app.showInHistory("", "", "session") }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Lab { text: app.th.up("Coming up") }
                Repeater {
                    model: (hm.today.coming || []).slice(0, 4)
                    delegate: RowLayout {
                        Layout.fillWidth: true; spacing: 10
                        Text { Layout.preferredWidth: 46; text: modelData.time || ""; elide: Text.ElideRight; font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                        Text { Layout.fillWidth: true; text: modelData.title || ""; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                }
                Text { visible: !(hm.today.coming || []).length; text: "Nothing on your calendar today."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Link { visible: !(hm.today.coming || []).length && !hm.today.calendar_connected; text: "Connect a calendar"; font.pixelSize: app.fs(13); onClicked: app.openSettings("privacy") }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Lab { text: app.th.up("This week") }
                RowLayout {
                    Layout.fillWidth: true; Layout.preferredHeight: 62; spacing: 8
                    readonly property int mx: Math.max(1, hm.week.reduce(function(a, w) { return Math.max(a, w.n || 0) }, 0))
                    Repeater {
                        model: hm.week
                        delegate: Item {
                            Layout.fillWidth: true; Layout.fillHeight: true
                            readonly property bool isToday: modelData.today !== undefined ? !!modelData.today : index === hm.week.length - 1
                            Rectangle { anchors.bottom: dl.top; anchors.bottomMargin: 3; width: parent.width; radius: 3
                                        height: Math.max(3, (modelData.n || 0) / parent.parent.mx * (parent.height - dl.height - 6))
                                        color: parent.isToday ? app.th.primary : (app.th.hud ? "#1d4258" : app.th.dark ? "#3a3229" : "#cfc8bb") }
                            Text { id: dl; anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter
                                   text: String(modelData.d || "").charAt(0); font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            ToolTip.visible: wma.containsMouse; ToolTip.text: (modelData.d || "") + ": " + (modelData.n || 0)
                            MouseArea { id: wma; anchors.fill: parent; hoverEnabled: true }
                        }
                    }
                }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: hm.today.week_line || (hm.weekTotal ? hm.weekTotal + (hm.weekTotal === 1 ? " task finished" : " tasks finished") + " this week" : "Your week fills in as tasks finish.")
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 8
                Lab { text: app.th.up("Pinned results") }
                GridLayout {
                    visible: hm.pinned.length > 0
                    Layout.fillWidth: true; columns: 2; columnSpacing: 8; rowSpacing: 8
                    Repeater {
                        model: hm.pinned.slice(0, 4)
                        delegate: Rectangle {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: pcol.implicitHeight + 20
                            radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
                            readonly property bool bars: Array.isArray(modelData.value)
                            readonly property string val: bars ? "" : String(modelData.value === undefined || modelData.value === null ? "" : modelData.value)
                            ColumnLayout {
                                id: pcol; x: 12; y: 10; width: parent.width - 24; spacing: 2
                                Text { Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.title || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                Text { visible: !parent.parent.bars && parent.parent.val.length <= 8; Layout.fillWidth: true; elide: Text.ElideRight
                                       text: parent.parent.val; font.family: app.th.mono; font.pixelSize: 24; font.weight: Font.DemiBold; color: app.th.text }
                                Text { visible: !parent.parent.bars && parent.parent.val.length > 8; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                       text: parent.parent.val; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                RowLayout {
                                    visible: parent.parent.bars; Layout.fillWidth: true; Layout.preferredHeight: 30; Layout.topMargin: 4; Layout.bottomMargin: 4; spacing: 4
                                    readonly property real mx: parent.parent.bars ? Math.max(1, Math.max.apply(null, modelData.value)) : 1
                                    Repeater {
                                        model: parent.parent.parent.bars ? modelData.value.slice(0, 8) : []
                                        delegate: Item { Layout.fillWidth: true; Layout.fillHeight: true
                                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; radius: 2; color: app.th.primary
                                                        height: Math.max(2, parent.height * modelData / parent.parent.mx) } }
                                    }
                                }
                                Text { visible: !!modelData.when; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.when || ""
                                       font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hm.openTask(modelData.id) }
                        }
                    }
                }
                Text { visible: hm.pinned.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: "Pin a task's answer and it stays here, kept up to date."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
        }
    }

    // ================================================================ right: needs you, running, skills, routines
    Item {
        id: rightCol
        x: parent.width - width; width: hm.rightW; height: parent.height
        clip: true
        Rectangle { width: 1; height: parent.height; color: app.th.line }
        ColumnLayout {
            x: 18; y: 16; width: parent.width - 36; height: parent.height - 32; spacing: 14
            // needs you
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Lab { text: app.th.up("Needs you") }
                Rectangle {
                    visible: hm.pending.length > 0
                    readonly property var p: hm.pending[0] || ({})
                    readonly property bool rich: !!p.card && ["mail", "invite", "system"].indexOf((p.card || {}).type) >= 0
                    Layout.fillWidth: true; implicitHeight: ncol.implicitHeight + 24
                    radius: app.th.cardRadius; color: app.th.amberSoft; border.width: 1.5; border.color: app.th.amber
                    ColumnLayout {
                        id: ncol; x: 12; y: 12; width: parent.width - 24; spacing: 2
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                               text: hm.needTitle(parent.parent.p); font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.amberText }
                        Text { Layout.fillWidth: true; elide: Text.ElideRight; visible: text !== ""
                               text: hm.needSub(parent.parent.p); font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        Text { Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.Wrap; visible: text !== ""
                               text: hm.needWarn(parent.parent.p); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                               color: app.th.amberText }
                        RowLayout {
                            Layout.fillWidth: true; Layout.topMargin: 8; spacing: 8
                            visible: !app.frozen
                            Btn { Layout.fillWidth: true; text: "Review"; kind: hm.needWarn(parent.parent.parent.p) !== "" ? "primary" : "normal"
                                  onClicked: app.openApprovals() }
                            Btn {
                                Layout.fillWidth: true; kind: "primary"
                                visible: hm.needWarn(parent.parent.parent.p) === ""
                                readonly property var c: parent.parent.parent.p.card || {}
                                text: !parent.parent.parent.rich ? "Open the task" : c.type === "mail" ? "Send" : c.type === "invite" ? ({ decline: "Decline", tentative: "Maybe" })[c.answer] || "Accept" : "Allow"
                                onClicked: {
                                    var p = parent.parent.parent.p
                                    if (!parent.parent.parent.rich) { app.openDetails(p.task); return }
                                    app.decide(p.task, p.id, "once", c.type === "invite" ? { answer: c.answer || "accept" } : undefined)
                                }
                            }
                        }
                        Link { visible: hm.pending.length > 1; Layout.topMargin: 4
                               text: (hm.pending.length - 1) + " more " + (hm.pending.length === 2 ? "waits" : "wait") + " for you"; onClicked: app.openNeeds() }
                    }
                }
                Text { visible: hm.pending.length === 0; text: "Nothing needs you right now."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            // running now
            ColumnLayout {
                Layout.fillWidth: true; spacing: 8
                Lab { text: app.th.up("Running now") }
                Repeater {
                    model: hm.running.slice(0, 4)
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        readonly property string stt: app.frozen ? "Frozen" : String(modelData.state || "")
                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Text { Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.title || ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text
                                   MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hm.openTask(modelData.id) } }
                            Text { Layout.maximumWidth: 140; elide: Text.ElideRight; text: parent.parent.stt
                                   font.family: app.th.font; font.pixelSize: app.fs(12)
                                   color: parent.parent.stt === "Frozen" ? app.th.danger : /^(Typing|Waiting)/.test(parent.parent.stt) ? app.th.amber : app.th.muted }
                        }
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 5; radius: 3; color: app.th.soft; clip: true
                                    Rectangle { height: parent.height; radius: 3; color: app.frozen ? app.th.danger : app.th.primary
                                                width: parent.width * Math.max(0, Math.min(100, modelData.pct || 0)) / 100 } }
                    }
                }
                Text { visible: hm.running.length === 0; text: "Nothing running."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            // everyday skills
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Lab { text: app.th.up("Everyday skills") }
                GridLayout {
                    Layout.fillWidth: true; columns: 3; columnSpacing: 6; rowSpacing: 6
                    Repeater {
                        model: hm.skills.slice(0, 6)
                        delegate: Rectangle {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: 46
                            radius: app.th.radius; color: skma.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.th.line
                            Column {
                                anchors.centerIn: parent; width: parent.width - 6; spacing: 3
                                LineIcon { anchors.horizontalCenter: parent.horizontalCenter; name: hm.iconFor(modelData); ink: app.th.primary }
                                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; text: modelData.label || modelData.name || ""
                                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                            }
                            MouseArea { id: skma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: app.fillBox(modelData.prompt || modelData.label || "") }
                            ToolTip.visible: skma.containsMouse && !!modelData.tip; ToolTip.text: modelData.tip || ""; ToolTip.delay: 500
                        }
                    }
                }
            }
            // routines
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
                clip: true
                Lab { text: app.th.up("Routines"); Layout.bottomMargin: 4 }
                RowLayout {
                    visible: hm.routines.length > 0
                    Layout.fillWidth: true; spacing: 8
                    Text { Layout.fillWidth: true; Layout.preferredWidth: 52; text: "Routine"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.muted }
                    Text { Layout.fillWidth: true; Layout.preferredWidth: 26; text: "When"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.muted }
                    Text { Layout.fillWidth: true; Layout.preferredWidth: 22; text: "Next"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.muted }
                }
                Rectangle { visible: hm.routines.length > 0; Layout.fillWidth: true; Layout.preferredHeight: 1; Layout.topMargin: 4; color: app.th.line }
                Repeater {
                    model: hm.routines
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        RowLayout {
                            Layout.fillWidth: true; Layout.topMargin: 5; Layout.bottomMargin: 5; spacing: 8
                            Text { Layout.fillWidth: true; Layout.preferredWidth: 52; elide: Text.ElideRight; text: modelData.title || ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Medium; color: app.th.text
                                   MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hm.openTask(modelData.id) } }
                            Text { Layout.fillWidth: true; Layout.preferredWidth: 26; elide: Text.ElideRight; text: modelData.when || ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                            Text { Layout.fillWidth: true; Layout.preferredWidth: 22; elide: Text.ElideRight; text: modelData.next || ""
                                   font.family: modelData.next === "Done" ? app.th.font : app.th.mono; font.pixelSize: app.fs(13)
                                   color: modelData.next === "Done" ? app.th.good : app.th.text }
                        }
                        Rectangle { visible: index < hm.routines.length - 1; Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                    }
                }
                Text { visible: hm.routines.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: "No routines yet. Ask for one, like “every Friday, chart my sales”."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Item { Layout.fillHeight: true }
            }
            // safety
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.max(36, sfText.implicitHeight + 16)
                radius: app.th.radius; color: sfma.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.frozen ? app.th.danger : app.th.line
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 8
                    LineIcon { width: 16; height: 16; name: "shieldPlain"; ink: app.frozen ? app.th.danger : app.th.good }
                    Text { id: sfText; Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; text: hm.safetyLine; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                    Text { text: app.th.up("Safety"); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.dark ? app.th.primary : app.th.accent }
                }
                MouseArea { id: sfma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.page = "safety" }
            }
        }
    }

    // ================================================================ centre: your agent
    Item {
        id: centre
        x: hm.leftW; width: parent.width - hm.leftW - hm.rightW; height: parent.height
        clip: true
        ColumnLayout {
            x: 20; y: 16; width: parent.width - 40; height: parent.height - 32; spacing: 10
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Text { text: app.th.up("Your agent"); font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1.5 : 0; color: app.th.text }
                Text { Layout.fillWidth: true; elide: Text.ElideRight; text: hm.agentLine; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Rectangle {
                    implicitWidth: cvRow.implicitWidth + 6; implicitHeight: 34; radius: app.th.radius
                    color: app.th.card; border.width: 1; border.color: app.th.line
                    Row {
                        id: cvRow; anchors.centerIn: parent; spacing: 2
                        Repeater {
                            model: [["rings", "Rings"], ["timeline", "Timeline"]]
                            delegate: Rectangle {
                                width: cvl.implicitWidth + 24; height: 28; radius: app.th.radius
                                color: hm.cview === modelData[0] ? app.th.soft : (cvma.containsMouse ? app.th.hover : "transparent")
                                Text { id: cvl; anchors.centerIn: parent; text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
                                MouseArea { id: cvma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: hm.cview = modelData[0] }
                            }
                        }
                    }
                }
            }
            Flow {
                Layout.fillWidth: true; spacing: 6
                visible: hm.cview === "rings" && hm.chips.length > 1
                Repeater {
                    model: hm.chips
                    delegate: Pill { text: modelData.label; n: String(modelData.n); on: hm.area === modelData.k
                                     dot: modelData.k === "all" ? app.th.muted : hm.byArea ? ring.areaColor(modelData.k) : ring.ringColor(modelData.k)
                                     onClicked: hm.area = modelData.k }
                }
            }
            // the ring map
            RingMap {
                id: ring
                visible: hm.cview === "rings"
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 200
                dots: hm.dots; markers: hm.markers
                centerName: app.loading ? (app.loading.name || "") : (app.st.cloud || {}).active ? app.modelLabel() : ((app.st.model || {}).name || "")
                areaFilter: hm.area; stateFilter: hm.stF
                onOpenNode: function(node) { hm.cardNode = node }
            }
            ColumnLayout {
                visible: hm.cview === "rings"
                Layout.fillWidth: true; spacing: 4
                Flow {
                    Layout.fillWidth: true; spacing: 6
                    visible: hm.markers.length > 0
                    Repeater {
                        model: [["need", "Needs you"], ["run", "Running"], ["sched", "Scheduled"], ["done", "Done today"]]
                        delegate: Pill { text: modelData[1]; glyph: modelData[0]; on: hm.stF === modelData[0]
                                         n: String(hm.markers.filter(function(m) { return m.state === modelData[0] }).length)
                                         onClicked: { hm.stF = hm.stF === modelData[0] ? "" : modelData[0]; ring.picked = "" } }
                    }
                }
                Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                       text: "Small dots are your apps, routines, notes and skills. Hover any dot for its name, double-click to open it."
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            }
            // the timeline: today's tasks by time
            Rectangle {
                id: tline
                visible: hm.cview === "timeline"
                Layout.fillWidth: true; Layout.fillHeight: true
                radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
                clip: true
                readonly property var raw: {
                    var t0 = hm.dayStart(), now = Date.now() / 1000
                    return hm.tasks.filter(function(t) { return (t.started || t.created || 0) >= t0 }).map(function(t) {
                        var a = t.started || t.created, b = t.finished || now
                        return { id: t.id, title: t.title || "", a: a, b: Math.max(b, a + 60), col: hm.markerState(t) === "need" ? app.th.amber : app.stateColor(t) }
                    }).sort(function(p, q) { return p.a - q.a })
                }
                readonly property real lo: raw.length ? Math.floor(Math.min.apply(null, raw.map(function(x) { return x.a })) / 1800) * 1800 : hm.dayStart() + 8 * 3600
                readonly property real hi: Math.max(lo + 3600, Math.ceil(Math.max.apply(null, [Date.now() / 1000].concat(raw.map(function(x) { return x.b }))) / 1800) * 1800)
                readonly property real plotH: height - 32
                // lanes: a block is at least 26 px tall, so pack by where it ends on screen
                readonly property var bars: {
                    var minDur = (hi - lo) * 30 / Math.max(1, plotH), ends = []
                    return raw.map(function(x0) {
                        var x = { id: x0.id, title: x0.title, a: x0.a, b: x0.b, col: x0.col }
                        var c = 0; while (c < ends.length && ends[c] > x.a) c++
                        ends[c] = Math.max(x.b, x.a + minDur); x.c = c
                        return x
                    })
                }
                readonly property int lanes: bars.reduce(function(m, x) { return Math.max(m, x.c + 1) }, 1)
                readonly property real laneW: Math.max(60, Math.min(128, (width - 86) / lanes))
                Repeater {
                    model: Math.min(12, Math.round((tline.hi - tline.lo) / 1800)) + 1
                    delegate: Text {
                        x: 16; y: 16 + index * (tline.plotH / Math.max(1, Math.min(12, Math.round((tline.hi - tline.lo) / 1800)))) - height / 2
                        text: Qt.formatTime(new Date((tline.lo + index * (tline.hi - tline.lo) / Math.max(1, Math.min(12, Math.round((tline.hi - tline.lo) / 1800)))) * 1000), "hh:mm")
                        font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.muted
                    }
                }
                Repeater {
                    model: tline.bars
                    delegate: Rectangle {
                        x: 70 + modelData.c * tline.laneW; width: tline.laneW - 8
                        y: 16 + (modelData.a - tline.lo) / (tline.hi - tline.lo) * tline.plotH
                        height: Math.max(26, (modelData.b - modelData.a) / (tline.hi - tline.lo) * tline.plotH)
                        visible: x + width < tline.width
                        radius: app.th.radius; color: modelData.col
                        Text { x: 8; y: 4; width: parent.width - 16; elide: Text.ElideRight; text: modelData.title
                               font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: "#ffffff" }
                        MouseArea { anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.openDetails(modelData.id)
                                    ToolTip.visible: containsMouse; ToolTip.delay: 300; ToolTip.text: modelData.title }
                    }
                }
                Text { visible: tline.bars.length === 0; anchors.centerIn: parent; text: "Nothing has run today yet."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            Text { visible: hm.cview === "timeline"; Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                   text: "Today's tasks by time. Older days are in History."; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }

        // first start: three things to try
        Rectangle {
            visible: hm.firstStart && !hm.cardNode
            width: Math.min(380, parent.width - 40); height: scol.implicitHeight + 40
            anchors.horizontalCenter: parent.horizontalCenter; y: parent.height * 0.52 - height / 2
            radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
            Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 5; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.12) }
            ColumnLayout {
                id: scol; x: 20; y: 20; width: parent.width - 40; spacing: 4
                Text { text: "Start here"; font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text }
                Text { Layout.fillWidth: true; Layout.bottomMargin: 8; wrapMode: Text.WordWrap
                       text: "Type in the box below, or pick one to try. Nothing changes until you say yes."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Repeater {
                    model: ["Tidy my Downloads folder", "Summarise a PDF for me", "Make a morning brief every day at 7"]
                    delegate: Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 40; Layout.topMargin: 4
                        radius: app.th.radius; color: stma2.containsMouse ? app.th.hover : app.th.soft; border.width: 1; border.color: app.th.line
                        Text { x: 12; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 24; elide: Text.ElideRight; text: modelData
                               font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                        MouseArea { id: stma2; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: index === 1 ? app.fillBox("Summarise ") : app.ask(modelData) }
                    }
                }
            }
        }

        // the task card (double-click on the map)
        Rectangle {
            anchors.fill: parent; z: 15; visible: !!hm.cardNode
            color: app.th.dark ? Qt.rgba(0, 0, 0, 0.62) : Qt.rgba(0.12, 0.11, 0.10, 0.45)
            MouseArea { anchors.fill: parent; onClicked: hm.cardNode = null }
        }
        Rectangle {
            id: tcard
            z: 16; visible: !!hm.cardNode
            readonly property var n: hm.cardNode || ({})
            readonly property var m: n.m || ({})
            readonly property var t: app.taskById(n.id)
            readonly property string st: app.frozen && m.state === "run" ? "frozen" : (m.state || "")
            readonly property color stColor: st === "frozen" ? app.th.danger : st === "need" ? app.th.amber : st === "run" ? app.th.primary : st === "done" ? app.th.good : app.th.muted
            readonly property real pct: m.pct !== undefined ? m.pct : (t.pct || 0)
            width: Math.min(420, parent.width - 32); height: tccol.implicitHeight + 36
            anchors.horizontalCenter: parent.horizontalCenter; y: Math.min(96, Math.max(16, parent.height - height - 16))
            radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
            ColumnLayout {
                id: tccol; x: 20; y: 18; width: parent.width - 40; spacing: 10
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        Text { Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; text: tcard.n.name || ""
                               font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.Bold; color: app.th.text }
                        Text { Layout.fillWidth: true; elide: Text.ElideRight; text: tcard.n.line || ""
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    }
                    Rectangle {
                        visible: tcard.st !== "" || tcard.n.kind === "dot"
                        Layout.alignment: Qt.AlignTop
                        implicitWidth: stl.implicitWidth + 20; implicitHeight: stl.implicitHeight + 6; radius: app.th.helm ? 3 : 12
                        color: "transparent"; border.width: 1.5; border.color: tcard.stColor
                        Text { id: stl; anchors.centerIn: parent; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: tcard.stColor
                               text: tcard.n.kind === "dot" ? (ring.ringKind[tcard.n.ring] || "Item")
                                   : ({ frozen: "Frozen by Stop", need: "Needs you", run: "Running", sched: "Scheduled", done: "Done today" })[tcard.st] || "" }
                    }
                    Rectangle {
                        Layout.alignment: Qt.AlignTop; implicitWidth: 30; implicitHeight: 30; radius: app.th.radius; color: app.th.soft
                        Text { anchors.centerIn: parent; text: "×"; font.pixelSize: 16; color: app.th.text }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hm.cardNode = null }
                    }
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight; visible: text !== ""
                    text: {
                        if (tcard.n.kind === "dot") {
                            var r = tcard.n.ring
                            return r === "apps" ? "Agent-OS can open it for you, or a task can use it with your OK."
                                 : r === "skills" ? "A skill the agent can use. Ask for it by name in the request box."
                                 : r === "memory" ? "A note in Memory. Tasks read it when it is relevant." : "A routine. It runs on its own schedule."
                        }
                        if (tcard.st === "frozen") return "Paused by Stop. Nothing more is sent until you press Resume all."
                        var steps = tcard.t.steps || []
                        return tcard.m.now || (steps.length ? steps[steps.length - 1].text : app.firstLine(tcard.t.last_result || tcard.t.output || ""))
                    }
                    font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                }
                Rectangle { visible: tcard.pct > 0 && tcard.pct < 100; Layout.fillWidth: true; Layout.preferredHeight: 6; radius: 3; color: app.th.soft; clip: true
                            Rectangle { height: parent.height; radius: 3; color: tcard.stColor; width: parent.width * tcard.pct / 100 } }
                Text { visible: !!tcard.t.id; Layout.fillWidth: true; elide: Text.ElideRight; text: tcard.t.id ? app.timeLine(tcard.t) : ""
                       font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                Flow {
                    Layout.fillWidth: true; Layout.topMargin: 4; spacing: 8
                    // a task
                    Btn { visible: tcard.st === "need"; kind: "primary"; text: "Review"; onClicked: { hm.cardNode = null; app.openApprovals() } }
                    Btn { visible: tcard.n.kind === "mark" && tcard.st === "sched"; kind: "primary"; text: "Run now"
                          onClicked: { hm.cardNode = null; if (tcard.t.id) app.runNow(tcard.t) } }
                    Btn { visible: tcard.n.kind === "mark"; text: tcard.st === "done" ? "Open result" : "Open conversation"
                          onClicked: { var id = tcard.n.id; hm.cardNode = null; hm.openTask(id) } }
                    Btn { visible: tcard.n.kind === "mark" && (tcard.st === "run" || tcard.st === "frozen") && !!tcard.t.id
                          text: tcard.t.paused ? "Resume" : "Pause"
                          onClicked: app.api("POST", "/api/tasks/" + tcard.n.id + (tcard.t.paused ? "/resume" : "/pause"), {}, function() { app.refresh() }) }
                    Btn { visible: tcard.n.kind === "mark" && tcard.st === "done"; text: "Run again"
                          onClicked: { app.api("POST", "/api/history/" + tcard.n.id + "/rerun", {}, function() { app.refresh() }); hm.cardNode = null } }
                    Btn { visible: tcard.n.kind === "mark" && (tcard.st === "run" || tcard.st === "frozen") && !!tcard.t.id; kind: "ghost"; text: "Stop this task"
                          onClicked: { app.api("POST", "/api/tasks/" + tcard.n.id + "/stop", {}, function() { app.refresh() }); hm.cardNode = null } }
                    // an item on a ring
                    Btn { visible: tcard.n.kind === "dot"; kind: "primary"
                          text: tcard.n.ring === "memory" ? "Open in Memory" : "Open"
                          onClicked: { var r = tcard.n.ring; hm.cardNode = null
                                       app.page = r === "apps" ? "apps" : r === "memory" ? "memory" : r === "skills" ? "skills" : "desk"
                                       if (r === "routines" && app.taskById(tcard.n.id).id) app.openDetails(tcard.n.id) } }
                    Btn { visible: tcard.n.kind === "dot" || tcard.st === "done"; text: "Show in History"
                          onClicked: { var n2 = tcard.n; hm.cardNode = null; app.showInHistory(n2.kind === "mark" ? n2.id : "", n2.kind === "dot" ? n2.name : "") } }
                }
            }
        }
    }
}
