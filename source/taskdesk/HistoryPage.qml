import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// History (v0.5): every task since you first started, kept across restarts, grouped by session.
// Filters on the left, sessions in the middle, the picked task's details on the right.
// GET /api/history?q=&when=&result=   GET /api/history/<id>   POST /api/history/<id>/rerun
Item {
    id: hp
    property string q: ""
    property string whenF: "all"        // session | today | week | all
    property string res: "all"          // all | done | stopped | failed | undone
    property var hd: ({ sessions: [], counts: { when: {} } })
    property var det: ({})
    property string sel: ""
    property bool loaded: false
    readonly property bool wide: width >= 1600
    readonly property bool compact: width < 1000

    function load() {
        var w = whenF === "session" ? "today" : whenF
        app.api("GET", "/api/history?q=" + encodeURIComponent(q) + "&when=" + w + "&result=" + res, null, function(o, code) {
            if (code === 200 && o) hp.hd = o
            else hp.hd = hp.fromState()          // an older service without /api/history: today's tasks only
            hp.loaded = true
            if (!hp.sel) { var r = hp.rows(); if (r.length) hp.pick(r[0].id) }
        })
    }
    function resOf(t) {
        var k = t.state === "failed" ? "failed" : app.stateKey(t)
        return k === "done" ? "done" : k === "failed" ? "failed" : k === "stopped" ? "stopped" : k === "needs" ? "needs_you" : (k === "working" || k === "queued") ? "running" : (t.state || "")
    }
    function fromState() {
        var q0 = q.toLowerCase()
        var rows = (app.st.tasks || []).filter(function(t) { return !q0 || String(t.title || "").toLowerCase().indexOf(q0) >= 0 })
            .filter(function(t) { return res === "all" || hp.resOf(t) === res })
            .map(function(t) { var ts = t.finished || t.started || t.created || 0
                return { id: t.id, title: t.title || "", kind: app.repeats(t) ? "recurring" : "one_off", result: hp.resOf(t), time: ts ? app.hm(ts) : "", ts: ts } })
            .sort(function(a, b) { return b.ts - a.ts })
        var sid = (app.st.session || {}).id || "live"
        return { sessions: [{ id: sid, title: "This session", sub: rows.length + (rows.length === 1 ? " task" : " tasks"), rows: rows }], counts: { when: {} }, fallback: true }
    }
    // Run again: the v0.5 endpoint, or the task's own run endpoint on an older service
    function rerun(id) {
        app.api("POST", "/api/history/" + id + "/rerun", {}, function(o, code) {
            if (code === 200) { app.say("Started again."); app.refresh() }
            else if (code === 404 && app.taskById(id).id)
                app.api("POST", "/api/tasks/" + id + "/run", {}, function(o2, c2) { if (c2 === 200) { app.say("Started again."); app.refresh() } })
        })
    }
    function pick(id) {
        sel = id
        if (!id) { det = {}; return }
        app.api("GET", "/api/history/" + id, null, function(o, code) {
            if (hp.sel !== id) return
            if (code === 200 && o) { hp.det = o; return }
            var t = app.taskById(id)
            try { if (t.id) hp.det = { id: t.id, title: t.title || "", kind: app.repeats(t) ? "recurring" : "one_off", result: hp.resOf(t),
                                 when: t.started ? app.when(t.started) : "", answer: app.firstLine(t.last_result || t.output || ""), acts: [], used: t.model || "",
                                 can_continue: app.stateKey(t) === "done" } } catch (e) { console.log("history fallback:", e) }
        })
    }
    readonly property var sessions: {
        var ss = hd.sessions || []
        if (whenF === "session") { var sid = (app.st.session || {}).id; ss = ss.filter(function(s) { return !sid || s.id === sid }).slice(0, 1) }
        if (q && !loaded) return []
        return ss.filter(function(s) { return (s.rows || []).length > 0 })
    }
    readonly property var sessionCount: {
        var sid = (app.st.session || {}).id, ss = (hd.sessions || []).filter(function(s) { return sid && s.id === sid })
        return ss.length ? (ss[0].rows || []).length : undefined
    }
    function rows() { var out = []; sessions.forEach(function(s) { out = out.concat(s.rows || []) }); return out }
    onVisibleChanged: if (visible) {
        if (app.histRes) { res = app.histRes; app.histRes = "" }     // v0.8: the Home ring's "didn't finish" link
        if (app.histQ !== "" || app.histWhen !== "" || app.histSel !== "") {
            q = app.histQ; qf.text = app.histQ
            if (app.histWhen) whenF = app.histWhen
            if (app.histSel) pick(app.histSel)
            app.histQ = ""; app.histWhen = ""; app.histSel = ""
        }
        load()
    }
    // without /api/history the list follows the live task list
    Connections {
        target: app
        function onStChanged() {
            if (!hp.visible || !hp.hd.fallback) return
            hp.hd = hp.fromState()
            if (!hp.sel) { var r = hp.rows(); if (r.length) hp.pick(r[0].id) }
        }
    }
    Timer { id: qTimer; interval: 300; onTriggered: hp.load() }
    Timer { interval: 5000; running: hp.visible; repeat: true; onTriggered: hp.load() }

    function resWord(r) { return ({ done: "Finished", finished: "Finished", failed: "Failed", stopped: "Stopped", undone: "Undone", running: "Running",
                                    needs_you: "Needed you", needed: "Needed you", declined: "Declined", blocked: "Blocked",
                                    held: "Not sent (stopped)" })[r] || (r ? r.charAt(0).toUpperCase() + r.slice(1) : "") }
    function resColor(r) { var w = resWord(r)
        return w === "Finished" ? app.th.good : (w === "Failed" || w === "Stopped" || w === "Blocked" || w === "Not sent (stopped)") ? app.th.danger
             : (w === "Needed you" || w === "Declined") ? app.th.amber : w === "Undone" ? app.th.muted : app.th.primary }
    function kindWord(k) { return ({ one_off: "One-off", oneoff: "One-off", ask: "One-off", recurring: "Recurring", project: "Project" })[k] || k || "" }

    component Lab: Text {
        textFormat: Text.PlainText      // v0.8.2: names and outside text show as written
        font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6; color: app.th.muted
    }

    // ================================================================ filters
    Item {
        id: fcol
        width: hp.wide ? 260 : hp.compact ? 184 : 230; height: hp.height
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: app.th.line }
        ColumnLayout {
            x: 18; y: 18; width: parent.width - 36; height: parent.height - 36; spacing: 16
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                Text { textFormat: Text.PlainText; text: app.th.up("History"); font.family: app.th.font; font.pixelSize: app.fs(20); font.weight: Font.Bold; font.letterSpacing: app.th.caps ? 1.5 : 0; color: app.th.text }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "Every task since you first started, kept across restarts."
                       font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Lab { text: app.th.up("Search") }
                Field { id: qf; Layout.fillWidth: true; placeholder: "Task, file or app"; onEdited: function(v) { hp.q = v; qTimer.restart() } }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Lab { text: app.th.up("When"); Layout.bottomMargin: 2 }
                Repeater {
                    model: [["session", "This session"], ["today", "Today"], ["week", "This week"], ["all", "All"]]
                    delegate: Rectangle {
                        Layout.fillWidth: true; implicitHeight: 34; radius: app.th.radius
                        color: hp.whenF === modelData[0] ? app.th.soft : (wma.containsMouse ? app.th.hover : "transparent")
                        readonly property var cnt: modelData[0] === "session" ? hp.sessionCount : ((hp.hd.counts || {}).when || {})[modelData[0]]
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                            Text { textFormat: Text.PlainText; Layout.fillWidth: true; text: modelData[1]; elide: Text.ElideRight; font.family: app.th.font; font.pixelSize: app.fs(13)
                                   font.weight: hp.whenF === modelData[0] ? Font.Bold : Font.Normal; color: app.th.text }
                            Text { textFormat: Text.PlainText; text: parent.parent.cnt !== undefined ? parent.parent.cnt : ""; font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                        }
                        MouseArea { id: wma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { hp.whenF = modelData[0]; hp.load() } }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Lab { text: app.th.up("Result") }
                Flow {
                    Layout.fillWidth: true; spacing: 6
                    Repeater {
                        model: [["all", "All"], ["done", "Finished"], ["stopped", "Stopped"], ["failed", "Failed"], ["undone", "Undone"]]
                        delegate: Rectangle {
                            width: rl.implicitWidth + 20; height: 30; radius: app.th.helm ? 3 : 15
                            color: hp.res === modelData[0] ? app.th.soft : (rma.containsMouse ? app.th.hover : app.th.card)
                            border.width: 1; border.color: hp.res === modelData[0] ? app.th.text : app.th.line
                            Text { textFormat: Text.PlainText; id: rl; anchors.centerIn: parent; text: modelData[1]; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text }
                            MouseArea { id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { hp.res = modelData[0]; hp.load() } }
                        }
                    }
                }
            }
            Item { Layout.fillHeight: true }
            Text {
                Layout.fillWidth: true; wrapMode: Text.WordWrap; textFormat: Text.StyledText
                text: "History stays on this computer for " + (hp.hd.days || app.st.history_days || 90) + " days. Change it in <a href='x'>Settings, Privacy</a>."
                linkColor: app.th.dark ? app.th.primary : app.th.accent
                font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted
                onLinkActivated: app.openSettings("privacy")
                MouseArea { anchors.fill: parent; acceptedButtons: Qt.NoButton; cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
            }
        }
    }

    // ================================================================ past tasks
    ScrollView {
        id: midScroll
        x: fcol.width; width: hp.width - fcol.width - dcol.width; height: hp.height
        clip: true; contentWidth: availableWidth
        ColumnLayout {
            width: midScroll.availableWidth; spacing: 14
            Item { Layout.preferredHeight: 0 }
            Repeater {
                model: hp.sessions
                delegate: ColumnLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 18; Layout.rightMargin: 18; spacing: 0
                    RowLayout {
                        Layout.fillWidth: true; Layout.bottomMargin: 6; spacing: 8
                        Text { textFormat: Text.PlainText; text: modelData.title || ""; font.family: app.th.font; font.pixelSize: app.fs(14); font.weight: Font.Bold; color: app.th.text }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.sub || ""; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                    Repeater {
                        model: modelData.rows || []
                        delegate: Rectangle {
                            Layout.fillWidth: true; implicitHeight: 40
                            color: hp.sel === modelData.id ? app.th.soft : (hrma.containsMouse ? app.th.hover : "transparent")
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: app.th.line }
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 10
                                Rectangle { Layout.preferredWidth: 10; Layout.preferredHeight: 10; radius: 5
                                            color: modelData.area ? ({ work: "#4c7bd9", mail: "#d0802e", files: "#2f9c8f", personal: "#a463d1", system: "#8c8c8c" })[modelData.area] || app.th.muted : hp.resColor(modelData.result) }
                                Text { textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight; text: modelData.title || ""
                                       font.family: app.th.font; font.pixelSize: app.fs(13); font.weight: Font.DemiBold; color: app.th.text }
                                Text { textFormat: Text.PlainText; visible: midScroll.width > 460; Layout.preferredWidth: 84; elide: Text.ElideRight; text: hp.kindWord(modelData.kind); font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
                                Text { textFormat: Text.PlainText; Layout.preferredWidth: 92; elide: Text.ElideRight; text: hp.resWord(modelData.result); font.family: app.th.font; font.pixelSize: app.fs(13); color: hp.resColor(modelData.result) }
                                Text { textFormat: Text.PlainText; visible: midScroll.width > 330; Layout.preferredWidth: 54; horizontalAlignment: Text.AlignRight; elide: Text.ElideRight
                                       text: modelData.time || (modelData.ts ? app.hm(modelData.ts) : ""); font.family: app.th.mono; font.pixelSize: app.fs(13); color: app.th.muted }
                            }
                            MouseArea { id: hrma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: hp.pick(modelData.id) }
                        }
                    }
                }
            }
            Text { textFormat: Text.PlainText;
                visible: hp.sessions.length === 0
                Layout.fillWidth: true; Layout.topMargin: 40; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: !hp.loaded && !hp.q ? "No past tasks yet. Finished tasks show here, grouped by when Svareon was running."
                                          : "No past tasks match. Try another word or choose All."
                font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.muted
            }
        }
    }

    // ================================================================ details
    Rectangle {
        id: dcol
        x: hp.width - width; width: hp.wide ? 460 : hp.compact ? 320 : 390; height: hp.height
        color: app.th.card
        Rectangle { width: 1; height: parent.height; color: app.th.line }
        Text { visible: !hp.det.id; anchors.centerIn: parent; width: parent.width - 60; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
               text: "Pick a task to see what it did."; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.muted }
        ColumnLayout {
            visible: !!hp.det.id
            x: 20; y: 18; width: parent.width - 40; height: parent.height - 36; spacing: 12
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                RowLayout {
                    spacing: 8
                    Rectangle { visible: kchip.text !== ""; implicitWidth: kchip.implicitWidth + 16; implicitHeight: kchip.implicitHeight + 4; radius: app.th.helm ? 2 : 10; color: app.th.soft
                                Text { textFormat: Text.PlainText; id: kchip; anchors.centerIn: parent; text: hp.kindWord(hp.det.kind); font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.text } }
                    Text { textFormat: Text.PlainText; text: hp.resWord(hp.det.result); font.family: app.th.font; font.pixelSize: app.fs(12); font.weight: Font.DemiBold; color: hp.resColor(hp.det.result) }
                }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; Layout.topMargin: 4; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; text: hp.det.title || ""
                       font.family: app.th.font; font.pixelSize: app.fs(18); font.weight: Font.Bold; color: app.th.text }
                Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: hp.det.when || ""; font.family: app.th.mono; font.pixelSize: app.fs(12); color: app.th.muted }
            }
            Flickable {
                Layout.fillWidth: true; Layout.fillHeight: true
                contentHeight: dbody.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                ColumnLayout {
                    id: dbody; width: parent.width; spacing: 12
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        Lab { text: app.th.up("Answer") }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: hp.det.answer || "No answer was given."
                               font.family: app.th.font; font.pixelSize: app.fs(13); color: hp.det.answer ? app.th.text : app.th.muted }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 0
                        Lab { text: app.th.up("What it did"); Layout.bottomMargin: 4 }
                        Repeater {
                            model: (hp.det.acts || []).length ? hp.det.acts : [{ t: "Nothing was changed." }]
                            delegate: ColumnLayout {
                                Layout.fillWidth: true; spacing: 0
                                RowLayout {
                                    Layout.fillWidth: true; Layout.topMargin: 5; Layout.bottomMargin: 5; spacing: 8
                                    Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.t || modelData.text || ""
                                           font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                                    Btn { visible: !!modelData.undo_id; small: true; text: "Undo"
                                          onClicked: app.api("POST", "/api/actions/" + modelData.undo_id + "/undo", {}, function(o, code) {
                                              app.say(code === 200 ? "Undone." : ((o && o.error) || "That couldn't be undone.")); hp.pick(hp.sel) }) }
                                }
                                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: app.th.line }
                            }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 2
                        visible: !!hp.det.used
                        Lab { text: app.th.up("Used") }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.Wrap; text: hp.det.used || ""; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
                    }
                }
            }
            GridLayout {
                Layout.fillWidth: true; columns: 2; columnSpacing: 8; rowSpacing: 8
                readonly property bool live: !!app.taskById(hp.det.id).id
                Btn { Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: 38; kind: "primary"
                      readonly property bool retry: !hp.det.can_continue && (hp.det.result === "failed" || hp.det.result === "stopped")
                      enabled2: hp.det.can_continue || retry || parent.live
                      text: hp.det.can_continue ? "Continue" : retry ? "Try again" : "Open task"
                      onClicked: {
                          if (retry) hp.rerun(hp.det.id)
                          else if (parent.live) app.openDetails(hp.det.id)
                          else app.say("This task is no longer open. Use Run again.")
                      } }
                Btn { Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: 38; text: "Run again"
                      onClicked: hp.rerun(hp.det.id) }
                Btn { Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: 38; enabled2: parent.live
                      text: app.taskById(hp.det.id).pinned ? "Unpin from Home" : "Pin to Home"
                      onClicked: app.pin(hp.det.id, !app.taskById(hp.det.id).pinned) }
                Btn { Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.preferredHeight: 38; text: "Show in action log"
                      onClicked: app.page = "actions" }
            }
        }
    }
}
