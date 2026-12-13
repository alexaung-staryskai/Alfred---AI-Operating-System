import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T

// v0.6 Deck: running and recent tasks as a fan of cards on a wallpaper of your choice.
// - Search (Ctrl+F) and chips find cards, cards you closed, and finished or stopped tasks in History.
// - Close (×) takes a card off the Deck; the task carries on and search still finds it. Undo, Show all.
// - Arrange turns the cards into sticky notes you place yourself: snap to grid, colours, notes,
//   Tidy up into columns, group labels, arrow keys, Undo, Reset to fan.
// - Wallpaper (Deck only): Calm, Plain, Horizon, Soft dots, Grid or your own picture, and the
//   Clean layout (clock, request box and your apps; Super+D brings the cards back).
// Everything here is kept in deck.json in the data folder (GET and POST /api/deck): ids,
// positions, colours and your notes, nothing from the answers.
Item {
    id: deck
    clip: true

    // ---------------------------------------------------------------- saved state
    property var ds: ({ wall: "calm", clean: false, mode: "fan", hidden: [], restored: [], pos: ({}), col: ({}),
                        notes: [], snap: true, labels: false, picture_url: "" })
    property var prevDs: null           // what Undo puts back
    property string toast: ""
    property bool loaded: false
    readonly property bool clean: !!ds.clean
    readonly property bool arrange: ds.mode === "arrange"
    readonly property bool onPicture: ds.wall === "picture" && ds.picture_url !== ""
    onVisibleChanged: if (visible) { load(); loadApps() }
    Component.onCompleted: { load(); loadApps() }
    Binding { target: app; property: "deckClean"; value: deck.visible && deck.clean }

    function task(id) { var t = app.taskById(id); return t && t.id ? t : null }
    function copy(o) { return JSON.parse(JSON.stringify(o)) }
    function load() {
        app.api("GET", "/api/deck", null, function(o, code) {
            if (code === 200 && o) { deck.ds = o; deck.loaded = true; deck.loadRestored() }
        })
    }
    // Change some keys now, then keep them. undoable: Undo puts the old values back.
    function save(upd, text, undoable) {
        var before = copy(ds), next = copy(ds), k
        for (k in upd) next[k] = upd[k]
        if (undoable) prevDs = before
        ds = next
        if (text !== undefined) { toast = text; toastTimer.restart() }
        app.api("POST", "/api/deck", upd, function(o, code) {
            if (code === 200 && o) { if (o.picture_url !== undefined) { var n = deck.copy(deck.ds); n.picture_url = o.picture_url; n.wall = o.wall; deck.ds = n } }
            else { deck.ds = before; deck.toast = "That didn't save. Your Deck is as it was."; toastTimer.restart() }
        })
    }
    function undo() {
        if (!prevDs) return
        var back = {}, keys = ["wall", "clean", "mode", "hidden", "restored", "pos", "col", "notes", "snap", "labels"]
        keys.forEach(function(k) { back[k] = deck.prevDs[k] })
        if (back.wall === "picture" && !deck.ds.picture_url) back.wall = "calm"
        prevDs = null
        save(back, "Undone", false)
    }
    Timer { id: toastTimer; interval: 10000; onTriggered: { deck.toast = ""; deck.prevDs = null } }

    // ---------------------------------------------------------------- the cards
    property real nowMs: Date.now()
    Timer { interval: 60000; running: deck.visible; repeat: true; onTriggered: deck.nowMs = Date.now() }
    property string q: ""
    property string chip: "all"
    property int front: 0
    property string selId: ""
    readonly property string ql: q.trim().toLowerCase()
    readonly property bool searching: ql !== "" || chip !== "all"
    function isHid(id) { return (ds.hidden || []).indexOf(id) >= 0 }
    function oldFinished(t) {     // finished or stopped more than 3 days ago: off the Deck, still in History
        var k = app.stateKey(t)
        if (k !== "done" && k !== "stopped") return false
        var ts = t.closed_at || t.finished || t.last_result_at || t.created || 0
        return ts > 0 && deck.nowMs / 1000 - ts > 3 * 86400
    }
    property var restInfo: ({})      // History rows for cards you put back whose task is gone
    function loadRestored() {
        (ds.restored || []).forEach(function(id) {
            if (deck.task(id) || deck.restInfo[id]) return
            app.api("GET", "/api/history/" + id, null, function(o, code) {
                if (code !== 200 || !o) return
                var n = {}, k
                for (k in deck.restInfo) n[k] = deck.restInfo[k]
                n[id] = { id: id, title: o.title || "", result: o.result || "done", kind_code: o.kind_code || o.kind || "", ts: o.updated || o.ts || 0 }
                deck.restInfo = n
            })
        })
    }
    readonly property var order: ({ needs: 0, working: 1, queued: 2, later: 3, done: 4, stopped: 5 })
    // Ids of every card the Deck holds, best first: what needs you, what's running, what's next,
    // then answers and finished work, newest first, then cards you put back from History.
    readonly property var allIds: {
        var ts = (app.st.tasks || []).filter(function(t) { return !deck.oldFinished(t) || (deck.ds.restored || []).indexOf(t.id) >= 0 })
        ts = ts.slice().sort(function(a, b) {
            var d = deck.order[app.stateKey(a)] - deck.order[app.stateKey(b)]
            return d !== 0 ? d : (b.last_result_at || b.created || 0) - (a.last_result_at || a.created || 0)
        })
        var ids = ts.map(function(t) { return t.id })
        ;(deck.ds.restored || []).forEach(function(id) { if (ids.indexOf(id) < 0 && deck.restInfo[id]) ids.push(id) })
        return ids
    }
    readonly property string allKey: allIds.join(",")
    function info(id) {
        var t = deck.task(id)
        if (t) {
            var k = app.stateKey(t), rout = app.repeats(t)
            var meta = k === "needs" ? (t.request ? (t.request.kind === "card" ? "Asks you a question" : app.askLine(t.request)) : "Waiting for you")
                     : k === "working" ? (t.paused ? "Paused · " + app.dur(t.elapsed) + " so far"
                                          : t.waiting === "model" ? "Waiting for the model"
                                          : ((t.steps || []).length ? String(t.steps[t.steps.length - 1].text).replace(/^─+\s*|\s*─+$/g, "") : "Starting") + " · " + app.dur(t.elapsed))
                     : k === "queued" ? (t.ahead ? "Starts when " + t.ahead + (t.ahead === 1 ? " task finishes" : " tasks finish") : "Starts when a task finishes")
                     : k === "later" ? app.schedText(t) + (t.next_run ? " · next " + app.when(t.next_run) : "")
                     : app.firstLine(t.last_result || t.output) || app.stateName(t)
            return { id: id, task: true, title: String(t.title || "").replace(/\s+/g, " "), app: app.kindWord(t), key: k,
                     pill: app.stateName(t) + (k === "done" && t.closed_at ? " " + app.when(t.closed_at) : ""), meta: meta, rout: rout,
                     prompt: t.prompt || "", paused: !!t.paused, failed: t.state === "failed" }
        }
        var h = deck.restInfo[id]
        if (!h) return { id: id, task: false, title: "", app: "", key: "done", pill: "", meta: "", rout: false, prompt: "" }
        var cancel = ["done"].indexOf(h.result) < 0
        return { id: id, task: false, title: h.title, app: h.kind_code === "recurring" ? "Repeats" : "One-off",
                 key: cancel ? "stopped" : "done", pill: (cancel ? "Stopped " : "Done ") + deck.day(h.ts), meta: "From History",
                 rout: h.kind_code === "recurring", prompt: "", failed: h.result === "failed" }
    }
    function day(ts) { return ts ? Qt.formatDate(new Date(ts * 1000), "ddd d MMM") + " " + deck.dayWords(ts) : "" }
    // Words for when something happened, so "yesterday", "last week" or "tuesday" find it.
    readonly property var dayVocab: ["today", "yesterday", "this", "last", "week", "month", "monday", "tuesday", "wednesday",
                                     "thursday", "friday", "saturday", "sunday"]
    function dayWords(ts) {
        var d = new Date(ts * 1000), now = new Date()
        var mid = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
        var days = Math.floor((mid - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86400000)
        var out = [Qt.formatDate(d, "dddd").toLowerCase()]
        var wk = (now.getDay() + 6) % 7            // days since Monday
        if (days === 0) out.push("today")
        if (days === 1) out.push("yesterday")
        if (days <= wk) out.push("this week")
        else if (days <= wk + 7) out.push("last week")
        if (d.getMonth() === now.getMonth() && d.getFullYear() === now.getFullYear()) out.push("this month")
        else if ((now.getMonth() - d.getMonth() + 12) % 12 === 1 && days < 62) out.push("last month")
        return out.join(" ")
    }
    readonly property var words: ({ needs: "needs you waiting question", working: "running working in progress", queued: "queued up next waiting",
                                     later: "scheduled later repeats", done: "done finished completed ready", stopped: "stopped cancelled canceled failed closed" })
    function matchQ(c) {
        if (!deck.ql) return true
        var hay = (c.title + " " + c.app + " " + c.meta + " " + c.pill + " " + c.prompt + " " + deck.words[c.key] +
                   (c.rout ? " routine repeats" : " one-time one-off") + (deck.isHid(c.id) ? " closed hidden" : "")).toLowerCase()
        return deck.ql.split(/\s+/).every(function(w) { return hay.indexOf(w) >= 0 })
    }
    function matchChip(c) {
        var ch = deck.chip
        return ch === "all" || (ch === "rout" ? c.rout : ch === "run" ? (c.key === "working" || c.key === "queued")
                : ch === "need" ? c.key === "needs" : ch === "done" ? c.key === "done"
                : ch === "closed" ? deck.isHid(c.id) : ch === "stop" ? c.key === "stopped" : false)
    }
    function match(c) { return matchQ(c) && matchChip(c) }
    // Cards in the fan (or on the board): closed ones come back only while you search.
    readonly property var shownIds: {
        var dep = app.st.tasks, r = deck.restInfo, hid = deck.ds.hidden    // eslint-disable-line no-unused-vars
        return deck.allIds.filter(function(id) { var c = deck.info(id); return deck.match(c) && (!deck.isHid(id) || deck.searching) })
    }
    readonly property string shownKey: shownIds.join(",")
    readonly property int nAll: allIds.length
    readonly property int nHid: allIds.filter(function(id) { return deck.isHid(id) }).length
    readonly property int nMatch: { var dep = app.st.tasks; return deck.allIds.filter(function(id) { return deck.match(deck.info(id)) }).length }
    readonly property bool someClosedHit: shownIds.some(function(id) { return deck.isHid(id) })
    onShownKeyChanged: if (front >= shownIds.length) front = Math.max(0, shownIds.length - 1)

    function hide(id) {
        var c = info(id)
        save({ hidden: (ds.hidden || []).concat([id]) }, c.title + " is off the Deck. The task carries on, and search finds it.", true)
    }
    function unhide(id) { save({ hidden: (ds.hidden || []).filter(function(h) { return h !== id }) }, "Back on the Deck", true) }
    function openCard(id) {
        if (deck.task(id)) app.openDetails(id)
        else app.setView("history")
    }

    // ---------------------------------------------------------------- History: finished or stopped tasks that left the Deck
    property var hist: []
    property bool histHidden: false
    readonly property var finals: ["done", "failed", "stopped", "undone", "declined", "blocked", "held"]
    readonly property var hits: {
        if (!deck.searching) return []
        var ids = deck.allIds, seen = {}
        return deck.hist.filter(function(r) {
            if (seen[r.id] || ids.indexOf(r.id) >= 0 || deck.finals.indexOf(r.result) < 0) return false
            seen[r.id] = true
            var hay = (r.title + " " + (r.kind || "") + " " + (r.result_words || "") + " " + deck.day(r.ts) + " history " +
                       (r.result === "done" ? deck.words.done : deck.words.stopped) + (r.kind_code === "recurring" ? " routine repeats" : " one-time one-off")).toLowerCase()
            if (deck.ql && !deck.ql.split(/\s+/).every(function(w) { return hay.indexOf(w) >= 0 })) return false
            var ch = deck.chip
            return ch === "all" || (ch === "done" ? r.result === "done" : ch === "stop" ? r.result !== "done"
                                    : ch === "rout" ? r.kind_code === "recurring" : false)
        })
    }
    readonly property bool histOn: hits.length > 0 && !histHidden && !clean
    onQChanged: { histHidden = false; histTimer.restart() }
    onChipChanged: { histHidden = false; histTimer.restart() }
    Timer {
        id: histTimer; interval: 250
        onTriggered: {
            if (!deck.searching) { deck.hist = []; return }
            var asked = deck.q
            // the service matches the words; the chip and closed-task rules are applied here
            var qw = deck.ql.split(/\s+/).filter(function(w) { return w && deck.dayVocab.indexOf(w) < 0 })
            app.api("GET", "/api/history?q=" + encodeURIComponent(qw[0] || ""), null, function(o, code) {
                if (asked !== deck.q) return
                var rows = []
                if (code === 200 && o) (o.sessions || []).forEach(function(g) { rows = rows.concat(g.rows || []) })
                deck.hist = rows
                deck.histDays = (o && o.days) || 90
            })
        }
    }
    property int histDays: 90
    function putBack(r) {
        var n = copy(restInfo); n[r.id] = { id: r.id, title: r.title, result: r.result, kind_code: r.kind_code, ts: r.ts }
        restInfo = n
        save({ restored: (ds.restored || []).concat([r.id]), hidden: (ds.hidden || []).filter(function(h) { return h !== r.id }) },
             r.title + " is back on the Deck as a finished card.", true)
    }

    // ---------------------------------------------------------------- Clean layout: your apps
    property var pinApps: []
    function loadApps() {
        app.api("GET", "/api/allapps", null, function(o, code) {
            if (code !== 200 || !o) return
            deck.pinApps = (o.apps || []).filter(function(a) { return a.pinned && a.kind !== "ready" }).slice(0, 8)
        })
    }
    function openApp(a) {
        app.api("POST", "/api/allapps/" + a.id + "/open", {}, function(o, code) {
            if (code !== 200) { app.say((o && o.error) || ("Couldn't open " + a.name + ".")); return }
            if (o.page) { app.goPage(o.page); return }
            app.say((a.running ? "Switching to " : "Opening ") + a.name + ".")
        })
    }

    // ---------------------------------------------------------------- keys
    Shortcut { sequence: "Ctrl+F"; enabled: deck.visible && !deck.clean; onActivated: { searchBox.forceActiveFocus(); searchBox.selectAll() } }
    Shortcut { sequences: ["Meta+D"]; enabled: deck.visible; onActivated: deck.save({ clean: !deck.clean }, deck.clean ? "Cards are back" : "Clean layout on. Super+D brings the cards back.", true) }

    // ---------------------------------------------------------------- wallpaper
    component Wall: Canvas {
        id: wc
        property string kind: "calm"
        property url picture: ""
        property string key: kind + "|" + app.themeName + "|" + width + "x" + height
        onKeyChanged: requestPaint()
        onPaint: {
            var c = getContext("2d"), w = width, h = height, dark = app.th.dark, hud = app.th.hud, g
            c.clearRect(0, 0, w, h)
            var bg = String(app.th.bg)
            function calm() {
                g = c.createLinearGradient(0, 0, w * 0.4, h)
                if (hud) { g.addColorStop(0, "#081420"); g.addColorStop(1, "#03060a") }
                else if (dark) { g.addColorStop(0, "#13100d"); g.addColorStop(1, "#050404") }
                else { g.addColorStop(0, "#f0ede7"); g.addColorStop(1, "#e1dbd0") }
                c.fillStyle = g; c.fillRect(0, 0, w, h)
                var r = Math.max(w, h) * 0.75
                g = c.createRadialGradient(w * 0.82, h * 0.02, 0, w * 0.82, h * 0.02, r)
                g.addColorStop(0, hud ? "rgba(51,214,255,0.10)" : dark ? "rgba(212,168,75,0.10)" : "rgba(255,255,255,0.8)"); g.addColorStop(0.62, "rgba(0,0,0,0)")
                c.fillStyle = g; c.fillRect(0, 0, w, h)
                g = c.createRadialGradient(w * 0.07, h * 1.04, 0, w * 0.07, h * 1.04, r * 0.85)
                g.addColorStop(0, hud ? "rgba(51,120,255,0.08)" : dark ? "rgba(232,160,72,0.05)" : "rgba(190,178,160,0.32)"); g.addColorStop(0.62, "rgba(0,0,0,0)")
                c.fillStyle = g; c.fillRect(0, 0, w, h)
            }
            if (kind === "plain") { c.fillStyle = bg; c.fillRect(0, 0, w, h) }
            else if (kind === "horizon") {
                g = c.createLinearGradient(0, 0, 0, h)
                if (dark) { g.addColorStop(0, bg); g.addColorStop(1, hud ? "#0a1a2a" : "#1a140e") } else { g.addColorStop(0, "#e6eaee"); g.addColorStop(1, "#efece6") }
                c.fillStyle = g; c.fillRect(0, 0, w, h)
                c.save(); c.translate(w / 2, h); c.scale(1.5, 0.55)
                g = c.createRadialGradient(0, 0, 0, 0, 0, w / 2 * 1.0)
                g.addColorStop(0, hud ? "rgba(51,160,255,0.22)" : dark ? "rgba(212,140,60,0.20)" : "#d8cdbb"); g.addColorStop(0.62, "rgba(0,0,0,0)")
                c.fillStyle = g; c.fillRect(-w, -h * 2, w * 2, h * 2); c.restore()
            } else if (kind === "dots") {
                calm()
                c.fillStyle = dark ? "rgba(255,255,255,0.07)" : "rgba(31,29,26,0.09)"
                var s = Math.max(10, 26 * w / 1280)
                for (var y = s / 2; y < h; y += s) for (var x = s / 2; x < w; x += s) { c.beginPath(); c.arc(x, y, Math.max(0.6, 1.3 * w / 1280), 0, Math.PI * 2); c.fill() }
            } else if (kind === "grid") {
                c.fillStyle = bg; c.fillRect(0, 0, w, h)
                c.strokeStyle = dark ? "rgba(255,255,255,0.06)" : "rgba(31,29,26,0.07)"; c.lineWidth = 1
                var gs = Math.max(8, 32 * w / 1280)
                c.beginPath()
                for (var gx = 0.5; gx < w; gx += gs) { c.moveTo(gx, 0); c.lineTo(gx, h) }
                for (var gy = 0.5; gy < h; gy += gs) { c.moveTo(0, gy); c.lineTo(w, gy) }
                c.stroke()
            } else calm()
        }
    }
    Wall { id: wall; anchors.fill: parent; kind: deck.onPicture ? "calm" : deck.ds.wall || "calm" }
    Image {
        anchors.fill: parent; visible: deck.onPicture; asynchronous: true; cache: false
        source: deck.onPicture ? deck.ds.picture_url : ""; fillMode: Image.PreserveAspectCrop
        sourceSize.width: 1920; sourceSize.height: 1200
    }
    Rectangle {     // a soft shade at the top so words stay readable on a picture
        visible: deck.onPicture; width: parent.width; height: 170
        gradient: Gradient { GradientStop { position: 0; color: Qt.rgba(0, 0, 0, 0.38) } GradientStop { position: 1; color: Qt.rgba(0, 0, 0, 0) } }
    }
    readonly property color onWall: onPicture ? "#ffffff" : app.th.text
    readonly property color onWallMuted: onPicture ? Qt.rgba(1, 1, 1, 0.9) : app.th.muted

    // ---------------------------------------------------------------- small parts
    component Ico: Canvas {
        id: ico
        property string name: "spark"
        property color ink: app.th.text
        property real lw: 2
        width: 18; height: 18
        onInkChanged: requestPaint()
        onNameChanged: requestPaint()
        readonly property var extra: ({
            fan: "M3.6 8.8l4.8-1.9 3.4 9-4.8 1.9z M20.4 8.8l-4.8-1.9-3.4 9 4.8 1.9z M8 4.5h8v13H8z",
            arrange: "M3 3h8v7H3z M13.5 4.5h7.5v6.5h-7.5z M3.5 13h7.5v7.5H3.5z M17 13.5v7 M13.5 17h7",
            search: "M11 4.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13z M16 16l4.5 4.5",
            close: "M6 6l12 12M18 6L6 18",
            note: "M5 4h14v11l-5 5H5z M14 20v-5h5"
        })
        onPaint: {
            var c = getContext("2d"); c.clearRect(0, 0, width, height)
            c.save(); c.scale(width / 24, height / 24)
            c.strokeStyle = ink; c.lineWidth = lw; c.lineCap = "round"; c.lineJoin = "round"
            c.beginPath(); c.path = extra[name] || app.iconPaths[name] || app.iconPaths.spark; c.stroke(); c.restore()
        }
    }
    component SqBtn: Rectangle {      // square icon button
        id: sb
        property string icon: "pic"
        property string tip: ""
        property bool on: false
        signal clicked()
        width: 38; height: 38; radius: app.th.radius
        color: on ? app.th.primary : sbm.containsMouse ? app.th.hover : app.th.card
        border.width: 1; border.color: on ? app.th.primary : app.th.line
        activeFocusOnTab: true
        Accessible.role: Accessible.Button; Accessible.name: tip
        Keys.onSpacePressed: clicked(); Keys.onReturnPressed: clicked()
        Rectangle { anchors.fill: parent; anchors.margins: -3; radius: parent.radius + 3; color: "transparent"; border.width: 2; border.color: app.th.primary; visible: sb.activeFocus }
        Ico { anchors.centerIn: parent; name: sb.icon; ink: sb.on ? app.th.inkAccent : app.th.text }
        MouseArea { id: sbm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: sb.clicked() }
        ToolTip.visible: sbm.containsMouse && tip !== ""; ToolTip.text: tip; ToolTip.delay: 500
    }
    component Pill: Rectangle {
        property string text: ""
        property color fg: app.th.muted
        property color bg2: app.th.soft
        property int px: 12
        implicitWidth: pl.implicitWidth + 16; implicitHeight: 22; height: 22; width: implicitWidth
        radius: app.th.helm ? 2 : app.th.hud ? 2 : 11; color: bg2
        Text { id: pl; anchors.centerIn: parent; text: parent.text; font.family: app.th.font; font.pixelSize: app.fs(parent.px); font.weight: Font.Bold; color: parent.fg }
    }
    component XBtn: Rectangle {
        id: xb
        property string tip: "Close"
        property color ink: app.th.muted
        property color bg2: app.th.soft
        signal clicked()
        width: 24; height: 24; radius: 12; color: xbm.containsMouse ? app.th.hover : bg2
        Accessible.role: Accessible.Button; Accessible.name: tip
        Ico { anchors.centerIn: parent; width: 10; height: 10; name: "close"; ink: xb.ink; lw: 3.2 }
        MouseArea { id: xbm; anchors.fill: parent; anchors.margins: -4; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: xb.clicked() }
        ToolTip.visible: xbm.containsMouse; ToolTip.text: tip; ToolTip.delay: 500
    }
    function pillColors(c) {
        if (c.key === "needs") return [app.th.amberSoft, app.th.amberText, app.th.amber]
        if (c.key === "working") return c.paused ? [app.th.soft, app.th.muted, app.th.muted] : [app.th.primary, app.th.inkAccent, app.th.primary]
        if (c.key === "done") return [app.th.soft, app.th.good, app.th.good]
        if (c.key === "stopped") return [app.th.soft, c.failed ? app.th.danger : app.th.muted, c.failed ? app.th.danger : app.th.muted]
        return [app.th.soft, app.th.muted, app.th.muted]
    }

    // ================================================================ header (cards view)
    readonly property bool narrow: width < 980
    RowLayout {
        id: head
        visible: !deck.clean
        x: 20; y: 12; width: deck.width - 40; height: 46; spacing: 10
        ColumnLayout {
            Layout.fillWidth: true; spacing: 0
            Text { text: app.th.up("Deck"); font.family: app.th.font; font.pixelSize: app.fs(20); font.weight: Font.Bold
                   font.letterSpacing: app.th.caps ? 1.6 : 0; color: deck.onWall; style: deck.onPicture ? Text.Raised : Text.Normal; styleColor: "#40000000" }
            Text { Layout.fillWidth: true; elide: Text.ElideRight; visible: deck.width >= 800
                   text: deck.arrange ? "Your cards as sticky notes. Drag them, or pick one and use the arrow keys."
                                      : "Running and recent tasks, one card each. Arrow keys or scroll flip through."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: deck.onWallMuted }
        }
        // search
        Rectangle {
            Layout.preferredWidth: deck.narrow ? 220 : 300; Layout.preferredHeight: 36
            radius: app.th.radius; color: app.th.card
            border.width: searchBox.activeFocus || deck.ql ? 2 : 1; border.color: searchBox.activeFocus || deck.ql ? app.th.primary : app.th.line
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 6; spacing: 6
                Ico { name: "search"; width: 16; height: 16; ink: app.th.muted }
                TextField {
                    id: searchBox
                    Layout.fillWidth: true; Layout.fillHeight: true
                    placeholderText: "Search tasks, also finished ones"; placeholderTextColor: app.th.muted
                    color: app.th.text; font.family: app.th.font; font.pixelSize: app.fs(14)
                    leftPadding: 0; rightPadding: 0
                    background: Item {}
                    Accessible.name: "Search cards, closed cards and History"
                    text: deck.q
                    onTextEdited: { deck.q = text; deck.front = 0 }
                    Keys.onEscapePressed: { if (deck.q !== "") { deck.q = ""; text = "" } else fanArea.forceActiveFocus() }
                    Keys.onReturnPressed: {
                        if (!deck.shownIds.length) return
                        if (deck.arrange) deck.selId = deck.shownIds[0]
                        else { deck.front = 0; fanArea.forceActiveFocus() }
                    }
                }
                XBtn { visible: deck.searching; width: 22; height: 22; tip: "Clear search"; onClicked: { deck.q = ""; searchBox.text = ""; deck.chip = "all" } }
                Text { visible: !deck.searching && !deck.narrow; text: "Ctrl+F"; font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.muted }
            }
        }
        // Fan or Arrange
        Rectangle {
            Layout.preferredWidth: 80; Layout.preferredHeight: 38; radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
            Accessible.role: Accessible.Grouping; Accessible.name: "Deck layout"
            Row {
                anchors.centerIn: parent; spacing: 2
                Repeater {
                    model: [["fan", "Fan: cards in a spread"], ["arrange", "Arrange: move cards like sticky notes"]]
                    delegate: Rectangle {
                        readonly property bool on: (deck.arrange ? "arrange" : "fan") === modelData[0]
                        width: 36; height: 30; radius: app.th.radius
                        color: on ? app.th.primary : mm.containsMouse ? app.th.hover : "transparent"
                        activeFocusOnTab: true
                        Accessible.role: Accessible.RadioButton; Accessible.name: modelData[1]; Accessible.checked: on
                        Keys.onSpacePressed: pick(); Keys.onReturnPressed: pick()
                        function pick() { if (!on) deck.save({ mode: modelData[0] }, undefined, false) }
                        Rectangle { anchors.fill: parent; anchors.margins: -2; radius: parent.radius + 2; color: "transparent"; border.width: 2; border.color: app.th.primary; visible: parent.activeFocus }
                        Ico { anchors.centerIn: parent; name: modelData[0]; ink: parent.on ? app.th.inkAccent : app.th.text }
                        MouseArea { id: mm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.pick() }
                        ToolTip.visible: mm.containsMouse; ToolTip.text: modelData[1]; ToolTip.delay: 500
                    }
                }
            }
        }
        SqBtn { id: wallBtn; icon: "pic"; tip: "Wallpaper and Clean layout"; on: picker.opened; onClicked: picker.opened ? picker.close() : picker.open() }
    }

    // chips, how many match, closed cards
    Flow {
        id: chipRow
        visible: !deck.clean
        x: 20; y: head.y + head.height + 10; width: deck.width - 40; spacing: 6
        Repeater {
            model: [["all", "All"], ["run", "Running"], ["need", "Needs you"], ["done", "Done"], ["closed", "Hidden"], ["stop", "Stopped"], ["rout", "Routines"]]
            delegate: Rectangle {
                readonly property bool on: deck.chip === modelData[0]
                width: cl.implicitWidth + 20; height: 26; radius: app.th.helm || app.th.hud ? 2 : 13
                color: on ? app.th.primary : cm.containsMouse ? app.th.hover : app.th.card
                border.width: 1; border.color: on ? app.th.primary : app.th.line
                activeFocusOnTab: true
                Accessible.role: Accessible.Button; Accessible.name: "Show " + modelData[1]; Accessible.checked: on
                Keys.onSpacePressed: deck.chip = modelData[0]
                Rectangle { anchors.fill: parent; anchors.margins: -3; radius: parent.radius + 3; color: "transparent"; border.width: 2; border.color: app.th.primary; visible: parent.activeFocus }
                Text { id: cl; anchors.centerIn: parent; text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                       color: parent.on ? app.th.inkAccent : app.th.text }
                MouseArea { id: cm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { deck.chip = modelData[0]; deck.front = 0 } }
            }
        }
        Text {
            height: 26; verticalAlignment: Text.AlignVCenter; leftPadding: 6
            text: deck.searching ? deck.nMatch + " of " + deck.nAll + " cards match" + (deck.someClosedHit ? ", some were closed" : "") +
                                   (deck.hits.length ? ", " + deck.hits.length + " more in History" : "")
                                 : (deck.nAll - deck.nHid) + (deck.nAll - deck.nHid === 1 ? " card" : " cards") + (deck.nHid ? " on the Deck" : "")
            font.family: app.th.font; font.pixelSize: app.fs(12); color: deck.onWall
        }
        Rectangle {
            visible: deck.nHid > 0
            width: hr.implicitWidth + 14; height: 26; radius: app.th.helm || app.th.hud ? 2 : 13; color: app.th.card; border.width: 1; border.color: app.th.line
            Row {
                id: hr; x: 10; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                Text { anchors.verticalCenter: parent.verticalCenter; text: deck.nHid + " closed"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Rectangle {
                    width: sal.implicitWidth + 16; height: 20; radius: app.th.helm || app.th.hud ? 2 : 10; color: sam.containsMouse ? app.th.hover : app.th.soft
                    Text { id: sal; anchors.centerIn: parent; text: "Show all"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: app.th.primary }
                    MouseArea { id: sam; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: deck.save({ hidden: [] }, "All cards are back on the Deck", true) }
                }
            }
        }
    }

    // ================================================================ the fan
    readonly property int topY: chipRow.y + chipRow.height + 8
    readonly property int bottomPad: 104                 // the request box floats over the bottom
    readonly property real fanRoom: (histOn ? histStrip.y - 34 : height - bottomPad - 30) - topY
    readonly property real cardW: Math.max(histOn ? 150 : 220, Math.min(320, width * 0.27, (fanRoom - 36) / 0.66))
    readonly property real cardH: Math.round(cardW * 0.66)
    readonly property real cs: cardW / 320
    FocusScope {
        id: fanArea
        visible: !deck.clean && !deck.arrange
        x: 0; y: deck.topY; width: deck.width
        height: Math.max(deck.cardH + 30, deck.fanRoom)
        activeFocusOnTab: true
        Accessible.role: Accessible.List; Accessible.name: "Deck of task cards. Left and right arrows flip through."
        Keys.onLeftPressed: deck.front = Math.max(0, deck.front - 1)
        Keys.onRightPressed: deck.front = Math.min(deck.shownIds.length - 1, deck.front + 1)
        Keys.onPressed: function(e) {
            if (e.key === Qt.Key_Home) { deck.front = 0; e.accepted = true }
            else if (e.key === Qt.Key_End) { deck.front = Math.max(0, deck.shownIds.length - 1); e.accepted = true }
            else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && deck.shownIds.length) { deck.openCard(deck.shownIds[deck.front]); e.accepted = true }
            else if (e.key === Qt.Key_Delete && deck.shownIds.length && !deck.isHid(deck.shownIds[deck.front])
                     && deck.info(deck.shownIds[deck.front]).key !== "needs") { deck.hide(deck.shownIds[deck.front]); e.accepted = true }
        }
        Rectangle { anchors.fill: parent; anchors.margins: 4; color: "transparent"; radius: app.th.cardRadius; border.width: 2; border.color: app.th.primary; visible: fanArea.activeFocus; opacity: 0.6 }
        MouseArea {
            anchors.fill: parent
            onClicked: fanArea.forceActiveFocus()
            onWheel: function(w) {
                var d = Math.abs(w.angleDelta.y) > Math.abs(w.angleDelta.x) ? w.angleDelta.y : -w.angleDelta.x
                if (d < 0) deck.front = Math.min(deck.shownIds.length - 1, deck.front + 1)
                else if (d > 0) deck.front = Math.max(0, deck.front - 1)
            }
        }
        Repeater {
            model: deck.shownKey ? deck.shownKey.split(",") : []
            delegate: Rectangle {
                id: fc
                readonly property var c: { var dep = [app.st.tasks, deck.restInfo, deck.ds.hidden]; return deck.info(modelData) }
                readonly property var pc: deck.pillColors(c)
                readonly property int o: index - deck.front
                readonly property int a: Math.abs(o)
                readonly property bool hid: deck.isHid(modelData)
                readonly property bool isFront: o === 0
                visible: a <= 4
                width: deck.cardW; height: deck.cardH
                x: deck.width / 2 - width / 2 + o * deck.cardW * 0.53
                y: Math.max(8, (fanArea.height - height) / 2 - 60 * deck.cs) + a * a * 14 * deck.cs
                z: 20 - a
                radius: app.th.cardRadius; color: app.th.card
                opacity: hid ? 0.85 : 1
                border.width: isFront || hid ? 2 : 1
                border.color: hid ? app.th.muted : isFront ? app.th.primary : app.th.line
                transform: Rotation { origin.x: fc.width / 2; origin.y: fc.height * 1.2; angle: fc.o * 7 }
                Behavior on x { enabled: app.motion; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                Behavior on y { enabled: app.motion; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                Accessible.role: Accessible.ListItem
                Accessible.name: c.title + ", " + c.pill + ". " + c.meta + (hid ? ". Closed card, found by search." : "") + ". Card " + (index + 1) + " of " + deck.shownIds.length
                // a soft shadow
                Rectangle { z: -1; anchors.fill: parent; anchors.topMargin: 8; anchors.leftMargin: 2; anchors.rightMargin: -2; anchors.bottomMargin: -10
                            radius: parent.radius + 2; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.45 : 0.12) }
                Rectangle { z: -1; anchors.fill: parent; radius: parent.radius; color: app.th.card }
                MouseArea {
                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                    onClicked: { fanArea.forceActiveFocus(); if (fc.isFront) deck.openCard(modelData); else deck.front = index }
                }
                ColumnLayout {
                    x: 16 * deck.cs + 2; y: 14 * deck.cs + 2; width: parent.width - 2 * x; height: parent.height - 2 * y; spacing: 6
                    RowLayout {
                        Layout.fillWidth: true; spacing: 6
                        Pill { text: fc.c.app; visible: text !== "" && deck.cardW >= 200; fg: app.th.muted; bg2: app.th.soft }
                        Item { Layout.fillWidth: true }
                        Pill { text: fc.c.pill; bg2: fc.pc[0]; fg: fc.pc[1]; Layout.maximumWidth: fc.width * 0.5 }
                        XBtn { visible: !fc.hid && fc.c.key !== "needs"; tip: "Hide the " + fc.c.title + " card (the task keeps running)"; onClicked: deck.hide(modelData) }
                    }
                    Text { Layout.fillWidth: true; text: fc.c.title; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                           font.family: app.th.font; font.pixelSize: app.fs(Math.max(13, 17 * deck.cs)); font.weight: Font.Bold; color: app.th.text; lineHeight: 1.1 }
                    Text { Layout.fillWidth: true; text: fc.c.meta; wrapMode: Text.WordWrap; maximumLineCount: fc.hid || deck.cardW < 200 ? 1 : 2; elide: Text.ElideRight
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    RowLayout {
                        visible: fc.hid; Layout.fillWidth: true; spacing: 8
                        Text { Layout.fillWidth: true; text: "Closed. Found by search."; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        Btn { small: true; text: "Show on Deck"; onClicked: deck.unhide(modelData) }
                    }
                    Item { Layout.fillHeight: true }
                    // A card that waits for you can be answered here: Review opens the full card, Don't allow says no.
                    RowLayout {
                        readonly property var req: (app.st.pending || []).filter(function(p) { return p.task === modelData })[0] || null
                        visible: fc.isFront && fc.c.key === "needs" && !!req && !app.frozen
                        Layout.fillWidth: true; spacing: 8
                        Btn { small: true; kind: "primary"; text: "Review"; onClicked: app.openApprovals() }
                        Btn { small: true; text: "Don't allow"; onClicked: app.decide(modelData, parent.req.id, "deny") }
                        Item { Layout.fillWidth: true }
                    }
                    Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 6; radius: 3; color: app.th.soft; clip: true
                        Rectangle {
                            id: bar
                            height: parent.height; radius: 3; color: fc.pc[2]
                            readonly property bool moving: fc.c.key === "working" && !fc.c.paused
                            width: fc.c.key === "done" || fc.c.key === "needs" ? parent.width : moving ? parent.width * 0.3 : fc.c.key === "stopped" ? parent.width * 0.5 : 0
                            x: 0
                            SequentialAnimation on x {
                                running: bar.moving && app.motion && fc.visible && deck.visible; loops: Animation.Infinite
                                NumberAnimation { from: -bar.width; to: bar.parent.width; duration: 1600 }
                            }
                        }
                    }
                }
            }
        }
        // nothing on the Deck, or nothing found
        Rectangle {
            visible: deck.shownIds.length === 0
            anchors.centerIn: parent; width: Math.min(420, parent.width - 40); height: emc.implicitHeight + 32
            radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
            ColumnLayout {
                id: emc; x: 18; y: 16; width: parent.width - 36; spacing: 8
                Text { Layout.alignment: Qt.AlignHCenter
                       text: deck.searching ? (deck.hits.length ? "No cards on the Deck match" : "No cards match") : deck.nAll ? "Every card is closed" : "No tasks yet"
                       font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                Text { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       text: deck.searching ? (deck.hits.length ? deck.hits.length + (deck.hits.length === 1 ? " finished task" : " finished or stopped tasks") + " in History match. They are below."
                                                                : "Search looks at titles, status and what each task is doing, including closed cards and History.")
                           : deck.nAll ? "The tasks carry on. Show all puts the cards back." : "Ask in the box below, and each task gets a card here."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                Btn { Layout.alignment: Qt.AlignHCenter; visible: deck.searching && !deck.hits.length; text: "Show all cards"
                      onClicked: { deck.q = ""; searchBox.text = ""; deck.chip = "all" } }
            }
        }
    }
    // dots and where you are
    Row {
        visible: !deck.clean && !deck.arrange && deck.shownIds.length > 0 && !deck.histOn
        anchors.horizontalCenter: parent.horizontalCenter; y: fanArea.y + fanArea.height + 2; spacing: 8; height: 20
        Repeater {
            model: deck.shownIds.length <= 15 ? deck.shownIds.length : 0
            delegate: Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: index === deck.front ? 22 : 8; height: 8; radius: app.th.helm || app.th.hud ? 1 : 4
                color: index === deck.front ? app.th.primary : deck.onPicture ? Qt.rgba(1, 1, 1, 0.7) : app.th.line
                MouseArea { anchors.fill: parent; anchors.margins: -5; cursorShape: Qt.PointingHandCursor; onClicked: deck.front = index }
            }
        }
        Text { anchors.verticalCenter: parent.verticalCenter; leftPadding: 6; text: (deck.front + 1) + " of " + deck.shownIds.length
               font.family: app.th.mono; font.pixelSize: app.fs(13); color: deck.onWall }
    }

    // ================================================================ Arrange: the board
    readonly property var colours: ({ card: "", yellow: "#f5e39a", green: "#cfe6bf", blue: "#c6dcf2", pink: "#f2cdd6" })
    readonly property var groups: [["Needs you", ["needs"]], ["In progress", ["working", "queued"]], ["Later", ["later"]], ["Done", ["done", "stopped"]]]
    function groupOf(key) { for (var g = 0; g < groups.length; g++) if (groups[g][1].indexOf(key) >= 0) return g; return 3 }
    // Board ids: the cards shown plus your notes
    readonly property var boardIds: {
        var ids = deck.shownIds.slice()
        ;(deck.ds.notes || []).forEach(function(n) { ids.push(n.id) })
        return ids
    }
    readonly property string boardKey: boardIds.join(",")
    function noteOf(id) { var ns = ds.notes || []; for (var i = 0; i < ns.length; i++) if (ns[i].id === id) return ns[i]; return null }
    function defaultPos(id) {
        var i = allIds.indexOf(id)
        if (i < 0) { var ns = ds.notes || []; for (var k = 0; k < ns.length; k++) if (ns[k].id === id) i = allIds.length + k }
        i = Math.max(0, i)
        return [40 + (i % 5) * 240, Math.min(360, 30 + Math.floor(i / 5) * 160 + Math.floor(i / 15) * 20)]
    }
    function posOf(id) { var p = (ds.pos || {})[id]; return p ? p : defaultPos(id) }
    function place(id, x, y) {
        var nx = Math.max(0, Math.min(1232 - 224, x)), ny = Math.max(0, Math.min(500 - 130, y))
        if (ds.snap) { nx = Math.round(nx / 20) * 20; ny = Math.round(ny / 20) * 20 }
        var np = copy(ds.pos || {}); np[id] = [nx, ny]
        selId = id
        save({ pos: np }, "Layout saved", true)
    }
    function tidy() {
        var cols = [[], [], [], []]
        allIds.forEach(function(id) { if (!deck.isHid(id)) cols[deck.groupOf(deck.info(id).key)].push(id) })
        ;(ds.notes || []).forEach(function(n) { var m = 0; for (var g = 1; g < 4; g++) if (cols[g].length < cols[m].length) m = g; cols[m].push(n.id) })
        var np = {}
        cols.forEach(function(list, g) {
            var step = list.length > 1 ? Math.min(140, (500 - 44 - 130) / (list.length - 1)) : 140
            list.forEach(function(id, i) { np[id] = [40 + g * 280, Math.round(44 + i * step)] })
        })
        save({ pos: np, labels: true }, "Tidied into columns: needs you, in progress, later, done", true)
    }
    function addNote() {
        var ns = (ds.notes || []).slice(), n = 1
        ns.forEach(function(x) { n = Math.max(n, parseInt(x.id.substring(4)) + 1) })
        var id = "note" + n
        ns.push({ id: id, text: "New note" })
        var np = copy(ds.pos || {}); np[id] = [520, 320]
        selId = id; editId = id
        save({ notes: ns, pos: np }, "Note added. Drag it where you like.", true)
    }
    property string editId: ""
    function setNote(id, text) {
        var ns = (ds.notes || []).map(function(x) { return x.id === id ? { id: id, text: text.replace(/\s+/g, " ").trim().substring(0, 200) || "Note" } : x })
        editId = ""
        save({ notes: ns }, "Note saved", true)
    }
    function dropNote(id) {
        var np = copy(ds.pos || {}); delete np[id]
        var nc = copy(ds.col || {}); delete nc[id]
        save({ notes: (ds.notes || []).filter(function(x) { return x.id !== id }), pos: np, col: nc }, "Note deleted", true)
        if (selId === id) selId = ""
    }
    readonly property real boardW: width - 40
    readonly property real boardH: Math.max(160, height - topY - bottomPad - 56)
    readonly property real bs: Math.min(boardW / 1232, boardH / 500)
    Rectangle {
        id: board
        visible: !deck.clean && deck.arrange
        x: (deck.width - width) / 2; y: deck.topY; width: 1232 * deck.bs + 2; height: 500 * deck.bs + 2
        radius: app.th.cardRadius; color: "transparent"
        border.width: 1; border.color: deck.onPicture || app.th.dark ? Qt.rgba(1, 1, 1, 0.45) : Qt.rgba(0, 0, 0, 0.22)
        Accessible.role: Accessible.Pane; Accessible.name: "Arrange board. Drag cards, or tab to one and use the arrow keys."
        MouseArea { anchors.fill: parent; onClicked: deck.selId = "" }
        Item {
            id: paper
            x: 1; y: 1; width: 1232; height: 500; scale: deck.bs; transformOrigin: Item.TopLeft
            // the grid it snaps to
            Canvas {
                anchors.fill: parent; visible: deck.ds.snap; opacity: 0.6
                property string key: app.themeName + deck.onPicture
                onKeyChanged: requestPaint()
                onPaint: {
                    var c = getContext("2d"); c.clearRect(0, 0, width, height)
                    c.fillStyle = deck.onPicture || app.th.dark ? "rgba(255,255,255,0.35)" : "rgba(31,29,26,0.18)"
                    for (var y = 20; y < height; y += 20) for (var x = 20; x < width; x += 20) c.fillRect(x - 0.6, y - 0.6, 1.2, 1.2)
                }
            }
            Repeater {
                model: deck.ds.labels ? deck.groups : []
                delegate: Text {
                    x: 40 + index * 280; y: 14; text: app.th.up(modelData[0])
                    font.family: app.th.font; font.pixelSize: 13; font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1.2 : 0.4
                    color: deck.onWall; style: deck.onPicture ? Text.Raised : Text.Normal; styleColor: "#55000000"
                }
            }
            Repeater {
                model: deck.boardKey ? deck.boardKey.split(",") : []
                delegate: Rectangle {
                    id: sk
                    readonly property string sid: modelData
                    readonly property var note: { var dep = deck.ds.notes; return deck.noteOf(sid) }
                    readonly property bool isNote: note !== null
                    readonly property var c: { var dep = [app.st.tasks, deck.restInfo, deck.ds.hidden]
                                               return isNote ? { id: sid, title: note.text, app: "Note", pill: "", meta: "Your note", key: "later", rout: false } : deck.info(sid) }
                    readonly property var pc: deck.pillColors(c)
                    readonly property var p: { var dep = deck.ds.pos; return deck.posOf(sid) }
                    readonly property string tint: isNote ? (deck.colours[(deck.ds.col || {})[sid] || "yellow"] || deck.colours.yellow) : (deck.colours[(deck.ds.col || {})[sid] || "card"] || "")
                    readonly property bool sel: deck.selId === sid
                    readonly property bool hid: !isNote && deck.isHid(sid)
                    readonly property bool hit: !isNote && deck.ql !== ""
                    readonly property color fg: tint !== "" ? "#1f1d1a" : app.th.text
                    readonly property color sub: tint !== "" ? Qt.rgba(0.12, 0.11, 0.10, 0.72) : app.th.muted
                    readonly property color chipBg: tint !== "" ? Qt.rgba(0.12, 0.11, 0.10, 0.08) : app.th.soft
                    property real dx: 0
                    property real dy: 0
                    width: 224; height: 130
                    Binding on x { value: sk.p[0]; when: !skm.drag.active; restoreMode: Binding.RestoreNone }
                    Binding on y { value: sk.p[1]; when: !skm.drag.active; restoreMode: Binding.RestoreNone }
                    z: skm.drag.active ? 100 : sel ? 60 : 10 + index
                    rotation: ((index * 37) % 5 - 2) * 0.6
                    radius: app.th.radius; color: tint !== "" ? tint : app.th.card
                    border.width: hid || sel || hit ? 2 : 1
                    border.color: sel ? app.th.primary : hid ? Qt.rgba(0.12, 0.11, 0.10, 0.45) : hit ? app.th.amber : Qt.rgba(0, 0, 0, 0.12)
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: c.title + (c.pill ? ", " + c.pill : "") + ". Arrow keys move it" + (deck.ds.snap ? " 20 points, Shift for 40." : ".")
                    onActiveFocusChanged: if (activeFocus) deck.selId = sid
                    Keys.onPressed: function(e) {
                        var step = (e.modifiers & Qt.ShiftModifier) ? 40 : 20
                        var d = e.key === Qt.Key_Left ? [-step, 0] : e.key === Qt.Key_Right ? [step, 0] : e.key === Qt.Key_Up ? [0, -step] : e.key === Qt.Key_Down ? [0, step] : null
                        if (d) { deck.place(sid, sk.p[0] + d[0], sk.p[1] + d[1]); e.accepted = true; return }
                        if (e.key === Qt.Key_Delete) { if (sk.isNote) deck.dropNote(sid); else if (!sk.hid) deck.hide(sid); e.accepted = true }
                        else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter) { if (sk.isNote) deck.editId = sid; else deck.openCard(sid); e.accepted = true }
                    }
                    Rectangle { z: -1; anchors.fill: parent; anchors.topMargin: 6; anchors.bottomMargin: -8; anchors.leftMargin: 1; anchors.rightMargin: -1
                                radius: parent.radius; color: Qt.rgba(0, 0, 0, sk.sel ? 0.3 : 0.18) }
                    Rectangle { z: -1; anchors.fill: parent; radius: parent.radius; color: sk.tint !== "" ? sk.tint : app.th.card }
                    Rectangle { anchors.fill: parent; anchors.margins: -5; radius: parent.radius + 5; color: "transparent"; border.width: 2; border.color: app.th.primary; visible: sk.activeFocus }
                    MouseArea {
                        id: skm
                        anchors.fill: parent; cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        drag.target: sk; drag.threshold: 4
                        drag.minimumX: 0; drag.maximumX: 1232 - 224; drag.minimumY: 0; drag.maximumY: 500 - 130
                        onPressed: deck.selId = sk.sid
                        onPositionChanged: if (drag.active) { sk.dx = sk.x; sk.dy = sk.y }
                        onReleased: if (sk.dx || sk.dy) { var x = sk.dx, y = sk.dy; sk.dx = 0; sk.dy = 0; deck.place(sk.sid, x, y) }
                        onDoubleClicked: { if (sk.isNote) deck.editId = sk.sid; else deck.openCard(sk.sid) }
                    }
                    ColumnLayout {
                        x: 11; y: 9; width: parent.width - 22; height: parent.height - 18; spacing: 4
                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Pill { text: sk.c.app; px: 11; height: 20; fg: sk.sub; bg2: sk.chipBg }
                            Item { Layout.fillWidth: true }
                            Pill { visible: sk.c.pill !== ""; text: sk.c.pill; px: 11; height: 20; bg2: sk.pc[0]; fg: sk.pc[1]; Layout.maximumWidth: 120 }
                            XBtn { visible: !sk.hid && (sk.isNote || sk.c.key !== "needs"); width: 20; height: 20; radius: 10; ink: sk.sub; bg2: sk.chipBg
                                   tip: sk.isNote ? "Delete this note" : "Hide the " + sk.c.title + " card (the task keeps running)"
                                   onClicked: sk.isNote ? deck.dropNote(sk.sid) : deck.hide(sk.sid) }
                        }
                        Text { visible: deck.editId !== sk.sid; Layout.fillWidth: true; text: sk.c.title; wrapMode: Text.WordWrap; maximumLineCount: sk.isNote ? 4 : 2; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: 14; font.weight: Font.Bold; color: sk.fg; lineHeight: 1.1 }
                        TextArea {
                            visible: deck.editId === sk.sid; Layout.fillWidth: true; Layout.fillHeight: true
                            text: sk.isNote ? sk.note.text : ""; wrapMode: TextEdit.Wrap; color: "#1f1d1a"
                            font.family: app.th.font; font.pixelSize: 14; font.weight: Font.Bold
                            background: Rectangle { color: Qt.rgba(1, 1, 1, 0.55); radius: 4 }
                            padding: 4
                            Accessible.name: "Note text. Enter saves, Escape cancels."
                            onVisibleChanged: if (visible) { forceActiveFocus(); selectAll() }
                            Keys.onReturnPressed: function(e) { if (e.modifiers & Qt.ShiftModifier) { e.accepted = false; return } deck.setNote(sk.sid, text) }
                            Keys.onEscapePressed: deck.editId = ""
                            onActiveFocusChanged: if (!activeFocus && deck.editId === sk.sid) deck.setNote(sk.sid, text)
                        }
                        Text { visible: !sk.isNote && deck.editId !== sk.sid; Layout.fillWidth: true; text: sk.c.meta; elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: 12; color: sk.sub }
                        Rectangle {
                            visible: sk.hid
                            Layout.preferredWidth: csl.implicitWidth + 16; Layout.preferredHeight: 22; radius: app.th.radius
                            color: app.th.card; border.width: 1; border.color: app.th.primary
                            Text { id: csl; anchors.centerIn: parent; text: "Closed · Show on Deck"; font.family: app.th.font; font.pixelSize: 11; font.weight: Font.Bold; color: app.th.primary }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: deck.unhide(sk.sid) }
                        }
                        Item { Layout.fillHeight: true; visible: deck.editId !== sk.sid }
                        Rectangle {
                            visible: !sk.isNote; Layout.fillWidth: true; Layout.preferredHeight: 5; radius: 3; color: sk.chipBg
                            Rectangle { height: parent.height; radius: 3; color: sk.pc[2]
                                        width: sk.c.key === "done" || sk.c.key === "needs" ? parent.width : sk.c.key === "working" ? parent.width * 0.5 : 0 }
                        }
                    }
                }
            }
        }
    }
    // the tools under the board
    Rectangle {
        id: tools
        visible: !deck.clean && deck.arrange
        x: 20; width: deck.width - 40; height: 42; y: board.y + board.height + 8
        radius: app.th.radius; color: app.th.card; border.width: 1; border.color: app.th.line
        Accessible.role: Accessible.ToolBar; Accessible.name: "Arrange tools"
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8; spacing: 10
            Text { visible: deck.width >= 1100; Layout.preferredWidth: 180; elide: Text.ElideRight
                   text: deck.selId ? (deck.noteOf(deck.selId) ? deck.noteOf(deck.selId).text : deck.info(deck.selId).title) : "Pick a card to colour it"
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Row {
                spacing: 5
                Accessible.role: Accessible.Grouping; Accessible.name: "Card colour"
                Repeater {
                    model: ["card", "yellow", "green", "blue", "pink"]
                    delegate: Rectangle {
                        readonly property string cur: deck.selId ? ((deck.ds.col || {})[deck.selId] || (deck.noteOf(deck.selId) ? "yellow" : "card")) : ""
                        width: 22; height: 22; radius: 11
                        color: modelData === "card" ? app.th.card : deck.colours[modelData]
                        border.width: cur === modelData ? 2 : 1; border.color: cur === modelData ? app.th.primary : app.th.line
                        opacity: deck.selId ? 1 : 0.45
                        Accessible.role: Accessible.RadioButton; Accessible.name: modelData === "card" ? "Card" : modelData.charAt(0).toUpperCase() + modelData.slice(1)
                        Accessible.checked: cur === modelData
                        MouseArea {
                            anchors.fill: parent; anchors.margins: -3; cursorShape: Qt.PointingHandCursor
                            onClicked: { if (!deck.selId) return; var nc = deck.copy(deck.ds.col || {}); nc[deck.selId] = modelData; deck.save({ col: nc }, undefined, true) }
                        }
                    }
                }
            }
            Rectangle { width: 1; height: 22; color: app.th.line }
            Item {
                implicitWidth: snapRow.implicitWidth; implicitHeight: 22
                Accessible.role: Accessible.CheckBox; Accessible.name: "Snap to grid"; Accessible.checked: !!deck.ds.snap
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: deck.save({ snap: !deck.ds.snap }, undefined, false) }
            Row {
                id: snapRow
                anchors.verticalCenter: parent.verticalCenter; spacing: 6
                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter; width: 32; height: 18; radius: 9; color: deck.ds.snap ? app.th.primary : app.th.line
                    Rectangle { y: 3; x: deck.ds.snap ? 17 : 3; width: 12; height: 12; radius: 6; color: "#ffffff" }
                }
                Text { anchors.verticalCenter: parent.verticalCenter; text: "Snap to grid"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
            }
            }
            Btn { small: true; text: "Group labels"; kind: deck.ds.labels ? "normal" : "ghost"; onClicked: deck.save({ labels: !deck.ds.labels }, undefined, false) }
            Btn { small: true; text: "Tidy up"; onClicked: deck.tidy() }
            Btn { small: true; text: "+ Note"; onClicked: deck.addNote() }
            Item { Layout.fillWidth: true }
            Btn { small: true; text: "Reset to fan"
                  onClicked: deck.save({ mode: "fan", pos: {}, col: {}, labels: false }, "Back to the fan. Your notes are kept for the next time you arrange.", true) }
        }
    }

    // ================================================================ History results
    Rectangle {
        id: histStrip
        visible: deck.histOn
        x: 20; width: deck.width - 40; height: hcol.implicitHeight + 20
        y: deck.height - deck.bottomPad - height - (deck.arrange ? 0 : 26)
        z: 30
        radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
        Accessible.role: Accessible.Grouping; Accessible.name: "Also found in History"
        ColumnLayout {
            id: hcol; x: 12; y: 10; width: parent.width - 24; spacing: 8
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Ico { name: "history"; width: 15; height: 15; ink: app.th.primary }
                Text { text: app.th.up("Also found in History"); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: app.th.text }
                Text { text: deck.hits.length + (deck.hits.length === 1 ? " task" : " tasks"); font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                Text { Layout.fillWidth: true; elide: Text.ElideRight; visible: deck.width >= 1000
                       text: "Finished and stopped tasks leave the Deck after 3 days. History keeps them for " + deck.histDays + " days."
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                Item { Layout.fillWidth: true; visible: deck.width < 1000 }
                Text { visible: deck.hits.length > deck.histShow; text: "+" + (deck.hits.length - deck.histShow) + " more"
                       font.family: app.th.font; font.pixelSize: app.fs(12); font.underline: true; color: app.th.primary
                       MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: app.setView("history") } }
                XBtn { width: 22; height: 22; tip: "Hide History results"; onClicked: deck.histHidden = true }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Repeater {
                    model: deck.hits.slice(0, deck.histShow)
                    delegate: Rectangle {
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: hic.implicitHeight + 14
                        radius: app.th.radius; color: app.th.soft; border.width: 1; border.color: app.th.line
                        ColumnLayout {
                            id: hic; x: 9; y: 7; width: parent.width - 18; spacing: 4
                            RowLayout {
                                Layout.fillWidth: true; spacing: 6
                                Text { Layout.fillWidth: true; text: modelData.title; elide: Text.ElideRight
                                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.text }
                                Pill { px: 11; height: 18; bg2: app.th.card
                                       text: (modelData.result_words || modelData.result) + (modelData.kind_code === "recurring" ? " · routine" : "")
                                       fg: modelData.result === "done" ? app.th.good : modelData.result === "failed" ? app.th.danger : app.th.muted }
                            }
                            Text { Layout.fillWidth: true; elide: Text.ElideRight; text: (modelData.kind || "One-off") + " · " + deck.day(modelData.ts)
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                            Row {
                                spacing: 6
                                Btn { small: true; text: deck.task(modelData.id) ? "Open" : "See in History"; onClicked: deck.openCard(modelData.id) }
                                Btn { small: true; text: "Put on Deck"; onClicked: deck.putBack(modelData) }
                            }
                        }
                    }
                }
            }
        }
    }
    readonly property int histShow: width >= 1300 ? 4 : width >= 900 ? 3 : 2

    // ================================================================ toast with Undo
    Rectangle {
        visible: deck.toast !== "" && !deck.clean
        z: 40
        anchors.horizontalCenter: parent.horizontalCenter
        y: deck.histOn ? histStrip.y - height - 8 : deck.arrange ? board.y + board.height - height - 10 : fanArea.y + fanArea.height - height - 6
        width: Math.min(deck.width - 40, trow.implicitWidth + 24); height: 36
        radius: app.th.helm || app.th.hud ? 3 : 18; color: app.th.card; border.width: 1; border.color: app.th.line
        Accessible.role: Accessible.AlertMessage; Accessible.name: deck.toast
        RowLayout {
            id: trow; anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 6; spacing: 10
            Text { Layout.fillWidth: true; text: deck.toast; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            Rectangle {
                visible: deck.prevDs !== null
                Layout.preferredWidth: ul.implicitWidth + 20; Layout.preferredHeight: 26; radius: app.th.helm || app.th.hud ? 2 : 13
                color: um.containsMouse ? app.th.hover : app.th.soft
                Text { id: ul; anchors.centerIn: parent; text: "Undo"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: app.th.primary }
                MouseArea { id: um; anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: deck.undo() }
            }
        }
    }

    // ================================================================ Clean layout
    Item {
        id: cleanView
        visible: deck.clean
        anchors.fill: parent
        readonly property var now: { var d = deck.nowMs; return app.nowHere() }
        Timer { interval: 1000; running: cleanView.visible; repeat: true; onTriggered: deck.nowMs = Date.now() }
        readonly property int nRun: (app.st.tasks || []).filter(function(t) { return app.stateKey(t) === "working" && !t.paused }).length
        readonly property int nNeed: (app.st.tasks || []).filter(function(t) { return app.stateKey(t) === "needs" }).length
        SqBtn { x: parent.width - width - 20; y: 12; icon: "pic"; tip: "Wallpaper and Clean layout"; on: picker.opened; onClicked: picker.opened ? picker.close() : picker.open() }
        ColumnLayout {
            id: clock
            anchors.horizontalCenter: parent.horizontalCenter
            y: Math.max(20, parent.height * 0.14); spacing: 4
            Text { Layout.alignment: Qt.AlignHCenter; text: Qt.formatTime(cleanView.now, "hh:mm")
                   font.family: app.th.font; font.pixelSize: Math.min(96, deck.height * 0.13); font.weight: Font.Light; color: deck.onWall
                   style: deck.onPicture ? Text.Raised : Text.Normal; styleColor: "#40000000" }
            Text { Layout.alignment: Qt.AlignHCenter; text: Qt.formatDate(cleanView.now, "dddd d MMMM")
                   font.family: app.th.font; font.pixelSize: app.fs(18); color: deck.onWallMuted }
            Rectangle {
                Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 12
                Layout.preferredWidth: srow.implicitWidth + 28; Layout.preferredHeight: 32
                radius: app.th.helm || app.th.hud ? 3 : 16; color: scm.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.th.line
                activeFocusOnTab: true
                Accessible.role: Accessible.Button; Accessible.name: "Show the Deck cards"
                Keys.onSpacePressed: deck.save({ clean: false }, undefined, false)
                Row {
                    id: srow; anchors.centerIn: parent; spacing: 8
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4; color: cleanView.nNeed ? app.th.amber : cleanView.nRun ? app.th.accent : app.th.good }
                    Text { anchors.verticalCenter: parent.verticalCenter
                           text: [cleanView.nRun ? cleanView.nRun + (cleanView.nRun === 1 ? " task running" : " tasks running") : "",
                                  cleanView.nNeed ? cleanView.nNeed + (cleanView.nNeed === 1 ? " needs you" : " need you") : ""]
                                 .filter(function(x) { return x }).join(", ").replace(/^$/, "Nothing running") + " · Show cards"
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                }
                MouseArea { id: scm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: deck.save({ clean: false }, undefined, false) }
            }
        }
        Rectangle {
            id: cleanBox
            anchors.horizontalCenter: parent.horizontalCenter
            y: clock.y + clock.height + Math.max(24, deck.height * 0.05)
            width: Math.min(640, parent.width - 60); height: 60
            radius: app.th.cardRadius; color: app.th.card; border.width: 2; border.color: app.th.primary
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 8; spacing: 10
                Ico { name: "search"; ink: app.th.muted }
                TextField {
                    id: cleanAsk
                    Layout.fillWidth: true; Layout.fillHeight: true
                    placeholderText: app.frozen ? "AI is stopped. Press Resume all to send requests." : "Ask, or say what to open"
                    placeholderTextColor: app.th.muted; color: app.th.text
                    font.family: app.th.font; font.pixelSize: app.fs(15)
                    background: Item {}
                    Accessible.name: "Ask, or say what to open"
                    Keys.onPressed: (e) => { if (cleanList.key(e)) e.accepted = true }
                    onAccepted: { if (cleanList.enter()) return; app.ask(text); text = "" }
                }
                Rectangle {
                    width: 44; height: 44; radius: app.th.radius; color: app.th.primary
                    Accessible.role: Accessible.Button; Accessible.name: "Send"
                    Ico { anchors.centerIn: parent; name: "chev"; ink: app.th.inkAccent; lw: 2.6 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { if (cleanList.enter()) return; app.ask(cleanAsk.text); cleanAsk.text = "" } }
                }
            }
        }
        QuickSuggest {
            id: cleanList
            field: cleanAsk; below: true
            on: deck.visible && deck.clean
            demo: deck.clean ? app.quickDemo : ""
            anchors.top: cleanBox.bottom; anchors.topMargin: 8
            anchors.horizontalCenter: cleanBox.horizontalCenter
            width: cleanBox.width
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: cleanBox.y + cleanBox.height + 28; spacing: 18
            Repeater {
                model: deck.pinApps
                delegate: Column {
                    width: 76; spacing: 6
                    Accessible.role: Accessible.Button; Accessible.name: "Open " + modelData.name
                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter; width: 54; height: 54; radius: app.th.helm || app.th.hud ? 4 : 14
                        color: am.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.th.line
                        LineIcon { anchors.centerIn: parent; width: 26; height: 26; name: modelData.icon; ink: app.th.primary }
                        MouseArea { id: am; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: deck.openApp(modelData) }
                    }
                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight; text: modelData.name
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: deck.onWall }
                }
            }
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 18
            width: Math.min(implicitWidth, parent.width - 40); elide: Text.ElideRight
            text: "Super: menu and search   ·   Super+D: show or hide the Deck cards"
            font.family: app.th.font; font.pixelSize: app.fs(13); color: deck.onWallMuted
        }
    }

    // ================================================================ wallpaper picker
    property var pics: []
    property bool picsOpen: false
    T.Popup {
        id: picker
        parent: T.Overlay.overlay
        readonly property point at: { var dep = [deck.width, deck.height, deck.clean, opened]; return wallBtn.mapToItem(null, 0, 0) }
        x: Math.max(8, (deck.clean ? deck.mapToItem(null, deck.width, 0).x - 20 : at.x + wallBtn.width) - width)
        y: (deck.clean ? deck.mapToItem(null, 0, 0).y + 12 : at.y) + 46
        width: Math.min(400, deck.width - 30); padding: 16
        implicitHeight: contentItem.implicitHeight + topPadding + bottomPadding
        closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutside
        onClosed: deck.picsOpen = false
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line
                                Rectangle { z: -1; anchors.fill: parent; anchors.topMargin: 10; anchors.bottomMargin: -14; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) } }
        contentItem: ColumnLayout {
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: deck.picsOpen ? "Pick your picture" : "Deck wallpaper"
                       font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold; color: app.th.text }
                XBtn { width: 28; height: 28; tip: "Close"; onClicked: picker.close() }
            }
            Text { Layout.fillWidth: true; Layout.topMargin: -8; wrapMode: Text.WordWrap
                   text: deck.picsOpen ? "From your Pictures, Downloads and Desktop folders. A copy is kept in Agent-OS's data folder, so it stays after updates."
                                       : "For the Deck page only. Home and Dashboard keep the standard look. Colours follow your theme."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            GridLayout {
                visible: !deck.picsOpen
                Layout.fillWidth: true; columns: 3; columnSpacing: 10; rowSpacing: 10
                Repeater {
                    model: [["calm", "Calm"], ["plain", "Plain"], ["horizon", "Horizon"], ["dots", "Soft dots"], ["grid", "Grid (v0.5)"], ["picture", "Your picture"]]
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; Layout.preferredWidth: 1; spacing: 4
                        readonly property bool on: (deck.onPicture ? "picture" : deck.ds.wall) === modelData[0]
                        Accessible.role: Accessible.RadioButton; Accessible.name: modelData[1]; Accessible.checked: on
                        Rectangle {
                            Layout.fillWidth: true; Layout.preferredHeight: 62; radius: app.th.radius; clip: true
                            color: app.th.soft; border.width: parent.on ? 2 : 1; border.color: parent.on ? app.th.primary : app.th.line
                            Wall { anchors.fill: parent; anchors.margins: 1; kind: modelData[0] === "picture" ? "calm" : modelData[0]; visible: modelData[0] !== "picture" || !deck.ds.picture_url }
                            Image { anchors.fill: parent; anchors.margins: 1; visible: modelData[0] === "picture" && deck.ds.picture_url !== ""
                                    source: visible ? deck.ds.picture_url : ""; fillMode: Image.PreserveAspectCrop; sourceSize.width: 240; asynchronous: true }
                            Text { visible: modelData[0] === "picture" && !deck.ds.picture_url; anchors.centerIn: parent; text: "+ Pick"
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.primary }
                            Rectangle { visible: parent.parent.on; x: parent.width - 22; y: 4; width: 18; height: 18; radius: 9; color: app.th.primary
                                        Text { anchors.centerIn: parent; text: "✓"; font.pixelSize: 11; font.bold: true; color: app.th.inkAccent } }
                            MouseArea {
                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (modelData[0] === "picture" && !deck.ds.picture_url) { deck.openPics(); return }
                                    deck.save({ wall: modelData[0] }, undefined, true)
                                }
                            }
                        }
                        Text { text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: parent.on ? Font.Bold : Font.Normal; color: app.th.text }
                    }
                }
            }
            Text { visible: !deck.picsOpen && !!deck.ds.picture_url; text: "Pick another picture"; font.family: app.th.font; font.pixelSize: app.fs(12); font.underline: true; color: app.th.primary
                   MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: deck.openPics() } }
            // Clean layout switch
            Rectangle {
                visible: !deck.picsOpen
                Layout.fillWidth: true; Layout.preferredHeight: crow.implicitHeight + 20; radius: app.th.radius; color: app.th.soft; border.width: 1; border.color: app.th.line
                Accessible.role: Accessible.CheckBox; Accessible.name: "Clean Deck layout"; Accessible.checked: deck.clean
                RowLayout {
                    id: crow; x: 12; y: 10; width: parent.width - 24; spacing: 12
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Text { text: "Clean Deck layout"; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: "Hide the Deck cards. Show only the clock, the request box and your apps. Super+D brings the cards back."
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                    Rectangle {
                        width: 40; height: 22; radius: 11; color: deck.clean ? app.th.primary : app.th.line
                        Rectangle { y: 3; x: deck.clean ? 21 : 3; width: 16; height: 16; radius: 8; color: "#ffffff"
                                    Behavior on x { enabled: app.motion; NumberAnimation { duration: 150 } } }
                    }
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: deck.save({ clean: !deck.clean }, undefined, false) }
            }
            // your pictures
            GridLayout {
                visible: deck.picsOpen && deck.pics.length > 0
                Layout.fillWidth: true; columns: 3; columnSpacing: 8; rowSpacing: 8
                Repeater {
                    model: deck.picsOpen ? deck.pics.slice(0, 9) : []
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; Layout.preferredWidth: 1; spacing: 2
                        Accessible.role: Accessible.Button; Accessible.name: "Use " + modelData.name
                        Rectangle {
                            Layout.fillWidth: true; Layout.preferredHeight: 62; radius: app.th.radius; clip: true; color: app.th.soft
                            border.width: pm.containsMouse ? 2 : 1; border.color: pm.containsMouse ? app.th.primary : app.th.line
                            Image { anchors.fill: parent; anchors.margins: 1; source: "file://" + modelData.path; fillMode: Image.PreserveAspectCrop
                                    sourceSize.width: 200; asynchronous: true }
                            MouseArea { id: pm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: deck.usePicture(modelData) }
                        }
                        Text { Layout.fillWidth: true; text: modelData.name; elide: Text.ElideMiddle; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                    }
                }
            }
            Text { visible: deck.picsOpen && deck.pics.length === 0; Layout.fillWidth: true; wrapMode: Text.WordWrap
                   text: "No pictures in Pictures, Downloads or Desktop yet. Save a PNG, JPEG or WebP there and it shows up here."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            Btn { visible: deck.picsOpen; text: "Back"; onClicked: deck.picsOpen = false }
        }
    }
    function openPics() {
        picsOpen = true
        app.api("GET", "/api/deck/pictures", null, function(o, code) { deck.pics = code === 200 && o ? (o.pictures || []) : [] })
    }
    function usePicture(p) {
        var before = copy(ds)
        app.api("POST", "/api/deck/picture", { path: p.path }, function(o, code) {
            if (code !== 200 || !o) return
            deck.prevDs = before; deck.ds = o; deck.picsOpen = false
            deck.toast = "Wallpaper set to " + p.name; toastTimer.restart()
        })
    }

    // ================================================================ snapshot hooks (tests)
    Connections {
        target: app
        function onDeckDemoChanged() {
            var d = app.deckDemo
            if (d === "picker") picker.open()
            else if (d === "pics") { picker.open(); deck.openPics() }
            else if (d.indexOf("cleanq-") === 0) { deck.ds = (function() { var n = deck.copy(deck.ds); n.clean = true; return n })()
                                                   app.quickDemo = d.substring(7).replace(/_/g, " "); cleanAsk.text = app.quickDemo }
            else if (d === "clean") deck.ds = (function() { var n = deck.copy(deck.ds); n.clean = true; return n })()
            else if (d.indexOf("search-") === 0) { deck.q = d.substring(7).replace(/_/g, " "); searchBox.text = deck.q }
            else if (d.indexOf("chip-") === 0) deck.chip = d.substring(5)
            else if (d.indexOf("front-") === 0) deck.front = parseInt(d.substring(6)) || 0
            else if (d === "arrange") deck.ds = (function() { var n = deck.copy(deck.ds); n.mode = "arrange"; return n })()
            else if (d === "tidy") { deck.ds = (function() { var n = deck.copy(deck.ds); n.mode = "arrange"; return n })(); deck.tidy(); deck.addNote(); deck.editId = "" }
            else if (d === "closed") { if (deck.allIds.length > 1) deck.hide(deck.allIds[1]) }
            else if (d.indexOf("wall-") === 0) deck.ds = (function() { var n = deck.copy(deck.ds); n.wall = d.substring(5); return n })()
        }
    }

    // v0.6: the Writer draft or summary you started from the request box
    WriterPanel {
        id: writerPanel
        anchors.right: parent.right; anchors.rightMargin: 24
        y: deck.clean ? 24 : 72
        width: Math.min(360, Math.max(300, deck.width * 0.4))
        compact: deck.height < 640 || deck.width < 1000
        visible: !!w && deck.visible && !deck.arrange
    }
}
