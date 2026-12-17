import QtQuick
import QtQuick.Window
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T
import "taskwords.js" as Words
import "askwords.js" as AskWords
import "settingsnav.js" as SettingsNavList
import "esc.js" as Esc

// Svareon desk: the shell. Talks to aiosd on 127.0.0.1:7700.
ApplicationWindow {
    id: app
    title: "Svareon"
    width: 1280; height: 800
    visible: true
    color: th.bg

    property string base: "http://127.0.0.1:7700"
    property var st: ({ tasks: [], pending: [], grants: [], downloads: [], model: {}, models: [], load: {}, net: {}, cloud: { providers: [] } })
    property bool online: false
    property string page: "desk"
    property string settingsTab: "network"
    property string appsTab: "apps"     // Apps page: apps | models | get
    property string allAppsOpen: ""     // test hook: All apps opens with this app's dots menu (or "add-<id>": its Add box)
    property string appsPick: ""        // All apps > What it can reach: the inventory id to show picked
    property string home: st.home || "/home/aios"
    property bool welcomeDismissed: false
    property bool welcomeForced: false  // v0.7: Settings, Help, Show welcome screen
    function showWelcome() { api("POST", "/api/settings", { welcome_hidden: false }, function() { refresh() }); welcomeDismissed = false; welcomeForced = true; page = "desk" }
    property bool motion: st.motion !== false
    // v0.7: before aiosd answers, draw Aurora (what a new install starts on), not the light Default, so first start does not flash light then dark
    property string themeName: st.theme || "aurora"
    property string toast: ""
    property string detailId: ""
    property var wins: []
    property bool fanOpen: false
    property bool winsDemo: false       // test pictures only: made-up windows in Open apps
    // v0.8: tasks and the Markdown editor open in their own labwc windows (WindowHost.qml)
    readonly property var taskWinWH: String(st.taskwin_size || "").split("x")
    readonly property int taskWinW: parseInt(taskWinWH[0]) || 720
    readonly property int taskWinH: parseInt(taskWinWH[1]) || 640
    function keepTaskWinSize(w, h) { if (Math.abs(w - taskWinW) > 4 || Math.abs(h - taskWinH) > 4) api("POST", "/api/settings", { taskwin_size: w + "x" + h }) }
    function showDesk() { app.raise(); app.requestActivate() }
    function openEditor(body) { winHost.requestEditor(body) }      // {path} or {note: id}
    property var minimized: wins.filter(function(w) { return w.minimized })
    readonly property string taskIds: (st.tasks || []).map(function(t) { return t.id }).join(",")
    readonly property int liveCount: (st.tasks || []).filter(function(t) { return ["queued", "thinking", "running", "needs_you"].indexOf(t.status) >= 0 }).length
    function taskById(id) {
        var ts = st.tasks || []
        for (var i = 0; i < ts.length; i++) if (ts[i].id === id) return ts[i]
        return ({})
    }
    // [page, menu name, extra words the menu search also matches]. Apps inventory sits with the safety pages.
    readonly property var pages: [["desk", "Desk", "home history tasks"], ["calendar", "Calendar", "events meetings invites"], ["files", "Files", "documents folders"],
                                  ["memory", "Memory", "notes mind map"], ["models", "Models", "ai model download"],
                                  ["routines", "Routines", "schedule repeat every daily weekly reminders jobs"], ["access", "Access", "permissions grants allowed"], ["actions", "Action log", "undo audit what happened"], ["safety", "Safety", "stop blocked permissions today"],
                                  ["apps", "Apps inventory", "inventory permissions apps installed remove sbom get install flathub"],
                                  ["skills", "Skills", "skill"], ["tools", "Tools and connections", "connectors mcp gmail google microsoft zoom thunderbird mail"],
                                  ["mail", "Mail through Thunderbird", "mail email gmail outlook thunderbird add-on drafts accounts"],
                                  ["google", "Google Workspace", "google calendar drive docs sheets slides contacts connect sign in"],
                                  ["microsoft", "Microsoft 365", "microsoft outlook calendar onedrive office connect sign in"],
                                  ["zoom", "Zoom", "zoom meetings recordings connect sign in"],
                                  ["git", "Code and git", "github gitlab git repository code pull request branch ssh"],
                                  ["settings", "Settings", "preferences phone telegram voice vision ocr screen reading display time zone folders"],
                                  ["settings/commands", "Terminal commands", "command rules allow block sandbox settings permissions"],
                                  ["allapps", "All apps", "apps programs open launch writer calc firefox terminal flathub add"]]
    // v0.6 grouped menu: [page, name, icon]. v0.8: the menu keeps the apps and one Settings row; Models, Skills,
    // Routines, Tools and connections, the Safety pages and Themes moved into Settings' grouped list (settingsnav.js).
    readonly property var menuGroups: [["Apps", [["desk", "Home", "home"], ["calendar", "Calendar", "cal"], ["files", "Files", "files"],
                                                 ["memory", "Memory", "memory"], ["allapps", "All apps", "apps"]]]]
    readonly property var settingsFamily: SettingsNavList.pages()      // pages shown beside the Settings list
    readonly property var safetyRows: [["safety", "Safety overview", "Today's actions, blocked attempts", "shieldPlain"],
                                       ["actions", "Action log", "Every AI action, with Undo", "log"],
                                       ["access", "Access and permissions", "What each app and model may do", "key"],
                                       ["apps", "Apps inventory", "App, account, files, libraries, kernel", "flow"],
                                       ["settings/commands", "Terminal commands", "What the AI may run without asking", "term"]]
    // menu search: [page or action, name, where it lives, icon, extra words]
    readonly property var menuIndex: [
        ["desk", "Home", "Apps", "home", "desk start tasks"], ["calendar", "Calendar", "Apps", "cal", "events meetings invites"],
        ["files", "Files", "Apps", "files", "documents folders find"], ["memory", "Memory", "Apps", "memory", "notes mind map remember"],
        ["allapps", "All apps", "Apps", "apps", "programs open launch writer calc firefox terminal flathub add"],
        ["!newskill", "New skill", "Settings › AI › Skills", "plus", "make create skill"],
        ["mail", "Mail through Thunderbird", "Settings › AI › Tools and connections", "mailbox", "mail email gmail outlook thunderbird add-on drafts"],
        ["google", "Google Workspace", "Settings › AI › Tools and connections", "mail", "google calendar drive docs sheets slides contacts connect"],
        ["microsoft", "Microsoft 365", "Settings › AI › Tools and connections", "apps", "microsoft outlook calendar onedrive connect"],
        ["zoom", "Zoom", "Settings › AI › Tools and connections", "meeting", "zoom meetings recordings connect"],
        ["git", "Code and git", "Settings › AI › Tools and connections", "flow", "github gitlab git repository code pull request branch ssh"],
        ["settings/appearance", "Themes: Default, Helm, Aurora", "Settings › Look › Appearance and themes", "palette", "theme colours colors dark light look aurora"],
        ["settings", "Settings", "Menu", "gear", "preferences"],
        ["!help", "Help and problem report", "Footer bar · Help", "help", "problem report bug"],
        ["!power", "Power and log out", "Footer bar · Power, also on the top bar", "powerIcon", "shut down restart lock log out"]].concat(SettingsNavList.searchRows({ "models": "model", "skills": "skill", "routines": "routine", "tools": "tools", "safety": "shieldPlain",
                                             "actions": "log", "access": "key", "apps": "flow", "settings/commands": "term", "settings/appearance": "wallpaper",
                                             "settings/network": "wifi", "settings/voice": "mic", "settings/phone": "phone", "settings/telegram": "mail" })
                .filter(function(r) { return r[0].indexOf("settings/") === 0 || app.pages.map(function(p) { return p[0] }).indexOf(r[0]) >= 0 }))
    readonly property var menuHits: {
        var q = menuQ.trim().toLowerCase(); if (!q) return []
        return menuIndex.filter(function(r) { return (r[1] + " " + r[2] + " " + r[4]).toLowerCase().indexOf(q) >= 0 }).slice(0, 7)
    }
    property bool menuSafetyOpen: false
    property bool menuThemesOpen: false
    property int allAppsCount: 0
    function menuGo(id) {
        agentMenu.close()
        if (id === "!newskill") { page = "skills"; skillsPage.openWizard() }
        else if (id === "!help") helpPop.open()
        else if (id === "!power") powerMenu.open()
        else if (id === "!themes") openSettings("appearance")       // v0.8: Themes live in Settings › Look
        else if (id === "desk") setView("home")
        else goPage(id)
    }
    // a menu row's page: "settings/<tab>" opens that settings tab
    function goPage(id) { if (id.indexOf("settings/") === 0) openSettings(id.substring(9)); else page = id }
    function pageOn(id) { return id.indexOf("settings/") === 0 ? page === "settings" && settingsTab === id.substring(9) : page === id && !(id === "settings" && settingsTab === "commands") }
    // the Action log, showing one group (and one row, when an id is given)
    function openActions(group, id) { actionLogPage.group = group || "all"; actionLogPage.q = ""; if (id) actionLogPage.sel = id; page = "actions" }
    property string menuQ: ""
    function menuMatch(row) {
        var q = menuQ.trim().toLowerCase()
        return q === "" || (row[1] + " " + (row[2] || "")).toLowerCase().indexOf(q) >= 0
    }

    // ------------------------------------------------------------------ the desk's views
    // Home is the first screen after start. Dashboard, Deck and History are one click away. v0.8: the Map tab is gone
    // (links between tasks are made by asking in plain English, and the Home ring draws them); a saved Map view opens Home.
    property string viewPick: ""
    readonly property string deskView: ["home", "dashboard", "deck", "history"].indexOf(viewPick) >= 0 ? viewPick : "home"
    function setView(v) {
        viewPick = v; page = "desk"; agentMenu.close()
        if (["dashboard", "deck"].indexOf(v) >= 0) api("POST", "/api/settings", { desk_view: v })
    }
    // ------------------------------------------------------------------ v0.5: safety, loading, voice
    readonly property var safety: st.safety || ({})
    readonly property bool frozen: !!safety.frozen
    readonly property var acting: (!frozen && safety.acting) ? safety.acting : null
    readonly property var loading: st.loading || null
    readonly property var voice: st.voice || ({})
    property bool listening: false
    property string listenText: ""
    property string histQ: ""           // History: search words set from elsewhere (Show in History)
    property string histSel: ""         // History: the task to show on the right
    property string histWhen: ""        // History: the When filter set from elsewhere (session, today...)
    property string histRes: ""         // v0.8: History: the result filter set from elsewhere (failed)
    function showInHistory(id, q, w) { histSel = id || ""; histQ = q || ""; histWhen = w || ""; setView("history") }
    function stopAll() {
        fastStop.send()         // v0.8.2: the fast route first (FastStop.qml); it doesn't wait for the web side
        api("POST", "/api/safety/stop", {}, function(o, code) {
            if (code === 200 && o && o.summary && !fastStop.confirmed) say(o.summary)
            else if (code === 404) {      // an older service: pause every running task instead
                var run = (st.tasks || []).filter(function(t) { return (t.state === "working" || t.state === "queued") && !t.paused })
                run.forEach(function(t) { api("POST", "/api/tasks/" + t.id + "/pause", {}) })
                say(run.length ? "Paused " + run.length + (run.length === 1 ? " task." : " tasks.") + " This service has no Stop all yet." : "Nothing was running.")
            }
            listening = false
            refresh()
        })
    }
    function resumeAll() { api("POST", "/api/safety/resume", {}, function() { refresh() }) }
    function startListening() {
        if (frozen) { say("AI is stopped. Press Resume all to send requests."); return }
        if (st.voice && voice.addon === false) { say(voice.why_not || "Voice isn't on this computer yet. Get it in Settings, AI vision and voice."); openSettings("voice"); return }
        if (st.voice && voice.model === "") { say("No speech model yet. Choose one in Settings, AI vision and voice."); openSettings("voice"); return }
        listenText = ""; listening = true
        api("POST", "/api/voice/listen", { action: "start" }, function(o, code) {
            if (code === 404) say("Speaking requests needs a newer Svareon service.")
            if (code === 409 && o && o.addon) { say(o.error); openSettings("voice") }
            if (code >= 400) listening = false
            else if (o && o.text) listenText = o.text
        })
    }
    function stopListening(send) {
        if (!send) { listening = false; api("POST", "/api/voice/listen", { action: "cancel" }); return }
        api("POST", "/api/voice/listen", { action: "stop" }, function(o, code) {
            listening = false
            var t = (o && o.text) ? o.text : (voice.partial || listenText)
            if (code === 200 && t) ask(t, [], { spoken: true })
            else if (code === 200) say("Nothing was heard. Try again, a little closer to the microphone.")
        })
    }
    function readScreen() {
        if (st.ocr && st.ocr.addon === false) { say(st.ocr.why_not || "Screen reading isn't on this computer yet. Get it in Settings, AI vision and voice."); openSettings("voice"); return }
        ocrPop.open()
    }
    function openApprovals() { if (richPending.length) apprPop.open(); else needMenu.open() }
    readonly property var richPending: (st.pending || []).filter(function(p) {
        return !!p.card && ["mail", "invite", "system", "routine", "link"].indexOf(p.card.type) >= 0 })
    property string mapPick: ""         // the task picked on the map
    property bool dashEdit: false       // the dashboard's Arrange mode
    property string dashDemo: ""        // snapshot hook for the dashboard's move states
    property bool deckClean: false      // the Deck shows the Clean layout (its own request box)
    property string deckDemo: ""        // snapshot hook for the Deck's states
    property string writerTask: ""      // v0.6: the Writer draft or summary the Deck's panel follows
    property string quickDemo: ""       // snapshot hook: the request box's list for this text
    property string writerDemo: ""      // snapshot hook: show the newest Writer task of this kind (writer_draft, writer_summary)
    property string useFrom: ""         // the request box starts a task that uses this task's result
    readonly property int needCount: Math.max(st.needs_you || 0, (st.pending || []).length)
    function showOnMap(id) { mapPick = id || ""; setView("home") }    // v0.8: no Map tab; kept so older callers still work
    function useResult(id) { useFrom = id; quick.forceActiveFocus() }
    function fillBox(text) { quick.text = text; quick.forceActiveFocus() }
    function pin(id, on) { api("POST", "/api/tasks/" + id + "/settings", { pinned: on }, function() { refresh() }) }
    function runNow(t) {       // a repeating task runs again now with its own request
        api("POST", "/api/tasks/" + t.id + "/run", {}, function() { refresh() })
    }
    function openNeeds() { needMenu.open() }
    // Time zone (Welcome, Settings > Display): the service sets the computer's zone and says it in st.tz. Qt follows
    // /etc/localtime by itself; timeZoneUpdated() tells the JS engine, and if the desk's own clock still disagrees
    // (a TZ fixed in its environment), the top bar's clock uses the service's offset, so no restart is needed.
    readonly property string tzZone: (st.tz || {}).zone || ""
    onTzZoneChanged: if (tzZone) Date.timeZoneUpdated()
    function nowHere() {
        var d = new Date(), tz = st.tz
        if (!tz || tz.offset === undefined || tz.offset === null) return d
        var shift = (tz.offset + d.getTimezoneOffset() * 60) * 1000
        return shift === 0 ? d : new Date(d.getTime() + shift)
    }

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
    function everyWord(t) { return (t.routine_paused ? "Paused · " : "") + Words.everyShort(t.schedule, t.trigger) }     // short: Hourly, Daily...
    function schedText(t) { return (t.routine_paused ? "Paused · " : "") + Words.everyLong(t.schedule, t.trigger, home) }  // long: Every day at 07:00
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
    // v0.8.2: an answer's first line is shown in many places as plain text; a "<" is followed by an invisible word
    // joiner, so a Text that would read markup in it (Text.AutoText) shows it as written and never loads a picture.
    function firstLine(md) { var l = plain(md); return l.length ? l[0].replace(/</g, "<\u2060") : "" }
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
        // v0.8.2: the HUD theme is gone (a saved "hud" opens as Default); kept false so older checks still read
        readonly property bool hud: false
        readonly property bool helm: app.themeName === "helm"
        // v0.7 Aurora: midnight blue, emerald teal for actions, champagne gold for "needs you" (gold takes amber's job)
        readonly property bool aurora: app.themeName === "aurora"
        readonly property bool caps: hud || helm          // labels in capitals
        readonly property bool dark: hud || helm || aurora
        readonly property string font: "Ubuntu Sans"
        readonly property string mono: "Ubuntu Sans Mono"
        // Helm palette: warm black, amber, teal, rust, steel blue, olive
        readonly property color c1: "#D4A84B"
        readonly property color c2: "#3FA7A0"
        readonly property color c3: "#DB6A50"          // v0.8.2: lighter rust, so dark ink on it passes 4.5:1
        readonly property color c4: "#6F8FB8"
        readonly property color c5: "#9FB06A"
        readonly property var blocks: [c1, c2, c5, c4, c3]
        // pick(default, hud, helm, aurora); the hud value is no longer used (v0.8.2)
        // v0.8.2 (#98): every text colour passes 4.5:1 on every surface of its theme (tests/look082_test.py)
        function pick(d, h, m, a) { return hud ? h : helm ? m : aurora ? a : d }
        readonly property color bg: pick("#ebe8e2", "#05090f", "#0A0908", "#071B33")
        readonly property color card: pick("#ffffff", "#0a1622", "#15120F", "#0D2747")
        readonly property color cardLine: pick("#dcd7ce", "#1f6f8b", Qt.rgba(0.91, 0.80, 0.65, 0.18), "#2A4B72")
        readonly property color line: pick("#d6d1c7", "#1d4d61", Qt.rgba(0.91, 0.80, 0.65, 0.18), "#2A4B72")
        readonly property color soft: pick("#f3f0ea", "#0c1c2a", Qt.rgba(0.91, 0.80, 0.65, 0.08), "#12304F")
        readonly property color text: pick("#1f1d1a", "#d4f4ff", "#F3E8D8", "#E8EDF3")
        readonly property color muted: pick("#605b53", "#6fa8bd", "#B4A58F", "#A9B8CB")
        readonly property color accent: pick("#2851cc", "#33d6ff", c2, "#00BFA5")
        readonly property color primary: helm ? c1 : accent
        readonly property color inkAccent: pick("#ffffff", "#041018", "#120E0A", "#071B33")
        readonly property color amber: pick("#875600", "#ffb020", "#E8A048", "#D4AF37")
        readonly property color amberSoft: pick("#fff4da", "#241a06", "#1E1710", "#2A2716")
        readonly property color amberText: pick("#7a4e00", "#ffcf6e", "#FFDDB0", "#E9CD6E")
        readonly property color inkAmber: pick("#ffffff", "#1f1400", "#120E0A", "#071B33")
        readonly property color dangerSoft: pick("#fde8ea", "#2a1410", "#2a1410", "#3A1A28")
        // ink on a filled danger, done or chart colour (Helm's and Aurora's are light, so they take dark ink)
        readonly property color inkDanger: pick("#ffffff", "#ffffff", "#120E0A", "#071B33")
        readonly property color inkGood: pick("#ffffff", "#ffffff", "#120E0A", "#071B33")
        readonly property color inkSeries: pick("#ffffff", "#ffffff", "#120E0A", "#071B33")
        readonly property color danger: pick("#b02e3e", "#ff5a6e", "#E2745E", "#FF8A80")
        readonly property color good: pick("#216b46", "#4dffb0", "#9FB86A", "#7ADB8F")
        readonly property color button: pick("#f6f4f0", "#0e2232", "#1C1814", "#11314F")
        readonly property color hover: pick("#ece8e1", "#143247", "#2A241D", "#1A3D63")
        readonly property color rail: pick("#e2ded6", "#07111b", "#0A0908", "#051528")
        readonly property color codeBg: pick("#f3f0ea", "#06101a", "#0F0D0B", "#0A2240")
        readonly property color topBar: pick("#f7f5f1", "#07131e", "#000000", "#051528")
        // v0.8.2 (#98): a switch's off track, at least 3:1 against the card it sits on
        readonly property color switchOff: pick("#7c766b", "#6fa8bd", "#776c5c", "#5f7fa3")
        readonly property int radius: hud ? 2 : helm ? 4 : 8
        readonly property int cardRadius: hud ? 2 : helm ? 4 : 12
        // colours for calendar events and charts
        readonly property var series: helm ? [c2, c1, c4, c5, c3, "#B98BD0"]
                                    : aurora ? ["#00BFA5", "#D4AF37", "#7ADB8F", "#FF8A80", "#B79CFF", "#8FB3E0"]
                                    : ["#2851cc", "#875600", "#216b46", "#b02e3e", "#6b40c4", "#56616e"]
        // the themes for Settings (v0.8.2: three; HUD removed): [id, name, note, preview bg, card, action, needs-you]
        readonly property var all: [["default", "Default", "Light and calm, for daytime", "#ebe8e2", "#ffffff", "#2851cc", "#875600"],
                                    ["helm", "Helm", "Dark with warm gold", "#0A0908", "#15120F", "#D4A84B", "#E8A048"],
                                    ["aurora", "Aurora", "Midnight blue, teal and gold", "#071B33", "#0D2747", "#00BFA5", "#D4AF37"]]
        function nameOf(id) { for (var i = 0; i < all.length; i++) if (all[i][0] === id) return all[i][1]; return "Default" }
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
    // v0.8: the desk's own key (sec08.py): only the desk may change settings and permissions. Read the same way.
    property string deskKeyFile: ""
    property string deskKey: ""
    function loadDeskKey() {
        if (!deskKeyFile) return
        var r = new XMLHttpRequest()
        try { r.open("GET", "file://" + deskKeyFile, false); r.send(null); deskKey = String(r.responseText || "").trim() } catch (e) { deskKey = "" }
    }
    // v0.8: the computer password (GET /api/account): the first start of an installed computer asks you to choose one
    property var acct: ({})
    function loadAcct() { api("GET", "/api/account", null, function(o, code) { if (code === 200 && o) app.acct = o }) }
    Timer { interval: 3000; running: app.online && app.acct.live === undefined; repeat: true; triggeredOnStart: true; onTriggered: app.loadAcct() }
    // Tests only: --fixture=<dir>[,<dir>] answers calls from <dir><path>.json (GET) or <dir>/POST<path>.json,
    // so the desk can be pictured before the service has a field. Live answers are used for everything else.
    property var fixtureDirs: []
    property var stExtra: null          // tests only: keys merged over the state (snapshot hooks)
    function readJson(file) {
        var r = new XMLHttpRequest()
        try { r.open("GET", "file://" + file, false); r.send(null) } catch (e) { return undefined }
        var t = String(r.responseText || "")
        if (!t.trim()) return undefined
        try { return JSON.parse(t) } catch (e2) { return undefined }
    }
    function fixtureRead(method, path) {
        var p = String(path).split("?")[0]
        for (var i = 0; i < fixtureDirs.length; i++) {
            var v = readJson(fixtureDirs[i] + (method === "GET" ? "" : "/" + method) + p + ".json")
            if (v !== undefined) return v
        }
        return undefined
    }
    function api(method, path, body, cb, again) {
        if (fixtureDirs.length && path.indexOf("/api/state") !== 0) {
            var fx = fixtureRead(method, path)
            if (fx !== undefined) { if (cb) Qt.callLater(function() { cb(fx, 200) }); return }
        }
        var x = new XMLHttpRequest()
        x.onreadystatechange = function() {
            if (x.readyState !== XMLHttpRequest.DONE) return
            if (x.status === 401 && !again && tokenFile) { loadToken(); api(method, path, body, cb, true); return }
            if (x.status === 403 && !again && deskKeyFile && String(x.responseText).indexOf("desk_only") >= 0) { loadDeskKey(); api(method, path, body, cb, true); return }
            var obj = null
            try { obj = JSON.parse(x.responseText) } catch (e) {}
            if (x.status >= 400 && obj && obj.error && x.status !== 409 && !(x.status === 404 && (method === "GET" || obj.error === "not found"))) app.say(obj.error)
            if (cb) cb(obj, x.status)
        }
        x.open(method, base + path)
        x.setRequestHeader("Content-Type", "application/json")
        if (token) x.setRequestHeader("X-AIOS-Token", token)
        if (deskKey) x.setRequestHeader("X-AIOS-Desk", deskKey)
        x.send(body === undefined || body === null ? null : JSON.stringify(body))
    }
    function refresh() {
        api("GET", "/api/state", null, function(o, code) {
            var live = (code === 200 && o !== null)
            var fx = app.fixtureDirs.length ? app.fixtureRead("GET", "/api/state") : undefined
            if (!live && fx === undefined) { app.online = false; return }
            var s = live ? o : {}, k
            if (fx !== undefined) for (k in fx) s[k] = fx[k]
            if (app.stExtra) for (k in app.stExtra) s[k] = app.stExtra[k]
            ;["tasks", "pending", "grants", "downloads", "models"].forEach(function(n) { if (!s[n]) s[n] = [] })
            ;["model", "load", "net"].forEach(function(n) { if (!s[n]) s[n] = {} })
            if (!s.cloud) s.cloud = { providers: [] }
            app.online = true; app.st = s; app.checkNotices()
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
        if (winsDemo) return
        api("GET", "/api/windows", null, function(o, code) { if (code === 200 && o) app.wins = o.windows || [] })
    }
    function ask(text, files, meta) {
        text = text.trim()
        if (!text) return
        if (frozen) { say("AI is stopped. Press Resume all to send requests."); return }
        var b = { prompt: text, files: files || [] }, k
        for (k in (meta || {})) b[k] = meta[k]      // spoken: true, screen_text: "...": read as outside text by the service
        if (useFrom) { b.uses = [{ id: useFrom, reruns: false }]; useFrom = "" }
        api("POST", "/api/tasks", b, function() { refresh() })
        page = "desk"
    }
    // v0.6: run one row of the request box's list (QuickSuggest.qml). Opening an app by name needs no model, so it works
    // even while the AI is stopped; a Writer draft or summary is a task like any other.
    function quickRun(row, text) {
        if (!row) return
        if (row.kind === "open") {
            api("POST", "/api/allapps/" + row.app + "/open", {}, function(o, code) {
                if (code !== 200) { say((o && o.error) || "Couldn't open that."); return }
                if (o && o.page) { goPage(o.page); return }
                say(row.title.replace(/^Open /, "Opening ") + ".")
            })
            return
        }
        if (frozen) { say("AI is stopped. Press Resume all to send requests."); return }
        if (row.kind === "draft" || row.kind === "summary") {
            api("POST", "/api/writer/" + row.kind, { text: text }, function(o, code) {
                if (code !== 200 || !o) { say((o && o.error) || "Couldn't start that."); return }
                writerTask = o.task
                refresh()
            })
            return
        }
        ask(text)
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
    // v0.8: a task opens in its own window; test pictures of the old panel (det- hooks) still use it
    function openDetails(id, tab) {
        if (snap.path && !snap.windows) { detailId = id; detailPop.open(); if (tab) detailTab.tab = tab; return }
        winHost.openTask(id, tab)
    }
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
                  "routine.save": "save routine", "routine.change": "change routine", "memory.save": "save note",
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
    // v0.7 plain words: the model's speed in words, not tokens (a token is about three quarters of an English word)
    function wordsPerSec(tps) { return Math.max(1, Math.round((Number(tps) || 0) * 0.75)) }
    function cloudProvider(id) {
        var ps = (st.cloud || {}).providers || []
        for (var i = 0; i < ps.length; i++) if (ps[i].id === id) return ps[i]
        return null
    }
    function modelLabel() {
        var c = st.cloud || {}
        if (c.active) { var p = cloudProvider(c.active); return (p ? p.name.split(" (")[0] : c.active) + " " + (p ? p.model : "") }
        if (!online) return "AI service starting"
        if (loading && loading.name) return loading.name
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
    //       cmd-open-<group> | cmd-find-<word> | cmd-reset (Settings > Command rules: a group open, a search, the reset question)
    Component.onCompleted: {
        var a = Qt.application.arguments
        for (var i = 0; i < a.length; i++) {
            if (a[i].indexOf("--snapshot=") === 0) {
                var parts = a[i].substring(11).split(":")
                snap.path = parts[0]; snap.interval = parseInt(parts[1] || "3000")
                if (parts[2]) { var pg = parts[2].split("/"); app.page = pg[0]; if (pg[1]) { if (pg[0] === "desk") app.viewPick = pg[1]; else if (pg[0] === "apps") app.appsTab = pg[1]; else if (pg[0] === "allapps") app.allAppsOpen = pg[1]; else app.settingsTab = pg[1] } }
                if (parts[3]) app.themeName = parts[3]
                snap.open = parts[4] || ""
                snap.start(); opener.start()
            }
            if (a[i].indexOf("--fixture=") === 0) app.fixtureDirs = a[i].substring(10).split(",").filter(function(d) { return d !== "" })
            // tests: another window size, applied once the window is built (resizing nested layouts
            // while they are still being created crashes Qt 6.4)
            if (a[i].indexOf("--size=") === 0) { var wh = a[i].substring(7).split("x"); sizer.w = parseInt(wh[0]); sizer.h = parseInt(wh[1]); sizer.start() }
            // Maximize only once the window is built: changing its size while the nested layouts are
            // still being created crashes Qt 6.4 (seen on a small 800x600 VM screen, ARM64 in UTM).
            if (a[i] === "--maximize") maximizer.start()
            if (a[i].indexOf("--api=") === 0) app.base = a[i].substring(6)   // tests: another service port
            if (a[i].indexOf("--token-file=") === 0) { app.tokenFile = a[i].substring(13); app.loadToken() }
            if (a[i].indexOf("--desk-key-file=") === 0) { app.deskKeyFile = a[i].substring(16); app.loadDeskKey() }
        }
    }
    // Tests only: merge <fixture dir>/states/<name>.json over the state (several names: a+b)
    function snapState(name) {
        name.split("+").forEach(function(n) {
            for (var i = 0; i < app.fixtureDirs.length; i++) {
                var v = app.readJson(app.fixtureDirs[i] + "/states/" + n + ".json")
                if (v === undefined) continue
                var s = app.stExtra || {}, k
                for (k in v) s[k] = v[k]
                app.stExtra = s
                break
            }
        })
        app.refresh()
    }
    Timer {
        id: opener
        interval: Math.max(200, snap.interval - 1600)
        onTriggered: {
            var all0 = snap.open.split(",")     // several hooks: a,b
            for (var n = 0; n < all0.length; n++) app.openHook(all0[n])
        }
    }
    // v0.5 hooks: stop | seal | loading | acting | meeting | voice | ocr | approvals | approval-mail | approval-invite |
    //   approval-system | approval-routine | approval-routine-change | history | safety | phone | telegram | voice-settings | privacy | empty (Home first start) |
    //   card (Home: the first marker's card) | tip (Home: hover the first marker) | rings-timeline | state-<name> |
    //   speak | read-screen (press the Speak or Read-screen button) | welcome (first start: no model, time zone not
    //   chosen; states/first-start.json) | welcome-tz (its time zone step) | tz-pick (Settings > Display: the list open)
    function openHook(o) {
            if (o === "stop") snapState("frozen")
            else if (o === "seal") snapState("seal")
            else if (o === "loading") { snapState("loading"); loadTimer.start() }
            else if (o === "acting") snapState("acting")
            else if (o === "meeting") snapState("meeting")
            else if (o === "voice") { snapState("voice"); app.listening = true; app.listenText = "" }
            else if (o === "ocr") { ocrPop.open(); ocrPop.read("screen") }
            else if (o === "speak" || o === "read-screen") { pressHook.what = o; pressHook.start() }   // after the state is in
            else if (o === "approval-routine" || o === "approval-routine-change") {
                // a routine to save ("every weekday at 8 summarize my mail"), or one to change and one to delete
                snapState(o === "approval-routine" ? "approvals-routine" : "approvals-routine-change"); apprPop.only = "routine"; apprTimer.start()
            }
            else if (o === "approvals" || o.indexOf("approval-") === 0) {
                snapState("approvals"); apprPop.only = o === "approvals" ? "" : o.substring(9); apprTimer.start()
            }
            else if (o === "history") app.setView("history")
            else if (o === "safety") app.page = "safety"
            else if (o === "phone" || o === "telegram" || o === "privacy") app.openSettings(o)
            else if (o === "voice-settings") app.openSettings("voice")
            else if (o === "phone-pair") { app.openSettings("phone"); settingsPage.hook("phone-pair") }
            else if (o === "empty") { snapState("empty"); homeHook.what = "empty"; homeHook.start() }
            else if (o === "card" || o === "tip" || o === "rings-timeline" || o.indexOf("map-") === 0) { homeHook.what = o; homeHook.start() }
            else if (o.indexOf("state-") === 0) snapState(o.substring(6))
            else if (o === "first-password" || o === "first-password-typed") { app.acct = { needs_password: true, live: false, installed: true }
                                                                               if (o === "first-password-typed") firstPw.fill("Blue-harbour7", "Blue-harbour7") }
            else if (o === "welcome" || o === "welcome-tz" || o === "welcome-hide") { snapState("first-start")
                if (app.acct.live === undefined) app.acct = { live: false, installed: false, needs_password: false }   // FS-2: Welcome waits for it
                if (o === "welcome-tz") welcomeHook.start(); if (o === "welcome-hide") welcomeBox.hideNext = true }
            else if (o.indexOf("tz-") === 0) settingsPage.hook(o)      // tz-pick: Settings > Display, the time zone list open
            else if (o === "sec-guard-tries") { app.page = "safety"; safetyPage.guardCompact = true }
            else if (o.indexOf("sec-you") === 0 || o.indexOf("sec-pol") === 0) settingsPage.hook(o)   // v0.7: Settings > System prompt and profile / Policies
            else if (o.indexOf("net-") === 0) settingsPage.hook(o)     // v0.7 net: net-search[-test|-feedtest|-pw], net-home
            else if (o.indexOf("cmd-") === 0) settingsPage.hook(o)     // cmd-open-<group> | cmd-find-<word> | cmd-reset: Settings > Command rules
            else if (o.indexOf("mem-") === 0) settingsPage.hook(o)     // v0.8: mem-try-<words>: Settings > Storage > Finding notes, Try an ask
            else app.oldHook(o)
    }
    Timer { id: loadTimer; interval: 300; onTriggered: if (app.loading) loadPop.open() }
    Timer { id: welcomeHook; interval: 500; onTriggered: welcomeBox.step = "tz" }
    Timer { id: apprTimer; interval: 300; onTriggered: apprPop.open() }
    Timer { id: pressHook; property string what: ""; interval: 700
            onTriggered: if (what === "speak") app.startListening(); else app.readScreen() }
    Timer { id: homeHook; property string what: ""; interval: what.indexOf("map-") === 0 ? 1500 : 300; onTriggered: deskPage.homeHook(what) }
    function oldHook(o) {
            if (o === "menu") agentMenu.open()
            else if (o === "menu-safety") { agentMenu.open(); app.menuSafetyOpen = true }
            else if (o === "menu-themes") { agentMenu.open(); app.menuThemesOpen = true }
            else if (o.indexOf("menu-find-") === 0) { app.menuQ = o.substring(10); agentMenu.open() }
            else if (o === "power") powerMenu.open()
            else if (o === "model") modelMenu.open()
            else if (o === "wifi") wifiMenu.open()
            else if (o === "fan") app.fanOpen = true
            else if (o === "wins-none") { app.winsDemo = true; app.wins = []; app.fanOpen = true }
            else if (o === "fan-demo" || o === "wins-demo" || o === "wins-many") {   // test pictures only: made-up windows
                app.winsDemo = true
                var wd = [{ app: "firefox", name: "Firefox", title: "Flight prices", focused: true }, { app: "net.thunderbird.Thunderbird", name: "Thunderbird", title: "Inbox - alex" },
                          { app: "net.thunderbird.Thunderbird", name: "Thunderbird", title: "Sign in - Google Accounts" }, { app: "foot", name: "Svareon Terminal", title: "~/projects/weather" },
                          { app: "libreoffice-writer", name: "LibreOffice Writer", title: "Q3 report.odt", minimized: true }]
                if (o === "wins-many") for (var wm = 1; wm <= 6; wm++) wd.splice(4, 0, { app: "org.qt-project.qml", name: "Svareon", title: "Task " + wm + " · Svareon", own: true })
                app.wins = wd
                app.fanOpen = true
            }
            else if (o.indexOf("taskwin-") === 0 || o.indexOf("editor-") === 0) winShot.take(o)   // v0.8: a task or editor window
            else if (o === "power-ask") app.power("shutdown")
            else if (o === "help") helpPop.open()
            else if (o === "wizard") skillsPage.openWizard()
            else if (o.indexOf("wizard-") === 0) skillsPage.openWizard(parseInt(o.substring(7)))
            else if (o === "skills-yours") skillsPage.showYours()
            else if (o === "add-mcp") toolsPage.openAdd("mcp")
            else if (o === "sandbox-ask") settingsPage.askSandboxOff()
            else if (o.indexOf("type-") === 0) app.fillBox(o.substring(5).replace(/_/g, " "))   // type-<words, _ for space>: text in the request box
            else if (o === "add-api") toolsPage.openAdd("api")
            else if (o.indexOf("mem-") === 0) {}   // handled by MemoryPage
            else if (o.indexOf("det-") === 0) {   // det-<words in title, _ for space>[~conv|task|did|load[~scroll y, or end]]
                var q = o.substring(4).split("~"), tl = app.st.tasks || []
                for (var k = 0; k < tl.length; k++) if (tl[k].title.indexOf(q[0].replace(/_/g, " ")) >= 0) { app.openDetails(tl[k].id); break }
                if (q[1] === "load") detailTab.showLoad = true
                else if (q[1]) detailTab.tab = q[1]
                if (q[2]) { detScroll.y = parseInt(q[2]) || 100000; detScroll.start() }   // ~<tab>~<y>: scrolled down
            }
            else if (o.indexOf("details-") === 0) {     // v0.8: one task's window, by id; details-<id>-task opens "This task"
                var dp = o.substring(8).split("-"); app.openDetails(dp[0]); if (dp[1]) detailTab.tab = dp[1] }
            else if (o === "details") { var ts = app.st.tasks || []; if (ts.length) app.openDetails(ts[0].id) }
            else if (o === "needs") needMenu.open()
            else if (o === "bell") noteMenu.open()
            else if (o === "toast") { var nn = app.st.notices || []; if (nn.length) app.noteToasts = [{ n: nn[0], until: Date.now() + 60000 }] }
            else if (o === "edit") app.dashEdit = true
            else if (o.indexOf("dash-") === 0) app.dashDemo = o.substring(5)
            else if (o.indexOf("deck-") === 0) app.deckDemo = o.substring(5)
            else if (o.indexOf("writer-") === 0) app.writerDemo = "writer_" + o.substring(7)
            else if (o.indexOf("quick-") === 0) { app.quickDemo = o.substring(6).replace(/_/g, " "); quick.text = app.quickDemo }
            else if (o === "pick" || o === "use") {
                var all = app.st.tasks || [], hit = all.filter(function(t) { return (t.uses || []).length > 0 })[0]
                var done = all.filter(function(t) { return !!t.last_result })[0]
                if (o === "pick" && hit) app.mapPick = hit.id
                if (o === "use" && done) app.useResult(done.id)
            }
    }
    Timer { id: maximizer; property bool wanted: false; interval: 400; onTriggered: { wanted = true; app.visibility = Window.Maximized } }
    // When the screen changes size after the desk opened (a slow VM switching to its full
    // resolution, or a new size picked in Settings), fill the new size: the compositor keeps the
    // old maximized size otherwise and the desk sits in a corner (seen on ARM64 virtio-gpu).
    readonly property int scrW: Screen.width
    readonly property int scrH: Screen.height
    onScrWChanged: if (maximizer.wanted) remax.restart()
    onScrHChanged: if (maximizer.wanted) remax.restart()
    // Some compositors don't resize a maximized window when the screen changes, and Qt may not
    // hear about the change at all: so also compare the desk with the screen every few seconds.
    // At most 3 tries per screen size, so a screen that won't let the desk grow can't cause a loop.
    property string fitFor: ""
    property int fitTries: 0
    Timer {
        interval: 4000; repeat: true; running: maximizer.wanted
        onTriggered: {
            if (Screen.width < 320 || Screen.height < 240) return
            if (app.width >= Screen.width - 8 && app.height >= Screen.height - 8) return
            var key = Screen.width + "x" + Screen.height
            if (key !== app.fitFor) { app.fitFor = key; app.fitTries = 0 }
            if (app.fitTries >= 3) return
            app.fitTries++
            remax.restart()
        }
    }
    Timer {
        id: remax; interval: 800
        onTriggered: {
            console.log("screen is " + Screen.width + "x" + Screen.height + ", desk is " + app.width + "x" + app.height + ": filling the screen again")
            app.visibility = Window.Windowed; remax2.start()
        }
    }
    Timer { id: remax2; interval: 400; onTriggered: { app.visibility = Window.Maximized; console.log("desk is now " + app.width + "x" + app.height) } }
    Timer { id: sizer; property int w: 0; property int h: 0; interval: 400; onTriggered: { app.width = w; app.height = h } }
    Timer { id: detScroll; property int y: 0; interval: 400; onTriggered: detailTab.scrollTo(y) }
    // v0.8 test pictures of the new windows: taskwin-<words in title, _ for space>[~tab][~acting] | editor-<absolute path or new>[~edit|split|preview][~by-ai][~close]
    WindowHost { id: winHost }
    Timer {
        id: winShot
        property string o: ""
        interval: 500
        function take(h) {
            o = h; snap.windows = true
            if (h.indexOf("taskwin-") === 0) {
                var q = h.substring(8).split("~"), tl = app.st.tasks || []
                for (var k = 0; k < tl.length; k++) if (tl[k].title.indexOf(q[0].replace(/_/g, " ")) >= 0) { winHost.openTask(tl[k].id, q[1] === "acting" ? "" : (q[1] || "")); break }
            } else {
                var e = h.substring(7).split("~")
                winHost.openEditor({ path: e[0] === "new" ? "" : e[0], by: e.indexOf("by-ai") > 0 ? "ai" : "you" })
            }
            start()
        }
        onTriggered: {
            var w = o.indexOf("taskwin-") === 0 ? winHost.lastTask() : winHost.lastEditor()
            if (!w) return
            var v = o.split("~")
            if (o.indexOf("editor-") === 0 && ["edit", "split", "preview"].indexOf(v[1]) >= 0) w.editor.view = v[1]
            if (o.indexOf("editor-") === 0 && v.indexOf("close") > 0) { w.editor.savedText += " "; w.editor.askClose() }
            if (o.indexOf("taskwin-") === 0 && v.indexOf("acting") > 0) w.demoActing = true
            // a window that was never on a screen (test pictures run offscreen) lays out once more before its picture
            w.width = w.width + 1; winShot2.w = w; winShot2.start()
        }
    }
    Timer { id: winShot2; property var w: null; interval: 300; onTriggered: { w.width = w.width - 1; snap.target = w.contentItem }
    }
    Timer {
        id: snap
        property string path: ""
        property string open: ""
        property var target: null       // v0.8: a task or editor window's drawing instead of the desk's
        property bool windows: false    // v0.8: openDetails opens task windows even in a test picture
        onTriggered: { var ok = (snap.target || app.contentItem.parent || app.contentItem).grabToImage(function(r) { console.log("snapshot saved", r.saveToFile(snap.path)); Qt.quit() }); console.log("grab requested", ok) }
    }

    // ------------------------------------------------------------------ small parts
    // Line icons drawn from 24 px SVG paths (the design's own), for Canvas: paintIcon(ctx, name, size, colour)
    readonly property var iconPaths: ({
        shield: "M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z M8.5 12l2.5 2.5 4.5-5",
        shieldPlain: "M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z",
        lock: "M7 11V8C7 5.2 9.2 3 12 3C14.8 3 17 5.2 17 8v3 M5 11h14v10H5z M12 15v2.5",
        mic: "M9 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0z M5 11a7 7 0 0 0 14 0M12 18v3",
        scan: "M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3 M8 10h8M8 14h5",
        warn: "M12 3l10 18H2z M12 10v5",
        phone: "M8.5 2h7a2.5 2.5 0 0 1 2.5 2.5v15a2.5 2.5 0 0 1-2.5 2.5h-7A2.5 2.5 0 0 1 6 19.5v-15A2.5 2.5 0 0 1 8.5 2z M9 12l2 2 4-4",
        proofread: "M4 20h4L19 9l-4-4L4 16zM14 6l4 4",
        mail: "M3 6h18v12H3zM3 7l9 6 9-6",
        files: "M3 7h6l2 2h10v10H3zM9 14h6",
        translate: "M4 6h9M8 4v2c0 4-2 7-4 8M6 10c1 2 3 3 5 3M13 20l4-9 4 9M14.5 17h5",
        fix: "M14 6a4 4 0 0 0-5 5l-6 6 3 3 6-6a4 4 0 0 0 5-5l-2 2-3-3z",
        meeting: "M9 3h6v11H9zM5 11a7 7 0 0 0 14 0M12 18v3",
        spark: "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6",
        // v0.6: the grouped menu and All apps
        home: "M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z",
        cal: "M4 6h16v14H4z M4 10h16 M8 3v5 M16 3v5",
        memory: "M6 3h12v18l-6-4-6 4z",
        apps: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
        model: "M7 7h10v10H7z M9 3v4 M15 3v4 M9 17v4 M15 17v4 M3 9h4 M3 15h4 M17 9h4 M17 15h4",
        skill: "M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z",
        tools: "M9 3v6 M15 3v6 M6 9h12v3a6 6 0 0 1-12 0z M12 18v3",
        routine: "M20 12a8 8 0 1 1-2.3-5.6 M20 4v4h-4 M12 8v4l3 2",
        globe: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z M3 12h18 M12 3c3 3.5 3 14.5 0 18 M12 3c-3 3.5-3 14.5 0 18",
        gear: "M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6z M12 2v3 M12 19v3 M2 12h3 M19 12h3 M4.9 4.9l2.1 2.1 M17 17l2.1 2.1 M4.9 19.1L7 17 M17 7l2.1-2.1",
        term: "M3 5h18v14H3z M7 9l3 3-3 3 M12 15h5",
        folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 10h18",
        doc: "M6 3h8l4 4v14H6z M14 3v4h4 M9 12h6 M9 16h6",
        sheet: "M4 4h16v16H4z M4 10h16 M4 15h16 M10 4v16",
        fox: "M12 3a9 9 0 1 0 9 9 M21 12c0-3-2-6-5-7 1 2 0 4-2 4-3 0-4 3-2 5",
        edit: "M4 20h4L19 9l-4-4L4 16z M14 6l4 4",
        pulse: "M3 12h4l2-5 4 10 2-5h6",
        slides: "M3 5h18v12H3z M12 17v4 M8 21h8 M7 9h6 M7 12h10",
        mailbox: "M3 6h18v12H3z M3 7l9 6 9-6 M17 3v3",
        pic: "M3 5h18v14H3z M3 16l5-5 4 4 3-3 6 6 M15 8.5h.01",
        play: "M3 5h18v14H3z M10 9v6l5-3z",
        key: "M8 16a4 4 0 1 1 0-8a4 4 0 1 1 0 8z M12 12h9 M18 12v3 M21 12v3",
        pen: "M12 3l7 10-7 8-7-8z M12 3v10 M12 13h.01",
        log: "M5 5h14M5 10h14M5 15h9M5 20h6",
        help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.7v.5M12 17h.01",
        powerIcon: "M12 3v8M6.3 6.8a8 8 0 1 0 11.4 0",
        plus: "M12 5v14M5 12h14",
        flow: "M3 5h4M3 12h4M3 19h4M7 5c6 0 6 7 14 7M7 19c6 0 6-7 14-7M7 12h14",
        chev: "M9 6l6 6-6 6",
        // v0.7: Look > Themes, and the wallpaper row
        palette: "M12 3a9 9 0 1 0 0 18c1.1 0 1.6-.8 1.6-1.6 0-.9-.7-1.3-.7-2.1 0-.9.7-1.5 1.6-1.5H17a4 4 0 0 0 4-4c0-4.7-4-8.8-9-8.8z M7.5 11.5h.01 M10 7.5h.01 M14.5 7.5h.01 M17 11h.01",
        wallpaper: "M4 5h16v14H4z M4 15l5-5 4 4 3-3 4 4",
        tick: "M5 12.5l4.5 4.5L19 7",
        close: "M6 6l12 12M18 6L6 18",
        history: "M4 12a8 8 0 1 0 2.3-5.6 M4 4v4h4 M12 8v4l3 2"
    })
    function paintIcon(c, name, size, ink) {
        c.save(); c.scale(size / 24, size / 24)
        c.strokeStyle = ink; c.lineWidth = 2; c.lineCap = "round"; c.lineJoin = "round"
        c.beginPath(); c.path = iconPaths[name] || iconPaths.spark; c.stroke()
        c.restore()
    }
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
                if (app.iconPaths[ib.icon]) { app.paintIcon(c, ib.icon, 22, ib.ink); return }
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
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: mr.text; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(14)
                   font.weight: mr.checked ? Font.DemiBold : Font.Normal; color: mr.danger ? app.th.danger : app.th.text }
            Text { textFormat: Text.PlainText; text: mr.hint; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
        }
        MouseArea { id: mra; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (mr.enabled2) mr.clicked() }
    }
    component MenuIconRow: Rectangle {  // v0.6 grouped menu row
        id: mir
        property string icon: "spark"
        property string text: ""
        property string sub: ""
        property string meta: ""
        property string badge: ""
        property string addTip: ""
        property bool checked: false
        property bool hasSub: false
        property bool open: false
        property bool indent: false
        property bool side: false          // opens a side menu (the chevron keeps pointing right)
        signal clicked()
        signal add()
        Layout.fillWidth: true; implicitHeight: sub !== "" ? 44 : 34
        radius: app.th.radius
        color: mira.containsMouse ? app.th.hover : (open || checked ? app.th.soft : "transparent")
        Accessible.role: Accessible.MenuItem; Accessible.name: text
        MouseArea { id: mira; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mir.clicked() }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: mir.indent ? 26 : 10; anchors.rightMargin: 8; spacing: 10
            LineIcon { width: 16; height: 16; name: mir.icon; ink: mir.checked ? app.th.primary : app.th.text }
            ColumnLayout { Layout.fillWidth: true; spacing: 0
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: mir.text; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(14)
                       font.weight: mir.checked ? Font.DemiBold : Font.Normal; color: app.th.text }
                Text { textFormat: Text.PlainText; visible: mir.sub !== ""; Layout.fillWidth: true; text: mir.sub; elide: Text.ElideRight
                       font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted } }
            Text { textFormat: Text.PlainText; visible: mir.meta !== ""; Layout.maximumWidth: 110; elide: Text.ElideRight; text: mir.meta
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Rectangle { visible: mir.badge !== ""; implicitHeight: 20; implicitWidth: bdt.implicitWidth + 12; radius: 10; color: app.th.amberSoft
                Text { textFormat: Text.PlainText; id: bdt; anchors.centerIn: parent; text: mir.badge; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; color: app.th.amberText } }
            Rectangle { visible: mir.addTip !== ""; implicitWidth: 24; implicitHeight: 24; radius: app.th.radius
                        color: adma.containsMouse ? app.th.button : "transparent"; border.width: 1; border.color: app.th.line
                        Accessible.name: mir.addTip
                LineIcon { anchors.centerIn: parent; width: 14; height: 14; name: "plus" }
                MouseArea { id: adma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mir.add() }
                ToolTip.visible: adma.containsMouse; ToolTip.text: mir.addTip; ToolTip.delay: 400 }
            LineIcon { visible: mir.hasSub; width: 14; height: 14; name: "chev"; ink: app.th.muted; rotation: mir.open && !mir.side ? 90 : 0 }
        }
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
        color: on ? app.th.primary : app.th.switchOff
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
            // Crowding: at 1280 px with the acting pill and a Needs-you pill the bar is full, so the clock
            // drops the day first and then the Needs-you pill shows only its number.
            TextMetrics { id: needTm; font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                          text: app.th.up(app.needCount === 1 ? "1 needs you" : app.needCount + " need you") }
            readonly property real fixedW: menuBtn.width + viewSwitch.width + stopBtn.width + 4 * 40 + 22 + 6 * 12 + (app.th.caps ? needTm.text.length : 0)
            readonly property real needFullW: app.needCount > 0 ? needTm.advanceWidth + 41 : 0
            readonly property bool compactClock: fixedW + 92 + needFullW + 170 + (app.acting ? 200 : 0) > width
            readonly property bool compactNeed: fixedW + 52 + needFullW + 130 + (app.acting ? 160 : 0) > width
            // A small screen (800x600 without scaling): the menu shows only its mark, the view names get tighter,
            // the model chip shows only its dot, and the Wi-Fi icon goes (it is also in the Svareon menu's status).
            readonly property bool tiny: width < 1000
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 12
                spacing: app.width < 1400 ? 6 : 8
                // The Svareon menu button
                Rectangle {
                    id: menuBtn
                    Layout.preferredHeight: 44; Layout.preferredWidth: mrow.implicitWidth + 24
                    radius: app.th.radius
                    color: agentMenu.visible ? app.th.hover : (mbma.containsMouse ? app.th.hover : "transparent")
                    Row {
                        id: mrow; anchors.centerIn: parent; spacing: 9
                        Image {         // v0.7: Svareon's ascending wings (platinum and teal on dark themes, navy and teal on Default)
                            width: 30; height: 23; anchors.verticalCenter: parent.verticalCenter
                            source: app.th.dark ? "brand/wings-dark.png" : "brand/wings-light.png"
                            fillMode: Image.PreserveAspectFit; smooth: true; mipmap: true
                            sourceSize.width: 128; sourceSize.height: 96
                            Accessible.ignored: true
                        }
                        Text { visible: !topbar.tiny; text: app.th.caps ? "SVAREON" : "Svareon"; anchors.verticalCenter: parent.verticalCenter
                               font.family: app.th.font; font.pixelSize: app.fs(app.width < 1400 ? 15 : 17); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? (app.width < 1400 ? 1 : 2) : 0; color: app.th.text }
                        Text { text: "▾"; font.pixelSize: app.fs(12); color: app.th.muted; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea { id: mbma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: agentMenu.open() }
                }
                // Home | Dashboard | Deck | History, next to the menu (v0.8: no Map)
                Rectangle {
                    id: viewSwitch
                    Layout.leftMargin: 4
                    implicitWidth: vrow.implicitWidth + 8; implicitHeight: 40
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 20
                    color: app.th.card; border.width: 1; border.color: app.th.line
                    Row {
                        id: vrow; anchors.centerIn: parent; spacing: 2
                        Repeater {
                            model: [["home", "Home"], ["dashboard", "Dashboard"], ["deck", "Deck"], ["history", "History"]]
                            delegate: Rectangle {
                                readonly property bool on: app.page === "desk" && app.deskView === modelData[0]
                                readonly property bool badge: modelData[0] === "deck" && app.needCount > 0 && !on && app.deskView !== "home"
                                width: vl.implicitWidth + (badge ? vb.width + 6 : 0) + (topbar.tiny ? 12 : app.width < 1400 ? 22 : 28); height: 32
                                radius: app.th.hud ? 2 : app.th.helm ? 3 : 16
                                color: on ? app.th.primary : (vma.containsMouse ? app.th.hover : "transparent")
                                Text { id: vl; x: topbar.tiny ? 6 : app.width < 1400 ? 11 : 14; anchors.verticalCenter: parent.verticalCenter
                                       text: app.th.up(modelData[1]); font.family: app.th.font; font.pixelSize: app.fs(topbar.tiny ? 11 : app.width < 1400 ? 12 : 13); font.weight: Font.DemiBold
                                       font.letterSpacing: app.th.caps ? (topbar.tiny ? 0 : app.width < 1400 ? 0.5 : 1) : 0; color: parent.on ? app.th.inkAccent : app.th.text }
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
                Item { Layout.fillWidth: true; Layout.minimumWidth: 4; Layout.preferredWidth: 4 }
                // The model chip: model, speed and load, or the loading progress. Opens the status panel
                // (or, while the model loads, the loading card).
                Rectangle {
                    id: statusPill
                    readonly property int working: (app.st.tasks || []).filter(function(t) { return t.state === "working" && !t.paused }).length
                    readonly property string info: {
                        var p = [working ? working + " working" : "Ready"]
                        if (app.st.model.tokens_per_sec && !(app.st.cloud || {}).active) p.push("about " + app.wordsPerSec(app.st.model.tokens_per_sec) + " words/s")
                        if ((app.st.grants || []).length) p.push((app.st.grants || []).length + " access open")
                        p.push("CPU " + Math.round((app.st.load || {}).cpu || 0) + "%")
                        return p.join(" · ")
                    }
                    readonly property real natural: 14 + 8 + 8 + pmodel.implicitWidth + 10 + (app.loading ? 70 + 8 + ppct.implicitWidth : pinfo.visible ? pinfo.implicitWidth : -8) + 10 + 12 + 14
                    Layout.fillWidth: true
                    Layout.preferredHeight: 38
                    Layout.preferredWidth: topbar.tiny ? 44 : Math.min(470, natural)
                    Layout.maximumWidth: topbar.tiny ? 44 : Math.min(470, natural)
                    Layout.minimumWidth: topbar.tiny ? 40 : 120
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 19
                    color: (modelMenu.visible || loadPop.visible) ? app.th.soft : (spma.containsMouse ? app.th.hover : app.th.card)
                    border.width: 1; border.color: app.th.line
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: topbar.tiny ? 10 : 14; anchors.rightMargin: topbar.tiny ? 10 : 14; spacing: 8
                        Rectangle { id: pdot; Layout.preferredWidth: 8; Layout.preferredHeight: 8; radius: app.th.helm ? 0 : 4
                                    color: !app.online ? app.th.muted : app.loading ? app.th.amber : app.needCount ? app.th.amber : (app.st.model.status === "ready" || (app.st.cloud || {}).active) ? app.th.good : app.st.model.status === "loading" ? app.th.amber : app.th.muted }
                        Text { id: pmodel; visible: !topbar.tiny; Layout.fillWidth: true; Layout.maximumWidth: implicitWidth; Layout.minimumWidth: 40
                               text: app.modelLabel(); elide: Text.ElideRight
                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                        Rectangle { visible: !!app.loading; Layout.preferredWidth: 70; Layout.preferredHeight: 6; radius: 3; color: app.th.soft; clip: true
                                    Rectangle { height: parent.height; radius: 3; color: app.th.primary; width: parent.width * Math.min(100, app.loading ? (app.loading.pct || 0) : 0) / 100 } }
                        Text { id: ppct; visible: !!app.loading; text: app.loading ? Math.round(app.loading.pct || 0) + "%" : ""
                               font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                        Text { textFormat: Text.PlainText; id: pinfo; visible: !app.loading && !(app.acting && app.width < 1400) && !(topbar.compactClock && app.width < 1400); Layout.fillWidth: true; elide: Text.ElideRight
                               text: statusPill.info; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                        Text { id: parr; text: "▾"; font.pixelSize: app.fs(11); color: app.th.muted }
                    }
                    MouseArea { id: spma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: if (app.loading) loadPop.open(); else modelMenu.open() }
                }
                // AI is acting: whenever the AI uses the mouse and keyboard, changes a setting, sends mail or reads the screen
                Rectangle {
                    id: actPill
                    visible: !!app.acting
                    readonly property real natural: actRow.implicitWidth + 28
                    Layout.fillWidth: true; Layout.preferredHeight: 36
                    Layout.preferredWidth: natural; Layout.maximumWidth: natural; Layout.minimumWidth: 150
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 18
                    color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                    RowLayout {
                        id: actRow; anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14; spacing: 8
                        Rectangle { Layout.preferredWidth: 10; Layout.preferredHeight: 10; radius: app.th.helm ? 0 : 5; color: app.th.amber
                                    SequentialAnimation on opacity { running: actPill.visible && app.motion; loops: Animation.Infinite
                                        NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 } } }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                               text: "AI is acting" + (app.acting && app.acting.what ? " · " + app.acting.what : "")
                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.amberText }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; hoverEnabled: true
                                onClicked: if (app.acting && app.acting.task) app.openDetails(app.acting.task)
                                ToolTip.visible: containsMouse; ToolTip.delay: 500
                                ToolTip.text: app.acting ? (app.acting.title ? app.acting.title + ": " : "") + (app.acting.what || "") : "" }
                }
                Item { Layout.fillWidth: true; Layout.minimumWidth: 4; Layout.preferredWidth: 4 }
                // Stop: freezes every AI action at once (also Super + Esc)
                Rectangle {
                    id: stopBtn
                    Layout.preferredHeight: 36; Layout.preferredWidth: stopRow.implicitWidth + 28
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 18
                    color: app.frozen ? app.th.danger : (stma.containsMouse ? Qt.rgba(app.th.danger.r, app.th.danger.g, app.th.danger.b, 0.1) : "transparent")
                    border.width: 2; border.color: app.th.danger
                    Row {
                        id: stopRow; anchors.centerIn: parent; spacing: 7
                        Rectangle { width: 11; height: 11; radius: 2; anchors.verticalCenter: parent.verticalCenter; color: app.frozen ? app.th.inkDanger : app.th.danger }
                        Text { text: app.th.up(app.frozen ? "Stopped" : "Stop"); anchors.verticalCenter: parent.verticalCenter
                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1 : 0
                               color: app.frozen ? app.th.inkDanger : app.th.danger }
                    }
                    MouseArea { id: stma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.stopAll()
                                ToolTip.visible: containsMouse; ToolTip.delay: 500; ToolTip.text: "Stop all AI actions (Super + Esc)" }
                }
                // Needs you: only when something waits for you
                Rectangle {
                    id: needPill
                    visible: app.needCount > 0
                    Layout.preferredHeight: 36; Layout.preferredWidth: nprow.implicitWidth + 26
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 18
                    color: npma.containsMouse ? Qt.darker(app.th.amberSoft, 1.04) : app.th.amberSoft
                    border.width: 1; border.color: app.th.amber
                    Row {
                        id: nprow; anchors.centerIn: parent; spacing: 7
                        Rectangle { width: 8; height: 8; radius: app.th.helm ? 0 : 4; color: app.th.amber; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: topbar.compactNeed ? String(app.needCount) : needTm.text; anchors.verticalCenter: parent.verticalCenter
                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.amberText }
                    }
                    MouseArea { id: npma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: needMenu.open()
                                ToolTip.visible: topbar.compactNeed && containsMouse; ToolTip.delay: 300; ToolTip.text: app.needCount === 1 ? "1 needs you" : app.needCount + " need you" }
                }
                // Safety page, with the number of blocked attempts today
                IconBtn {
                    id: safetyBtn
                    icon: "shield"; flat: true; tip: "Safety" + ((app.safety.blocked_today || 0) > 0 ? ", " + app.safety.blocked_today + " blocked today" : "")
                    color: app.page === "safety" ? app.th.soft : (ima2.containsMouse ? app.th.hover : "transparent")
                    onClicked: app.page = "safety"
                    MouseArea { id: ima2; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
                    Rectangle {
                        visible: (app.safety.blocked_today || 0) > 0
                        x: parent.width - 17; y: 2; width: Math.max(16, sbt.implicitWidth + 8); height: 16; radius: app.th.helm ? 2 : 8; color: app.th.danger
                        Text { id: sbt; anchors.centerIn: parent; text: app.safety.blocked_today || 0; font.family: app.th.mono; font.pixelSize: app.fs(10); font.weight: Font.Bold; color: app.th.inkDanger }
                    }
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
                    visible: !topbar.tiny
                    icon: (app.st.net || {}).wifi ? "wifi" : (app.st.net || {}).wired ? "wired" : "wifi-off"
                    tip: (app.st.net || {}).wifi ? "Wi-Fi: " + app.st.net.wifi : (app.st.net || {}).wired ? "Wired network" : "Offline"
                    flat: true
                    onClicked: wifiMenu.open()
                }
                Text {
                    id: clock
                    Layout.leftMargin: 2; Layout.rightMargin: 2
                    font.family: app.th.mono; font.pixelSize: app.fs(14); font.weight: Font.DemiBold
                    color: app.th.helm ? app.th.c1 : app.th.text
                    Timer { interval: 1000; running: true; repeat: true; triggeredOnStart: true
                            onTriggered: clock.text = Qt.formatDateTime(app.nowHere(), topbar.compactClock ? "hh:mm" : "ddd hh:mm") }
                }
                IconBtn { id: powerBtn; icon: "power"; tip: "Power"; flat: true; onClicked: powerMenu.open() }
            }
        }

        // ---------------------------------------------------------------- Stop pressed: everything is frozen
        Rectangle {
            id: frozenBar
            visible: app.frozen
            anchors.top: topbar.bottom; anchors.topMargin: app.th.helm ? 5 : 0
            width: parent.width; height: visible ? 54 : 0; z: 3
            color: app.th.dangerSoft
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 2; color: app.th.danger }
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 20; anchors.rightMargin: 20; spacing: 14
                Rectangle { Layout.preferredWidth: 18; Layout.preferredHeight: 18; radius: 3; color: app.th.danger }
                Text {
                    Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.StyledText
                    text: "<b>All AI actions are frozen.</b> <font color='" + app.th.muted + "'>" +
                          Esc.esc(app.safety.frozen_summary || "Running tasks are paused and nothing more is sent.") + "</font>"
                    font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text
                }
                Btn { text: "Review what happened"; onClicked: app.page = "safety" }
                Btn { text: "Resume all"; kind: "primary"; onClicked: app.resumeAll() }
            }
        }

        // ---------------------------------------------------------------- pages
        // v0.8: pages that moved into Settings show the Settings list beside them (the Settings page draws its own)
        SettingsNav {
            id: familyNav
            visible: app.page !== "settings" && app.settingsFamily.indexOf(app.page) >= 0
            anchors.top: topbar.bottom; anchors.topMargin: (app.th.helm ? 5 : 0) + frozenBar.height
            anchors.left: parent.left; anchors.bottom: parent.bottom
            anchors.bottomMargin: shell.barStrip ? 84 : app.page === "safety" ? 0 : 92
            width: visible ? (parent.width >= 1600 ? 240 : parent.width < 760 ? 190 : 220) : 0
        }
        Item {
            anchors.top: topbar.bottom; anchors.topMargin: (app.th.helm ? 5 : 0) + frozenBar.height
            anchors.left: familyNav.visible ? familyNav.right : parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.bottomMargin: shell.barStrip ? 84 : app.page === "desk" || app.page === "safety" ? 0 : 92
            DeskPage { id: deskPage; anchors.fill: parent; visible: app.page === "desk" }
            SafetyPage { id: safetyPage; anchors.fill: parent; visible: app.page === "safety" }
            RoutinesPage { anchors.fill: parent; visible: app.page === "routines" }
            AllAppsPage { anchors.fill: parent; visible: app.page === "allapps" }
            ConnServicePage { anchors.fill: parent; sid: ["microsoft", "zoom"].indexOf(app.page) >= 0 ? app.page : "google"; visible: ["google", "microsoft", "zoom"].indexOf(app.page) >= 0 }
            MailPage { id: mailPage; anchors.fill: parent; visible: app.page === "mail" }
            GitPage { anchors.fill: parent; visible: app.page === "git" }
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
        }

        // ---------------------------------------------------------------- request box, bottom centre
        // The request box sits in the middle of the free space: right of the dashboard's task list,
        // left of the map's side panel.
        readonly property int boxPadL: app.page === "desk" && app.deskView === "dashboard" && width >= 900 ? 300 : 0
        readonly property int boxPadR: 0        // v0.8: the Map's side panel is gone
        // Home and History: the request box sits in its own strip along the bottom (no box on the Safety page)
        readonly property bool barStrip: app.page === "desk" && (app.deskView === "home" || app.deskView === "history")
        // The Deck has its own wallpaper, so no fade under the box; the Clean layout has its own box.
        readonly property bool onDeck: app.page === "desk" && app.deskView === "deck"
        Rectangle {
            visible: shell.barStrip; z: 1
            anchors.bottom: parent.bottom; width: parent.width; height: 84; color: app.th.topBar
            Rectangle { width: parent.width; height: 1; color: app.th.line }
        }
        Rectangle {
            visible: !shell.barStrip && app.page !== "safety" && !shell.onDeck
            anchors.bottom: parent.bottom; x: shell.boxPadL; width: parent.width - shell.boxPadL - shell.boxPadR; height: 140
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(app.th.bg.r, app.th.bg.g, app.th.bg.b, 0) }
                GradientStop { position: 0.55; color: app.th.bg }
            }
        }
        // Under the request box: how often a request that starts like a repeat would run (the service decides).
        Text { textFormat: Text.PlainText;
            id: repeatHint
            // Asked of the service a moment after typing stops, so the hint is the same reading the task will get.
            property string hint: ""
            visible: hint !== "" && quick.text.trim() !== "" && bottomBar.visible; z: 2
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
        // v0.6: on the Deck the request box offers apps to open and Writer plans as you type
        QuickSuggest {
            id: quickList
            field: quick
            on: shell.onDeck && app.page === "desk" && !app.deckClean && !app.listening && !app.useFrom
            demo: app.quickDemo
            anchors.bottom: bottomBar.top; anchors.bottomMargin: 10
            anchors.horizontalCenter: bottomBar.horizontalCenter
            width: Math.min(680, bottomBar.width)
        }
        // v0.6 (S-19): while the request starts with "Translate", chips pick the language (remembered for next time)
        Row {
            id: langChips
            readonly property var tr: app.st.translate || {}
            readonly property string cur: { var m = /\b(?:into|to)\s+([A-Za-z]+)/i.exec(quick.text); return m ? m[1] : "" }
            visible: /^\s*translat/i.test(quick.text) && !quickList.visible && !app.listening && (tr.chips || []).length > 0
            anchors.bottom: bottomBar.top; anchors.bottomMargin: 8
            anchors.horizontalCenter: bottomBar.horizontalCenter
            spacing: 6; z: 3
            Text { text: "Into"; anchors.verticalCenter: parent.verticalCenter; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            Repeater {
                model: langChips.tr.chips || []
                delegate: Rectangle {
                    readonly property bool on: langChips.cur.toLowerCase() === String(modelData).toLowerCase()
                    width: lcT.implicitWidth + 20; height: 26; radius: 13
                    color: on ? app.th.primary : (lcM.containsMouse ? app.th.hover : app.th.card)
                    border.width: 1; border.color: on ? app.th.primary : app.th.line
                    Text { id: lcT; anchors.centerIn: parent; text: modelData; font.family: app.th.font; font.pixelSize: app.fs(12)
                           color: parent.on ? app.th.inkAccent : app.th.text }
                    MouseArea {
                        id: lcM; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            var t = quick.text
                            quick.text = /\b(into|to)\s+[A-Za-z]+/i.test(t) ? t.replace(/\b(into|to)\s+[A-Za-z]+/i, "into " + modelData)
                                                                           : t.replace(/^\s*(translate\w*)/i, "$1 into " + modelData)
                            app.api("POST", "/api/settings", { translate_to: modelData }, function() { app.refresh() })
                            quick.forceActiveFocus()
                        }
                    }
                }
            }
            // Another language: puts "into " in the box for you to type the language
            Rectangle {
                width: lmT.implicitWidth + 20; height: 26; radius: 13
                color: lmM.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.th.line
                Text { id: lmT; anchors.centerIn: parent; text: "Other…"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                MouseArea {
                    id: lmM; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var t = quick.text.replace(/\s+\b(into|to)\s+[A-Za-z]*\s*$/i, "")
                        quick.text = /\b(into|to)\s+[A-Za-z]+/i.test(t) ? t.replace(/\b(into|to)\s+[A-Za-z]+/i, "into ") : t.replace(/\s*$/, "") + " into "
                        quick.cursorPosition = quick.text.length
                        quick.forceActiveFocus()
                    }
                }
            }
        }
        ColumnLayout {
            id: bottomBar
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.horizontalCenterOffset: (shell.boxPadL - shell.boxPadR) / 2
            anchors.bottom: parent.bottom; anchors.bottomMargin: shell.barStrip ? 16 : 20
            width: Math.min(784, parent.width - 40 - shell.boxPadL - shell.boxPadR)
            spacing: 10; z: 2
            visible: app.page !== "safety" && !(shell.onDeck && app.deckClean)
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: shell.barStrip ? 52 : 56
                    radius: app.th.hud ? 2 : app.th.helm ? 4 : 28
                    color: app.th.card; border.width: 2; border.color: app.listening ? app.th.primary : app.th.accent
                    // Listening: the spoken words as they come, with Cancel and Send
                    RowLayout {
                        visible: app.listening
                        anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 6; spacing: 12
                        Row {
                            spacing: 3; Layout.alignment: Qt.AlignVCenter
                            Repeater {
                                model: [10, 18, 26, 14, 22, 30, 16, 24, 12, 20, 28, 14]
                                delegate: Rectangle {
                                    width: 3; radius: 2; color: app.th.primary; anchors.verticalCenter: parent.verticalCenter
                                    height: modelData * (shell.barStrip ? 0.85 : 1)
                                    SequentialAnimation on scale { running: app.listening && app.motion; loops: Animation.Infinite
                                        PauseAnimation { duration: index * 70 }
                                        NumberAnimation { from: 1; to: 0.35; duration: 450 } NumberAnimation { from: 0.35; to: 1; duration: 450 } }
                                }
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 0
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideLeft
                                   text: (app.voice.partial || app.listenText || "Listening, speak now") + "|"
                                   font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                   text: app.voice.line || ("Listening · " + (app.voice.model ? app.voice.model + " voice model" : "voice model") + " · stays on this computer")
                                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        }
                        Btn { text: "Cancel"; onClicked: app.stopListening(false) }
                        Btn { text: "Send"; kind: "primary"; onClicked: app.stopListening(true) }
                    }
                    RowLayout {
                        visible: !app.listening
                        anchors.fill: parent; anchors.leftMargin: app.useFrom ? 8 : 20; anchors.rightMargin: 6; spacing: 6
                        // "Uses: <task>": the new task gets that task's result
                        Rectangle {
                            visible: app.useFrom !== ""
                            Layout.preferredHeight: 38; Layout.preferredWidth: Math.min(260, ufr.implicitWidth + 24)
                            radius: app.th.hud ? 2 : app.th.helm ? 3 : 19
                            color: app.th.soft; border.width: 1; border.color: app.th.line
                            Row {
                                id: ufr; x: 12; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                                Text { textFormat: Text.PlainText; text: "Uses: " + app.shortTitle(app.taskById(app.useFrom)); font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold
                                       color: app.th.text; elide: Text.ElideRight; width: Math.min(implicitWidth, 200); anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "×"; font.pixelSize: app.fs(16); color: app.th.muted; anchors.verticalCenter: parent.verticalCenter }
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: app.useFrom = "" }
                            ToolTip.visible: false
                        }
                        TextField {
                            id: quick
                            Layout.fillWidth: true
                            placeholderText: app.frozen ? "AI is stopped. Press Resume all to send requests."
                                           : app.useFrom ? "What should a new task do with this result?"
                                           : app.page !== "desk" ? "Ask or tell your computer what to do"
                                           : app.deskView === "dashboard" ? "Ask, or set up a task that repeats" : "Ask or tell your computer what to do"
                            placeholderTextColor: app.th.muted
                            color: app.th.text
                            font.family: app.th.font; font.pixelSize: app.fs(16)
                            background: Item {}
                            Keys.onPressed: (e) => { if (quickList.key(e)) e.accepted = true }
                            onAccepted: { if (quickList.enter()) return; app.ask(text); text = "" }
                            focus: true
                        }
                        // Read the screen or a picture, and speak a request
                        Repeater {
                            model: [["scan", "Read the screen or a picture"], ["mic", "Speak a request"]]
                            delegate: Rectangle {
                                Layout.preferredWidth: 40; Layout.preferredHeight: 40; radius: app.th.hud ? 2 : app.th.helm ? 4 : 20
                                color: (modelData[0] === "scan" && ocrPop.visible) || rbma.containsMouse ? app.th.hover : "transparent"
                                LineIcon { anchors.centerIn: parent; width: 20; height: 20; name: modelData[0]; ink: app.th.text }
                                MouseArea { id: rbma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: if (modelData[0] === "scan") app.readScreen(); else app.startListening()
                                            ToolTip.visible: containsMouse; ToolTip.delay: 500; ToolTip.text: modelData[1] }
                            }
                        }
                        Rectangle {
                            Layout.preferredHeight: shell.barStrip ? 40 : 44; Layout.preferredWidth: gol.implicitWidth + 40
                            radius: app.th.hud ? 2 : app.th.helm ? 4 : 22
                            color: goma.containsMouse ? Qt.darker(app.th.primary, 1.1) : app.th.primary
                            Text { id: gol; anchors.centerIn: parent; text: app.th.up("Go"); font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold
                                   font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.inkAccent }
                            MouseArea { id: goma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { if (quickList.enter()) return; app.ask(quick.text); quick.text = "" } }
                        }
                    }
                }
                // v0.8 Open apps: every open window, open ones first (OpenApps.qml)
                OpenApps { id: stackBtn; barStrip: shell.barStrip; Layout.preferredWidth: width; Layout.preferredHeight: height }
            }
        }

        // ---------------------------------------------------------------- AI is acting: an amber edge round the screen
        Rectangle {
            anchors.fill: parent; z: 60; visible: !!app.acting
            color: "transparent"; border.width: 4; border.color: app.th.amber
            SequentialAnimation on opacity { running: !!app.acting && app.motion; loops: Animation.Infinite
                NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 } }
        }

        // ---------------------------------------------------------------- meeting notes, while a meeting is recorded
        Rectangle {
            id: meetCard
            readonly property var m: app.voice.meeting || null
            property bool keepTranscript: true      // End and save: keep the full transcript beside the notes
            visible: !!m
            anchors.right: parent.right; anchors.rightMargin: 24
            // low on the screen, so Needs you and Running now stay in view during a call
            y: Math.max(topbar.height + frozenBar.height + 18, parent.height - height - 110); z: 12
            width: Math.min(360, parent.width - 48); height: mcol.implicitHeight
            radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
            clip: true
            Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) }
            property int now: 0
            Timer { interval: 1000; repeat: true; running: meetCard.visible; triggeredOnStart: true; onTriggered: meetCard.now = Date.now() / 1000 }
            ColumnLayout {
                id: mcol; width: parent.width; spacing: 0
                RowLayout {
                    Layout.fillWidth: true; Layout.margins: 12; Layout.leftMargin: 14; Layout.rightMargin: 14; spacing: 8
                    Rectangle { Layout.preferredWidth: 10; Layout.preferredHeight: 10; radius: 5; color: app.th.danger
                                SequentialAnimation on opacity { running: meetCard.visible && app.motion && !(meetCard.m && meetCard.m.paused); loops: Animation.Infinite
                                    NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 } } }
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                           text: "Meeting notes" + (meetCard.m && meetCard.m.title ? " · " + meetCard.m.title : "")
                           font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                    Text { text: meetCard.m && meetCard.m.started && meetCard.now ? (function(sec) { sec = Math.max(0, Math.floor(sec)); var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), x = sec % 60
                                       return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (x < 10 ? "0" : "") + x })(meetCard.now - meetCard.m.started) : ""
                           font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.margins: 14; spacing: 6
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: mwarn.implicitHeight + 16; radius: app.th.radius; color: app.th.amberSoft
                        Text { textFormat: Text.PlainText; id: mwarn; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.WordWrap
                               text: meetCard.m && meetCard.m.line ? meetCard.m.line   // recording, paused, Stop is on, saving
                                     : "Let everyone know you are recording. Audio stays on this computer and is deleted once notes are saved."
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
                    }
                    Label2 { label: "Notes so far"; font.pixelSize: app.fs(11) }
                    Text { visible: !(meetCard.m && (meetCard.m.notes || []).length); text: "Nothing yet. Notes appear as people talk."
                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    Repeater {
                        model: meetCard.m ? (meetCard.m.notes || []).slice(-6) : []
                        delegate: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                                         text: typeof modelData === "string" ? modelData : (modelData.text || "")
                                         font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                    Label2 { visible: !!meetCard.m && (meetCard.m.actions || []).length > 0; label: "Action items"; font.pixelSize: app.fs(11); Layout.topMargin: 4 }
                    Repeater {
                        model: meetCard.m ? (meetCard.m.actions || []).slice(-4) : []
                        delegate: Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                         text: typeof modelData === "string" ? modelData : [modelData.text, modelData.who, modelData.when].filter(function(x) { return !!x }).join(" · ")
                                         font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                    RowLayout {
                        Layout.fillWidth: true; Layout.topMargin: 4; spacing: 8
                        Switch2 { on: meetCard.keepTranscript; onToggled: meetCard.keepTranscript = !meetCard.keepTranscript }
                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: meetCard.keepTranscript ? "Keep the full transcript with the notes (in Documents, Meetings)"
                                                             : "Save the notes only; the transcript is not kept"
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                    RowLayout {
                        Layout.fillWidth: true; Layout.topMargin: 6; spacing: 8
                        Btn { Layout.fillWidth: true; text: meetCard.m && meetCard.m.paused ? "Go on" : "Pause"
                              onClicked: app.api("POST", "/api/voice/meeting", { action: meetCard.m && meetCard.m.paused ? "resume" : "pause" }, function() { app.refresh() }) }
                        Btn { Layout.fillWidth: true; text: "End and save"; kind: "primary"
                              onClicked: app.api("POST", "/api/voice/meeting", { action: "end", transcript: meetCard.keepTranscript }, function() { app.refresh() }) }
                    }
                }
            }
        }

        // ---------------------------------------------------------------- first run
        Rectangle {
            anchors.fill: parent; z: 10
            // v0.8: waits until the computer password is chosen, so the two first-start screens never show together.
            // v0.8.1 (bug FS-2): and until the account has been read at all (acct.live is set), so on a slow first start
            // the Welcome window doesn't show for a moment before the password window replaces it.
            visible: app.online && app.acct.live !== undefined && !app.acct.needs_password
                     && ((!!app.st.needs_model && !app.welcomeDismissed && !app.st.welcome_hidden && !(app.st.cloud || {}).active) || app.welcomeForced)
            color: Qt.rgba(0, 0, 0, 0.45)
            MouseArea { anchors.fill: parent }
            Welcome { id: welcomeBox; anchors.centerIn: parent; width: Math.min(640, parent.width - 40) }
        }
        // v0.8: choose your computer password (installed computer, first start); over everything until it is saved
        Rectangle {
            anchors.fill: parent; z: 12
            visible: app.online && !!app.acct.needs_password
            color: Qt.rgba(0, 0, 0, 0.55)
            MouseArea { anchors.fill: parent }
            FirstPassword { id: firstPw; anchors.centerIn: parent; width: Math.min(560, parent.width - 40)
                            onSaved: app.loadAcct() }
        }

        // New notices: small cards at the top right
        Column {
            anchors.right: parent.right; anchors.rightMargin: 12; y: 66; z: 11; spacing: 8
            MemoryWarning {}        // v0.8.2 (MEM-1): memory is running low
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
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                   text: (modelData.n.kind === "reminder" ? "" : modelData.n.kind === "done" ? "Finished: " : modelData.n.kind === "failed" ? "Didn't finish: " : modelData.n.kind === "needs_you" ? "Needs you: " : modelData.n.kind === "warning" ? "Warning: " : "") + (modelData.n.title || "Svareon")
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; maximumLineCount: 1; elide: Text.ElideRight; visible: text !== ""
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

        // v0.5: a mail in its 10-second undo window, with a working Undo and a countdown
        Rectangle {
            id: undoBar
            readonly property var ob: (app.st.outbox || []).filter(function(o) { return o.state === "waiting" })[0] || null
            property real nowS: Date.now() / 1000
            readonly property int secsLeft: ob ? Math.max(0, Math.ceil((ob.send_at || 0) - nowS)) : 0
            Timer { interval: 250; repeat: true; running: !!undoBar.ob; onTriggered: undoBar.nowS = Date.now() / 1000 }
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom; anchors.bottomMargin: 64; z: 12
            visible: !!ob
            radius: app.th.radius; color: app.th.text
            width: Math.min(undoRow.implicitWidth + 28, parent.width - 40); height: undoRow.implicitHeight + 16
            RowLayout {
                id: undoRow; anchors.centerIn: parent; width: Math.min(implicitWidth, parent.parent.width - 68); spacing: 12
                Text { textFormat: Text.PlainText;
                    Layout.fillWidth: true; elide: Text.ElideRight
                    text: undoBar.ob ? (undoBar.secsLeft > 0 ? "Sending to " + [].concat(undoBar.ob.to || []).join(", ") + " in " + undoBar.secsLeft + " s"
                                                          : "Sending to " + [].concat(undoBar.ob.to || []).join(", ") + " now") : ""
                    color: app.th.bg; font.family: app.th.font; font.pixelSize: app.fs(13)
                }
                Btn {
                    small: true; kind: "amber"; text: "Undo"
                    onClicked: {
                        var id = undoBar.ob ? undoBar.ob.task : ""
                        if (!id) return
                        app.api("POST", "/api/tasks/" + id + "/undo_send", {}, function(o, code) {
                            if (code === 200 && o && o.ok) app.say("Undone. The mail wasn't sent, and nothing left this computer.")
                            else if (code === 409 && o && o.error) app.say(o.error)
                            else if (code !== 200 && !(o && o.error)) app.say("Too late to undo: the mail was already sent.")
                            app.refresh()
                        })
                    }
                }
            }
        }

        // Notices
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom; anchors.bottomMargin: 120; z: 11
            visible: !app.online || app.toast !== ""
            radius: app.th.radius; color: app.th.text
            width: Math.min(toastText.implicitWidth + 32, parent.width - 40); height: toastText.implicitHeight + 20
            Text { textFormat: Text.PlainText;
                id: toastText; anchors.centerIn: parent; width: Math.min(implicitWidth, parent.parent.width - 72); wrapMode: Text.WordWrap
                text: app.toast !== "" ? app.toast : "Starting the AI service..."
                color: app.th.bg; font.family: app.th.font; font.pixelSize: app.fs(13)
            }
        }
    }
    // ------------------------------------------------------------------ menus
    MenuBox {
        id: agentMenu
        // v0.7: the Themes side menu opens beside the menu, inside the same popup (so a press on it doesn't close the menu)
        x: 10; y: 54; width: 300 + (app.menuThemesOpen ? 306 : 0)
        onClosed: { app.menuQ = ""; app.menuSafetyOpen = false; app.menuThemesOpen = false }
        onOpened: { app.api("GET", "/api/allapps", null, function(o, c) { if (c === 200 && o && o.counts) app.allAppsCount = o.counts.all }) }
        background: Item {
            Rectangle { width: 300; height: parent.height; color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line
                Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 3; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.12) } }
        }
        contentItem: Item {
        implicitHeight: menuMain.implicitHeight
        ThemesMenu {
            id: themesSide
            visible: app.menuThemesOpen
            x: 300                                   // the popup's padding is 6: this sits 6 px right of the menu card
            // beside the Themes row, kept inside the menu's height
            y: Math.max(-6, Math.min(themesRow.mapToItem(menuMain, 0, 0).y - 12, menuMain.height - height + 6))
            onPicked: function(id) { app.setTheme(id) }
            onMore: app.menuGo("settings/appearance")
        }
        ColumnLayout {
        id: menuMain
        width: 288; height: parent.height
        spacing: 0
        Flickable {
            id: menuFl
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(menuCol.implicitHeight, app.height - 70 - menuFoot.implicitHeight)
            contentWidth: width; contentHeight: menuCol.implicitHeight
            clip: true; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: menuFl.contentHeight > menuFl.height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
        ColumnLayout {
            id: menuCol
            width: menuFl.width; spacing: 0
            Field {
                id: menuSearch; Layout.fillWidth: true; Layout.margins: 4
                placeholder: "Find a page or setting, e.g. log"
                text: app.menuQ; onTextEdited: app.menuQ = text
                Keys.onReturnPressed: if (app.menuHits.length) app.menuGo(app.menuHits[0][0])
            }
            // ---- search results: name and where it lives
            MenuHead { visible: app.menuQ.trim() !== ""; text: app.menuHits.length ? app.menuHits.length + (app.menuHits.length === 1 ? " MATCH" : " MATCHES") : "NO MATCH" }
            Repeater {
                model: app.menuHits
                delegate: MenuIconRow { icon: modelData[3]; text: modelData[1]; sub: modelData[2]; onClicked: app.menuGo(modelData[0]) }
            }
            Text { visible: app.menuQ.trim() !== "" && !app.menuHits.length; Layout.fillWidth: true; leftPadding: 10; rightPadding: 10; bottomPadding: 6
                   wrapMode: Text.Wrap; text: "Nothing here is called that. Ask the AI in the request box instead."
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            // ---- the groups
            Repeater {
                model: app.menuQ.trim() === "" ? app.menuGroups : []
                delegate: ColumnLayout {
                    Layout.fillWidth: true; spacing: 0
                    MenuHead { text: modelData[0].toUpperCase() }
                    Repeater {
                        model: modelData[1]
                        delegate: MenuIconRow {
                            icon: modelData[2]; text: modelData[1]
                            checked: modelData[0] === "desk" ? app.page === "desk" : app.pageOn(modelData[0])
                            meta: modelData[0] === "models" ? (app.st.model && app.st.model.status === "ready" ? app.st.model.name : "")
                                : modelData[0] === "allapps" ? (app.allAppsCount ? String(app.allAppsCount) : "")
                                : modelData[0] === "desk" && app.st.pending && app.st.pending.length ? app.st.pending.length + (app.st.pending.length === 1 ? " needs you" : " need you") : ""
                            addTip: modelData[0] === "skills" ? "New skill" : ""
                            onAdd: app.menuGo("!newskill")
                            onClicked: app.menuGo(modelData[0])
                        }
                    }
                }
            }
            // v0.8: one Settings row; Models, Skills, Routines, Tools, the Safety pages and Themes are in Settings' list
            MenuSep { visible: app.menuQ.trim() === "" }
            MenuIconRow {
                id: themesRow
                objectName: "menuSettings"
                visible: app.menuQ.trim() === ""
                icon: "gear"; text: "Settings"
                badge: (app.safety.blocked_today || 0) ? app.safety.blocked_today + " blocked" : ""
                checked: app.settingsFamily.indexOf(app.page) >= 0
                onClicked: app.menuGo("settings")
            }
        }
        }
        ColumnLayout {
            id: menuFoot; Layout.fillWidth: true; spacing: 0
            MenuSep {}
            // ---- footer: Settings, Help, Power
            RowLayout {
                Layout.fillWidth: true; Layout.leftMargin: 4; Layout.rightMargin: 4; spacing: 4
                Repeater {
                    model: [["!help", "Help", "help"], ["!power", "Power", "powerIcon"]]
                    delegate: Rectangle {
                        Layout.fillWidth: true; implicitHeight: 34; radius: app.th.radius
                        color: ftma.containsMouse ? app.th.hover : "transparent"
                        Accessible.name: modelData[1]
                        Row { anchors.centerIn: parent; spacing: 6
                            LineIcon { anchors.verticalCenter: parent.verticalCenter; width: 16; height: 16; name: modelData[2] }
                            Text { text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text } }
                        MouseArea { id: ftma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.menuGo(modelData[0]) }
                    }
                }
            }
            Text { Layout.fillWidth: true; leftPadding: 10; topPadding: 4; bottomPadding: 4
                   text: "Svareon " + (app.st.version || "") + (app.st.live ? " · running from the stick" : "")
                   font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
        }
        }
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
                        return [["Speed", c.active ? "Set by the cloud service" : app.st.model.tokens_per_sec ? "About " + app.wordsPerSec(app.st.model.tokens_per_sec) + " words a second" : "Not measured yet"],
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
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; leftPadding: 10; visible: !!(app.st.net || {}).wifi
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
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData.title || "Svareon"; elide: Text.ElideRight
                                               font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: modelData.seen ? Font.Normal : Font.DemiBold; color: app.th.text }
                                        Text { text: app.when(modelData.t); font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                                    }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: app.noticeLine(modelData); maximumLineCount: 1; elide: Text.ElideRight; visible: text !== ""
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
                text: "Type what you want in the box at the bottom of the desk, in your own words. Every step that changes something asks you first, and the Action log shows what was done and lets you undo file changes.\n\nThe manual (the README, the Connectors guide and Testing in a virtual machine) is in the Files app, in the folder /opt/aios/docs."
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
                Layout.fillWidth: true; spacing: 8
                // v0.7: brings back the welcome screen after "Don't show this again"
                Btn { text: "Show welcome screen"; kind: "ghost"; onClicked: { helpPop.close(); app.showWelcome() } }
                Item { Layout.fillWidth: true }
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
                      (powerAsk.action === "logout" ? "Svareon signs you in again by itself." : "")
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

    // ------------------------------------------------------------------ Stop: Super + Esc (the window manager calls the service too)
    Shortcut { sequences: ["Meta+Escape", "Meta+Esc"]; context: Qt.ApplicationShortcut; onActivated: app.stopAll() }
    FastStop { id: fastStop; keyFile: app.tokenFile; onStopped: function(summary) { if (summary) app.say(summary); app.refresh() } }

    // ------------------------------------------------------------------ the model is loading
    Popup {
        id: loadPop
        readonly property var l: app.loading || ({})
        readonly property real pct: Math.min(100, l.pct || 0)
        width: 360; padding: 16; y: 56
        x: Math.max(10, Math.min(app.width - width - 10, statusPill.mapToItem(shell, 0, 0).x + statusPill.width / 2 - width / 2))
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line
            Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) } }
        onVisibleChanged: if (visible && !app.loading) close()
        Connections { target: app; function onLoadingChanged() { if (!app.loading && loadPop.visible) loadPop.close() } }
        ColumnLayout {
            width: parent.width; spacing: 6
            RowLayout {
                Layout.fillWidth: true; spacing: 8
                Text { Layout.fillWidth: true; elide: Text.ElideRight
                       text: loadPop.pct >= 100 ? (loadPop.l.name || "The model") + " is ready" : "Loading " + (loadPop.l.name || "the model")
                       font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                Text { text: Math.round(loadPop.pct) + "%"; font.family: app.th.mono; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
            }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 8; radius: 4; color: app.th.soft; clip: true
                        Rectangle { height: parent.height; radius: 4; color: app.th.primary; width: parent.width * loadPop.pct / 100 } }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: text !== ""
                   text: loadPop.l.line || (loadPop.l.eta_s ? "About " + loadPop.l.eta_s + " s left" : "")
                   font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
            ColumnLayout {
                Layout.fillWidth: true; Layout.topMargin: 6; Layout.bottomMargin: 6; spacing: 4
                Repeater {
                    model: loadPop.l.steps || []
                    delegate: RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        Rectangle { Layout.preferredWidth: 10; Layout.preferredHeight: 10; radius: 5
                                    color: modelData.state === "done" ? app.th.good : modelData.state === "now" ? app.th.primary : app.th.line }
                        Text { Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.label || ""
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        Text { text: modelData.detail || (modelData.state === "done" ? "Done" : modelData.state === "now" ? "Now" : "")
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                }
            }
            Rectangle {
                visible: (loadPop.l.waiting || []).length > 0
                Layout.fillWidth: true; implicitHeight: lwt.implicitHeight + 16; radius: app.th.radius; color: app.th.soft
                Text { id: lwt; x: 10; y: 8; width: parent.width - 20; wrapMode: Text.WordWrap
                       text: { var w = loadPop.l.waiting || []
                               if (w.length === 1) return "Your request \"" + w[0] + "\" starts as soon as the model is ready."
                               return w.length + " requests start as soon as the model is ready: " + w.map(function(x) { return "\"" + x + "\"" }).join(", ") + "." }
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            }
            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: 6; spacing: 8
                Btn { Layout.fillWidth: true; visible: !!loadPop.l.small
                      text: "Use " + (loadPop.l.small ? String(loadPop.l.small.name || "the small model").split(" ").pop() : "") + " now"
                      onClicked: { app.api("POST", "/api/models/use_small", {}, function() { app.refresh() }); loadPop.close() } }
                Btn { Layout.fillWidth: true; text: "Hide"; onClicked: loadPop.close() }
            }
        }
    }

    // ------------------------------------------------------------------ approval cards for mail, invites and system changes
    Popup {
        id: apprPop
        property string only: ""            // tests: show one type
        readonly property var list: app.richPending.filter(function(p) { return !only || p.card.type === only })
        modal: true; focus: true; padding: 0
        x: 0; y: topbar.height; width: app.width; height: app.height - topbar.height
        closePolicy: Popup.CloseOnEscape
        T.Overlay.modal: Item {}
        background: Rectangle { color: app.th.dark ? Qt.rgba(0, 0, 0, 0.62) : Qt.rgba(0.12, 0.11, 0.10, 0.45)
                                MouseArea { anchors.fill: parent; onClicked: apprPop.close() } }
        onListChanged: if (visible && list.length === 0) close()
        ScrollView {
            anchors.fill: parent; clip: true; contentWidth: availableWidth
            Item {
                width: parent.width; implicitHeight: Math.max(apprPop.height, aflow.implicitHeight + 60)
                Flow {
                    id: aflow
                    readonly property real rowW: { var w = 0; apprPop.list.forEach(function(p) { w += (p.card.type === "mail" || p.card.type === "routine" ? 384 : 344) + 18 }); return Math.max(0, w - 18) }
                    // cards that don't fit in one row stack in one centred column
                    width: rowW <= parent.width - 40 ? rowW : Math.min(parent.width - 40, 384); spacing: 18
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: Math.max(30, (apprPop.height - implicitHeight) / 2)
                    Repeater {
                        model: apprPop.list
                        delegate: ApprovalCard { req: modelData; taskId: modelData.task || ""; taskTitle: modelData.title || "" }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ read the screen or a picture
    Popup {
        id: ocrPop
        property string mode: "area"
        property bool busy: false
        property string text: ""
        property bool tried: false
        property string shot: ""           // the screenshot the service keeps for 10 minutes, forgotten on close
        property string description: ""
        modal: true; focus: true; padding: 0
        x: 0; y: topbar.height; width: app.width; height: app.height - topbar.height - 84
        closePolicy: Popup.CloseOnEscape
        T.Overlay.modal: Item {}
        background: Rectangle { color: app.th.dark ? Qt.rgba(0, 0, 0, 0.62) : Qt.rgba(0.12, 0.11, 0.10, 0.45) }
        onOpened: { text = ""; tried = false; busy = false; mode = "area"; shot = ""; description = "" }
        onClosed: { if (shot) app.api("POST", "/api/ocr/forget", { shot: shot }); shot = "" }
        // Ask about the text or translate it: the screen's text goes as outside text, not as the user's own words
        function askAbout(job) { app.ask(job, [], { screen_text: ocrPop.text }); ocrPop.close() }
        function read(m, path) {
            mode = m
            if (m === "file" && !path) return
            busy = true; tried = true; text = ""; description = ""
            var b = { mode: m }; if (path) b.path = path
            app.api("POST", "/api/ocr", b, function(o, code) {
                ocrPop.busy = false
                ocrPop.text = (code === 200 && o) ? String(o.text || "") : ""
                if (code === 200 && o && o.shot) ocrPop.shot = o.shot
                if (code === 200 && o && o.cancelled) ocrPop.tried = false
                if (code === 404) app.say("Reading the screen needs a newer Svareon service.")
                if (code === 409 && o && o.addon) { app.say(o.error); ocrPop.close(); app.openSettings("voice") }
            })
        }
        TextEdit { id: copier; visible: false }
        // the mode bar
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter; y: 14
            width: obar.implicitWidth + 12; height: 44; radius: app.th.helm ? 4 : 22
            color: app.th.card; border.width: 1; border.color: app.th.line
            RowLayout {
                id: obar; anchors.centerIn: parent; spacing: 6
                Text { text: ocrPop.mode === "file" ? "Type the picture's path" : "Choose what to read"; leftPadding: 10; rightPadding: 6
                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                Repeater {
                    model: [["area", "Area"], ["window", "Window"], ["screen", "Whole screen"], ["file", "A picture file"]]
                    delegate: Btn { small: true; text: modelData[1]; kind: ocrPop.mode === modelData[0] ? "primary" : "normal"
                                    onClicked: ocrPop.read(modelData[0]) }
                }
                Btn { small: true; text: "Cancel"; onClicked: ocrPop.close() }
            }
        }
        RowLayout {
            visible: ocrPop.mode === "file"
            anchors.horizontalCenter: parent.horizontalCenter; y: 70; width: Math.min(560, parent.width - 40); spacing: 8
            Field { id: ocrPath; Layout.fillWidth: true; placeholder: "~/Pictures/scan.png"; onAccepted: readBtn.clicked() }
            Btn { id: readBtn; text: "Read it"; kind: "primary"; enabled2: ocrPath.text.trim() !== ""
                  onClicked: ocrPop.read("file", ocrPath.text.trim().replace(/^~/, app.home)) }
        }
        // what was found
        Rectangle {
            visible: ocrPop.tried
            anchors.horizontalCenter: parent.horizontalCenter; y: ocrPop.mode === "file" ? 120 : 76
            width: Math.min(440, parent.width - 40); height: ocol.implicitHeight + 28
            radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line
            ColumnLayout {
                id: ocol; x: 16; y: 14; width: parent.width - 32; spacing: 8
                Text { text: ocrPop.busy ? "Reading…" : ocrPop.text ? "Text found" : "No text found"
                       font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                Rectangle {
                    visible: ocrPop.text !== ""
                    Layout.fillWidth: true; Layout.preferredHeight: Math.min(otx.implicitHeight + 20, 220); radius: app.th.radius; color: app.th.soft; clip: true
                    Flickable { anchors.fill: parent; anchors.margins: 10; contentHeight: otx.implicitHeight; clip: true
                        Text { textFormat: Text.PlainText; id: otx; width: parent.width; wrapMode: Text.Wrap; text: ocrPop.text
                               font.family: app.th.mono; font.pixelSize: app.fs(12); lineHeight: 1.2; color: app.th.text } }
                }
                Flow {
                    visible: ocrPop.text !== ""
                    Layout.fillWidth: true; spacing: 6
                    Btn { kind: "primary"; text: "Ask what this means"; onClicked: ocrPop.askAbout("What does this text from my screen mean?") }
                    Btn { text: "Copy text"; onClicked: { copier.text = ocrPop.text; copier.selectAll(); copier.copy(); app.say("Copied.") } }
                    Btn { text: "Translate into " + ((app.st.translate || {}).to || "English")
                          onClicked: ocrPop.askAbout("Translate the text from my screen into " + ((app.st.translate || {}).to || "English") + ".") }
                }
                Text { textFormat: Text.PlainText; visible: ocrPop.description !== ""; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: ocrPop.description
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                RowLayout {
                    visible: !ocrPop.busy && !!(app.st.vision || {}).model && ocrPop.shot !== "" && ocrPop.description === ""
                    Layout.fillWidth: true; Layout.topMargin: 4; spacing: 10
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Say what the picture shows, with the vision model."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    Btn { small: true; text: "Describe it"
                          onClicked: { ocrPop.description = "Looking…"
                              app.api("POST", "/api/ocr/describe", { shot: ocrPop.shot }, function(o, code) {
                                  ocrPop.description = code === 200 && o ? String(o.text || "") : "" }) } }
                }
                RowLayout {
                    visible: !ocrPop.busy && !(app.st.vision || {}).model
                    Layout.fillWidth: true; Layout.topMargin: 4; spacing: 10
                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "Describe pictures too, not just text. Uses a small vision model" + ((app.st.vision || {}).size_h ? ", " + app.st.vision.size_h : "") + ", optional."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    Btn { small: true; text: "Get it"; onClicked: { ocrPop.close(); app.openSettings("voice") } }
                }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap
                       text: "Reading happens on this computer. Nothing is saved unless you ask."
                       font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
            }
        }
    }
}
