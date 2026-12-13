import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T
import "taskwords.js" as Words
import "askwords.js" as AskWords

// Agent-OS desk: the shell. Talks to aiosd on 127.0.0.1:7700.
ApplicationWindow {
    id: app
    title: "Agent-OS"
    width: 1280; height: 800
    visible: true
    color: th.bg

    property string base: "http://127.0.0.1:7700"
    property var st: ({ tasks: [], pending: [], grants: [], downloads: [], model: {}, models: [], load: {}, net: {}, cloud: { providers: [] } })
    property bool online: false
    property string page: "desk"
    property string settingsTab: "network"
    property string home: st.home || "/home/aios"
    property bool welcomeDismissed: false
    property bool motion: st.motion !== false
    property string themeName: st.theme || "default"
    property string toast: ""
    property string detailId: ""
    property var wins: []
    property bool fanOpen: false
    onFanOpenChanged: if (fanOpen) fan.at = stackBtn.mapToItem(shell, 0, 0)
    property var minimized: wins.filter(function(w) { return w.minimized })
    readonly property string taskIds: (st.tasks || []).map(function(t) { return t.id }).join(",")
    readonly property int liveCount: (st.tasks || []).filter(function(t) { return ["queued", "thinking", "running", "needs_you"].indexOf(t.status) >= 0 }).length
    function taskById(id) {
        var ts = st.tasks || []
        for (var i = 0; i < ts.length; i++) if (ts[i].id === id) return ts[i]
        return ({})
    }
    readonly property var pages: [["desk", "Desk"], ["calendar", "Calendar"], ["files", "Files"], ["apps", "Apps"],
                                  ["memory", "Memory"], ["models", "Models"], ["access", "Access"], ["actions", "Action log"], ["skills", "Skills"],
                                  ["tools", "Tools and connections"], ["browser", "Light browser"], ["settings", "Settings"]]

    // ------------------------------------------------------------------ the desk's three views
    // Dashboard (home), Deck and Map show the same tasks. The choice is kept in settings (desk_view).
    property string viewPick: ""
    readonly property string deskView: {
        if (viewPick) return viewPick
        var v = st.desk_view || ""
        return ["dashboard", "deck", "map"].indexOf(v) >= 0 ? v : "dashboard"
    }
    function setView(v) {
        viewPick = v; page = "desk"; agentMenu.close()
        api("POST", "/api/settings", { desk_view: v })
    }
    property string mapPick: ""         // the task picked on the map
    property bool dashEdit: false       // the dashboard's Edit tiles mode
    property string useFrom: ""         // the request box starts a task that uses this task's result
    readonly property int needCount: Math.max(st.needs_you || 0, (st.pending || []).length)
    function showOnMap(id) { mapPick = id || ""; setView("map") }
    function useResult(id) { useFrom = id; quick.forceActiveFocus() }
    function fillBox(text) { quick.text = text; quick.forceActiveFocus() }
    function pin(id, on) { api("POST", "/api/tasks/" + id + "/settings", { pinned: on }, function() { refresh() }) }
    function runNow(t) {       // a repeating task runs again now with its own request
        api("POST", "/api/tasks/" + t.id + "/run", {}, function() { refresh() })
    }
    function openNeeds() { needMenu.open() }

    // Words for a task's state, as the desk shows it
    function stateKey(t) {
        var s = t.state || ""
        if (s === "needs_you") return "needs"
        if (s === "failed" || s === "stopped") return "stopped"
        if (s === "working") return "working"
        if (s === "queued") return "queued"
        if (s === "scheduled" || ((t.ttype === "recurring" || t.schedule || t.trigger) && s !== "done" && s !== "ready")) return "later"
        return "done"
    }
    function stateName(t) {
        if (t.paused) return "Paused"
        return ({ needs: "Needs you", stopped: t.state === "failed" ? "Didn't finish" : "Stopped", working: "Working",
                  queued: "Up next", later: (t.schedule && t.schedule.every === "once" ? "Reminder" : "Repeats"), done: t.state === "done" ? "Done" : "Ready for you" })[stateKey(t)]
    }
    function stateColor(t) {
        if (t.paused) return th.muted
        return ({ needs: th.amber, stopped: t.state === "failed" ? th.danger : th.muted, working: th.accent,
                  queued: th.muted, later: th.muted, done: th.good })[stateKey(t)]
    }
    function repeats(t) { return !!(t.schedule || t.trigger) || t.ttype === "recurring" }
    function everyWord(t) { return Words.everyShort(t.schedule, t.trigger) }     // short: Hourly, Daily...
    function schedText(t) { return Words.everyLong(t.schedule, t.trigger, home) }  // long: Every day at 07:00
    function kindWord(t) { return Words.kindOf(t) }                                 // One-off, Project, Repeats
    function when(ts) {         // 07:00 today, Mon 07:00 on another day
        if (!ts) return ""
        var d = new Date(ts * 1000), n = new Date()
        if (d.toDateString() === n.toDateString()) return Qt.formatTime(d, "hh:mm")
        var tm = new Date(n.getTime() + 86400000)
        if (d.toDateString() === tm.toDateString()) return "tomorrow " + Qt.formatTime(d, "hh:mm")
        return Qt.formatDateTime(d, "ddd hh:mm")
    }
    function plain(md) {        // markdown to plain lines
        return String(md || "").split("\n").map(function(l) {
            return l.replace(/^\s*(#+|[-*+]|\d+[.)])\s+/, "").replace(/\*\*|__|`/g, "").replace(/^\s*::\w+.*$/, "").trim()
        }).filter(function(l) { return l.length > 0 })
    }
    function firstLine(md) { var l = plain(md); return l.length ? l[0] : "" }
    // A notice's text as one clean line: no Markdown, no "Needs you:" (the dot and the heading say it), ~ for home
    function noticeLine(n) {
        var l = firstLine(String(n.text || "")).replace(/^Needs you:\s*/i, "").split(home).join("~").replace(/\s+/g, " ").trim()
        return l ? l.charAt(0).toUpperCase() + l.slice(1) : ""
    }
    function shortTitle(t) { var s = t.title || ""; return s.length > 34 ? s.substring(0, 32) + "…" : s }

    // Text size: the sizes in these files are drawn for 13 px body text; fs() scales them
    // so body text is the chosen point size (11 pt by default = 14.7 px at 96 dpi).
    readonly property int textPt: (app.st && app.st.text_pt) ? app.st.text_pt : 11
    readonly property real fontScale: textPt * 96 / 72 / 13
    function fs(n) { return Math.max(8, Math.round(n * fontScale)) }

    // ------------------------------------------------------------------ theme
    property QtObject th: QtObject {
        readonly property bool hud: app.themeName === "hud"
        readonly property bool helm: app.themeName === "helm"
        readonly property bool caps: hud || helm          // labels in capitals
        readonly property bool dark: hud || helm
        readonly property string font: "Ubuntu Sans"
        readonly property string mono: "Ubuntu Sans Mono"
        // Helm palette: warm black, amber, teal, rust, steel blue, olive
        readonly property color c1: "#D4A84B"
        readonly property color c2: "#3FA7A0"
        readonly property color c3: "#C9553D"
        readonly property color c4: "#6F8FB8"
        readonly property color c5: "#9FB06A"
        readonly property var blocks: [c1, c2, c5, c4, c3]
        readonly property color bg: hud ? "#05090f" : helm ? "#0A0908" : "#ebe8e2"
        readonly property color card: hud ? "#0a1622" : helm ? "#15120F" : "#ffffff"
        readonly property color cardLine: hud ? "#1f6f8b" : helm ? Qt.rgba(0.91, 0.80, 0.65, 0.18) : "#dcd7ce"
        readonly property color line: hud ? "#1d4d61" : helm ? Qt.rgba(0.91, 0.80, 0.65, 0.18) : "#d6d1c7"
        readonly property color soft: helm ? Qt.rgba(0.91, 0.80, 0.65, 0.08) : hud ? "#0c1c2a" : "#f3f0ea"
        readonly property color text: hud ? "#d4f4ff" : helm ? "#F3E8D8" : "#1f1d1a"
        readonly property color muted: hud ? "#6fa8bd" : helm ? "#B4A58F" : "#6b665e"
        readonly property color accent: hud ? "#33d6ff" : helm ? c2 : "#2d5be3"
        readonly property color primary: helm ? c1 : accent
        readonly property color inkAccent: hud ? "#041018" : helm ? "#120E0A" : "#ffffff"
        readonly property color amber: hud ? "#ffb020" : helm ? "#E8A048" : "#e09a12"
        readonly property color amberSoft: hud ? "#241a06" : helm ? "#1E1710" : "#fff4da"
        readonly property color amberText: hud ? "#ffcf6e" : helm ? "#FFDDB0" : "#8a5a00"
        readonly property color inkAmber: helm ? "#120E0A" : "#1f1400"
        readonly property color danger: hud ? "#ff5a6e" : helm ? "#D2614A" : "#c8384a"
        readonly property color good: hud ? "#4dffb0" : helm ? "#9FB86A" : "#2f8f57"
        readonly property color button: hud ? "#0e2232" : helm ? "#1C1814" : "#f6f4f0"
        readonly property color hover: hud ? "#143247" : helm ? "#2A241D" : "#ece8e1"
        readonly property color rail: hud ? "#07111b" : helm ? "#0A0908" : "#e2ded6"
        readonly property color codeBg: hud ? "#06101a" : helm ? "#0F0D0B" : "#f3f0ea"
        readonly property color topBar: hud ? "#07131e" : helm ? "#000000" : "#f7f5f1"
        readonly property int radius: hud ? 2 : helm ? 4 : 8
        readonly property int cardRadius: hud ? 2 : helm ? 4 : 12
        // colours for calendar events and charts
        readonly property var series: helm ? [c2, c1, c4, c5, c3, "#B98BD0"] : hud ? ["#33d6ff", "#ffb020", "#4dffb0", "#ff5a6e", "#b48cff", "#e0e0e0"]
                                                                       : ["#2d5be3", "#e09a12", "#2f8f57", "#c8384a", "#7b4bd6", "#5f6b7a"]
        function up(s) { return caps ? String(s).toUpperCase() : s }
    }

    // ------------------------------------------------------------------ API
    // The service's key for this boot is in a file only this user can read (the launcher names it).
    // It changes when the service restarts, so a refused call reads the file again and tries once more.
    property string tokenFile: ""
    property string token: ""
    function loadToken() {
        if (!tokenFile) return
        var r = new XMLHttpRequest()
        try { r.open("GET", "file://" + tokenFile, false); r.send(null); token = String(r.responseText || "").trim() } catch (e) { token = "" }
    }
    function api(method, path, body, cb, again) {
        var x = new XMLHttpRequest()
        x.onreadystatechange = function() {
            if (x.readyState !== XMLHttpRequest.DONE) return
            if (x.status === 401 && !again && tokenFile) { loadToken(); api(method, path, body, cb, true); return }
            var obj = null
            try { obj = JSON.parse(x.responseText) } catch (e) {}
            if (x.status >= 400 && obj && obj.error && x.status !== 409) app.say(obj.error)
            if (cb) cb(obj, x.status)
        }
        x.open(method, base + path)
        x.setRequestHeader("Content-Type", "application/json")
        if (token) x.setRequestHeader("X-AIOS-Token", token)
        x.send(body === undefined || body === null ? null : JSON.stringify(body))
    }
    function refresh() {
        api("GET", "/api/state", null, function(o, code) {
            app.online = (code === 200 && o !== null)
            if (app.online) { app.st = o; app.checkNotices() }
        })
    }
    // Notices: a small card at the top right for each new one; the bell keeps the list.
    property var noteToasts: []
    property var noteShown: null        // ids already shown; null until the first refresh
    function checkNotices() {
        var ns = st.notices || []
        if (noteShown === null) { var s0 = {}; ns.forEach(function(n) { s0[n.id] = true }); noteShown = s0; return }
        var add = ns.filter(function(n) { return !n.seen && !noteShown[n.id] })
        if (!add.length) return
        var s = noteShown; add.forEach(function(n) { s[n.id] = true }); noteShown = s
        noteToasts = add.slice(0, 3).map(function(n) { return { n: n, until: Date.now() + (n.kind === "reminder" ? 86400000 : 8000) } }).concat(noteToasts).slice(0, 3)
    }
    function dropToast(id) { noteToasts = noteToasts.filter(function(x) { return x.n.id !== id }) }
    Timer { interval: 1000; running: app.noteToasts.length > 0; repeat: true
            onTriggered: app.noteToasts = app.noteToasts.filter(function(x) { return x.until > Date.now() }) }
    function refreshWindows() {
        api("GET", "/api/windows", null, function(o, code) { if (code === 200 && o) app.wins = o.windows || [] })
    }
    function ask(text, files) {
        text = text.trim()
        if (!text) return
        var b = { prompt: text, files: files || [] }
        if (useFrom) { b.uses = [{ id: useFrom, reruns: false }]; useFrom = "" }
        api("POST", "/api/tasks", b, function() { refresh() })
        page = "desk"
    }
    function decide(taskId, reqId, decision, answer) {
        var b = { request: reqId, decision: decision }
        if (answer) b.answer = answer
        api("POST", "/api/tasks/" + taskId + "/decide", b, function() { refresh() })
    }
    function setTheme(name) {
        api("POST", "/api/settings", { theme: name }, function() { refresh() })
        themeName = name
    }
    function openDetails(id) { detailId = id; detailPop.open() }
    function openSettings(tab) { settingsTab = tab; page = "settings" }
    function power(action) {
        if (action === "lock") { api("POST", "/api/power", { action: "lock" }); return }
        powerAsk.action = action; powerAsk.open()
    }
    function evColor(kind) {
        var m = { you: 0, ai: 1, google: 2, microsoft: 3, "import": 4, planned: 5 }
        return th.series[m[kind] !== undefined ? m[kind] : 5]
    }
    function say(msg) { toast = msg; toastTimer.restart() }
    function human(n) {
        var u = ["B", "KB", "MB", "GB", "TB"], i = 0
        while (n >= 1024 && i < 4) { n /= 1024; i++ }
        return (i ? n.toFixed(1) : n) + " " + u[i]
    }
    function dur(s) {
        s = Math.max(0, Math.round(s || 0))
        if (s < 60) return s + "s"
        if (s < 3600) return Math.floor(s / 60) + "m " + (s % 60 < 10 ? "0" : "") + (s % 60) + "s"
        return Math.floor(s / 3600) + "h " + Math.floor((s % 3600) / 60) + "m"
    }
    function hm(ts) { return ts ? Qt.formatTime(new Date(ts * 1000), "hh:mm") : "" }
    function statusText(t) {
        if (t.paused) return "Paused"
        if (t.waiting === "model") return "Waiting"
        return ({queued: "Queued", thinking: "Thinking", running: "Working", needs_you: "Needs you",
                 done: "Done", failed: "Didn't finish", stopped: "Stopped"})[t.status] || t.status || ""
    }
    function statusColor(t) {
        if (t.paused) return th.muted
        var s = t.status
        if (s === "needs_you") return th.amber
        if (s === "done") return th.good
        if (s === "failed") return th.danger
        if (s === "stopped" || s === "queued") return th.muted
        return th.accent
    }
    function timeLine(t) {
        var s = t.status
        if (s === "queued") return "Queued at " + hm(t.created) + (t.ahead ? " · " + t.ahead + " ahead" : " · next")
        if (["done", "failed", "stopped"].indexOf(s) >= 0)
            return (t.started ? "Took " + dur(t.elapsed) + " · " : "") + (s === "done" ? "finished " : "ended ") + hm(t.finished)
        var line = "Started " + hm(t.started) + " · " + dur(t.elapsed)
        if (t.paused) return line + " so far, paused"
        if (s === "needs_you") return line + " · waiting for you"
        if (t.waiting === "model") return line + " · waiting for the model" + (t.ahead ? " (" + t.ahead + " ahead)" : "")
        return line
    }
    function kindName(k) {
        return ({ "file.read": "read", "file.list": "open folder", "file.write": "write", "command.run": "run",
                  "app.install": "install", "disk.format": "erase disk", "web.read": "read web", "web.search": "search web", "skill.save": "save skill", "weather.read": "weather", "calendar.read": "calendar",
                  "calendar.add": "add event", "calendar.move": "move event", "connector.read": "read service",
                  "gpu.install": "install driver", "disk.install": "install OS", "cloud.send": "send to cloud" })[k] || k
    }
    function askLine(p) { return AskWords.line(p, home) }
    function appColor(id) {
        var h = 0; id = String(id || "")
        for (var i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) % 997
        return ["#2d5be3", "#3fa7a0", "#c9553d", "#6f8fb8", "#d4a84b", "#7b4bd6", "#2f8f57"][h % 7]
    }
    function appLetter(w) {
        var n = String(w.app || w.title || "?").split(".").pop()
        return n.charAt(0).toUpperCase()
    }
    function cloudProvider(id) {
        var ps = (st.cloud || {}).providers || []
        for (var i = 0; i < ps.length; i++) if (ps[i].id === id) return ps[i]
        return null
    }
    function modelLabel() {
        var c = st.cloud || {}
        if (c.active) { var p = cloudProvider(c.active); return (p ? p.name.split(" (")[0] : c.active) + " " + (p ? p.model : "") }
        if (!online) return "AI service starting"
        var m = st.model || {}
        return m.status === "ready" ? m.name : m.status === "loading" ? "Loading " + m.name : m.status === "error" ? "Model error" : "No model"
    }

    Timer { interval: 700; running: true; repeat: true; triggeredOnStart: true; onTriggered: app.refresh() }
    Timer { interval: 2000; running: app.online; repeat: true; triggeredOnStart: true; onTriggered: app.refreshWindows() }
    Timer { id: toastTimer; interval: 5000; onTriggered: app.toast = "" }

    // Test hook: qml main.qml -- --snapshot=/path.png:delayMs[:page[:theme[:open]]]
    // open: menu | power | model (the status panel) | wifi | fan | details | power-ask
    //       needs | bell | toast | edit (dashboard tiles) | pick (map: a task that uses another) | use (box uses a result)
    //       sandbox-ask (Settings: turn the sandbox off?) | type-<words> (the request box holds these words)
    Component.onCompleted: {
        var a = Qt.application.arguments
        for (var i = 0; i < a.length; i++) {
            if (a[i].indexOf("--snapshot=") === 0) {
                var parts = a[i].substring(11).split(":")
                snap.path = parts[0]; snap.interval = parseInt(parts[1] || "3000")
                if (parts[2]) { var pg = parts[2].split("/"); app.page = pg[0]; if (pg[1]) { if (pg[0] === "desk") app.viewPick = pg[1]; else app.settingsTab = pg[1] } }
                if (parts[3]) app.themeName = parts[3]
                snap.open = parts[4] || ""
                snap.start(); opener.start()
            }
            if (a[i] === "--maximize") app.visibility = Window.Maximized
            if (a[i].indexOf("--api=") === 0) app.base = a[i].substring(6)   // tests: another service port
            if (a[i].indexOf("--token-file=") === 0) { app.tokenFile = a[i].substring(13); app.loadToken() }
        }
    }
    Timer {
        id: opener
        interval: Math.max(200, snap.interval - 900)
        onTriggered: {
            var o = snap.open
            if (o === "menu") agentMenu.open()
            else if (o === "power") powerMenu.open()
            else if (o === "model") modelMenu.open()
            else if (o === "wifi") wifiMenu.open()
            else if (o === "fan") app.fanOpen = true
            else if (o === "fan-demo") {   // test pictures only: three made-up windows
                app.minimized = [{ app: "firefox", title: "Flight prices - Firefox" }, { app: "libreoffice", title: "Q3 report.odt - LibreOffice Writer" }, { app: "foot", title: "Terminal" }]
                app.fanOpen = true
            }
            else if (o === "power-ask") app.power("shutdown")
            else if (o === "help") helpPop.open()
            else if (o === "wizard") skillsPage.openWizard()
            else if (o.indexOf("wizard-") === 0) skillsPage.openWizard(parseInt(o.substring(7)))
            else if (o === "add-mcp") toolsPage.openAdd("mcp")
            else if (o === "sandbox-ask") settingsPage.askSandboxOff()
            else if (o.indexOf("type-") === 0) app.fillBox(o.substring(5).replace(/_/g, " "))   // type-<words, _ for space>: text in the request box
            else if (o === "add-api") toolsPage.openAdd("api")
            else if (o === "browse-demo") browserPage.demo()
            else if (o.indexOf("browse-") === 0) browserPage.go(o.substring(7))   // browse-<address>: open it (an error, on a test machine)
            else if (o.indexOf("mem-") === 0) {}   // handled by MemoryPage
            else if (o.indexOf("det-") === 0) {   // det-<words in title, _ for space>[~conv|task|did|load[~scroll y, or end]]
                var q = o.substring(4).split("~"), tl = app.st.tasks || []
                for (var k = 0; k < tl.length; k++) if (tl[k].title.indexOf(q[0].replace(/_/g, " ")) >= 0) { app.openDetails(tl[k].id); break }
                if (q[1] === "load") detailTab.showLoad = true
                else if (q[1]) detailTab.tab = q[1]
                if (q[2]) { detScroll.y = parseInt(q[2]) || 100000; detScroll.start() }   // ~<tab>~<y>: scrolled down
            }
            else if (o === "details") { var ts = app.st.tasks || []; if (ts.length) app.openDetails(ts[0].id) }
            else if (o === "needs") needMenu.open()
            else if (o === "bell") noteMenu.open()
            else if (o === "toast") { var nn = app.st.notices || []; if (nn.length) app.noteToasts = [{ n: nn[0], until: Date.now() + 60000 }] }
            else if (o === "edit") app.dashEdit = true
            else if (o === "pick" || o === "use") {
                var all = app.st.tasks || [], hit = all.filter(function(t) { return (t.uses || []).length > 0 })[0]
                var done = all.filter(function(t) { return !!t.last_result })[0]
                if (o === "pick" && hit) app.mapPick = hit.id
                if (o === "use" && done) app.useResult(done.id)
            }
        }
    }
    Timer { id: detScroll; property int y: 0; interval: 400; onTriggered: detailTab.scrollTo(y) }
    Timer {
        id: snap
        property string path: ""
        property string open: ""
        onTriggered: { var ok = (app.contentItem.parent || app.contentItem).grabToImage(function(r) { console.log("snapshot saved", r.saveToFile(snap.path)); Qt.quit() }); console.log("grab requested", ok) }
    }

    // ------------------------------------------------------------------ small parts
    component IconBtn: Rectangle {      // 40 px square button with a drawn icon
        id: ib
        property string icon: "wifi"    // wifi | wifi-off | wired | power | bell
        property color ink: app.th.text
        property string tip: ""
        property bool flat: false       // no frame until the pointer is on it
        signal clicked()
        width: 40; height: 40; radius: app.th.hud ? 2 : app.th.helm ? 4 : 10
        color: ima.containsMouse ? app.th.hover : flat ? "transparent" : app.th.button
        border.width: flat ? 0 : 1; border.color: app.th.line
        onInkChanged: icv.requestPaint()
        onIconChanged: icv.requestPaint()
        Canvas {
            id: icv; anchors.centerIn: parent; width: 22; height: 22
            onPaint: {
                var c = getContext("2d"); c.clearRect(0, 0, 22, 22)
                c.strokeStyle = ib.ink; c.fillStyle = ib.ink; c.lineWidth = 2; c.lineCap = "round"
                if (ib.icon === "power") {
                    c.beginPath(); c.arc(11, 12, 7, -Math.PI * 0.32, Math.PI * 1.32, false); c.stroke()
                    c.beginPath(); c.moveTo(11, 3); c.lineTo(11, 11); c.stroke()
                } else if (ib.icon === "bell") {
                    c.lineJoin = "round"
                    c.beginPath(); c.moveTo(5, 16); c.lineTo(17, 16); c.lineTo(15.5, 13.5); c.lineTo(15.5, 9.5)
                    c.arc(11, 9.5, 4.5, 0, Math.PI, true); c.lineTo(6.5, 13.5); c.closePath(); c.stroke()
                    c.beginPath(); c.arc(11, 18, 2, 0, Math.PI, false); c.stroke()
                } else if (ib.icon === "wired") {
                    c.strokeRect(4, 4, 14, 10); c.beginPath(); c.moveTo(8, 14); c.lineTo(8, 19); c.moveTo(14, 14); c.lineTo(14, 19); c.stroke()
                } else {
                    var off = ib.icon === "wifi-off"
                    c.globalAlpha = off ? 0.45 : 1
                    for (var i = 0; i < 3; i++) { c.beginPath(); c.arc(11, 18, 4 + i * 4.5, Math.PI * 1.22, Math.PI * 1.78, false); c.stroke() }
                    c.beginPath(); c.arc(11, 18, 1.6, 0, Math.PI * 2); c.fill()
                    if (off) { c.globalAlpha = 1; c.beginPath(); c.moveTo(4, 4); c.lineTo(18, 19); c.stroke() }
                }
            }
        }
        MouseArea { id: ima; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ib.clicked() }
        ToolTip.visible: ima.containsMouse && ib.tip !== ""; ToolTip.text: ib.tip; ToolTip.delay: 600
    }
    component MenuBox: Popup {          // a themed drop-down panel
        id: mb
        padding: 6
        modal: false; focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line
            Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 3; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.12) } }
    }
    component MenuRow: Rectangle {
        id: mr
        property string text: ""
        property string hint: ""
        property bool checked: false
        property bool danger: false
        property bool enabled2: true
        property color swatch: "transparent"
        signal clicked()
        Layout.fillWidth: true; implicitHeight: 34; implicitWidth: mrl.implicitWidth + 60
        radius: app.th.radius
        color: mra.containsMouse && enabled2 ? app.th.hover : "transparent"
        opacity: enabled2 ? 1 : 0.5
        RowLayout {
            id: mrl; anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 8
            Text { Layout.preferredWidth: 14; text: mr.checked ? "✓" : ""; font.pixelSize: app.fs(13); font.weight: Font.Bold; color: app.th.accent }
            Rectangle { visible: mr.swatch !== Qt.color("transparent"); width: 12; height: 12; radius: app.th.helm ? 0 : 3; color: mr.swatch }
            Text { Layout.fillWidth: true; text: mr.text; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(14)
                   font.weight: mr.checked ? Font.DemiBold : Font.Normal; color: mr.danger ? app.th.danger : app.th.text }
            Text { text: mr.hint; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }
        MouseArea { id: mra; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (mr.enabled2) mr.clicked() }
    }
    component MenuHead: Text {
        Layout.fillWidth: true; leftPadding: 10; topPadding: 6; bottomPadding: 2
        font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; font.letterSpacing: 0.8; color: app.th.muted
    }
    component MenuSep: Rectangle { Layout.fillWidth: true; Layout.topMargin: 4; Layout.bottomMargin: 4; implicitHeight: 1; color: app.th.line }
    component Switch2: Rectangle {      // on/off switch
        id: sw
        property bool on: false
        signal toggled()
        width: 44; height: 26; radius: 13
        color: on ? app.th.primary : app.th.line
        Rectangle { width: 20; height: 20; radius: 10; y: 3; x: sw.on ? 21 : 3; color: "#ffffff"
                    Behavior on x { enabled: app.motion; NumberAnimation { duration: 120 } } }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sw.toggled() }
    }

    // ------------------------------------------------------------------ the screen
    Item {
        id: shell
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: app.th.bg }
        Canvas {                        // HUD background grid
            anchors.fill: parent
            visible: app.th.hud
            onVisibleChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                var c = getContext("2d")
                c.clearRect(0, 0, width, height)
                c.strokeStyle = "rgba(51,214,255,0.07)"
                c.lineWidth = 1
                for (var x = 0; x < width; x += 32) { c.beginPath(); c.moveTo(x + 0.5, 0); c.lineTo(x + 0.5, height); c.stroke() }
                for (var y = 0; y < height; y += 32) { c.beginPath(); c.moveTo(0, y + 0.5); c.lineTo(width, y + 0.5); c.stroke() }
            }
        }

        // ---------------------------------------------------------------- top bar
        Rectangle {
            id: topbar
            width: parent.width; height: 56; z: 4
            color: app.th.topBar
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line; visible: !app.th.helm }
            Row {                       // Helm: the colour band under the top bar
                visible: app.th.helm
                anchors.top: parent.bottom; width: parent.width; height: 5
                Repeater {
                    model: [[0.18, app.th.c1], [0.12, app.th.c2], [0.32, app.th.c4], [0.38, app.th.c5]]
                    Rectangle { width: parent.width * modelData[0]; height: 5; color: modelData[1] }
                }
            }
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 12
                spacing: 8
                // The Agent-OS menu button
                Rectangle {
                    id: menuBtn
                    Layout.preferredHeight: 44; Layout.preferredWidth: mrow.implicitWidth + 24
                    radius: app.th.radius
                    color: agentMenu.visible ? app.th.hover : (mbma.containsMouse ? app.th.hover : "transparent")
                    Row {
                        id: mrow; anchors.centerIn: parent; spacing: 9
                        Rectangle {
                            width: 24; height: 24; radius: 12; anchors.verticalCenter: parent.verticalCenter
                            color: app.th.helm ? app.th.c1 : "transparent"; border.width: app.th.helm ? 0 : 3; border.color: app.th.accent
                            RotationAnimation on rotation { from: 0; to: 360; duration: 4000; loops: Animation.Infinite; running: app.th.hud && app.motion }
                            Rectangle { width: 8; height: 8; radius: 4; color: app.th.helm ? "#000000" : app.th.accent; anchors.centerIn: parent }
                        }
                        Text { text: app.th.helm ? "AGENT-OS" : "Agent-OS"; anchors.verticalCenter: parent.verticalCenter
                               font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 2 : 0; color: app.th.text }
                        Text { text: "▾"; font.pixelSize: app.fs(12); color: app.th.muted; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea { id: mbma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: agentMenu.open() }
                }
                // Dashboard | Deck | Map, next to the menu
                Rectangle {
                    id: viewSwitch
                    Layout.leftMargin: 4
                    implicitWidth: vrow.implicitWidth + 8; implicitHeight: 40
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 20
                    color: app.th.card; border.width: 1; border.color: app.th.line
                    Row {
                        id: vrow; anchors.centerIn: parent; spacing: 2
                        Repeater {
                            model: [["dashboard", "Dashboard"], ["deck", "Deck"], ["map", "Map"]]
                            delegate: Rectangle {
                                readonly property bool on: app.page === "desk" && app.deskView === modelData[0]
                                readonly property bool badge: modelData[0] === "deck" && app.needCount > 0 && !on
                                width: vl.implicitWidth + (badge ? vb.width + 6 : 0) + 28; height: 32
                                radius: app.th.hud ? 2 : app.th.helm ? 3 : 16
                                color: on ? app.th.primary : (vma.containsMouse ? app.th.hover : "transparent")
                                Text { id: vl; x: 14; anchors.verticalCenter: parent.verticalCenter
                                       text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                                       font.letterSpacing: app.th.caps ? 1 : 0; color: parent.on ? app.th.inkAccent : app.th.text }
                                Rectangle {
                                    id: vb; visible: parent.badge
                                    anchors.left: vl.right; anchors.leftMargin: 6; anchors.verticalCenter: parent.verticalCenter
                                    width: Math.max(18, vbt.implicitWidth + 10); height: 18; radius: app.th.helm ? 2 : 9; color: app.th.amber
                                    Text { id: vbt; anchors.centerIn: parent; text: app.needCount; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.inkAmber }
                                }
                                MouseArea { id: vma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.setView(modelData[0]) }
                            }
                        }
                    }
                }
                Item { Layout.fillWidth: true; Layout.minimumWidth: 8 }
                // One status pill: model, speed, access and load. Opens the status panel.
                Rectangle {
                    id: statusPill
                    readonly property int working: (app.st.tasks || []).filter(function(t) { return t.state === "working" && !t.paused }).length
                    readonly property string info: {
                        var p = [working ? working + " working" : "ready"]
                        if (app.st.model.tokens_per_sec && !(app.st.cloud || {}).active) p.push(app.st.model.tokens_per_sec + " tok/s")
                        if ((app.st.grants || []).length) p.push((app.st.grants || []).length + " access open")
                        p.push("CPU " + Math.round((app.st.load || {}).cpu || 0) + "%")
                        return p.join(" · ")
                    }
                    readonly property real modelW: Math.min(pmodel.implicitWidth, 190, Math.max(60, room - 60))
                    // what is left of the bar once everything else has its place
                    readonly property real room: topbar.width - 22 - 8 * (needPill.visible ? 9 : 8) - menuBtn.width - 4 - viewSwitch.width -
                                                 (needPill.visible ? needPill.width : 0) - 3 * 40 - clock.implicitWidth - 8 - 16
                    Layout.preferredHeight: 38
                    Layout.preferredWidth: Math.max(120, Math.min(470, room, 14 + 8 + 8 + modelW + 8 + pinfo.implicitWidth + 8 + 12 + 14))
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 19
                    color: modelMenu.visible ? app.th.soft : (spma.containsMouse ? app.th.hover : app.th.card)
                    border.width: 1; border.color: app.th.line
                    Rectangle { id: pdot; x: 14; anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: app.th.helm ? 0 : 4
                                color: !app.online ? app.th.muted : app.needCount ? app.th.amber : (app.st.model.status === "ready" || (app.st.cloud || {}).active) ? app.th.good : app.st.model.status === "loading" ? app.th.amber : app.th.muted }
                    Text { id: pmodel; x: 30; anchors.verticalCenter: parent.verticalCenter; width: statusPill.modelW
                           text: app.modelLabel(); elide: Text.ElideRight
                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                    Text { id: pinfo; anchors.left: pmodel.right; anchors.leftMargin: 8; anchors.right: parr.left; anchors.rightMargin: 8
                           anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight
                           text: statusPill.info; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Text { id: parr; anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                           text: "▾"; font.pixelSize: app.fs(11); color: app.th.muted }
                    MouseArea { id: spma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: modelMenu.open() }
                }
                Item { Layout.fillWidth: true; Layout.minimumWidth: 8 }
                // Needs you: only when something waits for you
                Rectangle {
                    id: needPill
                    visible: app.needCount > 0
                    Layout.preferredHeight: 38; Layout.preferredWidth: nprow.implicitWidth + 28
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 19
                    color: npma.containsMouse ? Qt.darker(app.th.amberSoft, 1.04) : app.th.amberSoft
                    border.width: 1; border.color: app.th.amber
                    Row {
                        id: nprow; anchors.centerIn: parent; spacing: 7
                        Rectangle { width: 8; height: 8; radius: app.th.helm ? 0 : 4; color: app.th.amber; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: app.th.up(app.needCount === 1 ? "1 needs you" : app.needCount + " need you"); anchors.verticalCenter: parent.verticalCenter
                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.amberText }
                    }
                    MouseArea { id: npma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: needMenu.open() }
                }
                // Notices
                IconBtn {
                    id: bellBtn
                    icon: "bell"; flat: true; tip: "Notices"
                    onClicked: noteMenu.open()
                    Rectangle {
                        visible: (app.st.unseen || 0) > 0
                        x: parent.width - 16; y: 2; width: Math.max(16, ubt.implicitWidth + 8); height: 16; radius: app.th.helm ? 2 : 8; color: app.th.primary
                        Text { id: ubt; anchors.centerIn: parent; text: app.st.unseen || 0; font.family: app.th.font; font.pixelSize: app.fs(10); font.weight: Font.Bold; color: app.th.inkAccent }
                    }
                }
                IconBtn {
                    id: wifiBtn
                    icon: (app.st.net || {}).wifi ? "wifi" : (app.st.net || {}).wired ? "wired" : "wifi-off"
                    tip: (app.st.net || {}).wifi ? "Wi-Fi: " + app.st.net.wifi : (app.st.net || {}).wired ? "Wired network" : "Offline"
                    flat: true
                    onClicked: wifiMenu.open()
                }
                Text {
                    id: clock
                    Layout.leftMargin: 4; Layout.rightMargin: 4
                    font.family: app.th.hud ? app.th.mono : app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold
                    color: app.th.helm ? app.th.c1 : app.th.text
                    Timer { interval: 1000; running: true; repeat: true; triggeredOnStart: true
                            onTriggered: clock.text = Qt.formatDateTime(new Date(), "ddd hh:mm") }
                }
                IconBtn { id: powerBtn; icon: "power"; tip: "Power"; flat: true; onClicked: powerMenu.open() }
            }
        }

        // ---------------------------------------------------------------- pages
        Item {
            anchors.top: topbar.bottom; anchors.topMargin: app.th.helm ? 5 : 0
            anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.bottomMargin: app.page === "desk" ? 0 : 92
            DeskPage { anchors.fill: parent; visible: app.page === "desk" }
            CalendarPage { anchors.fill: parent; visible: app.page === "calendar" }
            FilesPage { anchors.fill: parent; visible: app.page === "files" }
            AppsPage { anchors.fill: parent; visible: app.page === "apps" }
            MemoryPage { anchors.fill: parent; visible: app.page === "memory" }
            ModelsPage { anchors.fill: parent; visible: app.page === "models" }
            AccessPage { anchors.fill: parent; visible: app.page === "access" }
            SettingsPage { id: settingsPage; anchors.fill: parent; visible: app.page === "settings" }
            SkillsPage    { id: skillsPage;    anchors.fill: parent; visible: app.page === "skills" }
            ToolsPage     { id: toolsPage;     anchors.fill: parent; visible: app.page === "tools" }
            ActionLogPage { id: actionLogPage; anchors.fill: parent; visible: app.page === "actions" }
            BrowserPage   { id: browserPage;   anchors.fill: parent; visible: app.page === "browser" }
        }

        // ---------------------------------------------------------------- request box, bottom centre
        // The request box sits in the middle of the free space: right of the dashboard's task list,
        // left of the map's side panel.
        readonly property int boxPadL: app.page === "desk" && app.deskView === "dashboard" && width >= 900 ? 300 : 0
        readonly property int boxPadR: app.page === "desk" && app.deskView === "map" && width >= 900 ? 400 : 0
        Rectangle {
            anchors.bottom: parent.bottom; x: shell.boxPadL; width: parent.width - shell.boxPadL - shell.boxPadR; height: 140
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(app.th.bg.r, app.th.bg.g, app.th.bg.b, 0) }
                GradientStop { position: 0.55; color: app.th.bg }
            }
        }
        // Under the request box: how often a request that starts like a repeat would run (the service decides).
        Text {
            id: repeatHint
            // Asked of the service a moment after typing stops, so the hint is the same reading the task will get.
            property string hint: ""
            visible: hint !== "" && quick.text.trim() !== ""
            anchors.top: bottomBar.bottom; anchors.topMargin: 2
            x: bottomBar.x + 22; width: bottomBar.width - 44
            text: hint; elide: Text.ElideRight; maximumLineCount: 1
            font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
        }
        Timer {
            id: hintTimer; interval: 350
            onTriggered: {
                var q = quick.text
                if (!q.trim()) { repeatHint.hint = ""; return }
                app.api("POST", "/api/schedule/hint", { text: q }, function(o, code) {
                    if (quick.text === q) repeatHint.hint = (code === 200 && o && o.hint) ? o.hint : ""
                })
            }
        }
        Connections { target: quick; function onTextChanged() { hintTimer.restart() } }
        ColumnLayout {
            id: bottomBar
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.horizontalCenterOffset: (shell.boxPadL - shell.boxPadR) / 2
            anchors.bottom: parent.bottom; anchors.bottomMargin: 20
            width: Math.min(784, parent.width - 40 - shell.boxPadL - shell.boxPadR)
            spacing: 10
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 56
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 28
                    color: app.th.card; border.width: 2; border.color: app.th.accent
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: app.useFrom ? 8 : 20; anchors.rightMargin: 6; spacing: 8
                        // "Uses: <task>": the new task gets that task's result
                        Rectangle {
                            visible: app.useFrom !== ""
                            Layout.preferredHeight: 38; Layout.preferredWidth: Math.min(260, ufr.implicitWidth + 24)
                            radius: app.th.hud ? 2 : app.th.helm ? 3 : 19
                            color: app.th.soft; border.width: 1; border.color: app.th.line
                            Row {
                                id: ufr; x: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                                Text { text: "Uses: " + app.shortTitle(app.taskById(app.useFrom)); font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                                       color: app.th.text; elide: Text.ElideRight; width: Math.min(implicitWidth, 200); anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "×"; font.pixelSize: app.fs(16); color: app.th.muted; anchors.verticalCenter: parent.verticalCenter }
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: app.useFrom = "" }
                            ToolTip.visible: false
                        }
                        TextField {
                            id: quick
                            Layout.fillWidth: true
                            placeholderText: app.useFrom ? "What should a new task do with this result?"
                                           : app.page !== "desk" ? "Ask or tell your computer what to do"
                                           : app.deskView === "map" ? "Ask, or say which result to build on"
                                           : app.deskView === "dashboard" ? "Ask, or set up a task that repeats" : "Ask or tell your computer what to do"
                            placeholderTextColor: app.th.muted
                            color: app.th.text
                            font.family: app.th.font; font.pixelSize: app.fs(16)
                            background: Item {}
                            onAccepted: { app.ask(text); text = "" }
                            focus: true
                        }
                        Rectangle {
                            Layout.preferredHeight: 44; Layout.preferredWidth: gol.implicitWidth + 40
                            radius: app.th.hud ? 2 : app.th.helm ? 4 : 22
                            color: goma.containsMouse ? Qt.darker(app.th.primary, 1.1) : app.th.primary
                            Text { id: gol; anchors.centerIn: parent; text: app.th.up("Go"); font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold
                                   font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.inkAccent }
                            MouseArea { id: goma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { app.ask(quick.text); quick.text = "" } }
                        }
                    }
                }
                // Minimized apps: a stack that fans out
                Rectangle {
                    id: stackBtn
                    Layout.preferredWidth: 56; Layout.preferredHeight: 56
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 28
                    color: app.fanOpen ? app.th.hover : app.th.card
                    border.width: 2; border.color: app.fanOpen ? app.th.accent : app.th.line
                    Repeater {
                        model: Math.min(3, app.minimized.length)
                        delegate: Rectangle {
                            readonly property var w: app.minimized[app.minimized.length - 1 - index] || null
                            x: 11 + index * 5; y: 17 - index * 5; width: 26; height: 26; radius: 7
                            rotation: -6 + index * 6
                            color: w ? app.appColor(w.app) : app.th.soft
                            border.width: 2; border.color: app.th.card
                            Text { anchors.centerIn: parent; text: parent.w ? app.appLetter(parent.w) : ""; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: "#ffffff" }
                        }
                    }
                    Rectangle {
                        visible: app.minimized.length > 0
                        x: parent.width - 13; y: -5; width: Math.max(18, bc.implicitWidth + 8); height: 18; radius: 9; color: app.th.accent
                        Text { id: bc; anchors.centerIn: parent; text: app.minimized.length; font.pixelSize: app.fs(11); font.weight: Font.Bold; color: app.th.inkAccent }
                    }
                    // None minimized: a quiet outline of a window stack, so the button isn't a blank box
                    Item {
                        visible: app.minimized.length === 0
                        anchors.centerIn: parent; width: 26; height: 24; opacity: 0.45
                        Rectangle { x: 6; y: 0; width: 20; height: 16; radius: 4; color: "transparent"; border.width: 2; border.color: app.th.muted }
                        Rectangle { x: 0; y: 6; width: 20; height: 16; radius: 4; color: app.th.card; border.width: 2; border.color: app.th.muted }
                    }
                    MouseArea { id: sbma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { app.refreshWindows(); app.fanOpen = !app.fanOpen } }
                    ToolTip.visible: sbma.containsMouse && !app.fanOpen; ToolTip.delay: 500
                    ToolTip.text: app.minimized.length === 0 ? "No minimized apps" : app.minimized.length === 1 ? "1 minimized app" : app.minimized.length + " minimized apps"
                }
            }
        }

        // The fan of minimized apps
        MouseArea { anchors.fill: parent; visible: app.fanOpen; z: 8; onClicked: app.fanOpen = false }
        Item {
            id: fan
            visible: app.fanOpen; z: 9
            property point at: Qt.point(0, 0)
            x: at.x; y: at.y
            Repeater {
                model: app.minimized
                delegate: Item {
                    x: 4 + index * index * 1.6
                    y: -62 - index * 58
                    width: frow.width; height: frow.height
                    transformOrigin: Item.BottomLeft
                    rotation: -index * 2.5
                    Row {
                        id: frow; spacing: 10
                        Rectangle {
                            width: 48; height: 48; radius: 11; color: app.appColor(modelData.app)
                            Text { anchors.centerIn: parent; text: app.appLetter(modelData); font.pixelSize: app.fs(16); font.weight: Font.Bold; color: "#ffffff" }
                        }
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.min(280, ftx.implicitWidth + 28); height: 30; radius: 15
                            color: app.th.card; border.width: 1; border.color: app.th.line
                            Text { id: ftx; anchors.centerIn: parent; width: Math.min(implicitWidth, 252); elide: Text.ElideRight
                                   text: modelData.title; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        }
                    }
                    MouseArea {
                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: { app.api("POST", "/api/windows", { app: modelData.app, title: modelData.title, action: "focus" }, app.refreshWindows); app.fanOpen = false }
                    }
                }
            }
            Rectangle {
                visible: app.minimized.length === 0
                x: -60; y: -46; width: nmt.implicitWidth + 28; height: 30; radius: 15
                color: app.th.card; border.width: 1; border.color: app.th.line
                Text { id: nmt; anchors.centerIn: parent; text: "No minimized apps"; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
        }

        // ---------------------------------------------------------------- first run
        Rectangle {
            anchors.fill: parent; z: 10
            visible: app.online && !!app.st.needs_model && !app.welcomeDismissed && !(app.st.cloud || {}).active
            color: Qt.rgba(0, 0, 0, 0.45)
            MouseArea { anchors.fill: parent }
            Welcome { anchors.centerIn: parent; width: Math.min(640, parent.width - 40) }
        }

        // New notices: small cards at the top right
        Column {
            anchors.right: parent.right; anchors.rightMargin: 12; y: 66; z: 11; spacing: 8
            Repeater {
                model: app.noteToasts
                delegate: Rectangle {
                    width: 330; height: tcl.implicitHeight + 20; radius: app.th.cardRadius
                    color: app.th.card; border.width: 1
                    border.color: modelData.n.kind === "needs_you" ? app.th.amber : (modelData.n.kind === "failed" || modelData.n.kind === "warning") ? app.th.danger : app.th.line
                    Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 3; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.12) }
                    Rectangle { visible: app.th.helm; width: 6; height: parent.height
                                color: modelData.n.kind === "needs_you" ? app.th.amber : (modelData.n.kind === "failed" || modelData.n.kind === "warning") ? app.th.danger : app.th.good }
                    RowLayout {
                        id: tcl; x: 14 + (app.th.helm ? 4 : 0); y: 10; width: parent.width - 28 - (app.th.helm ? 4 : 0); spacing: 10
                        Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 6; width: 8; height: 8; radius: app.th.helm ? 0 : 4
                                    color: modelData.n.kind === "needs_you" ? app.th.amber : (modelData.n.kind === "failed" || modelData.n.kind === "warning") ? app.th.danger : modelData.n.kind === "done" ? app.th.good : app.th.accent }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            Text { Layout.fillWidth: true; elide: Text.ElideRight
                                   text: (modelData.n.kind === "reminder" ? "" : modelData.n.kind === "done" ? "Finished: " : modelData.n.kind === "failed" ? "Didn't finish: " : modelData.n.kind === "needs_you" ? "Needs you: " : modelData.n.kind === "warning" ? "Warning: " : "") + (modelData.n.title || "Agent-OS")
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                            Text { Layout.fillWidth: true; maximumLineCount: 1; elide: Text.ElideRight; visible: text !== ""
                                   text: app.noticeLine(modelData.n)
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                        Text { Layout.alignment: Qt.AlignTop; text: "×"; font.pixelSize: app.fs(16); color: app.th.muted
                               MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: app.dropToast(modelData.n.id) } }
                    }
                    MouseArea { anchors.fill: parent; z: -1; cursorShape: Qt.PointingHandCursor
                                onClicked: { app.dropToast(modelData.n.id); if (modelData.n.task) app.openDetails(modelData.n.task) } }
                }
            }
            Text {          // the full list is in the bell
                visible: app.noteToasts.length > 0 && (app.st.notices || []).length > app.noteToasts.length
                anchors.right: parent.right; rightPadding: 4
                text: "See all notices"; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; font.underline: true
                color: app.th.dark ? app.th.text : app.th.accent
                MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: { app.noteToasts = []; noteMenu.open() } }
            }
        }

        // Notices
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom; anchors.bottomMargin: 120; z: 11
            visible: !app.online || app.toast !== ""
            radius: app.th.radius; color: app.th.text
            width: Math.min(toastText.implicitWidth + 32, parent.width - 40); height: toastText.implicitHeight + 20
            Text {
                id: toastText; anchors.centerIn: parent; width: Math.min(implicitWidth, parent.parent.width - 72); wrapMode: Text.WordWrap
                text: app.toast !== "" ? app.toast : "Starting the AI service..."
                color: app.th.bg; font.family: app.th.font; font.pixelSize: app.fs(13)
            }
        }
    }
    // ------------------------------------------------------------------ menus
    MenuBox {
        id: agentMenu
        x: 10; y: 54; width: 272
        ColumnLayout {
            width: parent.width; spacing: 0
            Repeater {
                model: app.pages
                delegate: MenuRow {
                    text: modelData[1]; checked: app.page === modelData[0]
                    hint: modelData[0] === "desk" && app.st.pending.length ? app.st.pending.length + " need you" : ""
                    onClicked: { app.page = modelData[0]; agentMenu.close() }
                }
            }
            MenuRow { text: "New skill…"; onClicked: { agentMenu.close(); app.page = "skills"; skillsPage.openWizard() } }
            MenuSep {}
            MenuHead { text: "THEMES" }
            Repeater {
                model: [["default", "Default", "#2d5be3"], ["hud", "HUD", "#33d6ff"], ["helm", "Helm", "#d4a84b"]]
                delegate: MenuRow { text: modelData[1]; swatch: modelData[2]; checked: app.themeName === modelData[0]; onClicked: app.setTheme(modelData[0]) }
            }
            MenuSep {}
            MenuRow { text: "Help and problem report…"; onClicked: { agentMenu.close(); helpPop.open() } }
            MenuRow { text: "Power and log out…"; onClicked: { agentMenu.close(); powerMenu.open() } }
            MenuSep {}
            Text { Layout.fillWidth: true; leftPadding: 10; bottomPadding: 4
                   text: "Agent-OS " + (app.st.version || "") + (app.st.live ? " · running from the stick" : "")
                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
        }
    }
    MenuBox {
        id: powerMenu
        x: app.width - width - 10; y: 54; width: 240
        ColumnLayout {
            width: parent.width; spacing: 0
            Text { Layout.fillWidth: true; leftPadding: 10; topPadding: 6; bottomPadding: 6
                   text: "Signed in as aios"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            MenuSep {}
            MenuRow { text: "Lock screen"; onClicked: { powerMenu.close(); app.power("lock") } }
            MenuRow { text: "Log out…"; onClicked: { powerMenu.close(); app.power("logout") } }
            MenuRow { text: "Restart…"; onClicked: { powerMenu.close(); app.power("restart") } }
            MenuRow { text: "Shut down…"; danger: true; onClicked: { powerMenu.close(); app.power("shutdown") } }
            Text { visible: app.liveCount > 0; Layout.fillWidth: true; leftPadding: 10; rightPadding: 10; topPadding: 6; bottomPadding: 4; wrapMode: Text.WordWrap
                   text: app.liveCount + (app.liveCount === 1 ? " task is" : " tasks are") + " not finished. You'll be asked before they stop."
                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
        }
    }
    MenuBox {
        id: modelMenu          // the status panel: model, speed, access and load
        y: 54; width: 360
        onAboutToShow: x = Math.max(10, Math.min(app.width - width - 10, statusPill.mapToItem(shell, 0, 0).x + statusPill.width / 2 - width / 2))
        ColumnLayout {
            width: parent.width; spacing: 0
            MenuHead { text: "ON THIS COMPUTER" }
            Text { visible: (app.st.models || []).length === 0; Layout.fillWidth: true; leftPadding: 10; topPadding: 4; bottomPadding: 4
                   text: "No model downloaded yet."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            Repeater {
                model: app.st.models || []
                delegate: MenuRow {
                    text: modelData.name
                    checked: !(app.st.cloud || {}).active && app.st.model.path === modelData.path
                    hint: app.st.model.path === modelData.path ? (app.st.model.status === "loading" ? "loading" : app.st.model.status === "ready" ? "loaded" : "") : ""
                    onClicked: {
                        modelMenu.close()
                        if ((app.st.cloud || {}).mode === "cloud") app.api("POST", "/api/settings", { ai_mode: "local" }, app.refresh)
                        if (app.st.model.path !== modelData.path) app.api("POST", "/api/models/use", { path: modelData.path }, app.refresh)
                    }
                }
            }
            MenuSep {}
            MenuHead { text: "IN THE CLOUD (YOUR OWN KEY)" }
            Repeater {
                model: ((app.st.cloud || {}).providers || []).filter(function(p) { return p.has_key && p.model })
                delegate: MenuRow {
                    text: modelData.name.split(" (")[0] + " · " + modelData.model
                    checked: (app.st.cloud || {}).active === modelData.id
                    hint: "paid"
                    onClicked: { modelMenu.close(); app.api("POST", "/api/settings", { ai_mode: "cloud", cloud_provider: modelData.id }, app.refresh) }
                }
            }
            MenuRow { visible: !((app.st.cloud || {}).providers || []).some(function(p) { return p.has_key })
                      text: "Set up cloud mode…"; onClicked: { modelMenu.close(); app.openSettings("ai") } }
            MenuSep {}
            MenuRow { text: "Get more models…"; onClicked: { modelMenu.close(); app.page = "models" } }
            MenuSep {}
            GridLayout {
                Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 10; Layout.topMargin: 4; Layout.bottomMargin: 4
                columns: 2; columnSpacing: 14; rowSpacing: 6
                Repeater {
                    model: {
                        var c = app.st.cloud || {}, l = app.st.load || {}, k = app.st.counts || {}, g = (app.st.grants || []).length
                        var p = c.active ? app.cloudProvider(c.active) : null
                        return [["Speed", c.active ? "Set by the cloud service" : app.st.model.tokens_per_sec ? app.st.model.tokens_per_sec + " tokens a second" : "Not measured yet"],
                                ["Runs on", c.active ? "The cloud: " + (p ? p.name.split(" (")[0] : c.active) : "This computer, offline-first"],
                                ["Access open", g ? g + (g === 1 ? " permission" : " permissions") : "None"],
                                ["Computer load", "CPU " + Math.round(l.cpu || 0) + "% · " + (l.mem_total ? (l.mem_used / 1073741824).toFixed(1) + " of " + (l.mem_total / 1073741824).toFixed(0) + " GB" : "")],
                                ["Tasks", (k.running || 0) + " working · " + (k.queued || 0) + " queued"]].reduce(function(a, r) { return a.concat(r) }, [])
                    }
                    delegate: Text {
                        Layout.fillWidth: index % 2 === 1; elide: Text.ElideRight
                        text: modelData; font.family: app.th.font; font.pixelSize: app.fs(13); color: index % 2 ? app.th.text : app.th.muted
                    }
                }
            }
            MenuSep {}
            MenuRow { text: "Access you gave…"; hint: (app.st.grants || []).length ? (app.st.grants || []).length + " open" : ""; onClicked: { modelMenu.close(); app.page = "access" } }
            MenuRow { text: "AI settings…"; onClicked: { modelMenu.close(); app.openSettings("ai") } }
        }
    }
    MenuBox {
        id: wifiMenu
        width: 310; y: 54
        onAboutToShow: x = Math.min(app.width - width - 10, wifiBtn.mapToItem(shell, 0, 0).x - 120)
        property var nets: []
        property bool scanning: false
        property string pick: ""
        property bool busy: false
        function scan() {
            if (!(app.st.net || {}).has_wifi) return
            scanning = true
            app.api("GET", "/api/network/wifi", null, function(o, code) { wifiMenu.scanning = false; wifiMenu.nets = (o && o.networks) || [] })
        }
        onOpened: { pick = ""; scan() }
        ColumnLayout {
            width: parent.width; spacing: 4
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 6
                Text { Layout.fillWidth: true; text: "Wi-Fi"; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.DemiBold; color: app.th.text }
                Switch2 { visible: !!(app.st.net || {}).has_wifi; on: !!(app.st.net || {}).wifi_radio
                          onToggled: app.api("POST", "/api/network/wifi-radio", { on: !on }, function() { app.refresh(); wifiMenu.scan() }) }
            }
            Text { Layout.fillWidth: true; leftPadding: 10; rightPadding: 10; wrapMode: Text.WordWrap
                   visible: !(app.st.net || {}).has_wifi
                   text: "No Wi-Fi card found. In a virtual machine the network is always wired."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            Text { Layout.fillWidth: true; leftPadding: 10; visible: !!(app.st.net || {}).wifi
                   text: "Connected to " + ((app.st.net || {}).wifi || ""); font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.good }
            Text { Layout.fillWidth: true; leftPadding: 10; visible: !!(app.st.net || {}).has_wifi && wifiMenu.scanning && wifiMenu.nets.length === 0
                   text: "Looking for networks…"; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            MenuHead { visible: wifiMenu.nets.length > 0; text: "NETWORKS" }
            Repeater {
                model: wifiMenu.nets
                delegate: ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    MenuRow {
                        text: modelData.ssid; checked: modelData.in_use
                        hint: (modelData.secure ? "🔒 " : "") + (modelData.signal >= 67 ? "▂▄▆" : modelData.signal >= 34 ? "▂▄" : "▂")
                        onClicked: {
                            if (modelData.in_use) return
                            if (modelData.secure) wifiMenu.pick = (wifiMenu.pick === modelData.ssid ? "" : modelData.ssid)
                            else { wifiMenu.busy = true; app.api("POST", "/api/network/wifi-connect", { ssid: modelData.ssid }, function() { wifiMenu.busy = false; app.refresh(); wifiMenu.scan() }) }
                        }
                    }
                    RowLayout {
                        visible: wifiMenu.pick === modelData.ssid
                        Layout.fillWidth: true; Layout.leftMargin: 10; Layout.rightMargin: 6; spacing: 6
                        TextField {
                            id: pw; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "Password"
                            color: app.th.text; placeholderTextColor: app.th.muted; font.family: app.th.font; font.pixelSize: app.fs(13)
                            background: Rectangle { radius: app.th.radius; color: app.th.bg; border.width: 1; border.color: app.th.line }
                            onAccepted: cbtn.clicked()
                        }
                        Btn { id: cbtn; small: true; kind: "primary"; text: wifiMenu.busy ? "Joining…" : "Connect"; enabled2: !wifiMenu.busy
                              onClicked: { wifiMenu.busy = true
                                           app.api("POST", "/api/network/wifi-connect", { ssid: modelData.ssid, password: pw.text }, function(o, code) {
                                               wifiMenu.busy = false; pw.text = ""
                                               if (code === 200) { wifiMenu.pick = ""; app.say("Connected to " + modelData.ssid) }
                                               app.refresh(); wifiMenu.scan() }) } }
                    }
                }
            }
            MenuSep {}
            Text { Layout.fillWidth: true; leftPadding: 10
                   text: "Wired: " + ((app.st.net || {}).wired ? "connected" : "not connected") + " · Internet: " + ({ full: "yes", none: "no", limited: "limited", portal: "sign-in page", unknown: "not checked" })[(app.st.net || {}).internet || "unknown"]
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            MenuRow { text: "Network settings…"; onClicked: { wifiMenu.close(); app.openSettings("network") } }
        }
    }

    // ------------------------------------------------------------------ what needs you: the approval cards
    MenuBox {
        id: needMenu
        y: 54; width: Math.min(440, app.width - 20)
        onAboutToShow: x = Math.max(10, Math.min(app.width - width - 10, (needPill.visible ? needPill.mapToItem(shell, 0, 0).x + needPill.width : app.width) - width + 40))
        padding: 10
        ColumnLayout {
            width: parent.width; spacing: 10
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 4
                Text { Layout.fillWidth: true; text: app.th.up("Needs you"); font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold
                       font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.text }
                Text { text: (app.st.pending || []).length ? "Nothing happens until you choose." : ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            }
            Text { visible: (app.st.pending || []).length === 0; Layout.leftMargin: 4; text: "Nothing is waiting for you."
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            ScrollView {
                id: nsv
                visible: (app.st.pending || []).length > 0
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(ncards.implicitHeight, app.height - 200)
                clip: true; contentWidth: availableWidth
                ColumnLayout {
                    id: ncards; width: nsv.availableWidth; spacing: 10
                    Repeater {
                        model: app.st.pending || []
                        delegate: ColumnLayout {
                            Layout.fillWidth: true; spacing: 4
                            AccessCard { Layout.fillWidth: true; req: modelData; taskId: modelData.task; taskTitle: modelData.title; showTask: true }
                            Text { text: "Open the task"; font.family: app.th.font; font.pixelSize: app.fs(12); font.underline: true; color: app.th.muted; Layout.leftMargin: 4
                                   MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { needMenu.close(); app.openDetails(modelData.task) } } }
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ notices (the bell)
    MenuBox {
        id: noteMenu
        y: 54; width: 380
        property var all: []                 // the full list (/api/notices), read when it opens
        property bool showAll: false
        readonly property var list: showAll && all.length ? all : (app.st.notices || [])
        onAboutToShow: x = Math.max(10, Math.min(app.width - width - 10, bellBtn.mapToItem(shell, 0, 0).x - width + 60))
        onOpened: {
            showAll = false
            app.api("GET", "/api/notices", null, function(o, code) { if (code === 200 && o) noteMenu.all = o.notices || [] })
            if ((app.st.unseen || 0) > 0) app.api("POST", "/api/notices/seen", {}, function() { app.refresh() })
        }
        ColumnLayout {
            width: parent.width; spacing: 0
            MenuHead { text: "NOTICES" }
            Text { visible: noteMenu.list.length === 0; Layout.fillWidth: true; leftPadding: 10; topPadding: 4; bottomPadding: 8
                   text: "Nothing new. When a task finishes or needs you, it shows here."; wrapMode: Text.WordWrap
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            ScrollView {
                id: nlsv
                Layout.fillWidth: true; visible: noteMenu.list.length > 0
                Layout.preferredHeight: Math.min(nlcol.implicitHeight, app.height - 170)
                clip: true; contentWidth: availableWidth
                ColumnLayout {
                    id: nlcol; width: nlsv.availableWidth; spacing: 0
                    Repeater {
                        model: noteMenu.list
                        delegate: Rectangle {
                            Layout.fillWidth: true; implicitHeight: ncl.implicitHeight + 14; radius: app.th.radius
                            color: nma.containsMouse ? app.th.hover : "transparent"
                            RowLayout {
                                id: ncl; x: 10; y: 7; width: parent.width - 20; spacing: 10
                                Rectangle { Layout.alignment: Qt.AlignTop; Layout.topMargin: 6; width: 8; height: 8; radius: app.th.helm ? 0 : 4
                                            color: modelData.kind === "needs_you" ? app.th.amber : (modelData.kind === "failed" || modelData.kind === "warning") ? app.th.danger : modelData.kind === "done" ? app.th.good : app.th.accent }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 1
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { Layout.fillWidth: true; text: modelData.title || "Agent-OS"; elide: Text.ElideRight
                                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: modelData.seen ? Font.Normal : Font.DemiBold; color: app.th.text }
                                        Text { text: app.when(modelData.t); font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                                    }
                                    Text { Layout.fillWidth: true; text: app.noticeLine(modelData); maximumLineCount: 1; elide: Text.ElideRight; visible: text !== ""
                                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                                }
                            }
                            MouseArea { id: nma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { noteMenu.close(); if (modelData.task) app.openDetails(modelData.task) } }
                        }
                    }
                }
            }
            MenuSep { visible: noteMenu.all.length > (app.st.notices || []).length }
            MenuRow {
                visible: noteMenu.all.length > (app.st.notices || []).length
                text: noteMenu.showAll ? "Show only the newest" : "See all " + noteMenu.all.length + " notices"
                onClicked: noteMenu.showAll = !noteMenu.showAll
            }
        }
    }

    // ------------------------------------------------------------------ task details window
    Popup {
        id: detailPop
        modal: true; focus: true
        width: Math.min(680, app.width - 40)
        x: (app.width - width) / 2; y: 70
        padding: 0
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        T.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.3) }
        background: Item {}
        onClosed: app.detailId = ""
        contentItem: TaskDetails {
            id: detailTab
            t: app.detailId ? app.taskById(app.detailId) : ({})
            onClosed: detailPop.close()
        }
    }

    // ------------------------------------------------------------------ help: where to look, and a problem report
    Popup {
        id: helpPop
        property string saved: ""
        modal: true; focus: true
        width: Math.min(520, app.width - 40); x: (app.width - width) / 2; y: (app.height - height) / 4
        padding: 20
        T.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line }
        onOpened: { saved = ""; helpText.text = "" }
        ColumnLayout {
            width: parent.width; spacing: 10
            Text { text: "Help"; font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.DemiBold; color: app.th.text }
            Text {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: "Type what you want in the box at the bottom of the desk, in your own words. Every step that changes something asks you first, and the Action log shows what was done and lets you undo file changes.\n\nThe manual is in the folder /opt/aios/docs: the README, Connectors, and Testing in a VM."
                font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted
            }
            Text { text: "Report a problem"; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text; Layout.topMargin: 6 }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: 90; radius: app.th.radius; color: app.th.soft; border.width: 1; border.color: app.th.line
                TextArea {
                    id: helpText; anchors.fill: parent; anchors.margins: 4; wrapMode: TextEdit.Wrap
                    placeholderText: "What happened, and what did you expect?"; color: app.th.text
                    font.family: app.th.font; font.pixelSize: app.fs(13); background: null
                }
            }
            Text {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: helpPop.saved ? "Saved to " + helpPop.saved + ". Nothing was sent: attach it to a mail or message yourself."
                                    : "This saves a text file with your words, the version, the model and recent errors. Keys and passwords are left out, and nothing is sent anywhere."
                font.family: app.th.font; font.pixelSize: app.fs(12); color: helpPop.saved ? app.th.good : app.th.muted
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight; spacing: 8
                Btn { text: "Close"; onClicked: helpPop.close() }
                Btn { kind: "primary"; text: "Save problem report"; onClicked: app.api("POST", "/api/report", { text: helpText.text }, function(o, code) {
                          if (code === 200 && o && o.ok) helpPop.saved = String(o.path).split(app.home).join("~")
                          else app.say((o && o.error) || "The report wasn't saved.") }) }
            }
        }
    }

    // ------------------------------------------------------------------ power: ask first
    Popup {
        id: powerAsk
        property string action: "shutdown"
        readonly property string verb: ({ lock: "Lock the screen", logout: "Log out", restart: "Restart", shutdown: "Shut down" })[action]
        modal: true; focus: true
        width: 420; x: (app.width - width) / 2; y: (app.height - height) / 3
        padding: 20
        T.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line }
        function go() {
            app.api("POST", "/api/power", { action: action, stop_tasks: true }, function(o, code) {
                if (code !== 200) app.say((o && o.error) || "That didn't work")
            })
            close()
        }
        ColumnLayout {
            width: parent.width; spacing: 12
            Text { text: powerAsk.verb + "?"; font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.DemiBold; color: app.th.text }
            Text {
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                text: (app.liveCount > 0 ? app.liveCount + (app.liveCount === 1 ? " task is" : " tasks are") + " not finished. " +
                      (app.liveCount === 1 ? "It stops" : "They stop") + " and can't be resumed afterwards. " : "No task is open. ") +
                      (powerAsk.action === "logout" ? "Agent-OS signs you in again by itself." : "")
                font.family: app.th.font; font.pixelSize: app.fs(14); color: app.liveCount > 0 ? app.th.amberText : app.th.muted
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Item { Layout.fillWidth: true }
                Btn { text: "Cancel"; kind: "ghost"; onClicked: powerAsk.close() }
                Btn { text: app.liveCount > 0 ? "Stop tasks and " + powerAsk.verb.toLowerCase() : powerAsk.verb
                      kind: powerAsk.action === "shutdown" || app.liveCount > 0 ? "danger" : "primary"; onClicked: powerAsk.go() }
            }
        }
    }
}
