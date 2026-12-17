import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import "taskwords.js" as Words
import "esc.js" as Esc

// Action log: everything the AI did, who allowed it, and Undo where the change can be put back.
Item {
    id: al
    property var rows: []
    property var counts: ({})
    property bool loaded: false
    property string group: "all"
    property string q: ""
    property string sel: ""
    property bool asking: false
    property bool undoing: false
    readonly property int taskW: Math.max(110, Math.min(220, (width - 820) / 2.2))
    readonly property int howW: narrow ? 96 : 160
    readonly property bool narrow: width < 1000   // small screens: tighter filters and a narrower side panel
    // the service's groups (aiosd/actionlog.py GROUPS)
    // (blocked first: a command you said no to counts as blocked here)
    readonly property var groups: ({ blocked: ["guard.block", "tool.fixed", "tool.stopped", "guard.ask", "guard.note", "access.denied", "command.denied", "command.blocked"],
                                     changes: ["file.write", "file.move", "file.trash", "file.mkdir", "git.commit", "git.failed", "memory.forget", "skill.save", "undo",
                                               "memory.remember", "calendar.add", "calendar.move", "calendar.delete",
                                               "routine.create", "routine.change", "routine.pause", "routine.resume", "routine.delete"],
                                     access: ["access.grant", "access.revoke", "access.restore", "settings.change", "mcp.add", "mcp.remove",
                                              "mcp.change", "api.add", "api.remove", "api.change", "log.prune", "task.dismiss", "task.stop",
                                              "task.done", "task.reopen"],
                                     commands: ["command.run", "command.check", "command.blocked", "git.push"],
                                     web: ["web.read", "web.search", "news.read", "api.call", "api.write", "mcp.call", "mcp.risky", "connector.read", "file.read", "file.list", "cloud.send"] })
    // what kind of step a row is, in words
    function kindLabel(k) {
        return ({ "file.write": "Saved a file", "file.move": "Moved a file", "file.trash": "Put in the Trash", "file.mkdir": "Made a folder",
                  "file.read": "Read a file", "file.list": "Opened a folder", "git.commit": "Git commit", "git.push": "Git push",
                  "git.failed": "Git step that failed", "memory.forget": "Forgot a note", "skill.save": "Saved a skill", "undo": "Undo",
                  "command.run": "Ran a command", "command.check": "Checked with a command", "command.denied": "Command you said no to", "command.blocked": "Command your rules block",
                  "web.read": "Read a web page", "web.search": "Searched the web", "news.read": "Read news feeds", "api.call": "Read from a web service", "api.write": "Changed something in a web service",
                  "mcp.call": "Used a tool from an added tool server", "mcp.risky": "Used a tool from an added tool server that can change things", "connector.read": "Read from a service",
                  "cloud.send": "Sent to the cloud", "guard.block": "Blocked by Svareon", "guard.ask": "Bank-detail warning",
                  "access.denied": "Access you said no to", "tool.fixed": "Tool call fixed", "tool.stopped": "Tool call stopped",
                  "mcp.add": "Added a tool server", "api.add": "Added a web service", "api.change": "Changed a web service's settings",
                  "guard.note": "Outside text kept as a quote", "access.revoke": "Access ended", "access.restore": "Access brought back",
                  "log.prune": "Older log rows removed", "task.done": "Task marked done", "task.stop": "Task stopped by you",
                  "task.reopen": "Task reopened",
                  "access.grant": "Access given", "settings.change": "Changed a setting", "mcp.remove": "Removed a tool server",
                  "mcp.change": "Changed a tool server", "api.remove": "Removed a web service", "task.dismiss": "Task removed",
                  "memory.remember": "Saved a memory note", "calendar.add": "Added to the calendar", "calendar.move": "Moved an event",
                  "calendar.delete": "Deleted an event", "routine.create": "Made a routine", "routine.change": "Changed a routine",
                  "routine.pause": "Paused a routine", "routine.resume": "Turned a routine back on", "routine.delete": "Deleted a routine" })[k] || String(k).replace(/[._]/g, " ").replace(/^./, function(c) { return c.toUpperCase() })
    }
    function exportLog() {
        // What you see is what you export: the filter, the search and the dates you typed.
        var qs = ["group=" + encodeURIComponent(al.group), "q=" + encodeURIComponent(al.q.trim())]
        if (al.fromDate.trim()) qs.push("from=" + encodeURIComponent(al.fromDate.trim()))
        if (al.toDate.trim()) qs.push("to=" + encodeURIComponent(al.toDate.trim()))
        app.api("POST", "/api/actions/export?" + qs.join("&"), {}, function(o, code) {
            if (code === 200 && o && o.ok) app.say("Saved " + Words.plural(o.rows, "row") + " to " + al.tilde(o.path))
            else if (code !== 200 && !(o && o.error)) app.say("The log wasn't saved.")
        })
    }
    readonly property var tabs: [["all", "All"], ["changes", "Changes"], ["commands", "Commands"], ["web", "Reading and web"], ["access", "Access, tasks and settings"], ["blocked", "Blocked and fixed"]]
    property int total: 0
    function checkSeal() {
        app.api("GET", "/api/actions/verify", null, function(o, code) {
            if (code !== 200 || !o) return
            if (o.ok) app.say("The log is intact: " + Words.plural(o.checked, "sealed row") + " checked, none changed or removed.")
            else app.say("Warning: " + Words.plural(o.broken.length, "row") + " in the log changed or went missing after they were written. The first is from " + al.whenLong(o.broken[0].ts) + ".")
        })
    }
    function dateOk(v) { return !v.trim() || /^\d{4}-\d{2}-\d{2}$/.test(v.trim()) }
    property string fromDate: ""
    property string toDate: ""
    function groupOf(k) {
        for (var g in groups) if (groups[g].indexOf(k) >= 0) return g
        return "other"
    }
    readonly property var shown: rows.filter(function(r) { return group === "all" || al.groupOf(r.kind) === group })
    readonly property var cur: { for (var i = 0; i < rows.length; i++) if (rows[i].id === sel) return rows[i]; return shown.length ? shown[0] : null }
    function count(g) { return g === "all" ? rows.length : rows.filter(function(r) { return al.groupOf(r.kind) === g }).length }
    function load() {
        var qs = "limit=500&q=" + encodeURIComponent(q.trim())
        // The dates narrow the list too, not only the export (YYYY-MM-DD; a half-typed date is ignored).
        if (al.fromDate.trim() && al.dateOk(al.fromDate)) qs += "&from=" + al.fromDate.trim()
        if (al.toDate.trim() && al.dateOk(al.toDate)) qs += "&to=" + al.toDate.trim()
        app.api("GET", "/api/actions?" + qs, null, function(o, code) {
            if (code !== 200 || !o) return
            al.rows = o.actions || []; al.counts = o.counts || {}; al.loaded = true; al.total = o.total || al.rows.length
        })
    }
    onVisibleChanged: if (visible) load()
    Timer { interval: 3000; running: al.visible && !al.asking; repeat: true; onTriggered: al.load() }
    Timer { id: typing; interval: 300; onTriggered: al.load() }

    function tilde(s) { return String(s || "").split(app.home).join("~") }
    function when(ts) {
        var d = new Date(ts * 1000), now = new Date()
        return d.toDateString() === now.toDateString() ? Qt.formatTime(d, "hh:mm") : Qt.formatDate(d, "d MMM")
    }
    function whenLong(ts) {
        var d = new Date(ts * 1000), now = new Date()
        return (d.toDateString() === now.toDateString() ? "Today " : Qt.formatDate(d, "d MMM yyyy") + " ") + Qt.formatTime(d, "hh:mm:ss")
    }
    function icon(r) {
        if (r.undone) return "↺"
        return ({ "file.write": "▤", "file.move": "→", "file.trash": "✕", "file.mkdir": "□", "git.commit": "◆", "git.push": "↑",
                  "memory.forget": "−", "skill.save": "★", "command.run": "›_", "command.check": "›_", "web.read": "◎",
                  "web.search": "◎", "api.call": "⇄", "mcp.call": "⇄", "connector.read": "⇄", "guard.block": "⚠",
                  "guard.ask": "⚠", "guard.note": "❝", "access.revoke": "⊘", "access.restore": "↺", "log.prune": "−", "tool.fixed": "↻", "tool.stopped": "✕", "undo": "↺", "git.failed": "◆", "file.read": "◎",
                  "file.list": "◎", "cloud.send": "↗", "access.denied": "⊘", "command.denied": "⊘", "api.write": "⇄", "mcp.risky": "⇄",
                  "routine.create": "↻", "routine.change": "↻", "routine.pause": "‖", "routine.resume": "↻", "routine.delete": "✕" })[r.kind] || "•"
    }
    function iconColor(r) {
        var g = groupOf(r.kind)
        return g === "changes" ? app.th.accent : g === "commands" ? app.th.primary : g === "web" ? app.th.good : g === "blocked" ? app.th.amber : app.th.muted
    }
    function who(r) {    // how the step was allowed: "You: once", "Earlier OK: for this task"...
        if (r.how) return r.how.charAt(0).toUpperCase() + r.how.slice(1)
        if (r.kind.indexOf("guard.") === 0) return "Svareon guard"
        if (r.kind.indexOf("tool.") === 0) return "Svareon checker"
        if (r.kind === "undo") return "You: Undo"
        if (!r.task_id) return "You"
        return r.asked ? "You: allowed it" : "No need to ask"
    }
    function undoLabel(r) {
        return ({ "file.write": "Put the file back as it was", "file.move": "Move it back", "file.trash": "Take it out of the Trash",
                  "file.mkdir": "Remove the empty folder" })[r.kind] || "Undo this"
    }
    function undoAsk(r) {
        return ({ "file.write": "Put this file back as it was before? If it was new, it is removed. Either way a copy of the current file is kept for 30 days.",
                  "file.move": "Move it back where it was? Nothing else changes.",
                  "file.trash": "Take it out of the Trash and put it back where it was? Nothing else changes.",
                  "file.mkdir": "Remove the folder? It is removed only while it is still empty." })[r.kind] || "Undo this action?"
    }
    function noUndo(r) {
        if (r.undo_note && !r.undone) return r.undo_note
        if (r.undone) return "Undone at " + Qt.formatTime(new Date(r.undone * 1000), "hh:mm") + ". The undo is in the log too."
        var g = groupOf(r.kind)
        if (g === "changes") return "Can't be undone now: the file has changed since, or there is nothing left to put back."
        if (g === "blocked") return "Nothing to undo: nothing ran."
        if (g === "commands") return "Commands can't be undone from here. Checks change nothing."
        return "Nothing to undo: this step changed nothing on your computer."
    }
    function undo() {
        var r = cur
        if (!r) return
        undoing = true
        app.api("POST", "/api/actions/" + r.id + "/undo", {}, function(o, code) {
            al.undoing = false; al.asking = false
            if (code === 200 && o) app.say(o.message || "Undone")
            al.load()
        })
    }

    component Filter: Rectangle {
        id: fb
        property string text: ""
        property int n: 0
        property bool on: false
        signal clicked()
        implicitHeight: 30; implicitWidth: fr.implicitWidth + 24
        radius: app.th.hud ? 2 : app.th.helm ? 4 : 15
        color: on ? app.th.primary : (fma.containsMouse ? app.th.hover : app.th.card)
        border.width: 1; border.color: on ? app.th.primary : app.th.line
        Row {
            id: fr; anchors.centerIn: parent; spacing: 6
            Text { textFormat: Text.PlainText; text: app.th.up(fb.text); font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 0.8 : 0
                   color: fb.on ? app.th.inkAccent : app.th.text }
            Text { textFormat: Text.PlainText; text: fb.n; anchors.verticalCenter: parent.verticalCenter; font.family: app.th.font; font.pixelSize: app.fs(11); opacity: 0.75
                   color: fb.on ? app.th.inkAccent : app.th.text }
        }
        MouseArea { id: fma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: fb.clicked() }
    }
    component Cell: Text { textFormat: Text.PlainText;
        font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted; elide: Text.ElideRight
        Layout.alignment: Qt.AlignVCenter
    }

    RowLayout {
        anchors.fill: parent; anchors.margins: 18; anchors.topMargin: 14; spacing: 14
        // ------------------------------------------------ the log
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 8
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                PageTitle { title: "Action log" }
                Text { Layout.fillWidth: true; elide: Text.ElideRight; text: "Everything the AI did, who allowed it, and how to undo it"
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Repeater {
                    model: [[al.counts.today || 0, "actions today", app.th.c1], [al.counts.asked || 0, "asked you first", app.th.c2],
                            [al.counts.blocked || 0, "blocked", app.th.c3], [al.counts.fixed || 0, "tool calls fixed", app.th.c4],
                            [al.counts.undoable || 0, "can be undone", app.th.c5]]
                    delegate: Rectangle {
                        id: tile
                        // On a narrow window the label goes under the number, so it isn't cut off.
                        readonly property bool narrow: width < 150
                        Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0; clip: true; implicitHeight: narrow ? 62 : 46; radius: app.th.radius
                        color: app.th.card; border.width: 1; border.color: app.th.line
                        Rectangle { visible: app.th.helm; width: 4; height: parent.height; color: modelData[2] }
                        Row {
                            visible: !tile.narrow
                            anchors.verticalCenter: parent.verticalCenter; x: 12; spacing: 8
                            Text { textFormat: Text.PlainText; text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(22); font.weight: Font.Bold; color: app.th.text }
                            Text { textFormat: Text.PlainText; anchors.baseline: parent.children[0].baseline; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                        Column {
                            visible: tile.narrow
                            anchors.verticalCenter: parent.verticalCenter; x: 10; width: parent.width - 16
                            Text { textFormat: Text.PlainText; text: modelData[0]; font.family: app.th.font; font.pixelSize: app.fs(20); font.weight: Font.Bold; color: app.th.text }
                            Text { textFormat: Text.PlainText; width: parent.width; elide: Text.ElideRight; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                        }
                    }
                }
            }
            Flow {
                Layout.fillWidth: true; spacing: 6
                Repeater {
                    model: al.tabs
                    Filter { text: modelData[1]; n: al.count(modelData[0]); on: al.group === modelData[0]; onClicked: { al.group = modelData[0]; al.asking = false } }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 6
                Field { Layout.fillWidth: true; Layout.minimumWidth: al.narrow ? 70 : 110; Layout.maximumWidth: 260; implicitHeight: 30; placeholder: "Search"; font.pixelSize: app.fs(13)
                        onEdited: function(v) { al.q = v; typing.restart() } }
                Field { Layout.preferredWidth: al.narrow ? 108 : 150; implicitHeight: 30; placeholder: "From YYYY-MM-DD"; font.pixelSize: app.fs(12)
                        onEdited: function(v) { al.fromDate = v; typing.restart() } }
                Field { Layout.preferredWidth: al.narrow ? 100 : 140; implicitHeight: 30; placeholder: "To YYYY-MM-DD"; font.pixelSize: app.fs(12)
                        onEdited: function(v) { al.toDate = v; typing.restart() } }
                Btn { small: true; text: "Export"; onClicked: al.exportLog() }   // what the page shows, as a CSV file in Documents
                Btn { small: true; text: al.narrow ? "Check" : "Check the log"; onClicked: al.checkSeal() }
                Item { Layout.fillWidth: true; Layout.minimumWidth: 0 }
                Text { textFormat: Text.PlainText; visible: al.total > al.rows.length; elide: Text.ElideRight; Layout.maximumWidth: 260
                       text: "Showing the newest " + al.rows.length + " of " + al.total + ". Narrow the dates or search to see older ones; Export saves them all."
                       wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
            }
            // the table
            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true
                radius: app.th.cardRadius; color: app.th.card; border.width: 1; border.color: app.th.line; clip: true
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 1; spacing: 0
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: 30; color: app.th.soft; radius: app.th.cardRadius
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 15; anchors.rightMargin: 12; spacing: 8
                            Repeater {
                                model: [["Time", 54], ["", 26], ["What", -1], ["Task", al.taskW], ["Allowed", al.howW], ["", 84]]
                                Text { textFormat: Text.PlainText; visible: !(al.narrow && index === 3); Layout.preferredWidth: modelData[1] > 0 ? modelData[1] : -1; Layout.fillWidth: modelData[1] < 0
                                       text: modelData[0].toUpperCase(); font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.Bold
                                       font.letterSpacing: 0.6; color: app.th.muted }
                            }
                        }
                    }
                    ListView {
                        id: lv
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                        model: al.shown
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Rectangle {
                            readonly property bool isSel: al.cur !== null && al.cur.id === modelData.id
                            width: lv.width; height: 48
                            color: isSel ? app.th.soft : (rma.containsMouse ? app.th.hover : "transparent")
                            Rectangle { width: parent.width; height: 1; color: app.th.line }
                            Rectangle { width: 3; height: parent.height; color: parent.isSel ? app.th.accent : "transparent" }
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 15; anchors.rightMargin: 12; spacing: 8
                                Cell { Layout.preferredWidth: 54; text: al.when(modelData.ts); font.family: app.th.mono }
                                Text { textFormat: Text.PlainText; Layout.preferredWidth: 26; text: al.icon(modelData); font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold
                                       color: al.iconColor(modelData); horizontalAlignment: Text.AlignHCenter }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 1
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: al.tilde(modelData.summary)
                                           font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text
                                           font.strikeout: !!modelData.undone }
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                           text: al.kindLabel(modelData.kind) + (modelData.undo_note && !modelData.undone ? " · No undo: " + modelData.undo_note.charAt(0).toLowerCase() + modelData.undo_note.slice(1) : "")
                                           font.family: app.th.font; font.pixelSize: app.fs(11); color: app.th.muted }
                                }
                                Cell { visible: !al.narrow; Layout.preferredWidth: al.taskW; text: modelData.task_title || "—" }
                                Cell { Layout.preferredWidth: al.howW; text: al.who(modelData) }
                                Cell { Layout.preferredWidth: 84; font.pixelSize: app.fs(11); font.weight: Font.Bold
                                       text: modelData.undone ? "Undone " + Qt.formatTime(new Date(modelData.undone * 1000), "hh:mm") : modelData.can_undo ? "Can undo" : ""
                                       color: modelData.undone ? app.th.muted : app.th.good }
                            }
                            MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { al.sel = modelData.id; al.asking = false } }
                        }
                        Text { textFormat: Text.PlainText; visible: al.loaded && al.shown.length === 0; x: 16; y: 16; width: lv.width - 32; wrapMode: Text.WordWrap
                               text: al.q.trim() || al.group !== "all" ? "Nothing in the log matches." : "Nothing in the log yet. When a task saves, moves or runs something, it shows here."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                    }
                }
            }
        }

        // ------------------------------------------------ the chosen action
        ScrollView {
            Layout.preferredWidth: al.narrow ? 230 : Math.max(280, Math.min(360, al.width * 0.3)); Layout.fillHeight: true; clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: parent.width; spacing: 12
                Panel {
                    Layout.fillWidth: true; stripe: al.cur ? al.iconColor(al.cur) : app.th.c1
                    ColumnLayout {
                        width: parent.width; spacing: 8
                        Text { textFormat: Text.PlainText; visible: !al.cur; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: al.loaded ? "Pick an action to see it here." : "Reading the log…"
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                        RowLayout {
                            visible: !!al.cur; Layout.fillWidth: true; spacing: 8
                            Text { textFormat: Text.PlainText; Layout.alignment: Qt.AlignTop; text: al.cur ? al.icon(al.cur) : ""; font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.Bold
                                   color: al.cur ? al.iconColor(al.cur) : app.th.muted }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: al.cur ? al.tilde(al.cur.summary) : ""
                                   font.family: app.th.font; font.pixelSize: app.fs(17); font.weight: Font.Bold; color: app.th.text }
                        }
                        GridLayout {
                            visible: !!al.cur; Layout.fillWidth: true; columns: 2; columnSpacing: 8; rowSpacing: 4
                            Cell { Layout.preferredWidth: 86; text: "Kind"; font.pixelSize: app.fs(13) }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: al.cur ? al.kindLabel(al.cur.kind) : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                            Cell { Layout.preferredWidth: 86; text: "When"; font.pixelSize: app.fs(13) }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: al.cur ? al.whenLong(al.cur.ts) : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                            Cell { Layout.preferredWidth: 86; text: "Task"; font.pixelSize: app.fs(13) }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                                   readonly property bool linked: !!al.cur && !!al.cur.task_id && app.taskById(al.cur.task_id).id !== undefined
                                   text: al.cur ? (al.cur.task_title || "None: done by you") : ""
                                   font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: linked ? Font.DemiBold : Font.Normal
                                   color: linked ? app.th.accent : app.th.text
                                   MouseArea { anchors.fill: parent; enabled: parent.linked; cursorShape: parent.linked ? Qt.PointingHandCursor : Qt.ArrowCursor
                                               onClicked: app.openDetails(al.cur.task_id) } }
                            Cell { Layout.preferredWidth: 86; text: "Allowed"; font.pixelSize: app.fs(13) }
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: al.cur ? al.who(al.cur) : ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                        }
                        Rectangle {
                            visible: !!al.cur && !!al.cur.detail
                            Layout.fillWidth: true; Layout.preferredHeight: Math.min(200, dt.implicitHeight + 16)
                            radius: app.th.radius; color: app.th.soft
                            ScrollView {
                                anchors.fill: parent; anchors.margins: 8; clip: true
                                contentWidth: availableWidth
                                Text { textFormat: Text.PlainText; id: dt; width: parent.width; wrapMode: Text.WrapAnywhere; text: al.cur ? al.tilde(al.cur.detail) : ""
                                       font.family: al.cur && /^(---|@@|\+|-)/m.test(al.cur.detail || "") ? app.th.mono : app.th.font
                                       font.pixelSize: app.fs(12); color: app.th.text }
                            }
                        }
                        Btn { visible: !!al.cur && al.cur.can_undo && !al.asking; Layout.fillWidth: true; kind: "primary"
                              text: "↺ " + (al.cur ? al.undoLabel(al.cur) : ""); onClicked: al.asking = true }
                        Rectangle {
                            visible: !!al.cur && al.cur.can_undo && al.asking
                            Layout.fillWidth: true; implicitHeight: ua.implicitHeight + 20; radius: app.th.radius
                            color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                            ColumnLayout {
                                id: ua; x: 12; y: 10; width: parent.width - 24; spacing: 8
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: al.cur ? al.undoAsk(al.cur) : ""
                                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText }
                                RowLayout { spacing: 8
                                    Btn { small: true; kind: "primary"; text: al.undoing ? "Undoing…" : "Undo"; enabled2: !al.undoing; onClicked: al.undo() }
                                    Btn { small: true; text: "Keep it"; onClicked: al.asking = false } }
                            }
                        }
                        Text { textFormat: Text.PlainText; visible: !!al.cur && !al.cur.can_undo; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: al.cur ? al.noUndo(al.cur) : ""
                               font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                }
                Panel {
                    Layout.fillWidth: true; stripe: app.th.c2
                    ColumnLayout {
                        width: parent.width; spacing: 6
                        SectionHead { text: "How it keeps you safe"; block: app.th.c2 }
                        Repeater {
                            model: [["Every action is logged", "with the task, the time and who allowed it. The AI can add to the log but can't change or delete it."],
                                    ["Copies before changes:", "before a file is changed, moved or put in the Trash, a copy is kept for 30 days, so Undo can put it back."],
                                    ["Checked tool calls:", "each request from the model is checked against the tool's form. A broken one gets one repair try; if it still fails, nothing runs."],
                                    ["Outside text is data:", "words from web pages, mail and files can't start actions. After a task reads them, saves and web use ask every time."]]
                            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; textFormat: Text.StyledText
                                   text: "<b><font color='" + app.th.text + "'>" + Esc.esc(modelData[0]) + "</font></b> " + Esc.esc(modelData[1])
                                   font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                        }
                    }
                }
            }
        }
    }
}
