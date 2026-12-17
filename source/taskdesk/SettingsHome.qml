import QtQuick
import QtQuick.Layouts

// Settings, Home (v0.7; v0.8: one choice). What the circle on the Home screen shows. v0.8 merges "Show finished tasks
// from" into one choice, Close finished tasks after 1, 3 or 7 days, or Never (taskclose.py): a finished task with no
// activity for that long closes and moves to History. At most 8, 14 or 20 tasks show at once. Running, waiting and
// repeating tasks always show, however old they are.
// GET /api/settings {close_after, home_max}, POST /api/settings {close_after} or {home_max}, GET /api/homemap {window}.
// Licensed under the Apache License, Version 2.0.
ColumnLayout {
    id: hs
    spacing: 14
    property int days: 3                  // close_after: 1, 3, 7, or 0 for Never
    property int most: 14
    property var win: null                // GET /api/homemap window: {days, max, words, left_off, always, finished}
    property bool busy: false
    function load() {
        app.api("GET", "/api/settings", null, function(o, code) {
            if (code === 200 && o) { if (o.close_after !== undefined) hs.days = o.close_after; if (o.home_max) hs.most = o.home_max }
        })
        app.api("GET", "/api/homemap", null, function(o, code) { if (code === 200 && o && o.window) hs.win = o.window })
    }
    function save(k, v) {
        hs.busy = true
        var b = {}; b[k] = v
        app.api("POST", "/api/settings", b, function(o, code) {
            hs.busy = false
            if (code !== 200) app.say((o && o.error) || "Couldn't save that")
            hs.load()
        })
    }
    onVisibleChanged: if (visible) load()
    Component.onCompleted: if (visible) load()

    component Line: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Lab: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6; color: app.th.muted }

    GridLayout {
        Layout.fillWidth: true; columns: width > 900 ? 2 : 1; columnSpacing: 14; rowSpacing: 14
        Panel {
            Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c1
            ColumnLayout {
                width: parent.width; spacing: 10
                SectionHead { text: "The circle on Home"; block: app.th.c1 }
                Lab { text: app.th.up("Close finished tasks after") }
                SegPick { objectName: "closeAfter"; options: [[1, "1 day"], [3, "3 days"], [7, "7 days"], [0, "Never"]]; value: hs.days
                          onPicked: function(v) { if (!hs.busy && v !== hs.days) { hs.days = v; hs.save("close_after", v) } } }
                Sub { text: hs.days === 0 ? "Finished tasks stay until you close them. When the circle is full, the oldest are left off it."
                          : "A finished task with no activity for " + (hs.days === 1 ? "a day" : hs.days + " days")
                            + " closes by itself and moves to History, where you can reopen it. Opening it or writing in it starts the days again." }
                Sub { text: "Never closed by itself: a task that needs you, a routine, or a task waiting on Remember this?" }
                Lab { text: app.th.up("Most tasks at once") }
                SegPick { options: [[8, "8"], [14, "14"], [20, "20"]]; value: hs.most
                          onPicked: function(v) { if (!hs.busy && v !== hs.most) { hs.most = v; hs.save("home_max", v) } } }
                Sub { text: "When there are more, the oldest finished tasks are left off first." }
            }
        }
        Panel {
            Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; stripe: app.th.c2
            ColumnLayout {
                width: parent.width; spacing: 10
                SectionHead { text: "What shows"; block: app.th.c2 }
                Line { text: "Running tasks, tasks that need you and repeating tasks always show, however old they are." }
                Lab { text: app.th.up("On the circle now") }
                Line { font.weight: Font.DemiBold
                       text: !hs.win ? "Reading the Home screen…"
                             : (hs.win.always || 0) + (hs.win.finished || 0) === 0 ? "No tasks yet."
                             : ((hs.win.always || 0) + (hs.win.finished || 0)) + " tasks: " + (hs.win.always || 0) + " running, waiting or repeating, "
                               + (hs.win.finished || 0) + " finished" }
                Sub { visible: !!hs.win; text: hs.win ? hs.win.words + "." : "" }
                Line { visible: !!hs.win && hs.win.left_off > 0; color: app.th.amberText
                       text: hs.win ? (hs.win.left_off === 1 ? "1 older finished task is" : hs.win.left_off + " older finished tasks are") + " left off. They are still in History." : "" }
                Btn { small: true; text: "Open Home"; onClicked: { app.viewPick = "home"; app.page = "desk" } }
            }
        }
    }
}
