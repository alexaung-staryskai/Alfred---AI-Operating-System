import QtQuick
import QtQuick.Layouts

// Settings > Storage > Memory > Finding notes (v0.8, memfind.py). How a task finds its memory notes: how strict the
// match is, how many looked-up notes a task gets, how many "Always in mind" notes every task gets, the words given to
// the AI, and whether the archive (cold notes) is searched when little matches. "Try an ask" shows which notes an ask
// would get and why, and which were left out and why; it only reads. Reset to defaults puts the five back.
// GET /api/settings, POST /api/settings {memory_match|memory_lookup|memory_hot|memory_words|memory_archive},
// POST /api/memory/try {text, overrides}, POST /api/memory/finding/reset. Human-only: the AI has no tool for these, and
// the prompt guard refuses and logs an ask to change them. Licensed under the Apache License, Version 2.0.
Panel {
    id: fm
    property var d: ({})                  // GET /api/settings
    property string ask: ""
    property var tried: null              // POST /api/memory/try
    property bool busy: false
    signal changed()
    stripe: app.th.c2
    readonly property var modeWords: ({
        balanced: "Both searches agree, or one is very sure. Fewer wrong notes, and the right ones still come.",
        strict: "Both the word search and the meaning search must find a note. The fewest notes.",
        loose: "Either search is enough, as before v0.8. More notes, some of them off the point." })
    function save(k, v) {
        fm.busy = true
        var b = {}; b[k] = v
        app.api("POST", "/api/settings", b, function(o, code) {
            fm.busy = false
            if (code !== 200) app.say((o && o.error) || "Couldn't save that")
            fm.changed()
            if (fm.ask.trim()) fm.tryAsk()
        })
    }
    function reset() {
        fm.busy = true
        app.api("POST", "/api/memory/finding/reset", {}, function(o, code) {
            fm.busy = false
            app.say(code === 200 ? "Finding notes is back to its defaults." : ((o && o.error) || "Couldn't reset"))
            fm.changed()
            if (fm.ask.trim()) fm.tryAsk()
        })
    }
    function tryAsk() {
        if (!fm.ask.trim()) { fm.tried = null; return }
        app.api("POST", "/api/memory/try", { text: fm.ask }, function(o, code) { if (code === 200 && o) fm.tried = o })
    }
    function hook(w) {       // snapshot hook mem-try-<words, _ for space>: the box filled in and tried
        if (w.indexOf("mem-try-") === 0) { fm.ask = w.substring(8).replace(/_/g, " "); askBox.text = fm.ask; fm.tryAsk() }
    }
    readonly property bool atDefaults: !!d.memory_defaults && d.memory_match === d.memory_defaults.memory_match
        && d.memory_lookup === d.memory_defaults.memory_lookup && d.memory_hot === d.memory_defaults.memory_hot
        && d.memory_words === d.memory_defaults.memory_words && d.memory_archive === d.memory_defaults.memory_archive

    component Lab: Text { textFormat: Text.PlainText; font.family: app.th.font; font.pixelSize: app.fs(11); font.weight: Font.DemiBold; font.letterSpacing: app.th.caps ? 1.2 : 0.6; color: app.th.muted }
    component Sub: Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted }
    component Pick: RowLayout {
        property string label: ""
        property string help: ""
        default property alias rest: holder.data
        Layout.fillWidth: true; spacing: 12
        ColumnLayout { Layout.fillWidth: true; spacing: 2
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: parent.parent.label; font.family: app.th.font; font.pixelSize: app.fs(14); color: app.th.text }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: text !== ""; text: parent.parent.help; font.family: app.th.font; font.pixelSize: app.fs(12); color: app.th.muted } }
        RowLayout { id: holder; spacing: 6; Layout.alignment: Qt.AlignTop }
    }
    component NoteRow: RowLayout {        // one note in Try an ask: its words, then why
        property var n: ({})
        property bool kept: true
        Layout.fillWidth: true; spacing: 8
        Rectangle { width: 8; height: 8; radius: 4; Layout.alignment: Qt.AlignTop; Layout.topMargin: 6
                    color: parent.kept ? app.th.good : app.th.muted }
        ColumnLayout { Layout.fillWidth: true; spacing: 1
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; text: parent.parent.n.text || ""
                   font.family: app.th.font; font.pixelSize: app.fs(13); color: app.th.text }
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: parent.parent.n.why || ""
                   font.family: app.th.font; font.pixelSize: app.fs(12); color: parent.parent.kept ? app.th.text : app.th.muted; opacity: parent.parent.kept ? 0.8 : 1 } }
    }

    ColumnLayout {
        width: parent.width; spacing: 12
        RowLayout { Layout.fillWidth: true
            SectionHead { text: "Finding notes"; block: app.th.c2; Layout.fillWidth: true }
            Btn { objectName: "memReset"; small: true; kind: "ghost"; text: "Reset to defaults"; enabled2: !fm.busy && !fm.atDefaults; onClicked: fm.reset() } }
        Sub { text: "Which memory notes a task gets. A word search and a meaning search look for notes that fit the ask; common words like “find” or “from” are ignored. Only you can change these." }
        Pick { label: "How strict"; help: fm.modeWords[fm.d.memory_match || "balanced"] || ""
            SegPick { objectName: "memMatch"; options: [["balanced", "Balanced"], ["strict", "Strict"], ["loose", "Loose"]]; value: fm.d.memory_match || "balanced"
                      onPicked: function(v) { if (!fm.busy) fm.save("memory_match", v) } } }
        Pick { label: "Looked-up notes per task"; help: "The best matches a task gets, on top of the notes always given."
            SegPick { options: [[2, "2"], [4, "4"], [8, "8"]]; value: fm.d.memory_lookup || 4; onPicked: function(v) { if (!fm.busy) fm.save("memory_lookup", v) } } }
        Pick { label: "Notes always given"; help: "“Always in mind” notes every task gets. The rest are still searched like any note."
            SegPick { options: [[4, "4"], [8, "8"], [12, "12"]]; value: fm.d.memory_hot || 12; onPicked: function(v) { if (!fm.busy) fm.save("memory_hot", v) } } }
        Pick { label: "Words given to the AI"; help: "All the notes a task gets fit in this many words."
            SegPick { options: [[300, "300"], [600, "600"], [1200, "1200"], [2000, "2000"]]; value: fm.d.memory_words || 600
                      onPicked: function(v) { if (!fm.busy) fm.save("memory_words", v) } } }
        Pick { label: "Search the archive when little matches"; help: "Old notes in the archive are searched only when fewer than 2 notes fit."
            Switch2 { on: fm.d.memory_archive !== false; enabled2: !fm.busy; onToggled: fm.save("memory_archive", !on) } }
        Sub { visible: fm.d.memory !== undefined && fm.d.memory.meaning === false; color: app.th.amberText
              text: "The meaning search is off (no meaning model is running), so a note needs two real words in common with the ask, or one with Loose." }

        // ---- Try an ask
        Rectangle { Layout.fillWidth: true; height: 1; color: app.th.line }
        Lab { text: app.th.up("Try an ask") }
        RowLayout { Layout.fillWidth: true; spacing: 8
            Field { id: askBox; Layout.fillWidth: true; placeholder: "Type an ask, like: what does Lena like for her birthday?"
                    onEdited: function(v) { fm.ask = v } onAccepted: fm.tryAsk() }
            Btn { text: "Try"; small: true; enabled2: fm.ask.trim() !== ""; onClicked: fm.tryAsk() } }
        Sub { visible: !fm.tried; text: "Shows which notes this ask would get, and why. Nothing is sent to the AI and nothing is saved." }
        ColumnLayout {
            visible: !!fm.tried; Layout.fillWidth: true; spacing: 6
            Text { textFormat: Text.PlainText; Layout.fillWidth: true; wrapMode: Text.WordWrap; font.family: app.th.font; font.pixelSize: app.fs(13.5); font.weight: Font.DemiBold; color: app.th.text
                   text: !fm.tried ? "" : (fm.tried.used || []).length === 0 ? "No looked-up notes for this ask."
                         : "Would use " + fm.tried.used.length + " looked-up note" + (fm.tried.used.length === 1 ? "" : "s")
                           + ", plus " + (fm.tried.always || []).length + " always given" }
            Repeater { model: fm.tried ? fm.tried.used || [] : []
                       delegate: NoteRow { n: modelData; kept: true } }
            Sub { visible: !!fm.tried && (fm.tried.ignored || []).length > 0
                  text: fm.tried ? "Common words ignored: " + (fm.tried.ignored || []).join(", ") : "" }
            Lab { visible: !!fm.tried && (fm.tried.left_out || []).length > 0; text: app.th.up("Left out"); Layout.topMargin: 4 }
            Repeater { model: fm.tried ? (fm.tried.left_out || []).slice(0, 5) : []
                       delegate: NoteRow { n: modelData; kept: false } }
        }
    }
}
