import QtQuick
import QtQuick.Layouts

// Settings, What the AI learned (v0.8, smarter AI part 4; Licensed under the Apache License, Version 2.0).
// When a route fails for a technical reason (DuckDuckGo asks to check that a person is searching, the AI's sandbox isn't
// working, a feed can't be read three times in a row), Svareon proposes a short lesson: skip that route for a while.
// Nothing is kept until you press Save here. Dismiss keeps nothing: the AI tries the route again next time, and the same
// lesson isn't offered again for a day. Saved lessons can be cleared one by one or all at once, with no password.
// The sentences are Svareon's own, never the model's or a web page's, and a lesson can only make the AI skip a route;
// it never loosens a policy, a card or the injection guard. No AI tool can read, add, save or clear lessons.
// GET /api/lessons, POST /api/lessons/save {id, hours, note}, /api/lessons/dismiss {id}, /api/lessons/clear {id},
// /api/lessons/clear_all.
ColumnLayout {
    id: lp
    spacing: 14
    property var d: ({ saved: [], waiting: [], choices: [6, 24, 168] })
    property string busy: ""
    property var pick: ({})               // waiting lesson id -> hours picked
    property var notes: ({})              // waiting lesson id -> note typed
    property string msg: ""
    function load() { app.api("GET", "/api/lessons", null, function(o, code) { if (code === 200 && o && o.saved) lp.d = o }) }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()
    Timer { interval: 30000; repeat: true; running: lp.visible; onTriggered: lp.load() }
    function post(path, body, what) {
        lp.busy = what; lp.msg = ""
        app.api("POST", path, body, function(o, code) {
            lp.busy = ""
            if (code === 200 && o && o.saved) lp.d = o
            else lp.msg = (o && o.error) || "That didn't work."
        })
    }
    function hoursWords(h) { return h >= 168 ? "7 days" : h + " hours" }
    function hoursOf(w) { return lp.pick[w.id] || w.hours || 24 }
    // snapshot hook: net-learned (the page), net-learned-demo (with a lesson waiting and two saved, without the service)
    function hook(what) {
        if (what === "net-learned-demo")
            lp.d = { choices: [6, 24, 168],
                     waiting: [{ id: "w1", route: "search:duckduckgo", name: "DuckDuckGo", hours: 24, when: "15:02",
                                 why: "DuckDuckGo asked to check that a person was searching", task: "Find bus times to Changi" }],
                     saved: [{ id: "s1", route: "feed:bbc-asia", name: "BBC News · Asia", why: "the feed BBC News · Asia could not be read three times in a row",
                               until: "21:02", on: true, note: "Their feed is down this week", hours: 6 },
                             { id: "s2", route: "search:searxng", name: "your SearXNG server (search.example.org)", on: false,
                               why: "the AI's sandbox wasn't working, so your SearXNG server (search.example.org) couldn't be read",
                               until: "Sun 13 Dec, 09:10", note: "", hours: 24 }] }
    }

    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Dot: Rectangle { width: 9; height: 9; radius: 4.5; Layout.alignment: Qt.AlignVCenter }

    // ---- lessons waiting for you: "Save this lesson?"
    Panel {
        Layout.fillWidth: true; stripe: app.th.amber
        ColumnLayout {
            width: parent.width; spacing: 10
            SectionHead { text: "Save this lesson?"; block: app.th.amber }
            Line { visible: !(lp.d.waiting || []).length; text: "Nothing is waiting. When a search service or a news feed stops working, a lesson to skip it for a while shows up here for you to save or dismiss." }
            Sub { visible: (lp.d.waiting || []).length > 0
                  text: "Nothing is kept until you press Save. Dismiss keeps nothing: the AI tries it again next time, and the same lesson isn't offered again for a day." }
            Repeater {
                model: lp.d.waiting || []
                delegate: Rectangle {
                    id: wr
                    readonly property var w: modelData
                    Layout.fillWidth: true; implicitHeight: wcol.implicitHeight + 24; radius: app.th.radius
                    color: app.th.amberSoft; border.width: 1; border.color: app.th.amber
                    ColumnLayout {
                        id: wcol; x: 12; y: 12; width: parent.width - 24; spacing: 8
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(15); font.weight: Font.Bold
                               color: app.th.amberText; text: "Skip " + wr.w.name + " for " + lp.hoursWords(lp.hoursOf(wr.w)) + "?" }
                        Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText
                               text: "Why: " + wr.w.why.charAt(0).toUpperCase() + wr.w.why.substring(1) + "." + (wr.w.task ? " It happened in the task “" + wr.w.task + "” at " + wr.w.when + "." : "") }
                        RowLayout {
                            spacing: 6
                            Text { text: "For"; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.amberText }
                            Repeater {
                                model: lp.d.choices || [6, 24, 168]
                                delegate: Btn { small: true; text: lp.hoursWords(modelData); kind: lp.hoursOf(wr.w) === modelData ? "primary" : "normal"
                                                onClicked: { var p = lp.pick; p[wr.w.id] = modelData; lp.pick = p; lp.pickChanged() } }
                            }
                        }
                        Field { id: noteF; Layout.fillWidth: true; placeholder: "Your note (optional), like: blocked at the office"
                                onEdited: { var n = lp.notes; n[wr.w.id] = noteF.value; lp.notes = n } }
                        RowLayout {
                            spacing: 8
                            Btn { kind: "primary"; text: lp.busy === "save-" + wr.w.id ? "Saving…" : "Save"; enabled2: lp.busy === ""
                                  onClicked: lp.post("/api/lessons/save", { id: wr.w.id, hours: lp.hoursOf(wr.w), note: (lp.notes[wr.w.id] || "").trim() }, "save-" + wr.w.id) }
                            Btn { text: "Dismiss"; enabled2: lp.busy === ""; onClicked: lp.post("/api/lessons/dismiss", { id: wr.w.id }, "dismiss-" + wr.w.id) }
                        }
                    }
                }
            }
            RowLayout {
                visible: lp.msg !== ""
                Layout.fillWidth: true; spacing: 8
                Dot { color: app.th.amber }
                Line { text: lp.msg }
            }
        }
    }

    // ---- what the AI learned
    Panel {
        Layout.fillWidth: true; stripe: app.th.c3
        ColumnLayout {
            width: parent.width; spacing: 10
            RowLayout {
                Layout.fillWidth: true
                SectionHead { text: "What the AI learned"; block: app.th.c3; Layout.fillWidth: true }
                Btn { small: true; visible: (lp.d.saved || []).length > 1; text: "Clear all"; enabled2: lp.busy === ""
                      onClicked: lp.post("/api/lessons/clear_all", {}, "clear-all") }
            }
            Line { visible: !(lp.d.saved || []).length; text: "No lessons saved. The AI tries every route that is on." }
            Repeater {
                model: lp.d.saved || []
                delegate: Rectangle {
                    id: sr
                    readonly property var s: modelData
                    Layout.fillWidth: true; implicitHeight: scol.implicitHeight + 20; radius: app.th.radius
                    color: s.on ? app.th.soft : "transparent"; border.width: 1; border.color: app.th.line
                    RowLayout {
                        x: 12; y: 10; width: parent.width - 24; spacing: 10
                        Dot { color: sr.s.on ? app.th.amber : app.th.muted }
                        ColumnLayout {
                            id: scol; Layout.fillWidth: true; spacing: 2
                            Line { font.weight: Font.DemiBold; text: (sr.s.on ? "Skipping " : "Skipped ") + sr.s.name + " until " + sr.s.until + (sr.s.on ? "" : " (ended)") }
                            Sub { text: "Why: " + sr.s.why.charAt(0).toUpperCase() + sr.s.why.substring(1) + "." }
                            Sub { visible: !!sr.s.note; text: "Your note: " + sr.s.note }
                        }
                        Btn { small: true; text: "Clear"; enabled2: lp.busy === ""; onClicked: lp.post("/api/lessons/clear", { id: sr.s.id }, "clear-" + sr.s.id) }
                    }
                }
            }
            Sub { text: "Lessons are Svareon's own notes, never words from a web page or the model. A lesson can only make the AI skip a search service or a feed for a while: it never loosens a policy, a card or the injection guard, and no AI tool can read, add or clear lessons. Clearing needs no password." }
        }
    }
}
