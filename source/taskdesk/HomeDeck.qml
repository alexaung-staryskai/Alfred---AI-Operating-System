// Licensed under the Apache License, Version 2.0. See LICENSE.
// v0.8.2 Home, with the Deck folded in (Alex's design of 17 December 2026). One screen:
//   - the middle is the field: Core (default; one AI core with the tasks tied to it) or Rings (v0.6's ring map);
//   - slim side panels that open on hover or focus: Today on the left (date, time, coming up, this week, pinned
//     results, safety today, everyday skills), Needs you on the right (needs you, remember this?, running now,
//     routines). The pin keeps one open;
//   - the picked task's card floats over the field and can be moved (TaskFloat.qml);
//   - the Deck's cards sit in the bottom bar (DeckTray.qml), the ask box and the windows beside them (main.qml).
// Focus (Super+D, or the button at the bottom right) hides the panels. Solid panels, no blur, no endless animation.
// Draws from GET /api/home and GET /api/homemap (only when they change) and from /api/state, like the old Home.
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "ringopen.js" as RingOpen
import "homeicons.js" as Ico

Item {
    id: hm
    clip: true
    property var d: ({})
    property var override: null         // tests only
    readonly property var h: override || d
    property var g: ({})                 // the ring map: GET /api/homemap
    property var gOverride: null         // tests only
    readonly property var graph: gOverride || g
    function load() {
        app.api("GET", "/api/home", null, function(o, code) { if (code === 200 && o && JSON.stringify(o) !== JSON.stringify(hm.d)) hm.d = o })
        app.api("GET", "/api/homemap", null, function(o, code) { if (code === 200 && o && JSON.stringify(o) !== JSON.stringify(hm.g)) hm.g = o })
    }
    // Remember this?: the card, the choice for next time, and a short note after a choice (with Undo)
    readonly property var rem: graph.remember || ({})
    readonly property var ask: rem.ask || null
    property var askLines: null          // the lines the card offers (POST /api/homemap/remember/preview)
    property string askFor: ""
    property bool remBusy: false
    onAskChanged: {
        if (!ask) { askFor = ""; askLines = null; return }
        if (ask.task === askFor) return
        askFor = ask.task; askLines = ask.lines || null
        if (!askLines) app.api("POST", "/api/homemap/remember/preview", { task: ask.task }, function(o, code) {
            if (code === 200 && o && hm.askFor === hm.ask.task) hm.askLines = o.lines || [] })
    }
    function remember(what) {          // remember | skip | undo
        var id = what === "undo" ? (rem.last || {}).task : (ask || {}).task
        if (!id || remBusy) return
        remBusy = true
        app.api("POST", "/api/homemap/" + (what === "remember" ? "remember" : "remember/" + what), { task: id }, function(o, code) {
            hm.remBusy = false
            if (code !== 200) app.say((o && o.error) || "Couldn't do that just now.")
            hm.load(); app.refresh()
        })
    }
    function setPref(p) {
        app.api("POST", "/api/homemap/remember-pref", { pref: p }, function(o, code) { if (code === 200) hm.load() })
    }
    property string mf: "all"            // ring map filter: all | one | rout | need
    property bool remHover: false        // the pointer is on the Remember card: light that task's lines
    Timer { interval: 3000; running: hm.visible && !hm.override; repeat: true; triggeredOnStart: true; onTriggered: hm.load() }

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
    function needTitle(p) {
        var c = p.card || {}
        if (c.type === "mail") return (/^re:/i.test(c.subject || "") ? "Send the reply to " : "Send the email to ") + ((c.to || [])[0] || "someone") + "?"
        if (c.type === "invite") return ({ decline: "Decline", tentative: "Answer maybe to" })[c.answer] ? ({ decline: "Decline", tentative: "Answer maybe to" })[c.answer] + " “" + (c.title || "") + "”?" : "Accept “" + (c.title || "") + "”?"
        if (c.type === "system") return ({ display: "Change the display?", volume: "Change the volume?", brightness: "Change the brightness?", wifi: "Change the Wi-Fi?" })[c.what] || "Change a setting?"
        if (p.kind === "policy.ask") return "Your policy paused " + (p.title ? "“" + p.title + "”" : "a task")
        if (c.type === "link") return "Link " + (c.from || "a task") + " to " + String(c.to || "another").replace(/\?+$/, "") + "?"     // v0.8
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
        if (c.type === "link") return "You asked for this link. Nothing is linked until you choose."     // v0.8
        if (p.kind === "policy.ask") return p.reason || ""
        return p.title ? "Asked by " + p.title : ""
    }
    // tests: pictures of Home. empty | card (pick the first running task) | tip | rings-timeline (v0.8.2: Rings) |
    // map-* (the ring map's hooks, on Rings) | home-left | home-right | home-both (a panel open) | home-rings | home-focus |
    // home-move (the card moved by the keys)
    function hook(what) {
        if (what === "empty") {
            for (var i = 0; i < app.fixtureDirs.length; i++) { var v = app.readJson(app.fixtureDirs[i] + "/states/home-empty.json"); if (v) { hm.override = v; break } }
            var e = JSON.parse(JSON.stringify(hm.g)); e.tasks = []; e.mems = []; e.remember = { pref: (hm.rem.pref || "ask") }; hm.gOverride = e
        } else if (what === "rings-timeline" || what === "home-rings") cview = "rings"
        else if (what.indexOf("map-") === 0) { cview = "rings"; mapHook(what) }
        else if (what === "home-left") leftRail.forceOpen = true
        else if (what === "home-right") rightRail.forceOpen = true
        else if (what === "home-both") { leftRail.forceOpen = true; rightRail.forceOpen = true }
        else if (what === "home-focus") app.homeFocus = true
        else if (what === "home-move") { hook("card"); taskFloat.moveBy(-160, 96) }
        else {
            var ts = coreList.filter(function(t) { return app.stateKey(t) === "working" }).concat(coreList)
            if (!ts.length) return
            if (what === "tip") core.hoverId = ts[0].id
            else app.mapPick = ts[0].id
        }
    }
    function mapHook(what) {
        var ts = ring.tasks
        if (what === "map-sel" && ts.length) ring.sel = (ts.filter(function(t) { return t.mems.length }).concat(ts))[0].id
        else if (what === "map-skill") {
            var best = "", n = 0
            for (var k in ring.usage) if (ring.usage[k] > n) { n = ring.usage[k]; best = k }
            ring.hovS = best
        } else if (what === "map-mem") { var m = ring.mems.filter(function(x) { return x.tasks.length })[0]; if (m) ring.hovM = String(m.id) }
        else if (what === "map-ask") { remHover = true; rightRail.forceOpen = true }
        else if (what === "map-link") { var lk = ring.taskLinks[0]; if (lk) ring.hovT = lk.to }
        else if (what === "map-why") {
            var wt = ts.filter(function(t) { return t.mems.length })[0]
            if (wt) { ring.sel = wt.id; ring.hovM = String(wt.mems[0]) }
        }
        else if (what.indexOf("map-filter-") === 0) mf = what.substring(11)
        else if (what === "map-app" && ring.apps.length) ring.hovX = "a:" + ring.apps[0].id
        else if (what.indexOf("map-card-") === 0) {
            var kd = what.substring(9), p = null
            if (kd === "task" && ts.length) p = { kind: "task", id: ts[0].id }
            else if (kd === "app" && ring.apps.length) p = { kind: "app", id: ring.apps[0].id }
            else if (kd === "mem" && ring.mems.length) p = { kind: "mem", id: String(ring.mems[0].id) }
            else if (kd === "skill" && ring.skills.length) p = { kind: "skill", id: ring.skills[0].name }
            else if (kd === "tool" && ring.tools.length) p = { kind: "tool", id: ring.tools[0] }
            if (p) { var nd = ring.info(p); if (nd && nd.kind === "mark") app.mapPick = nd.id; else hm.dotNode = nd }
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
                            Text { anchors.centerIn: parent; text: "!"; font.pixelSize: 10; font.weight: Font.Black; color: app.th.aurora ? app.th.inkAmber : "#ffffff" } }
                Rectangle { visible: pl.glyph === "run"; anchors.centerIn: parent; width: 13; height: 13; radius: 6.5; color: "transparent"; border.width: 1.5; border.color: app.th.primary
                            Rectangle { anchors.centerIn: parent; width: 7; height: 7; radius: 3.5; color: app.th.primary } }
                Rectangle { visible: pl.glyph === "sched"; anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: app.th.card; border.width: 2; border.color: app.th.muted }
                Rectangle { visible: pl.glyph === "done"; anchors.centerIn: parent; width: 12; height: 12; radius: 6; color: app.th.good
                            Text { anchors.centerIn: parent; text: "✓"; font.pixelSize: 8; font.weight: Font.Bold; color: app.th.inkGood } }
            }
            Text { textFormat: Text.PlainText; text: pl.text; anchors.verticalCenter: parent.verticalCenter; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
            Text { textFormat: Text.PlainText; visible: pl.n !== ""; text: pl.n; anchors.verticalCenter: parent.verticalCenter; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
        }
        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pl.clicked() }
    }
    component Link: Text {
        signal clicked()
        font.family: app.th.font; font.pixelSize: app.fs(12); font.underline: true; color: app.th.dark ? app.th.primary : app.th.accent
        MouseArea { anchors.fill: parent; anchors.margins: -3; cursorShape: Qt.PointingHandCursor; onClicked: parent.clicked() }
    }


    // ---------------------------------------------------------------- v0.8.2: the combined Home
    property string cview: "core"        // core | rings (this session only)
    property var dotNode: null           // an item on the rings, picked
    readonly property var pickTask: app.mapPick ? app.taskById(app.mapPick) : ({})
    readonly property bool floatOn: (!!pickTask && !!pickTask.id) || !!dotNode
    readonly property bool focusMode: app.homeFocus
    readonly property int railTop: 16
    readonly property int railH: height - 32
    readonly property int sideSpace: focusMode ? 16 : 16 + 64 + 16
    onPickTaskChanged: if (pickTask && pickTask.id) dotNode = null
    Shortcut { sequences: ["Meta+D"]; enabled: hm.visible; onActivated: app.homeFocus = !app.homeFocus }
    Keys.onEscapePressed: { app.mapPick = ""; hm.dotNode = null }

    // the wallpaper: the Deck's picture (GET /api/deck, once each time Home shows), solid under the panels
    property var deckDs: ({})
    readonly property string photoFile: { var ps = deckDs.photos || []; for (var i = 0; i < ps.length; i++) if (ps[i].id === deckDs.wall) return ps[i].file; return "" }
    readonly property bool onPicture: deckDs.wall === "picture" && !!deckDs.picture_url
    readonly property url imageUrl: onPicture ? deckDs.picture_url : photoFile ? Qt.resolvedUrl("wallpapers/" + photoFile) : ""
    onVisibleChanged: if (visible) loadDeck()
    Component.onCompleted: if (visible) loadDeck()
    function loadDeck() {   // a fixture run reads it from the fixture when it has one, else from the service
                          app.api("GET", "/api/deck", null, function(o, code) { if (code === 200 && o && JSON.stringify(o) !== JSON.stringify(hm.deckDs)) hm.deckDs = o }) }
    DeckWall { anchors.fill: parent; kind: hm.imageUrl != "" ? "calm" : (hm.deckDs.wall && !hm.photoFile && hm.deckDs.wall !== "picture" ? hm.deckDs.wall : "calm") }
    Image {
        anchors.fill: parent; visible: hm.imageUrl != ""; asynchronous: true; cache: true
        source: hm.imageUrl; fillMode: Image.PreserveAspectCrop
        sourceSize.width: 1920; sourceSize.height: 1200
    }
    Rectangle {     // a shade over a photo so the lines and the core read; every word sits on a solid panel
        anchors.fill: parent; visible: hm.imageUrl != ""
        color: Qt.rgba(app.th.bg.r, app.th.bg.g, app.th.bg.b, app.th.dark ? 0.55 : 0.6)
    }

    // ---------------------------------------------------------------- the Core: tasks round the AI
    readonly property var coreList: {
        var order = { needs: 0, working: 1, queued: 2, later: 3, done: 4 }, t0 = dayStart()
        return tasks.filter(function(t) {
            var k = app.stateKey(t)
            return k in order && (k !== "done" || (t.finished || t.closed_at || 0) >= t0 || !!t.pinned)
        }).sort(function(a, b) {
            var d = order[app.stateKey(a)] - order[app.stateKey(b)]
            return d !== 0 ? d : (b.last_result_at || b.created || 0) - (a.last_result_at || a.created || 0)
        })
    }
    readonly property int coreCap: width >= 1500 ? 8 : width >= 1100 ? 6 : 4
    function coreLine(t) {
        var k = app.stateKey(t)
        if (k === "needs") return "Needs you · " + (t.request ? (t.request.kind === "card" ? "asks a question" : app.askLine(t.request)) : "waiting for you")
        if (k === "working") return app.frozen ? "Frozen by Stop" : t.paused ? "Paused" : "Working · step " + Math.max(1, t.steps_total || 1)
        if (k === "queued") return "Waiting its turn"
        if (k === "later") return (app.repeats(t) ? "Routine · " : "") + (t.next_run ? "next " + app.when(t.next_run) : app.everyWord(t) || "Scheduled")
        return "Done " + app.when(t.finished || t.closed_at || t.last_result_at || 0)
    }
    readonly property var coreItems: coreList.slice(0, coreCap).map(function(t) {
        var k = app.stateKey(t)
        return { id: t.id, title: String(t.title || "").replace(/\s+/g, " "), line: hm.coreLine(t),
                 kind: k === "needs" ? "needs" : k === "working" ? "work" : k === "done" ? "done" : app.repeats(t) ? "routine" : "idle" }
    })
    readonly property int workingN: tasks.filter(function(t) { return app.stateKey(t) === "working" && !t.paused }).length
    readonly property string coreWord: app.frozen ? "Stopped" : !app.online ? "Starting" : app.loading ? "Loading"
                                      : workingN > 0 ? "Thinking" : ((app.st.model || {}).status === "ready" || (app.st.cloud || {}).active) ? "Ready" : "Idle"

    // the field: everything between the side panels
    Item {
        id: field
        x: hm.sideSpace; y: hm.focusMode ? 16 : 64
        width: hm.width - 2 * hm.sideSpace; height: hm.height - y - 16
        CoreView {
            id: core
            anchors.fill: parent
            visible: hm.cview === "core" && !hm.firstStart
            items: hm.coreItems; more: Math.max(0, hm.coreList.length - hm.coreCap)
            picked: app.mapPick
            centreName: app.loading ? (app.loading.name || "") : (app.st.cloud || {}).active ? app.modelLabel() : ((app.st.model || {}).name || "")
            centreWord: hm.coreWord
            working: hm.workingN; needs: hm.pending.length
            onPick: function(id) { app.mapPick = app.mapPick === id ? "" : id }
            onShowMore: app.setView("deck")
        }
        ColumnLayout {
            anchors.fill: parent; spacing: 8
            visible: hm.cview === "rings"
            Flow {
                Layout.fillWidth: true; spacing: 6
                visible: ring.tasks.length > 0
                Repeater {
                    model: [["all", "All"], ["one", "One-time"], ["rout", "Routines"], ["need", "Needs you"]]
                    delegate: Pill { text: modelData[1]; on: hm.mf === modelData[0]
                                     n: String(ring.tasks.filter(function(t) { return modelData[0] === "all" || (modelData[0] === "need" ? t.st === "need" : t.kind === modelData[0]) }).length)
                                     dot: modelData[0] === "one" ? ring.col.one : modelData[0] === "rout" ? ring.col.rout : modelData[0] === "need" ? app.th.amber : "transparent"
                                     onClicked: { hm.mf = modelData[0]; ring.sel = "" } }
                }
            }
            RingMap {
                id: ring
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 200
                graph: hm.graph; filter: hm.mf
                pendTask: hm.ask && hm.remHover ? hm.ask.task : ""
                centerName: core.centreName
                onShowNode: function(node) {
                    if (node && node.kind === "mark") { hm.dotNode = null; app.mapPick = node.id }
                    else { app.mapPick = ""; hm.dotNode = node }
                }
                onOpenNode: function(node) { RingOpen.open(app, node) }      // double-click or Enter opens it
            }
            Rectangle {         // the legend, on a solid strip
                Layout.alignment: Qt.AlignHCenter
                implicitWidth: lg.implicitWidth + 20; implicitHeight: lg.implicitHeight + 10; radius: app.th.radius
                color: app.th.card; border.width: 1; border.color: app.th.line
                Row {
                    id: lg; anchors.centerIn: parent; spacing: 10
                    Repeater {
                        model: [["one", "One-time task"], ["rout", "Routine"], ["need", "Needs you"], ["hollow", "Done or scheduled"],
                                ["tool", "Tool"], ["sk", "Skill"], ["mem", "Memory"], ["app", "App"]]
                        delegate: Row {
                            spacing: 5; height: 18
                            Rectangle {
                                anchors.verticalCenter: parent.verticalCenter
                                width: modelData[0] === "tool" ? 7 : modelData[0] === "app" ? 11 : 10; height: width
                                radius: modelData[0] === "tool" ? 2 : modelData[0] === "app" ? 3 : width / 2
                                color: modelData[0] === "need" || modelData[0] === "hollow" ? "transparent"
                                     : modelData[0] === "app" ? app.th.card : (ring.col[modelData[0]] || app.th.muted)
                                border.width: modelData[0] === "need" ? 2.5 : modelData[0] === "hollow" ? 2 : modelData[0] === "app" ? 1 : 0
                                border.color: modelData[0] === "need" ? app.th.amber : modelData[0] === "hollow" ? app.th.muted : app.th.line
                            }
                            Text { textFormat: Text.PlainText; anchors.verticalCenter: parent.verticalCenter; text: modelData[1]
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                    }
                }
            }
        }
        // first start: three things to try
        Rectangle {
            visible: hm.firstStart && hm.cview === "core"
            width: Math.min(380, parent.width - 40); height: scol.implicitHeight + 40
            anchors.centerIn: parent
            radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
            Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 5; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.12) }
            ColumnLayout {
                id: scol; x: 20; y: 20; width: parent.width - 40; spacing: 4
                Text { text: "Start here"; font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text }
                Text { Layout.fillWidth: true; Layout.bottomMargin: 8; wrapMode: Text.WordWrap
                       text: "Point at the sparkle in the bottom bar and type, or pick one to try. Nothing changes until you say yes."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Repeater {
                    model: ["Tidy my Downloads folder", "Summarise a PDF for me", "Make a morning brief every day at 7"]
                    delegate: Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 40; Layout.topMargin: 4
                        radius: app.th.radius; color: stma2.containsMouse ? app.th.hover : app.th.soft; border.width: 1; border.color: app.th.line
                        Text { textFormat: Text.PlainText; x: 12; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 24; elide: Text.ElideRight; text: modelData
                               font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                        MouseArea { id: stma2; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: index === 1 ? app.fillBox("Summarise ") : app.ask(modelData) }
                    }
                }
            }
        }
    }

    // the header: what the agent is doing, and how the middle shows it
    Rectangle {
        id: head
        visible: !hm.focusMode
        x: hm.sideSpace; y: 14
        width: Math.min(hrow.implicitWidth + 24, hm.width - 2 * hm.sideSpace); height: 40
        radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
        RowLayout {
            id: hrow; anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 6; spacing: 10
            Text { textFormat: Text.PlainText; text: app.th.up("Your agent"); font.family: app.th.font; font.pixelSize: app.fs(16); font.weight: Font.Bold
                   font.letterSpacing: app.th.caps ? 1.5 : 0; color: app.th.text }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.maximumWidth: 420; elide: Text.ElideRight; text: hm.cview === "rings" ? ring.sub : hm.agentLine
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            Rectangle {
                implicitWidth: cvRow.implicitWidth + 6; implicitHeight: 30; radius: app.th.radius
                color: app.th.soft
                Accessible.role: Accessible.PageTabList; Accessible.name: "How the middle shows your agent"
                Row {
                    id: cvRow; anchors.centerIn: parent; spacing: 2
                    Repeater {
                        model: [["core", "Core"], ["rings", "Rings"]]
                        delegate: Rectangle {
                            readonly property bool on: hm.cview === modelData[0]
                            width: cvl.implicitWidth + 22; height: 24; radius: app.th.radius
                            color: on ? app.th.card : (cvma.containsMouse || activeFocus ? app.th.hover : "transparent")
                            border.width: on || activeFocus ? 1 : 0; border.color: activeFocus ? app.th.primary : app.th.line
                            activeFocusOnTab: true
                            Accessible.role: Accessible.PageTab; Accessible.name: modelData[1]; Accessible.checked: on
                            Keys.onReturnPressed: hm.cview = modelData[0]
                            Keys.onSpacePressed: hm.cview = modelData[0]
                            Text { textFormat: Text.PlainText; id: cvl; anchors.centerIn: parent; text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(12)
                                   font.weight: parent.on ? Font.Bold : Font.Normal; color: app.th.text }
                            MouseArea { id: cvma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: hm.cview = modelData[0] }
                        }
                    }
                }
            }
        }
    }
    // v0.7: the ring's time window in plain words, with the way to change it (Rings only)
    Rectangle {
        visible: !hm.focusMode && hm.cview === "rings" && !!(hm.graph || {}).window
        x: head.x + head.width + 8; y: 18; height: 32
        width: Math.min(wrow.implicitWidth + 20, hm.width - x - hm.sideSpace)
        radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
        RowLayout {
            id: wrow; anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 8
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                   text: { var w = (hm.graph || {}).window; if (!w) return ""; return w.words + (w.left_off > 0 ? " · " + w.left_off + " older left off" : "") } }
            Link { visible: (((hm.graph || {}).window || {}).failed || 0) > 0
                   text: ((hm.graph || {}).window || {}).failed + " didn't finish"
                   onClicked: { app.histRes = "failed"; app.setView("history") } }
            Link { text: "Change"; onClicked: { app.settingsTab = "home"; app.page = "settings" } }
        }
    }

    // the picked task's card
    TaskFloat {
        id: taskFloat
        z: 20
        visible: hm.floatOn && !hm.focusMode
        t: hm.pickTask
        node: hm.dotNode
        homeX: hm.width - hm.sideSpace - width - 12
        homeY: 72
        onClosed: { app.mapPick = ""; hm.dotNode = null }
    }

    // ================================================================ left: Today
    SlimRail {
        id: leftRail
        objectName: "todayRail"
        z: 10
        visible: !hm.focusMode
        side: "left"; title: "Today"
        x: 16; y: hm.railTop; height: hm.railH
        fullW: Math.min(320, Math.max(260, hm.width * 0.24))
        tiles: Column {
            width: 64; topPadding: 12; spacing: 10
            Column {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: 0
                Text { id: slimClock; anchors.horizontalCenter: parent.horizontalCenter
                       font.family: app.th.mono; font.pixelSize: 16; font.weight: Font.DemiBold; color: app.th.text
                       Timer { interval: 1000; running: hm.visible && !leftRail.open; repeat: true; triggeredOnStart: true
                               onTriggered: { var s = Qt.formatTime(new Date(), "hh:mm"); if (slimClock.text !== s) slimClock.text = s } } }
                Text { textFormat: Text.PlainText; anchors.horizontalCenter: parent.horizontalCenter; text: Qt.formatDate(new Date(), "ddd d")
                       font.family: app.th.font; font.pixelSize: 11; color: app.th.muted }
            }
            Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: 32; height: 1; color: app.th.line }
            RailTile { d: Ico.today; cap: "Today"; label: "Coming up"; onActivated: leftRail.openNow() }
            RailTile { d: Ico.week; cap: "Week"; label: "This week"; badge: hm.weekTotal ? String(hm.weekTotal) : ""; onActivated: leftRail.openNow() }
            RailTile { d: Ico.shield; cap: "Safety"; label: "Safety today"
                       badge: (app.safety.blocked_today || 0) > 0 ? String(app.safety.blocked_today) : ""; badgeColor: app.th.danger; badgeInk: app.th.dark ? app.th.inkAccent : "#ffffff"
                       onActivated: leftRail.openNow() }
            RailTile { d: Ico.skills; cap: "Skills"; label: "Everyday skills"; onActivated: leftRail.openNow() }
            RailTile { visible: hm.pinned.length > 0; d: Ico.pin; cap: "Pinned"; label: "Pinned results"; badge: String(hm.pinned.length); onActivated: leftRail.openNow() }
        }
        Flickable {
            anchors.fill: parent; anchors.topMargin: 4
            contentHeight: leftColumn.implicitHeight + 36; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ColumnLayout {
                id: leftColumn
                x: 20; y: 16; width: parent.width - 40; spacing: 18
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        Lab { text: app.th.up("Today") }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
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
                            Text { textFormat: Text.PlainText; visible: !!parent.started; text: "Svareon started at " + (typeof parent.started === "number" ? app.hm(parent.started) : parent.started) + " · "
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
                                Text { textFormat: Text.PlainText; Layout.preferredWidth: 46; text: modelData.time || ""; elide: Text.ElideRight; font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.title || ""; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                            }
                        }
                        Text { visible: !(hm.today.coming || []).length; text: "Nothing on your calendar today."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                        Link { visible: !(hm.today.coming || []).length && !hm.today.calendar_connected; text: "Connect a calendar"; font.pixelSize: app.fs(13); onClicked: app.openSettings("privacy") }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 6
                        Lab { text: app.th.up("This week") }
                        Row {
                            id: wkRow
                            Layout.fillWidth: true; Layout.preferredHeight: 62; height: 62; spacing: 8
                            readonly property int mx: Math.max(1, hm.week.reduce(function(a, w) { return Math.max(a, w.n || 0) }, 0))
                            Repeater {
                                model: hm.week.length      // a count, so the bars are not rebuilt on every refresh
                                delegate: Item {
                                    readonly property var wk: hm.week[index] || ({})
                                    width: Math.max(8, (wkRow.width - wkRow.spacing * (hm.week.length - 1)) / Math.max(1, hm.week.length)); height: wkRow.height
                                    readonly property bool isToday: wk.today !== undefined ? !!wk.today : index === hm.week.length - 1
                                    Rectangle { anchors.bottom: dl.top; anchors.bottomMargin: 3; width: parent.width; radius: 3
                                                height: Math.max(3, (wk.n || 0) / wkRow.mx * (parent.height - dl.height - 6))
                                                color: parent.isToday ? app.th.primary : (app.th.aurora ? "#2A4B72" : app.th.dark ? "#3a3229" : "#cfc8bb") }
                                    Text { textFormat: Text.PlainText; id: dl; anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter
                                           text: String(wk.d || "").charAt(0); font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                                    ToolTip.visible: wma.containsMouse; ToolTip.text: (wk.d || "") + ": " + (wk.n || 0)
                                    MouseArea { id: wma; anchors.fill: parent; hoverEnabled: true }
                                }
                            }
                        }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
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
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.title || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                        Text { textFormat: Text.PlainText; visible: !parent.parent.bars && parent.parent.val.length <= 8; Layout.fillWidth: true; elide: Text.ElideRight
                                               text: parent.parent.val; font.family: app.th.mono; font.pixelSize: 24; font.weight: Font.DemiBold; color: app.th.text }
                                        Text { textFormat: Text.PlainText; visible: !parent.parent.bars && parent.parent.val.length > 8; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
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
                                        Text { textFormat: Text.PlainText; visible: !!modelData.when; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.when || ""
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
                    // safety
                    Lab { text: app.th.up("Safety today"); Layout.bottomMargin: -12 }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: Math.max(36, sfText.implicitHeight + 16)
                        radius: app.th.radius; color: sfma.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.frozen ? app.th.danger : app.th.line
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 8
                            LineIcon { width: 16; height: 16; name: "shieldPlain"; ink: app.frozen ? app.th.danger : app.th.good }
                            Text { textFormat: Text.PlainText; id: sfText; Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; text: hm.safetyLine; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                            Text { textFormat: Text.PlainText; text: app.th.up("Safety"); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.dark ? app.th.primary : app.th.accent }
                        }
                        MouseArea { id: sfma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.page = "safety" }
                    }
                    // everyday skills
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 6
                        Lab { text: app.th.up("Everyday skills") }
                        // A plain grid with widths worked out here: a GridLayout sometimes left these buttons at no size in the VM.
                        Grid {
                            id: skGrid
                            Layout.fillWidth: true; columns: 3; spacing: 6
                            Repeater {
                                model: Math.min(6, hm.skills.length)   // a count, so the buttons are not rebuilt on every refresh
                                delegate: Rectangle {
                                    readonly property var sk: hm.skills[index] || ({})
                                    width: Math.max(40, (skGrid.width - skGrid.spacing * 2) / 3); height: 46
                                    radius: app.th.radius; color: skma.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.th.line
                                    Column {
                                        anchors.centerIn: parent; width: parent.width - 6; spacing: 3
                                        LineIcon { anchors.horizontalCenter: parent.horizontalCenter; name: hm.iconFor(sk); ink: app.th.primary }
                                        Text { textFormat: Text.PlainText; width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; text: sk.label || sk.name || ""
                                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                                    }
                                    MouseArea { id: skma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                onClicked: app.fillBox(sk.prompt || sk.label || "") }
                                    ToolTip.visible: skma.containsMouse && !!sk.tip; ToolTip.text: sk.tip || ""; ToolTip.delay: 500
                                }
                            }
                        }
                    }
            }
        }
    }

    // ================================================================ right: Needs you, Remember, Running now, Routines
    SlimRail {
        id: rightRail
        objectName: "needsRail"
        z: 10
        visible: !hm.focusMode
        side: "right"; title: "Needs you and running now"
        x: hm.width - width - 16; y: hm.railTop; height: hm.railH
        fullW: Math.min(340, Math.max(280, hm.width * 0.25))
        tiles: Column {
            width: 64; topPadding: 14; spacing: 10
            RailTile { d: Ico.needs; cap: "Needs you"; label: "Needs you"
                       badge: hm.pending.length ? String(hm.pending.length) : ""; badgeColor: app.th.amber; badgeInk: app.th.inkAmber
                       tint: hm.pending.length ? app.th.amberSoft : app.th.button; edge: hm.pending.length ? app.th.amber : app.th.line
                       onActivated: rightRail.openNow() }
            RailTile { visible: !!hm.ask; d: Ico.remember; cap: "Remember"; label: "Remember this?"; badge: "1"; onActivated: rightRail.openNow() }
            RailTile { d: Ico.running; cap: "Running"; label: "Running now"; badge: hm.running.length ? String(hm.running.length) : ""; onActivated: rightRail.openNow() }
            RailTile { d: Ico.routines; cap: "Routines"; label: "Routines"; badge: hm.routines.length ? String(hm.routines.length) : ""; onActivated: rightRail.openNow() }
        }
        Flickable {
            anchors.fill: parent; anchors.topMargin: 4
            contentHeight: rightColumn.implicitHeight + 36; clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ColumnLayout {
                id: rightColumn
                x: 18; y: 16; width: parent.width - 36; spacing: 14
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
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                       text: hm.needTitle(parent.parent.p); font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.amberText }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; visible: text !== ""; wrapMode: Text.Wrap; maximumLineCount: 3
                                       text: hm.needSub(parent.parent.p); font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.Wrap; visible: text !== ""
                                       text: hm.needWarn(parent.parent.p); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                                       color: app.th.amberText }
                                // v0.7: a policy's Ask me: two buttons only you can press (the AI can't, and a routine waits)
                                RowLayout {
                                    Layout.fillWidth: true; Layout.topMargin: 8; spacing: 8
                                    visible: !app.frozen && parent.parent.p.kind === "policy.ask"
                                    Btn { Layout.fillWidth: true; text: "Don't run"; onClicked: app.decide(parent.parent.parent.p.task, parent.parent.parent.p.id, "deny") }
                                    Btn { Layout.fillWidth: true; kind: "primary"; text: "Allow this once"
                                          onClicked: app.decide(parent.parent.parent.p.task, parent.parent.parent.p.id, "once") }
                                }
                                RowLayout {
                                    Layout.fillWidth: true; Layout.topMargin: 8; spacing: 8
                                    visible: !app.frozen && parent.parent.p.kind !== "policy.ask"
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
                    // Remember this? A finished one-time task asks before anything goes to Memory.
                    Rectangle {
                        id: remCard
                        visible: !!hm.ask && !app.frozen
                        Layout.fillWidth: true; implicitHeight: rcol.implicitHeight + 24
                        radius: app.th.cardRadius; color: app.th.soft; border.width: 1.5; border.color: ring.col.mem
                        HoverHandler { onHoveredChanged: hm.remHover = hovered }
                        ColumnLayout {
                            id: rcol; x: 12; y: 12; width: parent.width - 24; spacing: 8
                            Text { text: "Remember this?"; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
                                   text: hm.ask ? hm.ask.title + " is done. Should I keep what it learned in Memory?" : ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                            Text { Layout.fillWidth: true; visible: !!hm.ask && hm.ask.tainted; wrapMode: Text.Wrap
                                   text: "It read text from outside, like a web page or a mail, so I always ask for this one."
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                            Column {
                                Layout.fillWidth: true; spacing: 2; leftPadding: 4
                                Repeater {
                                    model: hm.askLines || []
                                    delegate: Text { textFormat: Text.PlainText; width: rcol.width - 4; wrapMode: Text.Wrap; maximumLineCount: 4; elide: Text.ElideRight; text: "• " + modelData
                                                     font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                                Text { visible: hm.askLines === null; text: "Picking what is worth keeping…"
                                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                Text { visible: hm.askLines !== null && hm.askLines.length === 0; width: rcol.width - 4; wrapMode: Text.Wrap
                                       text: "Nothing in it looks worth keeping."
                                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                            }
                            Flow {
                                Layout.fillWidth: true; spacing: 8
                                Text { height: 28; verticalAlignment: Text.AlignVCenter; text: "Next time"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                SegPick {
                                    small: true
                                    options: [["ask", "Ask me"], ["always", "Always"], ["never", "Never"]]
                                    value: hm.rem.pref || "ask"
                                    onPicked: function(v) { hm.setPref(v) }
                                }
                            }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap
                                   text: ((hm.rem.pref || "ask") === "ask" ? "I will ask after each one-time task."
                                         : hm.rem.pref === "always" ? "One-time tasks will be remembered without asking. You can still delete any note in Memory."
                                         : "One-time tasks will not be remembered. You can still save one by hand.") + " Nothing is saved until you choose."
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            Flow {
                                Layout.fillWidth: true; spacing: 8
                                Btn { kind: "primary"; text: "Remember"; enabled: !hm.remBusy && hm.askLines !== null && hm.askLines.length > 0; onClicked: hm.remember("remember") }
                                Btn { text: "Not this time"; enabled: !hm.remBusy; onClicked: hm.remember("skip") }
                            }
                        }
                    }
                    // after a choice: what happened, with Undo
                    Rectangle {
                        readonly property var last: hm.rem.last || null
                        visible: !!last && !hm.ask
                        Layout.fillWidth: true; implicitHeight: Math.max(36, lrow.implicitHeight + 14)
                        radius: app.th.radius; color: app.th.soft
                        RowLayout {
                            id: lrow; x: 10; width: parent.width - 20; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                            Rectangle { visible: !!parent.parent.last && parent.parent.last.state === "yes"; width: 8; height: 8; radius: 4; color: ring.col.mem }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                                   text: !parent.parent.last ? "" : parent.parent.last.state === "yes" ? "Saved to Memory: " + parent.parent.last.name
                                         : "Not saved. Nothing from this task went to Memory."
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                            Link { text: "Undo"; onClicked: hm.remember("undo") }
                        }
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
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.title || ""
                                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text
                                           MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hm.openTask(modelData.id) } }
                                    Text { textFormat: Text.PlainText; Layout.maximumWidth: 140; elide: Text.ElideRight; text: parent.parent.stt
                                           font.family: app.th.font; font.pixelSize: app.fs(12)
                                           color: parent.parent.stt === "Frozen" ? app.th.danger : /^(Typing|Waiting)/.test(parent.parent.stt) ? app.th.amberText : app.th.muted }
                                }
                                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 5; radius: 3; color: app.th.soft; clip: true
                                            Rectangle { height: parent.height; radius: 3; color: app.frozen ? app.th.danger : app.th.primary
                                                        width: parent.width * Math.max(0, Math.min(100, modelData.pct || 0)) / 100 } }
                            }
                        }
                        Text { visible: hm.running.length === 0; text: "Nothing running."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    }
                    // routines
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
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
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.preferredWidth: 52; elide: Text.ElideRight; text: modelData.title || ""
                                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Medium; color: app.th.text
                                           MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hm.openTask(modelData.id) } }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.preferredWidth: 26; elide: Text.ElideRight; text: modelData.when || ""
                                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.preferredWidth: 22; elide: Text.ElideRight; text: modelData.next || ""
                                           font.family: modelData.next === "Done" ? app.th.font : app.th.mono; font.pixelSize: app.fs(13)
                                           color: modelData.next === "Done" ? app.goodText : app.th.text }
                                }
                                Rectangle { visible: index < hm.routines.length - 1; Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                            }
                        }
                        Text { visible: hm.routines.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: "No routines yet. Ask for one, like “every Friday, chart my sales”."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    }
            }
        }
    }
}
