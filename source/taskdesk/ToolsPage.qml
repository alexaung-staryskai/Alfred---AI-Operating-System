import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Templates as T
import "taskwords.js" as Words
import "esc.js" as Esc

// Tools and connections: the built-in tools (on or off), MCP servers and APIs the AI may use.
Item {
    id: tp
    property var d: ({ builtin: [], mcp: [], apis: [] })
    property bool loaded: false
    property var openGroups: ({})          // built-in group -> showing its single tools
    property var openServers: ({})         // server id -> showing its tools
    property string askRemove: ""          // "mcp:<id>" or "api:<id>" waiting for a yes
    property var busy: ({})                // server id -> refreshing
    property var conns: []                 // v0.7: /api/connectors rows (Google, Microsoft 365, Zoom)
    property var mail: null                // /api/mail
    property var git: []                   // /api/git hosts
    function load() {
        app.api("GET", "/api/connections", null, function(o, code) { if (code === 200 && o) { tp.d = o; tp.loaded = true } })
        app.api("GET", "/api/connectors", null, function(o, code) { if (code === 200 && o) tp.conns = o.connectors || [] })
        app.api("GET", "/api/mail", null, function(o, code) { if (code === 200 && o) tp.mail = o })
        app.api("GET", "/api/git", null, function(o, code) { if (code === 200 && o) tp.git = o.hosts || o || [] })
    }
    function conn(id) { for (var i = 0; i < conns.length; i++) if (conns[i].id === id) return conns[i]; return null }
    // v0.7: every connection in one place, each with its own page: [page, icon, name, state, state colour, what]
    readonly property var cards: {
        var g = conn("google"), ms = conn("microsoft"), z = conn("zoom"), m = mail
        var gitOn = (Array.isArray(git) ? git : []).filter(function(h) { return h.on })
        function st(r) { return !r ? ["…", app.th.muted] : r.connected ? ["Connected", app.th.good] : r.has_client ? ["Ready to connect", app.th.primary] : ["Needs a sign-in app", app.th.amberText] }
        var gs = !g ? ["…", app.th.muted] : g.connected_count ? [g.status, app.th.good] : st(g)
        return [
            ["mail", "mailbox", "Mail through Thunderbird",
             !m ? "…" : !m.thunderbird ? "Get Thunderbird" : m.installed ? (m.open ? "Connected" : "Add-on added") : "Add-on not added",
             m && m.installed ? app.th.good : app.th.amberText,
             "Gmail and any other account in Thunderbird. The AI reads and drafts; you always press Send."],
            ["google", "mail", "Google Workspace", gs[0], gs[1],
             "Sheets, Docs, Drive, Calendar, Slides and Contacts, each connected on its own. Gmail comes through Thunderbird."],
            ["microsoft", "apps", "Microsoft 365", st(ms)[0], st(ms)[1], "Outlook calendar and OneDrive, read only. Answering invites starts off."],
            ["zoom", "meeting", "Zoom", st(z)[0], st(z)[1], "Upcoming meetings, read only."],
            ["git", "flow", "Code and git", gitOn.length ? "Connected" : "Not connected", gitOn.length ? app.th.good : app.th.muted,
             "GitHub, GitLab or your own git server. Reads freely; its own ai/ branches and pull requests ask first."]]
    }
    function openAdd(kind) { addPop.start(kind) }
    onVisibleChanged: if (visible) load()
    Timer { interval: 5000; running: tp.visible && !addPop.visible; repeat: true; onTriggered: tp.load() }

    // The built-in tools, grouped the way people think of them.
    readonly property var groups: [
        ["Files", "Reads, finds, saves, moves and renames files in folders you allow", ["read_file", "list_folder", "find_files", "write_file", "edit_file", "move_file", "rename_file", "trash_file", "make_folder"]],
        ["Linux commands", "Runs commands in a sandbox that sees only folders you allow", ["run_command"]],
        ["Firefox and web search", "Opens pages in a Firefox tab you can see, clicks and types there after your OK, and searches the web", ["read_web_page", "web_page_act", "web_search"]],
        ["Mail", "Searches and reads mail in Thunderbird and opens drafts there; it never sends", ["mail_search", "mail_read", "mail_draft"]],
        ["Programming", "Commits and pushes your git repositories, each asks", ["git_commit", "git_push"]],
        ["Weather", "Open-Meteo; only the place name leaves", ["get_weather"]],
        ["Calendar", "Your local calendar; adding or moving asks", ["calendar_list", "calendar_add", "calendar_move"]],
        ["Connected services", "Reads calendar, files and documents from services you connected", ["connector_read", "google_edit"]],
        ["Your APIs", "Calls the APIs you add on the right", ["call_api"]],
        ["Memory and skills", "Saves notes about you and new skills, after your OK", ["remember", "create_skill"]],
        ["Your tasks and routines", "Lists your tasks; sets up, pauses and changes routines that run on their own, each saved after your OK", ["my_tasks", "routine_list", "routine_create", "routine_change"]],
        ["Ask you a question", "A small form for a choice, date or short text", ["ask_user"]]]
    function tool(name) { var b = d.builtin || []; for (var i = 0; i < b.length; i++) if (b[i].name === name) return b[i]; return null }
    function groupTools(g) { return g[2].map(function(n) { return tp.tool(n) }).filter(function(t) { return t !== null }) }
    function otherTools() {
        var known = []; groups.forEach(function(g) { known = known.concat(g[2]) })
        return (d.builtin || []).filter(function(t) { return known.indexOf(t.name) < 0 })
    }
    function setBuiltin(names, on) {
        var left = names.length
        names.forEach(function(n) { app.api("POST", "/api/connections/builtin", { name: n, on: on }, function() { if (--left === 0) tp.load() }) })
    }
    function toggleOpen(obj, key) { var o = Object.assign({}, obj); o[key] = !o[key]; return o }
    function refreshServer(sid) {
        var b = Object.assign({}, busy); b[sid] = true; busy = b
        app.api("POST", "/api/connections/mcp/" + sid + "/refresh", {}, function(o, code) {
            var b2 = Object.assign({}, tp.busy); delete b2[sid]; tp.busy = b2
            if (code === 200) app.say("Checked again: " + ((o.server || {}).tools || []).length + " tools listed")
            tp.load()
        })
    }
    function scanLine(s) {
        var flagged = (s.tools || []).filter(function(t) { return t.flag })
        if (!(s.tools || []).length) return ["i", s.problem ? "Not checked yet: it didn't start." : "No tools listed yet. Press Check again.", app.th.muted]
        if (flagged.length) return ["⚠", flagged.length + (flagged.length === 1 ? " tool gives" : " tools give") + " orders to the AI in its description (" + flagged.map(function(t) { return t.name }).join(", ") + "), so it stays off", app.th.amberText]
        return ["✓", "Tool descriptions scanned: no hidden instructions found", app.th.good]
    }
    function signLine(s) {
        if (s.signed_by) return ["✓", "Signed by " + s.signed_by, app.th.good]
        if (s.url) return ["i", "Web server: no signature, checked by its address. Every tool still asks first.", app.th.muted]
        return ["⚠", "Not signed: its program was pinned when you added it. If the program changes, the server is switched off.", app.th.amberText]
    }
    // "2 tools the AI can use: a, b · 1 off · each asks first"
    function toolLine(s) {
        var ts = s.tools || []
        if (!ts.length) return "No tools listed yet"
        var on = ts.filter(function(t) { return t.mode !== "off" && !t.flag }), off = ts.length - on.length
        var line = on.length ? Words.plural(on.length, "tool") + " the AI can use: " + on.map(function(t) { return t.name }).join(", ")
                             : "All " + ts.length + " tools are off: the AI can't see them"
        if (on.length && off) line += " · " + off + " off"
        if (on.length) line += on.some(function(t) { return t.mode === "task" }) ? " · some don't ask the first time, the rest ask each time" : " · each asks first"
        return line
    }
    function setApi(a, body) {
        app.api("POST", "/api/connections/api/" + a.id, body, function(o, code) {
            if (code === 200 && o && o.api && "allow_write" in body)
                app.say(o.api.allow_write ? o.api.name + " may now make changes. Each change asks you first." : o.api.name + " now only reads.")
            tp.load()
        })
    }
    // "task" in the service (aiosd tool_mcp): no card, unless the task already read outside text. A tool's answer is
    // outside text, so in practice only its first use in a task goes ahead without asking. Tools that change or send
    // things can't have it.
    function modeName(m) { return ({ ask: "Ask each time", task: "Don't ask (reads only)", off: "Off" })[m] || m }

    component Toggle: Rectangle {
        id: sw
        property bool on: false
        property bool part: false            // some tools in a group on, some off
        signal toggled()
        implicitWidth: 36; implicitHeight: 20; radius: app.th.helm ? 3 : 10
        color: on ? (part ? Qt.rgba(app.th.good.r, app.th.good.g, app.th.good.b, 0.5) : app.th.good) : app.th.switchOff
        Rectangle { width: 16; height: 16; radius: app.th.helm ? 2 : 8; y: 2; x: sw.on ? 18 : 2; color: "#ffffff"
                    Behavior on x { enabled: app.motion; NumberAnimation { duration: 120 } } }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sw.toggled() }
    }
    component Tag: Rectangle {
        property string text: ""
        property color ink: app.th.muted
        implicitHeight: 20; implicitWidth: tgt.implicitWidth + 14; radius: app.th.helm ? 2 : 10
        color: Qt.rgba(ink.r, ink.g, ink.b, 0.14)
        Text { textFormat: Text.PlainText; id: tgt; anchors.centerIn: parent; text: app.th.up(parent.text); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
               font.letterSpacing: app.th.caps ? 0.6 : 0; color: parent.ink }
    }
    component Note: Text {
        textFormat: Text.PlainText      // v0.8.2: names and outside text show as written
        Layout.fillWidth: true; wrapMode: Text.WordWrap
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
    }
    component Mark: RowLayout {            // a ✓ / ⚠ / i line
        property var m: ["", "", "transparent"]
        Layout.fillWidth: true; spacing: 6
        Text { textFormat: Text.PlainText; Layout.preferredWidth: 14; Layout.alignment: Qt.AlignTop; text: parent.m[0]; font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; color: parent.m[2] }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: parent.m[1]; font.family: app.th.font; font.pixelSize: app.fs(12); color: parent.m[2] === app.th.muted ? app.th.muted : app.th.text }
    }
    component ColHead: RowLayout {
        property string text: ""
        property color block: app.th.c1
        property string add: ""
        signal added()
        Layout.fillWidth: true; Layout.minimumHeight: 28; spacing: 8
        Rectangle { implicitWidth: 10; implicitHeight: 10; radius: 2; color: parent.block }
        Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: app.th.up(parent.text); font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.Bold
               font.letterSpacing: app.th.caps ? 1.5 : 0.6; color: app.th.helm ? app.th.text : app.th.muted }
        Btn { visible: parent.add !== ""; small: true; kind: "primary"; text: parent.add; Layout.minimumWidth: implicitWidth + 14; Layout.preferredWidth: implicitWidth + 14; onClicked: parent.added() }
    }
    component FLabel: Text {
        textFormat: Text.PlainText      // v0.8.2: names and outside text show as written
        Layout.fillWidth: true; Layout.topMargin: 4
        font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.Bold; font.letterSpacing: 0.6
        color: app.th.helm ? app.th.c1 : app.th.muted
    }
    component Sep: Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: app.th.line }
    component AskRemove: Rectangle {      // "Remove …?" asked in place
        id: ar
        property string what: ""
        signal yes()
        signal no()
        Layout.fillWidth: true; implicitHeight: arl.implicitHeight + 16; radius: app.th.radius
        color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
        ColumnLayout {
            id: arl; x: 10; y: 8; width: parent.width - 20; spacing: 6
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: ar.what; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText }
            RowLayout { spacing: 6
                Btn { small: true; kind: "danger"; text: "Remove"; onClicked: ar.yes() }
                Btn { small: true; text: "Keep it"; onClicked: ar.no() } }
        }
    }

    ScrollView {
        anchors.fill: parent; anchors.margins: 18; clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: parent.width; spacing: 12
            PageTitle { title: "Tools and connections"
                        sub: "Everything the AI can use. Switch a tool off and the AI can't see it. Every tool, built in or added, still asks you before it acts, unless you allowed it for that task." }
            // v0.7: every connection in one place, each with its own page
            GridLayout {
                Layout.fillWidth: true; columns: width > 1060 ? 3 : width > 700 ? 2 : 1; columnSpacing: 14; rowSpacing: 10
                Repeater {
                    model: tp.cards
                    delegate: Rectangle {
                        Layout.fillWidth: true; Layout.preferredWidth: 10; implicitHeight: crow.implicitHeight + 20; radius: app.th.radius
                        color: cma.containsMouse ? app.th.hover : app.th.card; border.width: 1; border.color: app.th.line
                        RowLayout { id: crow; anchors.fill: parent; anchors.margins: 10; spacing: 10
                            LineIcon { Layout.alignment: Qt.AlignTop; width: 24; height: 24; name: modelData[1]; ink: app.th.primary }
                            ColumnLayout { Layout.fillWidth: true; spacing: 2
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData[2]; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                Tag { text: modelData[3]; ink: modelData[4] }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData[5]; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
                            Text { text: "›"; font.pixelSize: app.fs(20); color: app.th.muted } }
                        MouseArea { id: cma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: app.page = modelData[0] }
                    }
                }
            }
            Note { text: "Settings, Privacy no longer has connections. It keeps only what stays on this computer and for how long. Only you can connect or change these; the AI can't." }
            GridLayout {
                Layout.fillWidth: true; columns: width > 1060 ? 3 : width > 700 ? 2 : 1; columnSpacing: 14; rowSpacing: 14

                // ---------------------------------------------------- built-in tools
                Panel {
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 10; stripe: app.th.c5; pad: 14
                    Layout.rowSpan: parent.columns === 2 ? 2 : 1
                    ColumnLayout {
                        width: parent.width; spacing: 6
                        ColHead { text: "Built-in tools"; block: app.th.helm ? app.th.c5 : app.th.good }
                        Note { text: "Part of Svareon. Switch one off and the AI can't see it. They can't be removed." }
                        Note { visible: !tp.loaded; text: "Reading the tools…" }
                        Repeater {
                            model: tp.loaded ? tp.groups : []
                            delegate: ColumnLayout {
                                id: gr
                                readonly property var ts: tp.groupTools(modelData)
                                readonly property int nOn: ts.filter(function(t) { return t.on }).length
                                readonly property bool expanded: !!tp.openGroups[modelData[0]]
                                visible: ts.length > 0
                                Layout.fillWidth: true; spacing: 3
                                Sep {}
                                RowLayout {
                                    Layout.fillWidth: true; Layout.topMargin: 5; spacing: 8
                                    opacity: gr.nOn ? 1 : 0.6
                                    Toggle { on: gr.nOn > 0; part: gr.nOn > 0 && gr.nOn < gr.ts.length
                                             onToggled: tp.setBuiltin(gr.ts.map(function(t) { return t.name }), gr.nOn < gr.ts.length) }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Tag { text: gr.nOn === gr.ts.length ? "Built in" : gr.nOn + " of " + gr.ts.length + " on"; ink: gr.nOn === gr.ts.length ? app.th.muted : app.th.amber }
                                }
                                Note { text: modelData[1]; opacity: gr.nOn ? 1 : 0.6 }
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; font.family: app.th.mono; font.pixelSize: app.fs(11); color: app.th.muted
                                           text: gr.nOn ? gr.ts.filter(function(t) { return t.on }).map(function(t) { return t.name }).join(" · ") : "Off: the AI can't see these tools" }
                                    Btn { visible: gr.ts.length > 1; small: true; kind: "ghost"; text: gr.expanded ? "Done" : "Tools…"
                                          onClicked: tp.openGroups = tp.toggleOpen(tp.openGroups, modelData[0]) }
                                }
                                Repeater {
                                    model: gr.expanded ? gr.ts : []
                                    delegate: RowLayout {
                                        Layout.fillWidth: true; Layout.leftMargin: 14; spacing: 8
                                        Toggle { on: modelData.on; onToggled: tp.setBuiltin([modelData.name], !modelData.on) }
                                        ColumnLayout { Layout.fillWidth: true; spacing: 0
                                            Text { textFormat: Text.PlainText; text: modelData.name; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.text }
                                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.description; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted } }
                                    }
                                }
                            }
                        }
                        Repeater {        // tools a newer service adds that the groups above don't know
                            model: tp.loaded ? tp.otherTools() : []
                            delegate: ColumnLayout {
                                Layout.fillWidth: true; spacing: 3
                                Sep {}
                                RowLayout { Layout.fillWidth: true; Layout.topMargin: 5; spacing: 8
                                    Toggle { on: modelData.on; onToggled: tp.setBuiltin([modelData.name], !modelData.on) }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.name; font.family: app.th.mono; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                                    Tag { text: "Built in" } }
                                Note { text: modelData.description; maximumLineCount: 2; elide: Text.ElideRight }
                            }
                        }
                    }
                }

                // ---------------------------------------------------- MCP servers
                Panel {
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 10; stripe: app.th.c4; pad: 14
                    ColumnLayout {
                        width: parent.width; spacing: 6
                        ColHead { text: "MCP servers"; block: app.th.c4; add: "Add server…"; onAdded: addPop.start("mcp") }
                        Note { text: "Programs that give the AI more tools, run on this computer by a command or reached at a web address." }
                        Repeater {
                            model: tp.d.mcp || []
                            delegate: ColumnLayout {
                                id: sv
                                readonly property var s: modelData
                                readonly property bool expanded: !!tp.openServers[s.id]
                                Layout.fillWidth: true; spacing: 4
                                Sep {}
                                RowLayout {
                                    Layout.fillWidth: true; Layout.topMargin: 5; spacing: 8
                                    Toggle { on: sv.s.enabled
                                             onToggled: app.api("POST", "/api/connections/mcp/" + sv.s.id + "/enable", { on: !sv.s.enabled }, tp.load) }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: sv.s.name; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Tag { text: sv.s.url ? "MCP · URL" : "MCP · local"; ink: app.th.c4 }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 4; opacity: sv.s.enabled ? 1 : 0.6
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; text: (sv.s.command || sv.s.url).replace(app.home, "~")
                                           font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                                    Note { text: !sv.s.enabled ? "Off: the AI can't see its tools" : tp.toolLine(sv.s) }
                                    Note { visible: !!sv.s.url && !!sv.s.has_key; text: "Sign-in token kept in your private key file." }
                                    Text { textFormat: Text.PlainText; visible: !!sv.s.problem; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: sv.s.problem || ""
                                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.danger }
                                    Mark { m: tp.signLine(sv.s) }
                                    Mark { m: tp.scanLine(sv.s) }
                                }
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    Btn { small: true; text: tp.busy[sv.s.id] ? "Checking…" : "Check again"; enabled2: !tp.busy[sv.s.id] && sv.s.enabled; onClicked: tp.refreshServer(sv.s.id) }
                                    Btn { small: true; text: sv.expanded ? "Done" : "Tools…"; enabled2: (sv.s.tools || []).length > 0
                                          onClicked: tp.openServers = tp.toggleOpen(tp.openServers, sv.s.id) }
                                    Btn { small: true; kind: "ghost"; text: "Remove"; onClicked: tp.askRemove = "mcp:" + sv.s.id }
                                }
                                AskRemove {
                                    visible: tp.askRemove === "mcp:" + sv.s.id
                                    what: "Remove " + sv.s.name + "? Its tools go away, and its sign-in token, if any, is deleted."
                                    onNo: tp.askRemove = ""
                                    onYes: app.api("DELETE", "/api/connections/mcp/" + sv.s.id, null, function() { tp.askRemove = ""; tp.load() })
                                }
                                // per-tool choice: ask each time, once per task, or off
                                Rectangle {
                                    visible: sv.expanded
                                    Layout.fillWidth: true; implicitHeight: tl.implicitHeight; radius: app.th.radius
                                    color: "transparent"; border.width: 1; border.color: app.th.line; clip: true
                                    ColumnLayout {
                                        id: tl; width: parent.width; spacing: 0
                                        Rectangle { Layout.fillWidth: true; implicitHeight: 26; color: app.th.soft; radius: app.th.radius
                                            Text { textFormat: Text.PlainText; x: 10; anchors.verticalCenter: parent.verticalCenter; text: app.th.up("When the AI uses each tool")
                                                   font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; font.letterSpacing: 0.6; color: app.th.muted } }
                                        Repeater {
                                            model: sv.expanded ? (sv.s.tools || []) : []
                                            delegate: ColumnLayout {
                                                readonly property var t: modelData
                                                Layout.fillWidth: true; Layout.margins: 8; spacing: 4
                                                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; textFormat: Text.PlainText
                                                       text: parent.t.name; font.family: app.th.mono; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: app.th.text }
                                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight; wrapMode: Text.WordWrap
                                                       text: parent.t.flag ? "Switched off: its description " + parent.t.flag + "." : parent.t.description
                                                       font.family: app.th.font; font.pixelSize: app.fs(11); color: parent.t.flag ? app.th.amberText : app.th.muted }
                                                Flow {
                                                    Layout.fillWidth: true; spacing: 4
                                                    Repeater {
                                                        model: ["ask", "task", "off"]
                                                        Btn { small: true; text: tp.modeName(modelData)
                                                              readonly property var tt: parent.parent.t
                                                              kind: tt.mode === modelData ? "primary" : "normal"
                                                              enabled2: !(tt.flag && modelData !== "off") && !(tt.risky && modelData === "task")
                                                              onClicked: if (tt.mode !== modelData) app.api("POST", "/api/connections/mcp/" + sv.s.id + "/mode", { tool: tt.name, mode: modelData }, tp.load) }
                                                    }
                                                }
                                                Note { visible: parent.t.risky && !parent.t.flag; font.pixelSize: app.fs(11); text: "It changes or sends things, so it asks each time." }
                                                Note { visible: parent.t.mode === "task" && !parent.t.risky && !parent.t.flag; font.pixelSize: app.fs(11)
                                                       text: "No card the first time a task uses it, unless that task already read outside text. Its answer is outside text too, so later uses in that task ask you." }
                                            }
                                        }
                                    }
                                }
                                Item { implicitHeight: 2 }
                            }
                        }
                        Note { visible: tp.loaded && !(tp.d.mcp || []).length; text: "No servers. Press Add server to connect one." }
                    }
                }

                // ---------------------------------------------------- APIs
                Panel {
                    Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; Layout.preferredWidth: 10; stripe: app.th.c3; pad: 14
                    ColumnLayout {
                        width: parent.width; spacing: 6
                        ColHead { text: "APIs"; block: app.th.c3; add: "Add API…"; onAdded: addPop.start("api") }
                        Note { text: "Web services you call with a base address and a key. The key stays in your private key file and never goes into a prompt." }
                        Repeater {
                            model: tp.d.apis || []
                            delegate: ColumnLayout {
                                id: ap
                                readonly property var a: modelData
                                Layout.fillWidth: true; spacing: 4
                                Sep {}
                                RowLayout {
                                    Layout.fillWidth: true; Layout.topMargin: 5; spacing: 8
                                    Toggle { on: ap.a.enabled !== false; onToggled: tp.setApi(ap.a, { enabled: ap.a.enabled === false }) }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: ap.a.name; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                                    Tag { text: ap.a.allow_write ? "API · can change" : "API · only reads"; ink: ap.a.allow_write ? app.th.amber : app.th.good }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 4; opacity: ap.a.enabled !== false ? 1 : 0.6
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; text: ap.a.base; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                                    Note { text: ap.a.enabled === false ? "Off: the AI can't call it"
                                                 : (ap.a.has_key ? "Key •••• in your private key file" + (ap.a.header ? ", sent as " + ap.a.header : "") : "No key")
                                                   + " · " + (ap.a.allow_write ? "reads ask once per task, changes ask each time" : "reads only, each asks once per task") }
                                    RowLayout {
                                        Layout.fillWidth: true; Layout.topMargin: 2; spacing: 8
                                        Toggle { on: !!ap.a.allow_write; onToggled: tp.setApi(ap.a, { allow_write: !ap.a.allow_write }) }
                                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                                               text: ap.a.allow_write ? "Allow changes: it may also send, change or delete. Each change asks you every time."
                                                                      : "Allow changes: off. The AI may only read from it."
                                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                                    }
                                }
                                RowLayout { spacing: 6
                                    Btn { small: true; kind: "ghost"; text: "Remove"; onClicked: tp.askRemove = "api:" + ap.a.id } }
                                AskRemove {
                                    visible: tp.askRemove === "api:" + ap.a.id
                                    what: "Remove " + ap.a.name + "? Its key is deleted from your private key file."
                                    onNo: tp.askRemove = ""
                                    onYes: app.api("DELETE", "/api/connections/api/" + ap.a.id, null, function() { tp.askRemove = ""; tp.load() })
                                }
                                Item { implicitHeight: 2 }
                            }
                        }
                        Note { visible: tp.loaded && !(tp.d.apis || []).length; text: "No APIs. Press Add API to connect one." }
                    }
                }
            }
            Item { implicitHeight: 8 }
        }
    }

    // ------------------------------------------------------------ add a server or an API
    Popup {
        id: addPop
        property string kind: "mcp"            // mcp | api
        property string how: "local"           // local | url
        property bool net: false
        property bool write: false
        property bool busy: false
        property string msg: ""
        property var added: null               // the server as the service returned it
        function start(k) {
            kind = k; how = "local"; net = false; write = false; busy = false; msg = ""; added = null
            aName.text = ""; aCmd.text = ""; aUrl.text = ""; aKey.text = ""; aBase.text = ""; aHeader.text = "Authorization"
            open()
        }
        function save() {
            msg = ""; busy = true
            if (kind === "api") {
                app.api("POST", "/api/connections/api", { name: aName.text.trim(), base: aBase.text.trim(), header: aHeader.text.trim(), key: aKey.text, allow_write: write },
                        function(o, code) {
                            addPop.busy = false
                            if (code !== 200) { addPop.msg = (o && o.error) || "It wasn't added."; return }
                            app.say("Added the API " + o.api.name); tp.load(); addPop.close()
                        })
            } else {
                var b = { name: aName.text.trim(), network: net }
                if (how === "url") { b.url = aUrl.text.trim(); if (aKey.text) b.key = aKey.text } else b.command = aCmd.text.trim()
                app.api("POST", "/api/connections/mcp", b, function(o, code) {
                    addPop.busy = false
                    if (code !== 200) { addPop.msg = (o && o.error) || "It wasn't added."; return }
                    addPop.added = o.server; tp.load()
                })
            }
        }
        parent: app.contentItem
        modal: true; focus: true
        width: Math.min(680, (parent ? parent.width : 700) - 40)
        x: ((parent ? parent.width : width) - width) / 2; y: 72
        height: Math.min(implicitHeight, (parent ? parent.height : 800) - 90)
        padding: 20
        closePolicy: Popup.CloseOnEscape
        T.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
        background: Rectangle { color: app.th.card; radius: app.th.cardRadius; border.width: 1; border.color: app.th.line
            Rectangle { z: -1; anchors.fill: parent; anchors.margins: -1; anchors.topMargin: 4; radius: parent.radius; color: Qt.rgba(0, 0, 0, app.th.dark ? 0.5 : 0.14) } }

        contentItem: ScrollView {
            clip: true; contentWidth: availableWidth
            implicitHeight: form.implicitHeight
            ColumnLayout {
                id: form
                width: parent.width; spacing: 6
                Text { textFormat: Text.PlainText; text: addPop.added ? "Added " + addPop.added.name : addPop.kind === "api" ? "Add an API" : "Add an MCP server"
                       font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.Bold; color: app.th.text }

                // ---- the form
                ColumnLayout {
                    visible: !addPop.added; Layout.fillWidth: true; spacing: 4
                    Row {
                        visible: addPop.kind === "mcp"; spacing: 6; Layout.bottomMargin: 4
                        Btn { small: true; text: "Local command"; kind: addPop.how === "local" ? "primary" : "normal"; onClicked: addPop.how = "local" }
                        Btn { small: true; text: "Web address (URL)"; kind: addPop.how === "url" ? "primary" : "normal"; onClicked: addPop.how = "url" }
                    }
                    FLabel { text: app.th.up("Name") }
                    Field { id: aName; Layout.fillWidth: true; placeholder: addPop.kind === "api" ? "Weather alerts" : addPop.how === "url" ? "Support desk" : "My notes" }
                    // MCP by command
                    FLabel { visible: addPop.kind === "mcp" && addPop.how === "local"; text: app.th.up("Command") }
                    Field { id: aCmd; visible: addPop.kind === "mcp" && addPop.how === "local"; Layout.fillWidth: true; font.family: app.th.mono
                            placeholder: "uvx mcp-notes-server --folder ~/Notes" }
                    Text { visible: addPop.kind === "mcp" && addPop.how === "local"; Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "Runs in the sandbox. It sees only its own program folder, and no network unless you switch it on below."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    RowLayout {
                        visible: addPop.kind === "mcp" && addPop.how === "local"; Layout.fillWidth: true; Layout.topMargin: 4; spacing: 10
                        Toggle { on: addPop.net; onToggled: addPop.net = !addPop.net }
                        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Let it use the network (only if the server needs the internet)"
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                    // MCP by URL
                    FLabel { visible: addPop.kind === "mcp" && addPop.how === "url"; text: app.th.up("Server address") }
                    Field { id: aUrl; visible: addPop.kind === "mcp" && addPop.how === "url"; Layout.fillWidth: true; font.family: app.th.mono
                            placeholder: "https://mcp.example.com/mcp" }
                    Text { visible: addPop.kind === "mcp" && addPop.how === "url"; text: "Must start with https://"
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    // API
                    FLabel { visible: addPop.kind === "api"; text: app.th.up("Base address") }
                    Field { id: aBase; visible: addPop.kind === "api"; Layout.fillWidth: true; font.family: app.th.mono; placeholder: "https://api.example.com/v2" }
                    Text { visible: addPop.kind === "api"; text: "Must start with https://"; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    FLabel { visible: addPop.kind === "api"; text: app.th.up("Send the key in this header") }
                    Field { id: aHeader; visible: addPop.kind === "api"; Layout.fillWidth: true; font.family: app.th.mono; placeholder: "Authorization" }
                    // key: API key, or the sign-in token of a URL server
                    FLabel { visible: addPop.kind === "api" || addPop.how === "url"; text: app.th.up(addPop.kind === "api" ? "API key" : "Sign-in token (optional)") }
                    Field { id: aKey; visible: addPop.kind === "api" || addPop.how === "url"; Layout.fillWidth: true; echoMode: TextInput.Password; font.family: app.th.mono
                            placeholder: addPop.kind === "api" ? "Paste the key" : "Paste the token, if the server needs one" }
                    Text { visible: addPop.kind === "api" || addPop.how === "url"; Layout.fillWidth: true; wrapMode: Text.WordWrap
                           text: "Kept in your private key file (only you can read it). Never shown to the AI."
                           font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    RowLayout {
                        visible: addPop.kind === "api"; Layout.fillWidth: true; Layout.topMargin: 4; spacing: 10
                        Toggle { on: addPop.write; onToggled: addPop.write = !addPop.write }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap
                               text: addPop.write ? "Allow changes: the AI may also send, change or delete through this API. Each of those asks you every time."
                                                  : "Read only: the AI may only read from this API. Switch on to allow changes."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                }

                // ---- after adding a server: what it brought and the checks
                ColumnLayout {
                    visible: !!addPop.added; Layout.fillWidth: true; spacing: 6
                    readonly property var s: addPop.added || ({ tools: [] })
                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13)
                           color: parent.s.problem || parent.s.error ? app.th.danger : app.th.good
                           text: parent.s.problem || parent.s.error ? "⚠ " + (parent.s.problem || parent.s.error)
                                 : "✓ Started · " + (parent.s.tools || []).length + ((parent.s.tools || []).length === 1 ? " tool found" : " tools found") }
                    Rectangle {
                        visible: (parent.s.tools || []).length > 0
                        Layout.fillWidth: true; implicitHeight: atl.implicitHeight; radius: app.th.radius
                        color: "transparent"; border.width: 1; border.color: app.th.line; clip: true
                        ColumnLayout {
                            id: atl; width: parent.width; spacing: 0
                            Rectangle { Layout.fillWidth: true; implicitHeight: 26; color: app.th.soft
                                Text { textFormat: Text.PlainText; x: 10; anchors.verticalCenter: parent.verticalCenter; text: app.th.up("Tools it adds · when the AI uses it")
                                       font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold; font.letterSpacing: 0.6; color: app.th.muted } }
                            Repeater {
                                model: addPop.added ? (addPop.added.tools || []) : []
                                delegate: RowLayout {
                                    Layout.fillWidth: true; Layout.margins: 8; spacing: 8
                                    Text { Layout.fillWidth: true; elide: Text.ElideRight; textFormat: Text.StyledText
                                           text: "<b>" + Esc.esc(modelData.name) + "</b>  <font color='" + app.th.muted + "'>" + Esc.esc(modelData.flag ? "switched off: " + modelData.flag : modelData.description) + "</font>"
                                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                    Text { textFormat: Text.PlainText; text: tp.modeName(modelData.mode); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold
                                           color: modelData.mode === "off" ? app.th.muted : app.th.text }
                                }
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: ckl.implicitHeight + 16; radius: app.th.radius
                        color: "transparent"; border.width: 1; border.color: app.th.line
                        ColumnLayout {
                            id: ckl; x: 10; y: 8; width: parent.width - 20; spacing: 4
                            FLabel { Layout.topMargin: 0; text: app.th.up("Safety checks") }
                            Mark { m: tp.signLine(parent.parent.parent.s) }
                            Mark { m: tp.scanLine(parent.parent.parent.s) }
                            Mark { m: ["✓", "Only these tools are shown to the AI. Tools that change or send things ask each time. Change this with Tools… on the server.", app.th.good] }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true; Layout.topMargin: 4; implicitHeight: wtx.implicitHeight + 18; radius: app.th.radius
                    color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                    Text { textFormat: Text.PlainText; id: wtx; x: 12; y: 9; width: parent.width - 24; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.amberText
                           text: addPop.kind === "api"
                                 ? "⚠ Whoever runs this API can see everything the AI sends it. Add only services you trust. Each call still asks you first, and the key never goes into a prompt."
                                 : "⚠ An MCP server can see everything the AI sends it, and a local one runs code on this computer (inside the sandbox). Add only servers you trust. Its tools still ask you before they act, whatever the server says." }
                }
                Text { textFormat: Text.PlainText; visible: addPop.msg !== ""; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: addPop.msg
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.danger }
                RowLayout {
                    Layout.fillWidth: true; Layout.topMargin: 4; spacing: 8
                    Item { Layout.fillWidth: true }
                    Btn { visible: !addPop.added; text: "Cancel"; onClicked: addPop.close() }
                    Btn { visible: !addPop.added; kind: "primary"
                          text: addPop.busy ? (addPop.kind === "api" ? "Adding…" : "Starting it…") : addPop.kind === "api" ? "Add API" : "Add and list its tools"
                          enabled2: !addPop.busy && aName.text.trim() !== "" && (addPop.kind === "api" ? aBase.text.trim() !== "" : addPop.how === "url" ? aUrl.text.trim() !== "" : aCmd.text.trim() !== "")
                          onClicked: addPop.save() }
                    Btn { visible: !!addPop.added; kind: "ghost"; text: "Remove it again"
                          onClicked: app.api("DELETE", "/api/connections/mcp/" + addPop.added.id, null, function() { tp.load(); addPop.close() }) }
                    Btn { visible: !!addPop.added; kind: "primary"; text: "Done"
                          onClicked: { if ((addPop.added.tools || []).length) { var o = Object.assign({}, tp.openServers); o[addPop.added.id] = false; tp.openServers = o } addPop.close() } }
                }
            }
        }
    }
}
