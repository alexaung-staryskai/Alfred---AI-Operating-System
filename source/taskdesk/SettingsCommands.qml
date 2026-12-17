import QtQuick
import QtQuick.Layouts

// Settings, Command rules: which terminal commands the AI may run without asking, which ask first, which never run.
// Every command still runs in the sandbox; these rules only decide whether the card shows first (aiosd/cmdrules.py).
// GET /api/commands/rules, POST /api/commands/rules {group, state} | {command, state} (state "default": as the group),
// POST /api/commands/rules/reset. The layout is kept plain on purpose, so it is easy to restyle.
ColumnLayout {
    id: cr
    spacing: 14
    property var d: ({ groups: [], recent: [], states: [] })
    property string q: ""
    property var open: ({})             // group id -> expanded
    property bool confirmReset: false
    property string filt: "all"         // v0.6: all | allow | ask | block
    readonly property string qq: q.trim().toLowerCase()
    readonly property bool wordOk: /^[A-Za-z0-9._+-]{1,40}$/.test(q.trim())
    readonly property var stateWords: ({ allow: "Allowed", ask: "Asks first", block: "Blocked" })
    readonly property var tones: ({ allow: app.th.good, ask: app.th.amberText, block: app.th.danger })
    readonly property var picks: [["allow", "Allowed"], ["ask", "Asks first"], ["block", "Blocked"]]
    readonly property var cmdPicks: [["default", "As group"], ["allow", "Allowed"], ["ask", "Asks first"], ["block", "Blocked"]]
    function load() { app.api("GET", "/api/commands/rules", null, function(o, code) { if (code === 200 && o && o.groups) cr.d = o }) }
    function post(path, body, words) {
        app.api("POST", path, body, function(o, code) {
            if (code === 200 && o && o.groups) { cr.d = o; if (words) app.say(words) }
            else app.say((o && o.error) || "That rule wasn't saved.")
        })
    }
    function setGroup(g, s) { if (g.state !== s) post("/api/commands/rules", { group: g.id, state: s }, g.name + ": " + stateWords[s]) }
    function setCmd(w, s) { post("/api/commands/rules", { command: w, state: s }, w + ": " + (s === "default" ? "as its group" : stateWords[s])) }
    function shownCmds(g) {
        return g.commands.filter(function(c) {
            return (cr.qq === "" || c.word.toLowerCase().indexOf(cr.qq) >= 0) && (cr.filt === "all" || c.state === cr.filt) })
    }
    // a typed word no group lists: it follows Everything else, and can get a rule of its own
    readonly property var unlisted: {
        if (!cr.wordOk) return null
        var w = cr.q.trim(), gs = cr.d.groups || []
        for (var i = 0; i < gs.length; i++) for (var j = 0; j < gs[i].commands.length; j++) if (gs[i].commands[j].word === w) return null
        var other = gs.filter(function(g) { return g.id === "other" })[0]
        return { word: w, state: other ? other.state : "ask" }
    }
    function outcomeTone(o) {
        return /^(Ran|Checked)/.test(o) ? app.th.good : /^Blocked|outside/.test(o) ? app.th.danger : /^Failed/.test(o) ? app.th.amberText : app.th.muted
    }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()
    Timer { interval: 5000; repeat: true; running: cr.visible; onTriggered: cr.load() }

    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Link: Text { textFormat: Text.PlainText;
        signal hit()
        font.family: app.th.font; font.pixelSize: app.fs(12.5); font.weight: Font.DemiBold
        color: lma.containsMouse ? app.th.text : (app.th.dark ? app.th.primary : app.th.accent)
        MouseArea { id: lma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.hit() }
    }

    // ---- what these rules are, and the search
    Panel {
        Layout.fillWidth: true; stripe: app.th.c2
        ColumnLayout {
            width: parent.width; spacing: 8
            Line { text: "Every command the AI runs stays in a sandbox: it sees only the folders you give it, and has no network unless you say so. "
                         + "These rules decide which commands may run without asking you first." }
            Sub { text: "Allowed: runs without the card, still in the sandbox. Asks first: you see the card. Blocked: never runs, and shows on the Safety page. "
                        + "A line with $, backticks, < or > still asks, and so does a command that wants to change a folder or use the network. "
                        + "After a task reads outside text (a web page, an email), it asks each time anyway. Only you can change these rules." }
            Sub { visible: !!cr.d.error; color: app.th.amberText; text: cr.d.error || "" }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Field { id: findBox; Layout.fillWidth: true; Layout.maximumWidth: 380; placeholder: "Find a command, e.g. ping"; text: cr.q; onTextEdited: cr.q = text }
                Btn { visible: cr.q !== ""; small: true; kind: "ghost"; text: "Clear"; onClicked: cr.q = "" }
                SegPick { small: true; options: [["all", "All"], ["allow", "Allowed"], ["ask", "Asks first"], ["block", "Blocked"]]
                          value: cr.filt; onPicked: function(v) { cr.filt = v } }
                Item { Layout.fillWidth: true }
            }
        }
    }

    // ---- a typed command no group lists
    Panel {
        visible: !!cr.unlisted
        Layout.fillWidth: true; stripe: app.th.c4
        RowLayout {
            width: parent.width; spacing: 12
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: cr.unlisted ? cr.unlisted.word : ""; font.family: app.th.mono; font.pixelSize: app.fs(14); font.weight: Font.DemiBold; color: app.th.text }
                Sub { text: "No group lists this command, so it follows Everything else (" + (cr.unlisted ? cr.stateWords[cr.unlisted.state] : "") + "). You can give it a rule of its own." }
            }
            SegPick { small: true; options: cr.cmdPicks; tones: cr.tones; value: "default"; onPicked: function(v) { if (cr.unlisted) cr.setCmd(cr.unlisted.word, v) } }
        }
    }

    // ---- the groups
    Repeater {
        model: cr.d.groups || []
        delegate: Panel {
            id: gp
            readonly property var g: modelData
            readonly property var cmds: cr.shownCmds(g)
            readonly property bool expanded: cr.qq !== "" || cr.filt !== "all" || !!cr.open[g.id]
            visible: cr.filt === "all" ? (cr.qq === "" || cmds.length > 0 || g.name.toLowerCase().indexOf(cr.qq) >= 0)
                                       : (cmds.length > 0 || (cr.qq === "" && g.state === cr.filt))
            Layout.fillWidth: true; stripe: cr.tones[g.state] || app.th.accent
            ColumnLayout {
                width: parent.width; spacing: 8
                RowLayout {
                    Layout.fillWidth: true; spacing: 12
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: app.th.up(gp.g.name); font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold
                               font.letterSpacing: app.th.caps ? 1 : 0; color: app.th.text }
                        Sub { text: gp.g.about }
                    }
                    SegPick { Layout.alignment: Qt.AlignTop; options: cr.picks; tones: cr.tones; value: gp.g.state; onPicked: function(v) { cr.setGroup(gp.g, v) } }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 12
                    Link {
                        visible: cr.qq === "" && gp.g.commands.length > 0
                        text: (gp.expanded ? "Hide the commands" : "Show " + gp.g.commands.length + " command" + (gp.g.commands.length === 1 ? "" : "s"))
                        onHit: { var m = cr.open; m[gp.g.id] = !m[gp.g.id]; cr.open = m; cr.openChanged() }
                    }
                    Sub {
                        Layout.fillWidth: true
                        text: (gp.g.state !== gp.g["default"] ? "Default: " + cr.stateWords[gp.g["default"]] + ". " : "")
                              + (gp.g.overrides ? gp.g.overrides + " with a rule of their own." : "")
                              + (gp.g.id === "other" && !gp.g.commands.length ? "Type a command in the search box to give it a rule of its own." : "")
                    }
                }
                ColumnLayout {
                    visible: gp.expanded && gp.cmds.length > 0
                    Layout.fillWidth: true; spacing: 0
                Repeater {
                    model: gp.expanded ? gp.cmds : []
                    delegate: ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                        RowLayout {
                            Layout.fillWidth: true; Layout.topMargin: 3; Layout.bottomMargin: 3; spacing: 10
                            Text { textFormat: Text.PlainText; Layout.preferredWidth: 120; elide: Text.ElideRight; text: modelData.word; font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.text }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                   text: modelData.rule ? "Own rule: " + cr.stateWords[modelData.rule] + (modelData.note ? " · " + modelData.note : "")
                                                        : "As group: " + cr.stateWords[gp.g.state] + (modelData.note ? " · " + modelData.note : "")
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: modelData.rule ? cr.tones[modelData.rule] : app.th.muted }
                            SegPick { visible: !modelData.locked; small: true; options: cr.cmdPicks; tones: cr.tones; value: modelData.rule || "default"
                                      onPicked: function(v) { if (v !== (modelData.rule || "default")) cr.setCmd(modelData.word, v) } }
                            Text { visible: !!modelData.locked; text: "Always blocked for the AI"; font.family: app.th.font; font.pixelSize: app.fs(12)
                                   font.weight: Font.DemiBold; color: app.th.danger }
                        }
                    }
                }
                }
            }
        }
    }

    // ---- what ran lately
    Panel {
        Layout.fillWidth: true; stripe: app.th.c4
        ColumnLayout {
            width: parent.width; spacing: 6
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                SectionHead { Layout.fillWidth: true; text: "Recent commands"; block: app.th.c4 }
                Btn { small: true; text: "Open the Action log"; onClicked: app.openActions("commands", "") }
            }
            Sub { visible: !(cr.d.recent || []).length; text: "No commands yet." }
            Repeater {
                model: (cr.d.recent || []).slice(0, 20)
                delegate: ColumnLayout {
                    Layout.fillWidth: true; spacing: 0
                    Rectangle { visible: index > 0; Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                    RowLayout {
                        Layout.fillWidth: true; Layout.topMargin: 5; Layout.bottomMargin: 5; spacing: 10
                        Text { textFormat: Text.PlainText; Layout.preferredWidth: 46; text: modelData.time || ""; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.command || ""; font.family: app.th.mono; font.pixelSize: app.fs(12.5); color: app.th.text }
                        Text { textFormat: Text.PlainText; Layout.preferredWidth: 200; elide: Text.ElideRight; text: modelData.outcome + (modelData.rule && /^(Ran|Checked)/.test(modelData.outcome || "") ? " (your rules)" : "")
                               font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: cr.outcomeTone(modelData.outcome || "") }
                        Link { text: "Show"; visible: !!modelData.action_id; onHit: app.openActions("commands", modelData.action_id) }
                    }
                }
            }
        }
    }

    // ---- v0.6: the rules you added (from this page or from the Safety page), each with Undo
    Panel {
        Layout.fillWidth: true; stripe: app.th.c2
        ColumnLayout {
            width: parent.width; spacing: 6
            SectionHead { Layout.fillWidth: true; text: "Rules you added"; block: app.th.c2 }
            Sub { visible: !(cr.d.added || []).length; text: "None. Everything is on its default." }
            Repeater {
                model: cr.d.added || []
                delegate: ColumnLayout {
                    Layout.fillWidth: true; spacing: 0
                    Rectangle { visible: index > 0; Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                    RowLayout {
                        Layout.fillWidth: true; Layout.topMargin: 5; Layout.bottomMargin: 5; spacing: 10
                        ColumnLayout { Layout.fillWidth: true; spacing: 1
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.rule + "  →  " + cr.stateWords[modelData.state]
                                   font.family: app.th.mono; font.pixelSize: app.fs(12.5); color: app.th.text }
                            Sub { text: (modelData.kind === "exact" ? "Only this exact command. " : "") + (modelData.from || "") } }
                        Btn { small: true; text: "Undo"
                              onClicked: modelData.kind === "exact" ? cr.post("/api/commands/rules", { exact: modelData.rule, state: "default" }, "Removed your rule.")
                                                                    : cr.setCmd(modelData.rule, "default") }
                    }
                }
            }
        }
    }

    // ---- back to the defaults (asks first, right here)
    Panel {
        Layout.fillWidth: true; stripe: app.th.c3
        ColumnLayout {
            width: parent.width; spacing: 8
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Line { text: cr.d.changed ? "You changed some rules." : "These are the default rules." }
                Btn { visible: !cr.confirmReset; enabled2: !!cr.d.changed; small: true; text: "Reset to defaults"; onClicked: cr.confirmReset = true }
            }
            RowLayout {
                visible: cr.confirmReset
                Layout.fillWidth: true; spacing: 8
                Line { color: app.th.amberText; text: "Put every command back to its default? This undoes " + (cr.d.changed_count || 0)
                                                      + (cr.d.changed_count === 1 ? " change" : " changes") + " you made, including rules added from the Safety page." }
                Btn { small: true; kind: "ghost"; text: "Cancel"; onClicked: cr.confirmReset = false }
                Btn { small: true; kind: "danger"; text: "Reset"; onClicked: { cr.confirmReset = false; cr.post("/api/commands/rules/reset", {}, "Terminal commands are back to the defaults.") } }
            }
        }
    }
}
